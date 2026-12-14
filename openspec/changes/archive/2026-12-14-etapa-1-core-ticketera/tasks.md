# Plan de implementación — Etapa I: Event Service

> **Estado al cierre:** conciliación documental contra implementación y evidencias, sin nueva ejecución. La planificación nació en `feature/event-service` y después incorporó Identity, Sales e integración. Los textos fechados describen sus cortes originales. Una casilla abierta puede indicar evidencia parcial o un requisito de revisión, no necesariamente ausencia de código.
> **Fuentes:** `design.md`, `docs/api/events-openapi.yaml`, `docs/api/sales-openapi.yaml`, `docs/events/event.published.v1.schema.json` y specs `event-management` / `event-publication-integration`.

<a id="conciliacion-archivo"></a>
### Conciliación para el archivo · corte de entrega

Se conservaron los 115 criterios originales. **36 → 84 verificados** por revisión de artefactos y resultados ya registrados, sin ejecutar suites. Los hitos P0–P4 y C1–C3 más abajo mantienen su fecha y alcance. Las pruebas de componente no suplen la aprobación de un compañero.

| Casillas regularizadas (48) | Evidencia utilizada |
|---|---|
| 0.2–0.3; 1.1–1.5 | Contratos y deltas presentes; corrección de nulabilidad en `851f51e`; `services/event-service/pyproject.toml`, `app/main.py`, `tests/test_app.py`; Ruff y suite Event documentados. |
| 2.1–2.5; 3.1–3.6 | Migración `0001_create_events` (ventana temporal e índices de catálogo/propietario), tests de migración/repositorio en PostgreSQL descartable y `test_events_api.py` frente a las rutas v1. |
| 4.1–4.6; 5.1–5.6 | `test_auth_jwt.py`, `test_jwks_cache.py`, `test_internal_events_api.py`, `test_http_logging.py`, `test_sales_readiness_http_client.py` y `test_publish_event_api.py`; además del recorrido readiness/publicación en Ubuntu. |
| 6.1–6.5, 6.7; 7.2; 8.2 | Migración `0002_create_outbox_messages`, tests de payload, worker, atomicidad, rollback y dos publicaciones concurrentes; commits `97515c6` a `f0cc154`, suite Event y smoke documentados en la [guía ES7](../../../../services/event-service/integration/README.md). |
| ID-B1.1–.2, ID-C.2, ID-D.2–.4, ID-F.1 | [Bitácora de Identity](../../../../services/identity-service/docs/bitacora.md): B1 (roles y email), B4 (registro); [B5](../../../../services/identity-service/docs/b5-authentication.md): login, perfil, JWT y JWKS; inspección de corrida y uso efectivo en [Ubuntu](../../../../integration/etapa-1/README.md). |
| ID-G.7–.9 | Emisión en P1; suites de ambos consumidores P2/P3 y endurecimiento P4A descritos abajo (incluidos fallos con dobles); identidad de servicio y autorización recíproca ejercidas en el recorrido real P4B. No incluye TLS productivo. |

**Lectura de las 31 casillas abiertas:**

