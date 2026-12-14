# Decisiones de ingeniería · Ticketera Virtual

**UNLP · Grupo 3.** Registro iniciado el 16/11/2026. Los identificadores ADR-001–030 son estables. Se ordenan por fase; «implementada» describe el software y no acredita por sí sola la ratificación formal de un contrato. Los registros diarios y comandos permanecen en las [bitácoras](docs/bitacora-documentacion.md#inventario). El detalle contemporáneo anterior a esta edición se conserva en `532a945:DECISIONES-consolidado.md`.

**Índice:** [Base](#base) · [Etapa I](#nucleo) · [Integración I](#integracion-i) · [Planificación II](#plan-ii) · [Bloque C y coordinación](#bloque-c) · [Evolución del asistente y persistencia](#evolucion) · [Validación y pendientes](#cierre).

<a id="base"></a>
## 1. Base de trabajo y arquitectura inicial · noviembre

El 17/11 se comprobó en Ubuntu Server 24.04 (acceso desde Windows por SSH) que `dev`, `demo-api`, PostgreSQL y RabbitMQ podían convivir en Compose: resolución DNS y conexiones TCP, no venta de entradas. El Dev Container disponía de Python 3.12.16, OpenCode 1.19.5 y OpenSpec 2.0.0. La primera infraestructura quedó integrada en `5bb63cf`. Las decisiones siguientes explican el paso de ese prototipo al núcleo de negocio.

| ID | Elección frente a la alternativa | Consecuencia y estado al cierre |
|---|---|---|
| ADR-001 | Git y GitHub en vez de entregar carpetas. | Una base común, versiones y comparación entre ramas. Secretos fuera del historial. |
| ADR-002 | Ramas pequeñas y Conventional Commits, con PR y revisión previstos frente al merge unilateral. | Se usaron ramas por servicio, por bloque y de integración. Un merge identifica código integrado, no prueba quién lo revisó; no se presume protección de ramas. |
| ADR-003 | Separar herramientas (`dev`) de procesos en ejecución (`demo-api`, bases y luego APIs). | El prototipo general no equivale a la demo integrada. Compose coordina contenedores, no los aloja dentro de `dev`. |
| ADR-004 | Dev Container común en lugar de instalaciones manuales por integrante. | En Ubuntu, `/workspace` monta el mismo directorio de trabajo del host; editar no exige sincronizar copias. No hay reproducción completa acreditada en cada plataforma. |
| ADR-005 | Python 3.12/FastAPI para los tres servicios iniciales, frente a stacks heterogéneos. | Validación y pruebas comparables, despliegues independientes. Stack también empleado en Assistant. |
| ADR-006 | Una instancia y una base PostgreSQL 17 con tres esquemas, en lugar de servidores separados. | Cada servicio migra y opera su esquema; comunicación por contrato, sin joins entre dominios. ADR-025 añade el cuarto esquema. |
| ADR-007 | REST para decisiones inmediatas y RabbitMQ 4 para hechos de negocio, en vez de usar un único transporte. | La proyección de publicación es eventual; el stock se protege localmente. |
| ADR-008 | Especificar comportamientos antes de generar cambios con IA. | Aclara quién produce y quién consume. ADR-016/017 desarrollan el proceso; la spec no reemplaza el criterio humano. |
| ADR-009 | Tres dominios para I: Identity, Event y Sales. | Inventario y compra comparten transacción; pagos y notificaciones no se separaron como servicios. Una Saga quedó como posibilidad, no como implementación. |
| ADR-010 | Combinar pruebas por componente, integración y CI en vez de depender de una demo manual. | La CI implementada cubre Ruff y pytest de tres servicios; contratos y recorridos desplegados se verificaron además fuera de la matriz. |
| ADR-011 | Contract First frente a inferir interfaces solo del código. | OpenAPI v1 y JSON Schema versionados. Compatibilidad probada y aprobación grupal son afirmaciones distintas. |
| ADR-012 | JWT RS256, JWKS y RBAC frente a introspección por cada llamada. | Firma privada en Identity; cada consumidor valida firma, audiencia, sujeto, rol y, cuando corresponde, propiedad. |
| ADR-013 | Reservas temporales, bloqueos de fila para asientos, decremento condicional para cupos e idempotencia. | Evita sobreventa y doble emisión. La llamada de verificación a Event queda fuera de la transacción de reserva. La guarda temporal usa el reloj de BD. |
| ADR-014 | Pago simulado dentro de Sales, no pasarela externa. | Aprobación, rechazo, liberación y ticket tienen resultado terminal recuperable por clave; no hay cobro bancario. |
| ADR-015 | Middleware de correlación y logs HTTP sin cuerpos ni credenciales. | Permite seguir errores y medir duración, sin convertir logs en un historial privado. No se declara una plataforma de trazas distribuida. |

<a id="nucleo"></a>
## 2. Etapa I · del contrato a servicios comprobables

| ID y período | Problema, decisión y resultado |
|---|---|
| ADR-016 · corte del 22/11 | Combinar requisitos observables de OpenSpec con contratos REST y de mensaje. Event pudo probar publicación contra un doble de Sales antes de la integración. La especificación compartida no equivale a su ratificación. |
| ADR-017 · noviembre | Acotar cada sesión de OpenCode por tarea, archivos y evidencia. Una propuesta de dependencia de testing se corrigió al contrastarla con el entorno. Una migración sobre una base local mostró por qué se debe autorizar explícitamente el destino y usar bases descartables. |
| ADR-018 · noviembre | Event avanzó por API y persistencia (`97515c6`), JWT (`58c9e9e`), readiness (`100f1c2`), Outbox atómico (`4fcf42b`) y worker (`a650875`). La entrega es al menos una vez: confirmar en el broker y perder el marcado en BD puede duplicar el mensaje. No hay backfill automático para publicaciones anteriores. |
| ADR-019 · noviembre | Separar credenciales de usuario y de servicio y validar JWKS. La política preliminar de token interno fue reemplazada por la emisión dinámica de ADR-022; no se mantiene un bearer estático compartido. |
| ADR-020 · ES7, noviembre | Verificar Event y worker contra PostgreSQL descartable y RabbitMQ existente con topología temporal (`f0cc154`). Se verificó publicación real, con Identity y Sales simulados; la integración trilateral vino después. |
| ADR-021 · planificación de Sales y corte del 02/12 | Concentrar inventario general/numerado, reserva, expiración y compra en Sales. Reserva `HELD` con TTL configurable; `CONSUMED`, `CANCELLED` o `EXPIRED` liberan o consumen según la transición. Ante replay se reproduce el resultado terminal, no el pago. La política administrativa sobre inventarios ajenos sigue sujeta a ratificación. |

**Identity y persistencia.** La normalización de email, el hash, la unicidad y la asignación pública exclusiva de `CUSTOMER` se prueban por separado de la provisión de roles privilegiados. El arnés B6 exige control sobre base, roles, red, material RSA y versiones del driver; corregir el entorno ante una incompatibilidad no significa relajar las guardas. Ver [desarrollo y evidencia Identity](services/identity-service/docs/bitacora.md).

<a id="integracion-i"></a>
## 3. Integración y cierre técnico de I · 08–10/12

**ADR-022 · autenticación interna.** En P0 (`1e83d0c`) se eligió la alternativa B: credenciales distintas por servicio y emisión RS256 corta desde Identity frente a un token fijo o una identidad genérica. P1 implementó el emisor; P2 y P3 implementaron los clientes. JWT de servicio: `aud=ticketera-internal`, `SERVICE`, TTL hasta 120 s, margen de renovación de 30 s, caché por proceso y *single-flight*. Readiness admite solo `event-service`; el GET interno de Event solo `sales-service`. Un error de token no es lo mismo que JWKS indisponible. El único replay de GET por expiración no habilita repetir escrituras. Se verificó en Ubuntu con la excepción HTTP aislada; TLS operativo fuera de ese entorno no quedó acreditado. [Matriz de reglas](docs/contracts-etapa-1.md).

**ADR-023 · Inbox de Sales.** Un Outbox por sí solo no resuelve duplicados en el consumidor. Sales confirma Inbox y proyección versionada en una transacción y hace ACK después del commit. Cola durable y DLQ; reintentos acotados, contador volátil, reprocesamiento manual. El smoke SALES-B comprobó entrega, deduplicación y no regresión de versión con RabbitMQ real; no provocó un fallo real de DLQ ni una caída entre commit y ACK.

**ADR-024 · acceso web.** Se eligió HTML/JS con Nginx same-origin y publicación solo en loopback frente a exponer las APIs por separado. Añadir una segunda red solo a `web` permitió el acceso desde navegador manteniendo la red interna aislada. La demo de organizador y comprador confirmó dos entradas y stock 98/100. En I, la consulta por ID obligaba al navegador a recordar compras; el JWT era de sesión. ADR-029 reemplaza el historial local; no cambia el consentimiento ni la autoridad transaccional. [Matriz de cumplimiento](docs/cumplimiento-etapa-1.md).

El arranque limpio exigió corregir la representación de `network_mode: none` y el aprovisionamiento de PG17. Las pruebas anteriores de conectividad o con dobles no se reinterpretan como E2E. Etapa I llegó a `test` mediante PR #4 y a `main` mediante PR #5; la existencia de esos merges no demuestra ratificación individual de todas las decisiones.

<a id="plan-ii"></a>
## 4. Etapa II · planificación del 10/12 y decisiones de A, B y C

La versión común `42bf450` fijó interfaces antes del desarrollo en paralelo. Integración planificada por PR de cada bloque hacia `test`; integración efectiva por merges en `integration/etapa-2`. [Diseño y propiedad de componentes](openspec/changes/archive/2026-12-14-etapa-2-ia-cache/design.md).

| ID / bloque | Alternativa elegida y consecuencia comprobable |
|---|---|
| ADR-025 · A | Assistant FastAPI y pgvector en esquema propio frente a leer tablas vecinas o sumar otra base. Búsqueda exacta suficiente para el catálogo académico. Grants de migración y runtime distintos. |
| ADR-026 · A | MiniLM multilingüe en CPU y pesos precargados frente a cómputo externo para cada búsqueda. Consulta, preferencias e historial reordenan el resultado; generación RAG opcional, sin entrenamiento ni LangChain. La afinidad puede dominar una consulta actual: no se garantiza la pertinencia. |
| ADR-027 · A | Reconciliación periódica por REST en vez de ampliar el contrato RabbitMQ. Incluye catálogo previo; se conserva la generación anterior ante barrido incompleto y se verifica el detalle antes de recomendar. |
| ADR-028 · B | Redis cache-aside solo para páginas públicas anónimas, TTL 30 s e invalidación tras commit. No incluye disponibilidad ni datos privados. **Objetivo**: mejorar p95 caliente en 20 %; **observación local**: 71,98 % por mediana de corridas, con coste en frío. [Medición original](docs/benchmarks/catalog-cache-b4.md). |
| ADR-029 · C | Nueva lectura Sales de compras confirmadas propias, con cursor y filtro por sujeto antes de paginar. Sustituye la lista de IDs del navegador y permite cambiar de dispositivo sin replicar historiales en Assistant. |
| ADR-030 · C | Herramientas de lectura y preparación frente a venta automática. Borrador privado con cuerpo, titular, clave y vencimiento; reserva y compra exigen confirmaciones separadas. Sales conserva la última decisión. Sin precio informado no se inventa un importe. |

<a id="bloque-c"></a>
## 5. Antecedentes de la primera entrega y coordinación del bloque C

**Antecedentes.** En I, coordinar las actividades, sostener su continuidad y esperar componentes dependientes afectó los tiempos previstos para la primera entrega. Integrar JWT interno, catálogo, inventario y mensajería requirió resolver discrepancias que las pruebas de cada servicio no podían mostrar. Es una experiencia de planificación y riesgo del equipo: no cabe atribuir todos los retrasos a un integrante ni a los modelos. De allí surgió la necesidad de seguimiento frecuente y decisiones de continuidad antes del vencimiento de un plazo.

**Decisión de continuidad.** En II se distribuyeron A, B y C en ramas independientes sobre una base, especificaciones y contratos previamente acordados para el desarrollo. Las cuotas de los planes gratuitos de IA y sus tiempos de renovación interrumpieron sesiones. Con el plazo de entrega próximo y otros bloques dependiendo de las interfaces de C, se acordó avanzar también en otra rama para evitar detener la integración. Esto permitió integrar A (`00fb531`, merge `45b4248`), B (`0d16c45`, `4db00b3`) y C (`246978f`, `1940dba`), validar el conjunto y continuar con chat RAG y Gemini. El integrante originalmente responsable siguió trabajando y publicó su implementación independiente.

| Evidencia Git de C | Variante incorporada (`feature/assistant-tools-ui-c`, `246978f`) | Variante independiente (`origin/feature/assistant-tools-ui`, `3e77c87`) |
|---|---|---|
| Organización y persistencia | `actions/preparation.py`, `confirmation.py`, `store.py`; migración `0003_private_actions` encadenada. | `preparations.py`, `service.py`, `repository.py`; plantilla `migrations/actions_revision.py.template`. |
| Herramientas e historial | Registro con modelos de frontera y lecturas separadas; consulta paginada Sales. | Contratos, errores, dependencias y clientes HTTP en módulos distintos; cursor propio y revisión `0005_purchase_history_index`. |
| Frontend | Lógica conversacional en `services/web/assistant.js`, pruebas jsdom. | Otra organización en `index.html`, pruebas y guía propia del flujo. |

Base común verificable: `git merge-base 246978f 3e77c87` → `42bf450`. Para profundizar sin cambiar de rama: `git diff --stat 246978f 3e77c87 -- services`. La comparación describe **estructuras**: no se ejecutaron ambas soluciones en condiciones equivalentes ni se demostró equivalencia funcional, calidad relativa o causalidad exclusiva del modelo utilizado. Influyeron también el contexto, la sesión y las decisiones de implementación.

**Resolución y aprendizaje.** Por acuerdo entre los integrantes involucrados se conservó la implementación previamente integrada, priorizando estabilidad, evidencia ya obtenida y plazo. La alternativa sigue disponible para evaluación y eventual incorporación selectiva de mejoras. SDD alineó los requisitos y facilitó el reemplazo de dobles por servicios reales, pero no fijó por sí mismo migraciones compatibles ni una única estructura interna. Para próximos trabajos se recomiendan puntos de control sobre interfaces, avisos tempranos de cuota, criterios de persistencia explícitos y un traspaso documentado antes de reasignar una tarea. Una investigación futura podría variar modelos con spec, base y pruebas constantes y comparar cumplimiento, legibilidad, mantenibilidad, cobertura, rendimiento y coste de integrar. Los datos de esta entrega no constituyen ese experimento.

<a id="evolucion"></a>
## 6. Del ranking a la conversación, seguridad y persistencia

| Fase | Decisión y motivo | Límite |
|---|---|---|
| I1–I4, integración | Componer una vez el registro cerrado, compartir la lectura autorizada de historial y separar escritor Sales del chat. Probar catálogo de 15 eventos y perfiles contrastantes antes de añadir generación. | Un resultado de similitud no confirma fecha, stock ni titularidad. |
| A6–A8 | Gemini presenta solo fuentes públicas y verificadas; buscador y chat son vistas independientes. Modo deshabilitado mantiene el descubrimiento. Secreto en montaje privado y salida externa solo para Assistant. | La red con salida no es por sí sola un filtro de destinos. No se persiste conversación. |
| A8.1–A8.2 | Tras perder la configuración de `/dev/shm` se constató que la corrida tmpfs anterior también había perdido datos. Vault privado para configuración; para nuevas corridas persistentes, volúmenes `pgdata` y `rabbitmq_data`, `identity_seed` y restauración de tmpfs de Identity. | Recuperar configuración no recupera datos de tmpfs. Redis y clave Gemini siguen descartables; persistencia local no es backup externo. |
| A9 | Intención estructurada con resolución local frente a exponer herramientas ejecutables al modelo. Una llamada como máximo, foco público efímero revalidado, selección inequívoca o aclaración. | No hay ejecución por texto; el cliente confirma la propuesta correspondiente. Compra iniciada enteramente por lenguaje natural pendiente de prueba integral real. |
| A9.4 parcial | `851f51e` alinea los campos nulos reales de Event; `923fd92` permite variar modelo y timeout sin cambiar código. | El cambio a Gemini 3.1 Flash Lite con 8 s permitió una consulta y también se observó fallback; no garantiza disponibilidad. |

<a id="cierre"></a>
## 7. Validaciones, decisiones vigentes y deuda de entrega

Las cifras 1224 y 1365 en `c3e98b2`, y 1388 en una revisión posterior, son sumas históricas por servicio. La regresión de I alcanzó 1440; la final de II, 1677 en `3d31f06`. La CI #26 sobre `532a945` acreditó el subconjunto de tres servicios (1462 según la evidencia de la entrega). El arreglo instaló Redis en el job Event después de nueve skips: no se eliminaron pruebas para obtener verde. El check final de Ubuntu acredita Nginx, migración, salud y fronteras HTTP; las comprobaciones funcionales se registran por separado en la [bitácora de integración](docs/bitacora-integracion-etapa-2.md).

La decisión vigente es congelar funcionalidad, mantener explícitas las tareas parciales y diferir la estabilización externa, A10 y la Etapa III. Revisiones formales, fallo independiente desplegado de Sales, TLS productivo, reproducción en otros equipos y DLQ real no se deducen de una CI verde. El archivo de OpenSpec requiere decisión explícita tras revisar esas limitaciones; no modifica ni borra la contribución alternativa de C.
