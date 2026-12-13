# Diseño de integración para el 14/12

## Context
Identity firma JWT RS256 y publica JWKS. Event permite listar páginas públicas o consultar un evento; Sales tiene disponibilidad, reserva, compra y consulta por ID, pero ningún listado por titular. El índice del navegador no prueba titularidad ni completitud. El proxy de `services/web` ya ofrece un único origen. Ver `proposal.md` para el alcance.

## Goals / Non-Goals
Los tres bloques parten de los mismos ejemplos v1 y deben poder sustituir sus dobles sin cambiar consumidores. No hay joins entre esquemas, acceso del modelo a URLs libres, memoria persistente de conversación ni obligación de Redis para comprar. No se publican precios ni se cambia el pago simulado.

## Decisions

### Composición y propiedad (rutas de implementación futuras)

| Ruta | Dueño | Interfaz / límite |
|---|---|---|
| `services/assistant-service/app/{domain,application,ports,adapters,api}` | A | FastAPI hexagonal; `application/recommendations`, puertos de embeddings, índice, generación y herramientas. API de chat y recomendaciones. |
| `services/assistant-service/app/bootstrap.py` | A | Único punto de composición. Construye puertos, llama una vez a `tools.registration.register_tools(registry, deps)` de C, registra aparte `actions.router` de C con autenticación. En pruebas puede inyectar un registro simulado. |
| `services/assistant-service/app/{tools,actions}` | C | `tools/registration.py` registra los siete nombres del contrato; `actions/` posee persistencia, ruta de confirmación y cliente de escritura Sales. Ningún handler registrado recibe el cliente de escritura. |
| `services/assistant-service/migrations/` | A coordina con C | A: catálogo/vector; C: acciones privadas, con revisiones encadenadas acordadas. No compartir sesiones SQL con Event o Sales. |
| `services/sales-service/` y `services/web/` | C | Lectura de compras propias; UI y proxy `/api/assistant/` hacia Assistant sin exponer rutas internas. Revisión Sales para el delta de lectura. |
| `services/event-service/`, `integration/etapa-2/benchmark/` | B | Caché pública y medición; contrato Event existente inalterado. |
| `integration/etapa-2/` fuera del benchmark | Coordinación | Recorrido real de A+B+C, resultados y limitaciones. |
| `docs/api/`, este change, ADR, Compose, `.env.example`, Nginx y CI | Coordinación | Propuesta de diff por productor, acuerdo del consumidor y revisión del coordinador; no editar en paralelo. Cada bloque actualiza solo sus casillas al aportar evidencia. |

### Interfaz A ↔ C
Contratos normativos en `docs/api/assistant-openapi.yaml`, `sales-openapi.yaml` y `assistant-tools/tools.yaml`. Dentro del proceso (no RPC), `registry.register(name, handler)` acepta un nombre único; `registry.invoke(call, ctx)` valida argumentos y resultado. El handler recibe `(args, ctx)` y devuelve el valor indicado por `x-result-schema` en la variante de `call`. Fallos normalizados con `ErrorResponse` y estado HTTP equivalente; un timeout no equivale a cero resultados. `ctx` contiene `subject`, roles, bearer y `correlationId` creados por middleware, nunca por el modelo. Los resultados privados se renderizan en servidor, no se serializan completos hacia el proveedor.

C aporta `deps.catalog` (listado/detalle público) y `deps.history` (página propia con JWT) a A mediante adaptadores sustituibles. A aporta `deps.recommend(args, ctx)` a C: `get_recommendations` lo invoca directamente, sin volver al chat ni invocarse a sí misma. El ranker consume `deps.history` y `deps.catalog`, no el registro. `list_events/get_event` llaman a Event; `get_availability/get_my_history` a Sales; `prepare_*` solo usan lecturas y almacenamiento local. El adaptador de confirmación usa el bearer de la petición actual y nunca persiste tokens. Todos propagan `X-Correlation-ID`. Las tarjetas se construyen a partir de resultados tipados, no de JSON libre del LLM.