- **Parcial / evidencia específica faltante:** 6.6 (fallo transitorio y retry controlados, sin acreditar aquí caída y recuperación del broker desplegado); 7.1 y 0.4 (alineación y verificaciones de rutas, sin cotejo exhaustivo de cada respuesta/acuerdo); ID-B2.1–.2, B3.1, B4.1–.2, B5.1–.2, C.3, E.1–.2 (hay modelo, migración, endpoints, verificación con dobles y flujos reales; no se extrapola la suite ordinaria a la ejecución completa de la matriz S01–S36, las sondas de rollback/concurrencia ni a cada protocolo originalmente pedido).
- **Pendiente de evidencia de proceso o ratificación:** 0.1, 0.5, 8.1, 8.3–8.5; ID-0.1–.3, C.1, D.1, D.5, F.2 y G.11. El PR #3 integró la rama Event y hay decisiones de BUILD; esto no documenta automáticamente revisión cruzada, autorización previa o tratamiento de observaciones para todos los criterios compuestos. B4 sustituyó el calendario histórico de aprobación separada de persistencia y registro.
- **Diferido / parcial:** ID-G.10 (aprovisionamiento aislado sí, TLS externo no); C3.8 y C3.9 (otros equipos, ratificación y decisión sobre DLQ). No se acredita como ejecutado lo diferido. **C3.10 no ejecutada íntegramente:** el PR de integración existe; el change raíz no fue archivado. Orden y condiciones en la [nota de archivo](../../../../docs/bitacora-documentacion.md#archivo).

## 0. Preparación y contratos (bloqueante para implementación compartida)

> **Seguimiento P4B-A (09/12/2026, `integration/etapa-1`) — CERRADO:** integración real exitosa en Ubuntu (tercer intento). Compose validado, aislamiento B6 inspeccionado, APIs y workers saludables, smoke funcional `PASS` completo. Se marcan 7.3–7.7 como completadas. ID-G.10/11 permanecen abiertas (revisión grupal pendiente). El consumidor RabbitMQ de Sales fue posteriormente implementado y validado en Ubuntu en SALES-B, corrida `etapa1-097dc21845bab49433dea0dcc57a4aaf`. Deuda no bloqueante: deprecación de Pika `BlockingConnection`. Evidencia y comandos: [runbook](../../../../integration/etapa-1/README.md).

- [ ] 0.1 Comprobar que el repositorio está en `feature/event-service` y que no se sobrescriben cambios de terceros.
- [x] 0.2 Verificar la ubicación de los cinco contratos en `docs/` y las dos capacidades OpenSpec en `openspec/changes/etapa-1-core-ticketera/specs/`.
- [x] 0.3 Validar sintaxis y referencias de los tres YAML OpenAPI y del JSON Schema; documentar cualquier incompatibilidad detectada.
- [ ] 0.4 Revisar que `proposal.md`, contratos, `specs`, `design.md` y `tasks.md` utilicen las mismas rutas, estados, campos y nombres de servicio.
- [ ] 0.5 Registrar en el PR que Identity/Sales y sus contratos son **propuestas pendientes de revisión grupal**. No presentarlos como interfaces ya aprobadas.

**Evidencia:** archivos ubicados correctamente, validaciones documentadas, sin modificaciones involuntarias a `main`, `test` ni otros servicios.

## 1. Estructura ejecutable de Event Service

- [x] 1.1 Crear `services/event-service/` con paquetes `app/api`, `app/schemas`, `app/domain`, `app/application`, `app/infrastructure`, `app/core` y `tests`.
- [x] 1.2 Definir dependencias y versiones compatibles con Python 3.12 (FastAPI, Pydantic, SQLAlchemy 2, psycopg, Alembic, httpx, cliente RabbitMQ, pytest y Ruff).
- [x] 1.3 Crear `app/main.py`, configuración por variables de entorno y mecanismo de inyección de dependencias; evitar credenciales codificadas.
- [x] 1.4 Crear prueba mínima que levante la app con TestClient sin requerir Identity/Sales reales.
- [x] 1.5 Ejecutar Ruff y pytest; conservar resultados.

**Evidencia:** aplicación importable y pruebas básicas verdes. No modificar `compose.yaml` hasta revisar el Compose existente.

## 2. Persistencia propia

- [x] 2.1 Crear modelo `Event` con UUID, propietario, título, descripción, fechas, sede, estado, versión y timestamps.
- [x] 2.2 Configurar SQLAlchemy y Alembic para crear **solo** objetos del esquema `events`.
- [x] 2.3 Agregar índices de catálogo y eventos del propietario; validación `startsAt < endsAt` y manejo de UTC.
- [x] 2.4 Crear repositorio Event y tests de creación, búsqueda, actualización, paginación y versionado.
- [x] 2.5 Probar migración contra PostgreSQL real en el entorno local, sin borrar volúmenes ni tablas ajenas.

**Evidencia:** migraciones aplicadas y consultas reales verificadas.

## 3. Casos de uso y API pública

- [x] 3.1 Implementar DTOs Pydantic equivalentes a `EventCreate`, `EventPatch`, `Venue`, `Event`, `EventList` y `ErrorResponse` del OpenAPI.
- [x] 3.2 Implementar `POST /v1/events`: crea `DRAFT`, `version=1`, propietario desde JWT; responde 201.
- [x] 3.3 Implementar `PATCH /v1/events/{id}`: solo dueño/ADMIN, solo `DRAFT`, validación de fechas y aumento de versión.
- [x] 3.4 Implementar `GET /v1/events`: catálogo público solo `PUBLISHED`, paginación y `mine=true` autenticado.
- [x] 3.5 Implementar `GET /v1/events/{id}`: visibilidad de `DRAFT` restringida, 404 inexistente.
- [x] 3.6 Incorporar errores uniformes con `code`, `message`, `correlationId`, `details?` y pruebas de códigos 401/403/404/409/422.

**Evidencia:** pruebas de endpoints y ejemplos de respuestas compatibles con OpenAPI.

## 4. Autenticación, autorización y observabilidad

- [x] 4.1 Implementar verificador JWT RS256 con `iss`, `aud`, `exp`, `sub`, `kid`, roles y JWKS configurable.
- [x] 4.2 Implementar permisos `EVENT_OWNER`/`ADMIN` y comprobación de propiedad; rechazar `ownerId` externo.
- [x] 4.3 Implementar verificación independiente de JWT de servicio para rutas `/internal/v1/...` (audiencia interna).
- [x] 4.4 Implementar `GET /internal/v1/events/{id}` con esquema `InternalEvent`.
- [x] 4.5 Incorporar middleware de correlación y logs JSON con método, ruta, estado y duración; no registrar tokens.
- [x] 4.6 Probar tokens válidos, inválidos, expirados, rol insuficiente y token de usuario en endpoint interno.

**Evidencia:** tests de seguridad y logs de prueba sin secretos. Usar claves y tokens de **prueba**, nunca privados de producción.

## 5. Publicación con Sales simulado

- [x] 5.1 Crear interfaz `SalesReadinessClient` y adaptación HTTP `httpx` para `GET /internal/v1/events/{id}/inventory-readiness`.
- [x] 5.2 Configurar timeout, autenticación de servicio y propagación de `X-Correlation-ID`.
- [x] 5.3 Implementar caso de uso de publicación con chequeo de propietario/ADMIN y estado `DRAFT`.
- [x] 5.4 Probar `ready=false` → 409 sin cambio de estado; timeout/error Sales → 503 sin cambio de estado.
- [x] 5.5 Probar `ready=true` → `PUBLISHED`, `publishedAt` y versión incrementada.
- [x] 5.6 Probar repetición sobre `PUBLISHED` → 200 sin nueva transición; solicitudes concurrentes no duplican publicación.

**Evidencia:** tests con mock de Sales que cumple el esquema `InventoryReadiness`.

## 6. RabbitMQ y entrega confiable

- [x] 6.1 Crear modelo y migración `events.outbox_messages`, con unicidad por evento/tipo/versión.
- [x] 6.2 Guardar transición `DRAFT`→`PUBLISHED` y mensaje outbox en **una sola transacción**.
- [x] 6.3 Construir el JSON `event.published.v1` con `messageId`, `eventId`, `version`, `occurredAt` y `data` contractual.
- [x] 6.4 Validar el mensaje generado contra `docs/events/event.published.v1.schema.json`.
- [x] 6.5 Crear publicador/worker de outbox para RabbitMQ, confirmación de publicación y reintentos sin crear mensajes nuevos.
- [ ] 6.6 Probar RabbitMQ indisponible: evento persistido, outbox pendiente y entrega posterior; documentar semántica **al menos una vez**.
- [x] 6.7 Probar publicación doble/concurrente: un único hecho de negocio y un único registro outbox para esa transición.

**Evidencia:** mensaje real observable en RabbitMQ y prueba de reintento. No afirmar que Sales lo consumió si aún no existe consumidor real.

## 7. Integración, contrato y calidad

- [ ] 7.1 Verificar rutas y respuestas implementadas frente a `docs/api/events-openapi.yaml` (tipos, errores, seguridad y ejemplos).
- [x] 7.2 Ejecutar pruebas unitarias y API con mocks; registrar comandos y resultados.
- [x] 7.3 Ejecutar pruebas reales con PostgreSQL y RabbitMQ; documentar configuración reproducible.
- [x] 7.4 Cuando Sales esté disponible, probar readiness real y consulta interna de Event; si no está, registrar explícitamente la dependencia pendiente.
- [x] 7.5 Cuando Identity esté disponible, probar JWT/JWKS reales; mientras tanto, mantener pruebas con claves de desarrollo.
- [x] 7.6 Añadir Event a Docker Compose **sin sustituir ni romper** `dev`, `demo-api`, `postgres`, `rabbitmq` o Nginx existente; validar con el equipo los puertos y servicios.
- [x] 7.7 Preparar evidencias: endpoints, errores, tiempos HTTP, tests, logs y flujo de publicación.

**Evidencia:** reporte de pruebas, capturas/comandos reproducibles y limitaciones identificadas.

## 8. Revisión grupal y Git

- [ ] 8.1 Revisar `git diff` y `git status` antes de agregar archivos; confirmar que no se incluyeron secretos ni archivos ajenos.
- [x] 8.2 Hacer commits descriptivos siguiendo Conventional Commits (`docs`, `feat`, `test`, `chore`, según corresponda).
- [ ] 8.3 Publicar `feature/event-service` y crear PR hacia `test`, **sin merge unilateral**.
- [ ] 8.4 Solicitar revisión de un compañero diferente del autor, especialmente de contratos y fronteras Event/Sales/Identity.
- [ ] 8.5 Resolver observaciones, repetir pruebas y recién después integrar a `test`; `main` queda fuera de esta integración inicial.

**Evidencia:** PR, revisión, cambios aceptados y pruebas de integración.

## Orden recomendado para trabajar con OpenCode

1. **Primera iteración:** tareas 1.1–1.5 y 2.1–2.4; no generar todavía llamadas reales a otros servicios.
2. **Segunda iteración:** tareas 3.1–3.6 y 4.1–4.6, con JWT de desarrollo y tests.
3. **Tercera iteración:** tareas 5.1–5.6, usando mock contractual de Sales.
4. **Cuarta iteración:** tareas 6.1–6.7 y 7.1–7.7; integrar gradualmente infraestructura real.
5. **Cierre:** tareas 8.1–8.5 con revisión cruzada.

**Regla de ejecución:** OpenCode debe implementar una iteración pequeña, mostrar archivos modificados y pruebas, y esperar revisión antes de continuar. No usar un único prompt para generar toda la Ticketera; no modificar los servicios de los compañeros ni los contratos compartidos sin propuesta de cambio.

## Dependencias externas y criterios de avance

- **Identity, Sales y RabbitMQ:** las dependencias simuladas fueron criterios históricos de Event. P4B-A y SALES-B superaron esas limitaciones para el flujo Etapa I mediante integración Ubuntu real; esta referencia no vuelve a abrir esa evidencia ni ratifica los contratos.
- **Contratos pendientes de aprobación:** mantener la propuesta versionada y registrar los supuestos que cambien.

**Definición de terminado para Event:** cumple el contrato público e interno, persiste en `events`, controla permisos, publica con outbox y tiene pruebas automatizadas. **Definición de terminado para la Etapa I completa:** requiere además integración real con Identity y Sales, compra sin sobreventa y evidencia conjunta del equipo.

---

## Identity Service — bloque aditivo de planificación

El contenido previo, su numeración y casillas corresponden a Event y se conservan íntegros. Este bloque usa IDs propios; no actualiza retrospectivamente el progreso de Event. Propuesta del responsable de Identity pendiente de revisión grupal. Fuentes: `specs/authentication/spec.md`, secciones ID.* de design.md y `docs/api/identity-openapi.yaml`.

### ID-0 — Preparación SDD y aprobación

- [ ] ID-0.1 Revisar con el equipo los diez requisitos ID-AUTH-01–10, escenarios S01–S36 y matriz de trazabilidad ID.8.
- [ ] ID-0.2 Contrastar las cuatro operaciones, esquemas y respuestas con Identity OpenAPI; distinguir decisiones confirmadas, contrato propuesto y recomendaciones pendientes.
- [ ] ID-0.3 Aprobar diseño persistente y entorno PostgreSQL descartable; obtener autorización explícita de BUILD B. La validación de documentos no la sustituye.

### ID-A — Antecedente histórico, sin nuevas tareas de implementación

Etapa A implementada y aprobada por el responsable de Identity en `8ca46e9`: base técnica, liveness, configuración, errores, correlación y logging sanitizado. Evidencia histórica: 12 passed, 1 warning Starlette/HTTPX, Ruff satisfactorio y HTTP real de salud con Uvicorn. No se marca una nueva tarea como realizada ni se atribuye una especificación previa inexistente; conservar esa base como regresión.

### ID-B1 — Dominio y normalización (sin endpoints de negocio)

- [x] ID-B1.1 Implementar normalización de email mediante trim/minúsculas antes de formato y consultas; probar S01–S03 en unidad sin admitir emails inválidos ni equivalencias de proveedor.
- [x] ID-B1.2 Representar roles permitidos, múltiples, sin duplicados, sin jerarquía y con al menos uno para creación; probar S08–S11. No implementar alta privilegiada.

### ID-B2 — Modelo persistente propio

- [ ] ID-B2.1 Crear modelo identity.users con UUID, email normalizado único, display_name, password_hash opaco y created_at UTC; probar S12/S14 a nivel persistente sin credenciales reales.
- [ ] ID-B2.2 Crear identity.user_roles con PK compuesta, FK interna y roles restringidos; probar S08–S11 y ausencia de roles huérfanos. Garantizar mínimo un rol mediante la operación transaccional propuesta, sin afirmar que FK/PK lo imponen por sí solas.

### ID-B3 — Migraciones aisladas

- [ ] ID-B3.1 Configurar SQLAlchemy/Alembic y versión en identity; migración solo de objetos propios; probar S15 en PostgreSQL 17 descartable autorizado, sin fallback compartido ni cambios de Compose raíz.

### ID-B4 — Repositorio y atomicidad

- [ ] ID-B4.1 Crear puerto/adaptador mínimo de creación con roles y búsqueda por UUID/email normalizado; verificar round-trip y S02.
- [ ] ID-B4.2 Rechazar creación sin roles y confirmar usuario/roles conjuntamente; probar S11–S13 con rollback real ante fallo de rol, sin usuario parcial.

### ID-B5 — Verificación y cierre de B

- [ ] ID-B5.1 Probar UNIQUE concurrente sobre el mismo email normalizado y aislamiento de migración/SQL (S14–S15); distinguir error de email de otros errores de integridad. La traducción HTTP 201/409 se prueba en C.
- [ ] ID-B5.2 Ejecutar tests unitarios/persistencia, regresión de A (S33–S36), Ruff check/format; registrar resultados, limitaciones y solicitar revisión sin avanzar automáticamente a C ni realizar operaciones Git sin autorización.

### ID-C — Registro público (requiere autorización posterior)

- [ ] ID-C.1 Acordar biblioteca/algoritmo/parámetros de hash antes de implementarlo; probar S16–S18. No persistir contraseñas reales en B ni fijar Argon2id como decisión ya aprobada.
- [x] ID-C.2 Implementar únicamente POST /v1/auth/register y DTO contractuales, normalización previa a formato y asignación CUSTOMER (S01/S03–S07).
- [ ] ID-C.3 Probar contrato 201/409/422, límites/campos extra, concurrencia HTTP (S14), User sin hash y errores/correlación sin secretos (S17–S18/S32–S36); ejecutar Ruff y registrar evidencia.

### ID-D — Login, perfil, JWT y JWKS (bloqueos explícitos)

- [ ] ID-D.1 Resolver y revisar ID.7: claims definitivos, TTL, kid, provisión/custodia/rotación de claves, errores operativos y usuario inexistente en /me; acordar alta privilegiada e identidad interna antes de sus respectivos usos. No crear endpoints nuevos ni asumir que la aprobación persistente cubre estas decisiones.
- [x] ID-D.2 Implementar POST /v1/auth/login y emisión RS256 tras los acuerdos aplicables; probar S02/S03/S19–S22/S26–S28, TokenResponse y expiración coherente.
- [x] ID-D.3 Implementar GET /v1/users/me con bearerAuth y acuerdos de validación; probar S23–S25 sin introducir un rol privilegiado para el perfil propio.
- [x] ID-D.4 Implementar GET /.well-known/jwks.json con claves públicas utilizables; probar S29–S31 sin publicar parámetros privados.
- [ ] ID-D.5 Probar casos negativos de autenticación y secretos (S18/S20–S25/S28/S30–S36), incluyendo kid desconocido/audiencia incorrecta según el acuerdo, verificar OpenAPI, ejecutar Ruff y solicitar revisión.

### ID-E — Compatibilidad con Event (requiere autorización posterior)

- [ ] ID-E.1 Verificar JWT/JWKS reales de Identity con el verificador original de Event en proceso aislado y sin editar su código (S26–S31); distinguir esa evidencia del cliente equivalente y de integración HTTP entre servicios.
- [ ] ID-E.2 Verificar rol insuficiente, token de usuario rechazado en ruta interna y fallo JWKS con/sin caché según el consumidor; autenticación interna real bloqueada hasta aprobar mecanismo de emisión/provisión/renovación. No modificar las specs Event.

### ID-F — Integración operativa (requiere autorización específica)

- [x] ID-F.1 Detectar entorno, recursos y puertos antes de preparar un despliegue aislado; no modificar infraestructura compartida ni ejecutar migraciones persistentes sin aprobación.
- [ ] ID-F.2 Presentar evidencias/limitaciones y solicitar revisión; commit, push, PR o merge requieren autorización independiente. No sincronizar specs ni archivar automáticamente este change.

### ID-G — Autenticación interna de microservicios (ADR-022)

P0 documentado en `1e83d0c`; P1 autorizada y verificada para emisión en Identity. Fuentes: ADR-022, `docs/contracts-etapa-1.md` §2.1/§3/§7, `docs/api/identity-openapi.yaml`, `specs/authentication/spec.md` ID-AUTH-11..14, `design.md` ID.9.

#### P0 — Documentación y especificación

- [x] ID-G.1 Registrar ADR-022 con Alternativa B, alternativas, claims, TTL, caché, autorización por emisor, errores y consecuencias; marcar ratificación grupal pendiente.
- [x] ID-G.2 Actualizar contratos con emisión interna, transporte, autorización por emisor y matriz de pruebas.
- [x] ID-G.3 Agregar `POST /internal/v1/auth/service-token`, `ServiceTokenRequest`, `ServiceTokenResponse` y respuestas de error al OpenAPI Identity.
- [x] ID-G.4 Agregar ID-AUTH-11..14 / S37–S57 y las secciones ID.9/ID-G de design y tasks, con trazabilidad ADR↔contratos↔spec↔tasks.
- [x] ID-G.5 Validar OpenSpec y sintaxis de contratos; registrar resultados y limitaciones. P0 no modifica código, migraciones, dependencias ni base de datos, y no realiza commits.

#### P1+ — Implementación (requiere autorización explícita)

- [x] ID-G.6 Implementar `POST /internal/v1/auth/service-token` en Identity con validación de credenciales, claims internos y TTL acotado; no emitir `SERVICE` en login ni persistirlo en `user_roles`.
- [x] ID-G.7 Implementar en Event y Sales el cliente de credenciales, caché en memoria, margen de renovación, single-flight, timeout, reintento único y fail-closed.
- [x] ID-G.8 Implementar autorización por `sub` emisor en los endpoints internos, reemplazando la confianza en un token estático y evitando permisos amplios por audiencia.
- [x] ID-G.9 Cubrir escenarios S37–S57: emisión válida, credenciales inválidas, configuración ausente, token de usuario en ruta interna, token interno en ruta de usuario, emisor no autorizado, expiración, Identity/JWKS caído y concurrencia de renovación.
- [ ] ID-G.10 Aprovisionar credenciales por entorno (`SecretStr`), sin secretos versionados, y verificar HTTPS/TLS fuera del entorno local aislado.
- [ ] ID-G.11 Registrar evidencia de pruebas/Ruff y solicitar revisión grupal; commit, push, PR o merge requieren autorización independiente.

**P2 — evidencia parcial de Event (08/12/2026).** ID-G.7/.8/.9: el proveedor
consume el contrato de ID-AUTH-11/12 (S37–S45); `test_identity_token_provider`
prueba respuesta firmada, credenciales rechazadas y errores sanitizados. Para
ID-AUTH-13 (S46–S51), ver `test_auth_jwt`, `test_internal_events_api` y
`test_jwks_cache`: sujeto autorizado, audiencias, roles, expiración y distinción
entre token inválido y JWKS indisponible. Para ID-AUTH-14 (S52–S57), ver
`test_identity_token_provider` y `test_sales_readiness_http_client`: caché,
margen, single-flight de éxito/fallo, timeout, replay condicional único y
denegación de HTTP en demo. La regresión de publicación comprueba DRAFT,
versión, publishedAt y outbox sin cambios ante fallo de autenticación.
ID-G.10/.11: configuración y evidencia local en
`services/event-service/integration/README.md` (149 aprobadas); al cierre de P2
quedaban pendientes TLS operativo, aprovisionamiento, Sales y validación integral.
Esta evidencia no cierra ninguna casilla compartida ni modifica la ratificación
de ADR-022.

**P3 — evidencia parcial de Sales (08/12/2026).** ID-G.7/.8/.9: el proveedor
propio consume ID-AUTH-11/12 (S37–S45) como `sales-service`;
`test_identity_token_provider` y `test_event_catalog_http_client` cubren
credenciales, JWT, caché, single-flight, replay y errores sanitizados. Para
ID-AUTH-13 (S46–S51), `test_service_auth`, `test_auth_jwt` y `test_jwks_cache`
verifican `event-service`, roles, audiencias, firma, expiración y JWKS. El
endurecimiento final rechaza cabeceras inválidas sin consultar JWKS y configura
`urllib` sin proxies del entorno, sin redirecciones y con TLS verificado. Para
ID-AUTH-14 (S52–S57), las mismas pruebas cubren margen, concurrencia, timeout,
un único replay elegible, generaciones nuevas y política HTTP/HTTPS. Las
regresiones con PostgreSQL temporal verifican ausencia de transacción activa
en el GET y preservación de inventario, reservas e idempotencia. ID-G.10/.11:
`services/sales-service/docs/p3-autenticacion-interna.md` registra 288 casos
aprobados (221 base + 67), Ruff y controles; quedan pendientes aprovisionamiento,
TLS, revisión grupal e integración real. Etapa G no se modificó ni ejecutó.
No se cierra ninguna casilla compartida ni cambia la ratificación de ADR-022.

**P4A — evidencia de Event para ID-G.7–.11.** `test_config`, `test_auth_jwt` y
`test_jwks_cache` verifican el opt-in HTTP local/test, URL y configuración JWT,
rechazo de cabeceras antes de JWKS y distinción 401/403/503 (S46–S51, S57).
Regresión del proveedor, replay, readiness y publicación con Outbox (S52–S56):
109 focalizadas y 172 en la suite de Event sin skips; PostgreSQL descartable
eliminado. Ver `services/event-service/integration/README.md`, sección P4A.
No acredita aprovisionamiento, TLS de despliegue, revisión grupal ni integración real.

**Evidencia parcial de P1:** Para ID-G.9, `tests/test_service_tokens.py` de Identity cubre ID-AUTH-11/12 (S37–S45); faltan los escenarios de consumidores. Para ID-G.10 se verificaron configuración por entorno, aislamiento de secretos y ejemplo sin credenciales utilizables; faltan aprovisionamiento operativo y verificación de TLS. Para ID-G.11 quedaron registrados 928 tests aprobados y Ruff conforme en la bitácora de Identity; queda pendiente la revisión grupal. Al cierre de P1, ID-G.7/.8 seguían sin implementar; P2 y P3 registran su evidencia por separado. Ver matriz ID.8 de design.md e ID.9.8. ADR-022 sigue pendiente de ratificación grupal.

---

## Sales Service — Bloque B: consumidor `event.published.v1`

> **Estado inicial:** planificación SDD incorporada el 09/12/2026 antes de modificar código. Base `integration/etapa-1`, HEAD `722e1fc`. El Bloque A y su evidencia histórica se conservan. Las tareas solo se marcarán tras verificar cada comportamiento; la ejecución Docker Compose real en Ubuntu se registrará por separado y no se presumirá desde el Dev Container.

- [x] SALES-B.1 Revisar y actualizar proposal, spec, diseño y tareas con topología propia, contrato vigente, Inbox, proyección, ACK posterior a commit, reintentos acotados, DLQ, REST autoritativo y aislamiento del esquema `sales`.
- [x] SALES-B.2 Agregar modelos y migración `0004` exclusivamente para `sales.inbox_messages` y `sales.published_events`, con unicidad por `messageId`, proyección por `eventId`, versión positiva y grants runtime mínimos.
- [x] SALES-B.3 Incorporar el esquema JSON sin modificarlo y un validador de infraestructura con Draft 2020-12 y comprobación de formatos; rechazo permanente de JSON/metadatos inválidos sin escrituras.
- [x] SALES-B.4 Implementar el caso de uso transaccional: `INSERT ... ON CONFLICT DO NOTHING` de Inbox, UPSERT condicionado a versión estrictamente mayor, resultados aplicado/duplicado/desactualizado y rollback completo ante fallos.
- [x] SALES-B.5 Implementar el proceso consumidor RabbitMQ independiente, `prefetch=1`, ACK manual posterior al commit, duplicados sin efectos, reintentos con backoff acotado sobre la misma entrega, rechazo a DLQ sin requeue, reconexión y sonda de disponibilidad.
- [x] SALES-B.6 Integrar cola/binding/DLQ durables y usuario RabbitMQ con permisos mínimos en `compose.integration.yaml`, además del servicio aislado `sales-consumer` y sus comprobaciones de arranque/salud.
- [x] SALES-B.7 Extender el smoke para capturar el mensaje real, verificar Inbox/proyección, republicar el mismo `messageId`, probar ausencia de efectos duplicados y usar un mensaje posterior desactualizado como testigo de procesamiento y no regresión de versión.
- [x] SALES-B.8 Ejecutar pruebas focalizadas de validación, deduplicación, atomicidad, versiones, ACK y errores; completar Ruff, `git diff --check`, `openspec validate --strict`, decisiones/runbook y comandos Ubuntu. Distinguir evidencia local de validación Compose en Ubuntu.

**Evidencia SALES-B local (09/12/2026, Dev Container):** 61 pruebas puras y 10 con PostgreSQL temporal aprobadas; Ruff check/format, pip check, `bash -n`, compilación Python, assets Compose, `openspec validate etapa-1-core-ticketera --strict` y `git diff --check` conformes. Sin bases temporales residuales ni cambios en Identity/Event.

**Evidencia SALES-B real (09/12/2026, Ubuntu):** integración exitosa en la corrida `etapa1-097dc21845bab49433dea0dcc57a4aaf`. Construcción de las tres imágenes, migraciones y aprovisionamiento completados; Identity, Event, Sales, RabbitMQ, PostgreSQL, Outbox Worker, Expiration Worker y Sales Consumer operativos. `PASS B6 isolation and tmpfs inspection`; `PASS availability, JWKS, customer registrations`; `PASS Sales persisted event.published.v1 and deduplicated repeated messageId`; `PASS DRAFT, real readiness before/after inventory, public PUBLISHED`; `PASS reservation, confirmed payment, replay and two persisted tickets`; `PASS outbox routed to etapa1.probe`. Compra de prueba: `1ef3fc4f-2834-4f3b-8298-159e642865f0`.

**Incompatibilidad resuelta antes del éxito:** el `run.env` de una corrida del Bloque A no contenía `SALES_BROKER_PASSWORD`; Compose lo exigía incluso para `logs`/`down`. `run.sh` genera ahora un valor aleatorio efímero solo para esas acciones cuando falta, sin persistirlo ni usarlo para AMQP. La validación de arranque sigue siendo obligatoria y `prepare` crea la credencial real. La posterior secuencia `run down && run prepare && run validate && run up && run smoke` completó la integración exitosa registrada.

**Pendientes al cierre histórico SALES-B:** regresión general del Bloque C; validación real específica de DLQ (el smoke no la ejercitó); revisión de interfaz web, posteriormente completada en C2.4; ratificación grupal; deprecación de Pika `BlockingConnection`; contador volátil de reintentos y reprocesamiento manual de DLQ.

---

## Integración Etapa I — Bloque C1: cierre técnico y académico

> Base `integration/etapa-1`, HEAD `6c02627`. C1 no repite las 71 pruebas de SALES-B ni la integración Docker A/B y no archiva el change.

- [x] C1.1 Alinear S51 con respuestas 503 de los OpenAPI internos Event/Sales; conservar readiness `200 ready=false`; acotar S49 a rutas autenticadas y mantener disponibilidad pública. Documentar ADMIN sobre inventario ajeno como decisión pendiente sin modificar la política.
- [x] C1.2 Incorporar `CONTRIBUTE.md` con feature branches, PR/revisión, Conventional Commits, pruebas, seguridad y SDD/OpenSpec.
- [x] C1.3 Incorporar `.github/workflows/ci.yml` con Python 3.12, instalación de dependencias declaradas, Ruff y pytest para los tres servicios. No se afirma ejecución ni éxito de GitHub Actions.
- [x] C1.4 Verificar logging HTTP existente en Identity/Sales y agregar en Event correlación, resultado, autenticación y duración sin credenciales. Ejecutar solo `tests/test_http_logging.py`: **3 passed**; Ruff de Python modificado conforme.
- [x] C1.5 Revisar frontend y artefactos generados: prototipo estático HTML/CSS/JavaScript con Nginx y proxy a `demo-api`, reutilizable en C2 mediante adaptación contractual; `sales_service.egg-info` versionado y coherente con dependencias, sin limpieza general.
- [x] C1.6 Actualizar decisiones/tareas y referencias actuales obsoletas; ejecutar únicamente OpenSpec estricto y `git diff --check` final. Mantener pendientes C2/C3, DLQ real, ratificación, Pika y límites de retry/DLQ.

**Validación C1 real:** tres pruebas focalizadas de logging Event aprobadas y Ruff conforme sobre Python modificado; `openspec validate etapa-1-core-ticketera --strict` válido y `git diff --check` conforme. No se ejecutaron suites generales, Docker, smoke E2E ni GitHub Actions. El change permanece activo.

---

## Integración Etapa I — Bloque C2: frontend mínimo funcional

> Base `integration/etapa-1`, HEAD `2841100`. Se reutilizan únicamente los tres archivos existentes de `services/web`, sin frameworks ni dependencias frontend. No se repiten suites de backend ni el smoke E2E y no se archiva el change.

- [x] C2.1 Sustituir los datos ficticios por llamadas same-origin a Identity, Event y Sales; cubrir registro, login/logout con JWT real, catálogo, gestión de evento/inventario/publicación para roles autorizados, disponibilidad, reserva, pago simulado y consulta de tickets. Priorizar `GENERAL` y reservar un contenedor vacío para el chatbot de Etapa II sin implementarlo.
- [x] C2.2 Configurar Nginx como proxy de los tres servicios, integrar la web al Compose aislado con único puerto publicado sobre loopback y conservar PostgreSQL/RabbitMQ/APIs sin publicar. Reutilizar `organizer.py` mediante una acción de `run.sh`, sin credenciales fijas. Corrección posterior: red bridge `frontend` exclusiva de `web`, manteniendo `isolated` interna.
- [x] C2.3 Actualizar runbook y decisiones; realizar solo comprobaciones estáticas de los archivos modificados, OpenSpec estricto y `git diff --check`. En este paso inicial no se afirmó validación de navegador ni Docker.
- [x] C2.4 Ejecutar en el host Ubuntu el arranque y recorrido completo desde el navegador: registro, promoción/login de organizador, alta/publicación, compra y consulta de entradas. Evidencia real del 09/12/2026 detallada abajo.

**Validación C2 local inicial:** `bash -n` de `run.sh`, sintaxis del JavaScript inline con Node, estructura HTML estática sin IDs duplicados, `openspec validate etapa-1-core-ticketera --strict` y `git diff --check` conformes. Docker y Nginx no estaban disponibles en el Dev Container; en ese paso no se ejecutaron arranque, `nginx -t`, navegador, suites de backend ni smoke E2E.

**Validación funcional C2.4 real (09/12/2026):** acceso desde Windows mediante túnel SSH hacia Ubuntu y `WEB_PORT=8081`; HTTP 200 de Nginx; registro e inicio de sesión; rol `EVENT_OWNER` mediante `run organizer`; creación de Fiesta de la Cerveza; inventario GENERAL de 100; publicación y catálogo; registro de comprador; reserva y pago simulado de dos entradas; compra `CONFIRMED`; dos UUID distintos; disponibilidad 98/100; compra y tickets visibles en Mis entradas. Se usaron los tres microservicios, PostgreSQL y RabbitMQ reales. La corrección de acceso agregó `frontend` solo a `web` y recreó únicamente ese contenedor, sin reconstruir microservicios ni eliminar datos.

**Límite contractual:** Sales no expone listado de compras. El navegador conserva localmente los IDs de compras realizadas/consultadas y obtiene sus tickets mediante `GET /v1/purchases/{id}`; no se agregó un endpoint ni un mecanismo alternativo de autenticación. C2.4 queda completada para el recorrido GENERAL descrito; no acredita mapa NUMBERED, gestión ADMIN completa, regresión final ni CI.

---

## Integración Etapa I — Bloque C3: cierre documental y verificación académica

> Cierre sobre `integration/etapa-1`, sin comenzar Etapa II, detener la corrida operativa, reconstruir imágenes, ejecutar suites completas ni archivar. Las evidencias manuales son del 09/12/2026; la actualización documental y de scripts es del 10/12/2026.

- [x] C3.1 Registrar la validación manual C2.4, la corrección Docker de doble red, la corrección Ruff E501 y las decisiones HTML/CSS/JavaScript, Nginx same-origin, loopback, JWT/roles y UUID en ADR-024, runbook y bitácora.
- [x] C3.2 Documentar reproducción desde `test` tras el PR, ramas feature, requisitos/sistemas verificados, comandos del runner, credenciales/RSA efímeras, inicialización, acceso directo/túnel opcional y limpieza destructiva. Persistir `WEB_PORT` por corrida y adaptar `inspect_run.py` a `isolated` + `frontend`, puerto loopback único y recursos propios, sin ejecutar Docker.
- [x] C3.3 Incorporar `docs/cumplimiento-etapa-1.md` y `docs/bitacora-documentacion.md`, diferenciando implementación, verificación y pendientes. Registrar 928 + 172 + 288 = 1388 solo como total histórico, además de pruebas focalizadas, E2E A/B y validación manual.
- [x] C3.4 Ejecutar únicamente `openspec validate etapa-1-core-ticketera --strict`, `git diff --check` y validación sintáctica de `run.sh`/`inspect_run.py`; registrar resultados reales.
- [x] C3.5 Regresión final de `180c2e7`: Identity 931, Event 175 y Sales 334; 1440 aprobadas, 0 fallidas y 0 omitidas.
- [x] C3.6 [GitHub Actions](https://github.com/pcrodriguez84/ticketera-virtual/actions/runs/48453368109) verde en 45 segundos; Ruff aprobado en los tres servicios.
- [x] C3.7 Arranque limpio y smoke verificados en Ubuntu, corrida `etapa1-daab106afa199e837edc82cd44a8c314`; ver el [resultado integrado y la corrección del inspector](../../../../docs/cumplimiento-etapa-1.md).
- [ ] C3.8 Comprobar la reproducción en las computadoras de los compañeros y dejar constancia de sistemas verificados; cualquier excepción debe ser aceptada explícitamente por el grupo.
- [ ] C3.9 Ratificar grupalmente contratos/ADR y alcance funcional, revisar el diff/PR y decidir si la validación real DLQ pendiente es bloqueante o deuda aceptada. Mantener explícitos los demás límites.
- [ ] C3.10 Archivar `etapa-1-core-ticketera` únicamente después de cerrar C3.4–C3.9 y actualizar las evidencias; preparar el PR de `integration/etapa-1` hacia `test` sin merge unilateral.

**Criterio de bloqueo:** C3.4–C3.9 son los controles previos al archivado. La validación real específica de DLQ sigue abierta aunque existan pruebas focalizadas; no se marca como realizada. La deuda Pika, el retry volátil, el replay manual DLQ y las limitaciones del frontend se conservan en la matriz.

**Validación histórica C3.4:** `openspec validate etapa-1-core-ticketera --strict` devolvió `Change 'etapa-1-core-ticketera' is valid`; `git diff --check`, `bash -n integration/etapa-1/run.sh` y el parseo `ast.parse` de `inspect_run.py` finalizaron sin errores. En ese control todavía no se había ejercitado el arranque limpio registrado después en C3.7.