### Índice y recuperación
Un worker de A ejecuta un barrido inmediatamente al arrancar y luego cada `ASSISTANT_SYNC_INTERVAL_SECONDS=300` desde el fin del anterior, sin solapamiento (lock por índice). GET anónimo `/v1/events?page=N&pageSize=50` (`ASSISTANT_SYNC_PAGE_SIZE`, 1–100); `ASSISTANT_HTTP_TIMEOUT_SECONDS=3` por petición. Solo `PUBLISHED`. Identidad `(eventId, modelo/revisión)`; comparar versión y hash del texto antes de recalcular. Texto: título, descripción, recinto, ciudad y fecha. `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, 384 dimensiones, CPU; fijar revisión inmutable al empaquetar y precargar pesos. Cambio de modelo: construir otra generación y conmutar solo al completarla.

Publicar el lote reconciliado atómicamente tras recorrer todas las páginas; si cambian totales, hay duplicados, falta una página o falla el encoder, descartar el barrido y conservar generación anterior. Ante ausencia, consultar detalle público para descartar corrimiento de página; retirar solo por 404/no público, nunca por timeout. Reintentos de barrido con backoff 5–60 s configurable; registrar última sincronización exitosa, filas y errores. Sin índice inicial utilizable, comunicar indisponibilidad. Con índice anterior, revalidar candidatos vía detalle público antes de mostrarlos, omitir no públicos/pasados o no verificables. La paginación no es un snapshot: la convergencia es eventual.

### Personalización y proveedor
Recuperar candidatos por similitud coseno en pgvector (búsqueda exacta). Reordenar por similitud con consulta, preferencias declaradas y centroide de descripciones públicas asociadas a eventos del historial confirmado del sujeto. Considerar hasta las 20 compras más recientes; omitir metadatos ya no disponibles. Normalizar pesos sobre señales presentes; desempatar por `eventId`. Un motivo identifica las señales usadas, sin exponer tickets. La evaluación varía historial y preferencias por separado, con consulta y candidatos fijos. No persistir perfiles privados en el índice.

Puerto LLM configurable por proveedor, URL de despliegue permitida, modelo, secreto de entorno y tiempo máximo (8 s por defecto). Recibe solo contexto público y señales minimizadas, nunca el JWT, tickets ni historial bruto. Texto del usuario y catálogo son datos. Salida inválida o fuera de plazo: plantilla con fuentes verificadas y aviso. Sin LangChain: un flujo explícito permite probar el mismo ranking sin generación.

### Borradores y ejecución
**Entrada conversacional A9.** El chat elegirá una sola ruta por turno: comando local, interpretación estructurada o presentación RAG. Una interpretación nunca desencadena otra generación. Gemini devuelve una intención con indicios de evento, zona, referencia, cantidad y asientos, sin herramientas ejecutables. Solo recibe una proyección acotada del mensaje actual: vocabulario de la ticketera y referencias efímeras en lugar de nombres y texto libre; las referencias se restituyen localmente. No se envían turnos anteriores, recibos ni contexto de autenticación. Salida inválida, ambigua o proveedor ausente: aclaración o comando estructurado, sin despacho especulativo.

El servidor resolverá el título por igualdad normalizada y luego por coincidencia parcial única en el catálogo público; un listado incompleto no demuestra unicidad. Verificará detalle y stock antes de preparar. Solo se infiere una zona si es la única válida para la selección; en zonas numeradas se solicitan los asientos por el mecanismo actual. El foco público opcional del navegador es efímero, no autentica y se revalida. Para comprar se examinan recibos propios de Assistant vigentes y no consumidos: con uno se prepara; con varios se pide distinguirlos, nunca se elige por recencia. La búsqueda independiente y las dos confirmaciones quedan fuera del intérprete.

Solo CUSTOMER; Sales conserva el control final. `prepare_reservation` consulta detalle público y disponibilidad autoritativa; distingue cantidad GENERAL y asientos NUMBERED. Guarda en `assistant` sujeto, cuerpo exacto, operación, selección mostrada, `actionId`, clave Sales única, estado y caducidad (5 min). Para `prepare_purchase` se acepta únicamente una reserva propia confirmada por Assistant con recibo Sales persistido; la caducidad nunca excede `Reservation.expiresAt`. No hay GET de reserva en Etapa I: no inferir titularidad de un UUID ni volver a exigir disponibilidad libre para asientos ya retenidos. Las reservas creadas fuera del chat conservan su flujo de compra original.

Primera confirmación: verificar sujeto, borrador vigente y condiciones observables; si cambian, devolver conflicto y preparar de nuevo. Transición atómica de preparado a envío, antes del POST; nunca mutar cuerpo/clave. Sales decide el resultado transaccional. Tras respuesta perdida, mantener resultado desconocido y repetir el mismo POST idempotente; no aplicar caducidad de primer uso al replay iniciado. Persistir recibo terminal, servirlo en doble clic, incluso tras reinicio. Descartar tarjeta no revierte una operación ya enviada. No hay reintento automático por el LLM.

### Redis y protocolo de medición
Caché-aside únicamente en listado anónimo validado. Clave `catalog:v1:<generation>:<page>:<pageSize>`; generación renovada tras commit que afecta visibilidad/orden/contenido. Un lector concurrente rellena solo en su generación original. `CATALOG_CACHE_ENABLED`, `CATALOG_CACHE_TTL_SECONDS=30`, timeout Redis 100 ms. No almacenar errores ni datos de sesión. Desactivar o fallar Redis deriva al repositorio Event.

B entrega dataset fijo, comando, versiones y datos crudos. Misma máquina, páginas, concurrencia y duración; tres repeticiones alternando orden. Deshabilitado: acceso directo; frío: vaciar solo namespace de prueba y registrar primeras lecturas miss; caliente: precargar esas páginas antes de medir. Informar número de muestras, percentiles, tasa, errores, hits/misses y consultas al origen. Reducción = `100 * (1 - mediana(p95 caliente)/mediana(p95 deshabilitado))`. El 20 % es hipótesis experimental, no garantía ni condición para aceptar un informe válido.

## Risks / Trade-offs
- Sin conectividad/modelo → precarga y proveedor simulado para pruebas; identificar claramente demo degradada.
- Consistencia eventual → ningún embedding o página en Redis autoriza una operación de negocio.
- Reloj y concurrencia → tiempos UTC del servidor, dueño y caducidad verificados en cada primera confirmación.
- Historial vacío, parcial por paginación o inaccesible → declarar solo señales utilizadas; no reconstruir historial desde el navegador.

## Migration Plan
Integrar contratos primero en `test`; A/B/C desarrollan en paralelo con fixtures. A requiere pgvector en PG17 y grants solo sobre `assistant`; B puede desplegar con caché deshabilitada; C añade lectura Sales compatible con sus clientes actuales. Integrar después proxy, variables y Compose bajo coordinación. Rollback: retirar acceso web a Assistant, desactivar caché y detener worker; preservar recibos pendientes para reconciliación. No revertir transacciones Sales ni eliminar esquemas de Etapa I.
