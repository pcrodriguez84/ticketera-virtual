# Diseño técnico — Etapa I: Event Service

> **Lectura al cierre:** diseño incremental con cortes históricos. Implementación y pruebas se concilian en [tasks.md](tasks.md); no se presume ratificación grupal de todo lo propuesto.
> **Cambio OpenSpec:** `etapa-1-core-ticketera`.
> **Alcance de este documento:** diseño detallado de `event-service` y de sus fronteras con Identity y Sales. El `proposal.md` general también contempla los otros dos servicios, cuyos diseños internos corresponden a sus responsables.
> **Fuentes contractuales:** `docs/contracts-etapa-1.md`, `docs/api/events-openapi.yaml`, `docs/api/sales-openapi.yaml`, `docs/api/identity-openapi.yaml`, `docs/events/event.published.v1.schema.json` y las capacidades `event-management` / `event-publication-integration` de este cambio.

## 1. Contexto, objetivos y límites

**Integración P4B-A (09/12/2026, validada en el tercer intento):** `compose.integration.yaml` materializa las fronteras en una red interna por corrida. Las APIs se esperan por sondas independientes; el catálogo público de Event comprueba además su acceso SQL. La publicación exige readiness de Sales con token de Identity; Sales consulta Event con su propia identidad. En la evidencia histórica del Bloque A, una cola enlazada recibió el Outbox sin consumidor de Sales. Se corrigieron tres incompatibilidades reales de PostgreSQL 17/B6 sin debilitar guardas (secuencias vs. índices, `pg_settings` con `UPDATE` a `PUBLIC`, y TOAST de tablas Identity). Procedimiento, evidencia y correcciones: [runbook](../../../../integration/etapa-1/README.md). El Bloque B se especifica en la sección SALES-B.

La Etapa I requiere crear, editar, publicar y consultar eventos. `event-service` es dueño de los metadatos y del estado de publicación, **no** del inventario, las reservas, los asientos, los pagos ni los usuarios. Se integra con:

- **Identity:** verifica JWT RS256 usando claves públicas/JWKS; no consulta Identity en cada solicitud.
- **Sales:** consulta por REST si el inventario está preparado antes de publicar y expone una consulta interna de estado de evento para Sales.
- **RabbitMQ:** publica el hecho `event.published.v1` para que Sales mantenga una proyección local, sin convertir el broker en mecanismo de reserva o de control de stock.

Objetivos: implementar primero un flujo mínimo demostrable, preservar propiedad de datos por servicio, permitir pruebas con mocks y mantener los contratos versionados. No implementar una Saga, gateway obligatorio, pagos reales ni funcionalidades de Etapas II/III.

## 2. Decisiones de diseño propuestas

| Aspecto | Elección propuesta | Justificación / compromiso |
| --- | --- | --- |
| Plataforma | Python 3.12, FastAPI, Pydantic | Coherencia con ADR y OpenAPI, validación de entradas |
| Persistencia | PostgreSQL 17, esquema `events` | Propiedad exclusiva de datos, integridad y transacciones |
| Acceso a datos | SQLAlchemy 2 + driver PostgreSQL `psycopg` + Alembic | Migraciones explícitas, sin SQL manual disperso |
| HTTP saliente | `httpx` con timeout y cliente inyectable | Mock de Sales y pruebas de fallos |
| Mensajería | RabbitMQ 4, exchange `ticketera.events`, routing key `event.published.v1` | Convención definida en borrador contractual; requiere aprobación |
| Fiabilidad de eventos | **Transactional outbox** en el esquema `events` y publicador independiente | Evita perder mensajes si la API confirma la publicación pero RabbitMQ está caído |
| Seguridad | JWT RS256; `iss`, `aud`, `exp`, `sub`, `kid` y roles; JWKS | No compartir clave privada de Identity |
| Pruebas | pytest, pruebas de API/servicio/repositorio/contrato, Ruff | Evidencia repetible y revisión antes del merge |

Estas son **decisiones de implementación propuestas**, no librerías ya instaladas ni funcionalidades existentes. Ajustarlas si los compañeros modifican contratos; no cambiar unilateralmente la interfaz compartida.

## 3. Estructura interna sugerida

```text
services/event-service/
├── app/
│   ├── main.py                 # FastAPI y registro de routers/middleware
│   ├── api/                    # Rutas y dependencias HTTP
│   ├── schemas/                # DTO Pydantic compatibles con OpenAPI
│   ├── domain/                 # Reglas y estados de evento
│   ├── application/            # Casos de uso; interfaces/puertos
│   ├── infrastructure/
│   │   ├── db/                 # Modelos SQLAlchemy, sesión y repositorios
│   │   ├── auth/               # Verificación JWT/JWKS
│   │   ├── sales/              # Cliente HTTP de readiness
│   │   └── messaging/          # Outbox y publicador RabbitMQ
│   └── core/                   # Configuración, errores y logging
├── migrations/                # Alembic
├── tests/                     # Unitarias, API, contrato e integración
├── pyproject.toml
└── Dockerfile                  # Solo al integrar el servicio a Compose
```

Mantener routers delgados. Las reglas de negocio viven en casos de uso y dominio; las dependencias externas se inyectan mediante interfaces para sustituirlas en tests. No crear ni modificar carpetas de Identity/Sales desde este cambio.

## 4. Modelo de datos de Event

### Tabla `events.events`

| Campo | Tipo sugerido | Regla |
| --- | --- | --- |
| `id` | UUID, PK | Generado por Event |
| `owner_id` | UUID, NOT NULL | Extraído del JWT; sin FK al esquema Identity |
| `title` | VARCHAR(180), NOT NULL | Mínimo 3 caracteres |
| `description` | TEXT, NULL | Máximo 5000 caracteres en validación |
| `starts_at`, `ends_at` | TIMESTAMPTZ, NOT NULL | `starts_at < ends_at`; UTC |
| `venue` | JSONB, NOT NULL | `name`, `city`, `address` opcional, conforme a `Venue` |
| `status` | VARCHAR, NOT NULL | `DRAFT` o `PUBLISHED` |
| `version` | INTEGER, NOT NULL | Inicial 1, incrementa en edición/publicación |
| `created_at`, `updated_at` | TIMESTAMPTZ, NOT NULL | UTC |
| `published_at` | TIMESTAMPTZ, NULL | Solo tras publicación |

Índices propuestos: `(status, starts_at)` para catálogo y `(owner_id, created_at)` para `mine=true`. Usar migraciones Alembic con `schema='events'`; la conexión del servicio tendrá permisos solo sobre su esquema. No hacer joins, FKs ni escrituras en `identity` o `sales`.

### Tabla `events.outbox_messages`

Campos mínimos: `id` (UUID = `messageId`), `aggregate_id` (UUID de evento), `event_type` (`event.published.v1`), `aggregate_version` (entero), `payload` (JSONB), `created_at`, `published_at` (nullable), `attempts`, `last_error` (sin secretos). Restricción única propuesta `(aggregate_id, event_type, aggregate_version)`.

El cambio de estado y el registro en outbox se realizan **en la misma transacción**. El worker publica el payload al broker con confirmación y marca el registro como enviado; si falla, lo deja pendiente para reintento. Esta estrategia ofrece entrega **al menos una vez**, no exactamente una vez: Sales debe deduplicar por `messageId`/versión. Para múltiples workers, reclamar lotes con bloqueo adecuado (`FOR UPDATE SKIP LOCKED`) y definir recuperación de registros atascados.

## 5. Endpoints y reglas

**Contrato fuente de verdad:** `docs/api/events-openapi.yaml`. La implementación debe respetar nombres, tipos, estados HTTP y DTO; no inventar endpoints alternativos.

| Operación | Comportamiento |
| --- | --- |
| `POST /v1/events` | Requiere `EVENT_OWNER` o `ADMIN`. Crea `DRAFT`, `version=1`, `ownerId` del JWT. Responde 201. |
| `PATCH /v1/events/{id}` | Solo dueño/ADMIN, solo `DRAFT`. Valida resultado completo y aumenta versión. `PUBLISHED` → 409. |
| `GET /v1/events` | Público: solo `PUBLISHED`, paginado (`page` desde 1, `pageSize` 1–100). `mine=true`: autenticado, solo propios, incluidos borradores. |
| `GET /v1/events/{id}` | `PUBLISHED` público; `DRAFT` visible a dueño/ADMIN. Inexistente → 404; borrador ajeno → 403 conforme al borrador. |
| `POST /v1/events/{id}/publish` | Dueño/ADMIN; consulta readiness de Sales, persiste publicación + outbox. Repetición en `PUBLISHED` → 200 sin nuevo mensaje. |
| `GET /internal/v1/events/{id}` | Solo token de servicio con audiencia interna; devuelve `InternalEvent` para Sales. |

Errores de aplicación: objeto `{code, message, correlationId, details?}`. Validaciones de entrada → 422; sin credencial → 401; sin permisos → 403; recurso inexistente → 404; conflicto de estado → 409; dependencia Sales indisponible → 503. Respetar el contrato si se ajustan los códigos en revisión grupal.

## 6. Flujo de publicación y consistencia

1. Validar JWT, rol y propiedad; leer evento. Si ya es `PUBLISHED`, responder 200 **sin** invocar Sales ni crear outbox nuevo.
2. Si está `DRAFT`, consultar `GET /internal/v1/events/{id}/inventory-readiness` en Sales con credencial interna, timeout y `X-Correlation-ID`.
3. Si `ready=false`, devolver 409 conservando `DRAFT`. Si Sales falla/no responde, devolver 503 conservando `DRAFT`.
4. Si `ready=true`, abrir transacción corta y bloquear la fila del evento; volver a comprobar `status=DRAFT` para evitar duplicar la transición por solicitudes concurrentes.
5. Actualizar `status=PUBLISHED`, `publishedAt`, `updatedAt`, `version += 1`; insertar un outbox con payload que valide contra `docs/events/event.published.v1.schema.json`; confirmar la transacción.
6. Responder 200 con `Event`. El worker entrega el outbox a RabbitMQ de forma asíncrona y reintenta fallos; la respuesta 200 significa **publicación persistida y mensaje pendiente/registrado**, no entrega ya confirmada al consumidor.
7. Sales consume idempotentemente. Una notificación tardía **no** habilita una reserva sin consultar el estado actual de Event por HTTP interno.

**Riesgo de carrera entre servicios:** la verificación de inventario y el cambio de estado no son una transacción distribuida. Para Etapa I se acepta esa ventana como limitación explícita, se prueban los casos principales y se acuerda que Sales revalide estado y capacidad. No introducir Saga ni transacción distribuida sin necesidad demostrada.

## 7. Seguridad, configuración y observabilidad

- **JWT de usuario:** validar firma RS256, `iss=ticketera-identity`, `aud=ticketera-api`, expiración, `sub` UUID y roles; obtener clave pública por `kid` desde JWKS. Nunca confiar en `ownerId` enviado por el cliente.
- **JWT de servicio:** para `/internal/v1/...`, exigir audiencia `ticketera-internal` y una identidad/rol de servicio autorizado. Un JWT de usuario no basta. Para Event → Sales, el mecanismo de emisión del token interno está **pendiente de ratificación** con Identity; usar mock de proveedor en pruebas, sin credenciales fijas en Git.
- **Configuración:** variables de entorno para DSN, URL de Sales, JWKS, emisor/audiencias, timeout, URL RabbitMQ, exchange y frecuencia del publicador. Documentar nombres en `.env.example` sin secretos reales.
- **Logs:** JSON a stdout; middleware con `X-Correlation-ID`, ruta, método, código HTTP y duración. No registrar JWT, contraseñas ni información sensible. Propagar `correlationId` a Sales y como metadato del mensaje cuando el broker lo permita, sin alterar el JSON contractual.
- **Disponibilidad:** endpoint técnico `/health` puede agregarse como infraestructura, separado del contrato de negocio, y debe documentarse antes de exponerlo. No confundir health con pruebas funcionales.

## 8. Estrategia de pruebas y aceptación

| Nivel | Evidencia mínima |
| --- | --- |
| Validación de contrato | OpenAPI parseable y DTO/respuestas compatibles; JSON Schema de mensaje validado |
| Unitarias | Reglas de fechas, estado, propiedad, versión e idempotencia de publicación |
| API | 201/200/401/403/404/409/422/503; paginación, `mine=true`, `correlationId` |
| Persistencia | Migración en esquema `events`; creación/edición/publicación reales con PostgreSQL |
| Integración simulada | Sales mock `ready=true/false/timeout`; JWT de prueba firmado; publicador mock |
| Integración real | Consulta HTTP a Sales y entrega RabbitMQ con consumidor de prueba; caída/reintento de broker |
| Calidad | Ruff, pytest y PR revisado por integrante distinto del autor |

Criterio de terminado **para Event**: los endpoints cumplen OpenAPI; se conserva el estado ante errores; publicación crea un único evento de negocio y un outbox transaccional; pruebas automatizadas y evidencia de integración están disponibles. Los mocks permiten avance independiente, pero no sustituyen pruebas entre servicios para cerrar la Etapa I.

## 9. Decisiones pendientes de validación del equipo

1. Campos definitivos de `Venue`, fechas y política de edición pospublicación (en el borrador, solo `DRAFT`).
2. Emisión/rotación de JWT internos y valores exactos de `iss`/`aud`/JWKS.
3. Timeout de Sales, política de reintentos y si `ready=false` debe incluir razones visibles al cliente.
4. Nombres de exchange/colas, confirmaciones RabbitMQ y política de reintentos/DLQ del outbox.
5. Estrategia para reducir la ventana de carrera entre readiness y publicación.
6. Aprobación de los contratos de Identity/Sales antes de considerar la integración definitiva.

Registrar cualquier cambio incompatible primero en los contratos y specs, y luego adaptar implementación y tests. No editar unilateralmente los servicios ajenos.

---

## SALES-B — Consumidor RabbitMQ de Sales Service

### SALES-B.1 Alcance y arquitectura hexagonal

El Bloque B completa la comunicación asíncrona iniciada por Outbox sin alterar `event.published.v1`, los OpenAPI, Identity ni Event. Sales agrega un proceso independiente de FastAPI y del worker de expiración. El flujo se divide en:

1. **Adapter de entrada RabbitMQ (infraestructura):** conexión, `prefetch=1`, consumo manual, validación UTF-8/JSON/JSON Schema y metadatos AMQP, ACK/reject, reintentos y reconexión.
2. **Caso de uso (aplicación):** recibe un DTO ya validado, delimita una transacción y devuelve `APPLIED`, `DUPLICATE` o `STALE`; no importa Pika ni JSON Schema.
3. **Adapter de persistencia (infraestructura):** modelos SQLAlchemy y repositorio PostgreSQL para Inbox y proyección. Ninguna consulta accede a `events` o `identity`.
4. **Composition root:** crea un engine por proceso, inyecta la session factory y expone el comando `python -m app.workers.event_published_consumer`.

La proyección es lectura local eventualmente consistente. El cliente HTTP `EventCatalogClient` continúa siendo la autoridad para configurar inventario y reservar; las compras siguen dependiendo de reservas y bloqueos transaccionales. El consumidor no invoca casos de uso de inventario ni crea disponibilidad.

### SALES-B.2 Topología y credenciales

| Recurso | Decisión |
| --- | --- |
| Exchange de origen | `ticketera.events`, topic durable existente |
| Routing key | `event.published.v1`, sin cambios |
| Cola Sales | `sales.event-published`, durable, ACK manual |
| DLX Sales | `ticketera.sales.dead`, direct durable |
| DLQ Sales | `sales.event-published.dlq`, durable, enlazada con `sales.event-published.dead` |
| Argumentos de la cola principal | `x-dead-letter-exchange=ticketera.sales.dead`, `x-dead-letter-routing-key=sales.event-published.dead` |

El job de topología declara estos recursos antes de iniciar Outbox y el consumidor. La integración aprovisiona `sales-consumer` mediante la API Management disponible solo en la red interna, con `configure='^$'`, `write='^$'` y `read='^sales\.event-published$'`. El consumidor no recibe credenciales del Outbox, secretos JWT ni permisos sobre la sonda o la DLQ. El smoke usa una credencial de prueba separada de la del consumidor para capturar/republicar mensajes.

### SALES-B.3 Contrato y persistencia Sales

Se copia sin cambios `docs/events/event.published.v1.schema.json` al paquete de infraestructura de Sales. `Draft202012Validator` usa `FormatChecker`; se exige `content_type=application/json`, `type=event.published.v1` y coincidencia entre AMQP `message_id` y el `messageId` del cuerpo. `correlationId` es opcional y solo se propaga a logs. Los errores de validación no abren una transacción de proyección.

Migración lineal `0004_event_inbox`, después de `0003_idempotency_keys`:

- **`sales.inbox_messages`:** `message_id` UUID PK, `event_id` UUID, `version` entero positivo, `payload` JSONB y `received_at` TIMESTAMPTZ. No hay FK hacia otros esquemas ni actualización de la fila en un duplicado.
- **`sales.published_events`:** `event_id` UUID PK, `version` entero positivo, `occurred_at`, `title`, `starts_at`, `ends_at`, `venue` JSONB, `created_at` y `updated_at`. No contiene stock ni estado autoritativo de Event.

Ambas tablas usan únicamente el esquema configurado de Sales y los grants runtime se limitan a `SELECT, INSERT, UPDATE`.

### SALES-B.4 Transacción, deduplicación y versiones

Por cada intento se abre una sesión nueva y un único `session.begin()`:

1. Insertar Inbox con `INSERT ... ON CONFLICT (message_id) DO NOTHING ... RETURNING`.
2. Si no devuelve fila, finalizar la transacción como `DUPLICATE`; no releer ni actualizar proyección y no modificar la fila Inbox.
3. Si inserta, ejecutar UPSERT de `published_events` por `event_id`. El `DO UPDATE` tiene `WHERE published_events.version < EXCLUDED.version` y `RETURNING event_id`.
4. Si actualiza/inserta, devolver `APPLIED`; si la condición excluye una versión igual/anterior, conservar la fila y devolver `STALE`. La Inbox nueva también se confirma para ese mensaje desactualizado.
5. Confirmar antes de devolver el control al adapter. Cualquier excepción revierte Inbox y proyección juntas.

La restricción única resuelve carreras entre réplicas. La entrega RabbitMQ sigue siendo **al menos una vez**: si el proceso cae después del commit y antes del ACK, la reentrega encuentra Inbox, no repite efectos y se confirma. Esto es idempotencia de aplicación, no una promesa exactly-once del broker.

### SALES-B.5 ACK, reintentos y DLQ

| Resultado | Acción AMQP |
| --- | --- |
| `APPLIED`, `DUPLICATE`, `STALE` tras commit | `basic_ack` |
| Error transitorio recuperable antes del máximo | Nueva sesión e intento sobre la misma entrega tras backoff exponencial; sin NACK/requeue |
| Error transitorio al agotar `SALES_SERVICE_CONSUMER_MAX_ATTEMPTS` (3 por defecto) | `basic_reject(requeue=False)` → DLQ |
| JSON/esquema/metadatos inválidos o error permanente | `basic_reject(requeue=False)` → DLQ |
| Fallo de ACK/cierre AMQP | Reentrega posterior; Inbox absorbe el duplicado |

No se introducen colas de retry, TTL ni republicación del consumidor: acotar los intentos sobre la entrega ya recibida evita ciclos de reencolado y reduce permisos. Un crash puede reiniciar el contador volátil, como limitación explícita de la entrega at-least-once; nunca se ejecuta un loop `nack(requeue=True)`.

### SALES-B.6 Disponibilidad, integración y pruebas

`compose.integration.yaml` agrega `sales-consumer`, dependiente de migraciones/grants/topología, sin puertos y con solo DSN Sales y AMQP propio. Un archivo de heartbeat en tmpfs se actualiza mientras conexión/canal están activos; `python -m app.workers.event_published_consumer --healthcheck` exige frescura y el runner comprueba salud, no solo proceso vivo.

Pruebas focalizadas: contrato y formatos; primera entrega; duplicado secuencial y concurrente; rollback entre Inbox/proyección y en commit; versión igual/anterior; orden commit→ACK; reintento recuperable y agotado; inválido/permanente a DLQ; migraciones y esquema configurable. El smoke captura el mensaje real en una cola temporal, espera Inbox/proyección, republica exactamente los mismos bytes/propiedades y publica después un `messageId` nuevo con versión anterior. Como el consumidor es FIFO con `prefetch=1`, observar la Inbox del testigo prueba que el duplicado anterior terminó; se verifica una sola Inbox original y proyección/version/timestamps sin regresión. La ejecución real Compose se completó posteriormente en Ubuntu el 09/12/2026, corrida `etapa1-097dc21845bab49433dea0dcc57a4aaf`; no se atribuye al Dev Container. El smoke verificó persistencia, deduplicación y no regresión de versión, pero no una caída commit/ACK ni DLQ real.

---

## C2/C3 — Frontend mínimo, exposición web y reproducción por corrida

### C2.1 Decisiones de interfaz y proxy

El entregable de mockup se materializa como un único `services/web/index.html` con HTML/CSS/JavaScript vanilla, sin framework, bundler ni nuevas dependencias. Nginx sirve ese archivo y concentra el acceso del navegador mediante proxy same-origin:

| Origen del navegador | Destino interno | Alcance |
|---|---|---|
| `/api/identity/` | `identity:8001` | Registro, login, perfil/JWKS según el frontend; rutas internas bloqueadas |
| `/api/event/` | `event-service:8000` | Catálogo, borradores y publicación |
| `/api/sales/` | `sales-service:8000` | Inventario, disponibilidad, reservas, compras y tickets |

Las ubicaciones `/api/*/internal/` devuelven 404. Esta restricción de Nginx no sustituye JWT interno ni autorización por emisor. El JWT de usuario se obtiene de Identity y se guarda en `sessionStorage`; los backends siguen verificando firma, claims y roles. La interfaz solo oculta/muestra controles para `EVENT_OWNER`/`ADMIN`. `run organizer` asigna ese rol a una cuenta registrada mediante el fixture de prueba y requiere un nuevo login; no se agregó alta privilegiada pública.

Sales no ofrece listado de compras. Para no crear un contrato nuevo, la web guarda IDs por usuario en `localStorage`, consulta `GET /v1/purchases/{id}` y también permite recuperación manual por ID. Los tickets conservan los UUID emitidos por Sales. Esta aproximación no es un historial omnicanal.

### C2.2 Redes, publicación y ciclo de vida

Se conservan dos redes con responsabilidades distintas:

- **`isolated`:** bridge `internal: true`; conecta APIs, workers, PostgreSQL, RabbitMQ y también `web` para alcanzar los upstream.
- **`frontend`:** bridge no interno; conecta exclusivamente `web` y permite la publicación controlada.

Solo `web` declara `127.0.0.1:${WEB_PORT}:80`. Identity, Event, Sales, PostgreSQL, RabbitMQ y Management no publican puertos. El túnel SSH es una forma opcional de acceder al loopback del host, no una dependencia del sistema.

`run.sh prepare` valida y guarda `WEB_PORT` (8081 por defecto) en el `run.env` privado de la corrida. `validate`, `up`, `organizer`, `smoke`, `logs` y `down` cargan ese mismo archivo, por lo que el puerto y el identificador aleatorio permanecen estables entre terminales. Cambiar el puerto exige una corrida nueva. `inspect_run.py`, antes de iniciar cualquier job, inspecciona las dos redes y todos los contenedores creados: exige que solo `web` esté en `frontend`, prohíbe bindings en servicios internos y compara el binding web con loopback/puerto configurado. Las guardas B6 de volúmenes, secretos y contenedores se conservan.

La limpieza usa el proyecto Compose aleatorio y los tags de la corrida; no adopta ni elimina recursos ajenos. `down` es destructivo para datos, redes, contenedores, volúmenes y configuración de esa ejecución. No se ejecutó durante este cierre.

### C2.3 Verificación y límites

El 09/12/2026 se validó desde Windows mediante túnel SSH a Ubuntu y puerto 8081: HTTP 200, registro/login, rol `EVENT_OWNER`, creación de Fiesta de la Cerveza, GENERAL 100, publicación/catálogo, registro de comprador, reserva/compra simulada de dos unidades, compra `CONFIRMED`, dos UUID distintos, disponibilidad 98/100 y consulta en Mis entradas. Los tres microservicios, PostgreSQL y RabbitMQ fueron reales. La corrección de red recreó únicamente `web` y no eliminó datos.

La interfaz queda limitada a GENERAL, sin mapa NUMBERED ni gestión ADMIN completa. Pagos e infraestructura son simulados/efímeros según corresponda. La revisión final de `run.sh`/`inspect_run.py` es una corrección de compatibilidad estática: no se afirma todavía un nuevo arranque limpio ni reproducción en las computadoras de los compañeros. Regresión, CI y ratificación siguen en C3.

---

## Identity Service — ampliación aditiva para revisión del equipo

Las secciones anteriores conservan íntegramente el diseño de Event y su contexto histórico. Esta ampliación desarrolla Identity; no altera las responsabilidades ni decisiones de Event/Sales. Fuentes: `docs/api/identity-openapi.yaml`, `docs/contracts-etapa-1.md`, ADR-011/012/015/019 del consolidado y `specs/authentication/spec.md`.

### ID.1 Alcance, estado y antecedente

- **Confirmado para la propuesta Identity:** trim y minúsculas antes de validar, persistir o consultar email; almacenar y devolver email normalizado; roles ADMIN/EVENT_OWNER/CUSTOMER sin jerarquía; registro público solo CUSTOMER; múltiples roles sin duplicados; usuario creado con al menos un rol; PostgreSQL, esquema identity, tablas users y user_roles; creación transaccional.
- **Contrato propuesto:** cuatro operaciones y sus esquemas/estados, todavía sujetos a ratificación grupal. Los requisitos SHALL de la spec describen esa propuesta, no una aprobación atribuida al equipo.
- **Recomendación técnica:** tipos físicos, restricciones y organización interna descritos abajo, sujetos a revisión antes de BUILD B.
- **Pendientes de seguridad:** ID.7; no se convierten en defaults aprobados.

La Etapa A fue aprobada por el responsable de Identity y registrada en `8ca46e9`: create_app, configuración IDENTITY_SERVICE_, liveness, errores uniformes, correlación y logs JSON con diagnóstico ERROR sanitizado. Se reportaron 12 pruebas satisfactorias, Ruff check/format satisfactorios y una comprobación HTTP real de `/health` con Uvicorn, luego detenido. Persiste un warning Starlette/HTTPX. Son antecedentes históricos; esta spec se redacta después y no atribuye SDD retroactivo a A. La bitácora local conserva las evidencias de desarrollo.

No se agregan endpoints administrativos, refresh, logout ni recuperación de contraseña. `/health` permanece técnico fuera del YAML de negocio. No se incorpora RabbitMQ a Identity para estas operaciones. **Actualización ADR-022 (08/12/2026):** se propone una operación interna de emisión de tokens de servicio (`POST /internal/v1/auth/service-token`), detallada en ID.9. Es una propuesta posterior, pendiente de ratificación grupal, y no forma parte de las etapas A–E de Identity ni de su contrato de usuario.

### ID.2 Superficie contractual y validaciones

| Operación existente | Entrada y condición | Respuestas declaradas |
| --- | --- | --- |
| POST /v1/auth/register | RegisterRequest; pública, solo CUSTOMER | 201 User; 409 ErrorResponse; 422 ErrorResponse |
| POST /v1/auth/login | LoginRequest; pública | 200 TokenResponse; 401 ErrorResponse; 422 ErrorResponse |
| GET /v1/users/me | bearerAuth; usuario autenticado | 200 User; 401 ErrorResponse |
| GET /.well-known/jwks.json | Pública, solo material público | 200 Jwks |

RegisterRequest requiere email, password y displayName, sin propiedades adicionales; password 8–128 y displayName 1–120 caracteres. LoginRequest requiere email/password y prohíbe propiedades adicionales, pero no declara límites de contraseña. No trasladarlos del registro ni añadir complejidad de contraseña o trim/rechazo de displayName no acordados. User requiere id UUID, email, displayName, roles (mínimo uno) y createdAt date-time. TokenResponse requiere accessToken, tokenType constante Bearer y expiresIn entero >= 1. ErrorResponse solo admite code, message, correlationId y details opcional de tipo objeto; omitir details si no existe.

Los códigos/message concretos de errores de negocio aún deben acordarse; no confundirlos con los HTTP ya declarados. El 409 de registro permite inferir existencia de un email según el contrato: no prometer ausencia total de enumeración. El 500 técnico de A no amplía el YAML ni resuelve los estados operativos por DB o firma indisponibles.

### ID.3 Normalización y modelo persistente

Normalización confirmada: eliminar espacios externos mediante trim y convertir a minúsculas antes de validar formato, persistir y consultar. Un resultado inválido sigue siendo inválido (422 en registro/login). Aplicar la misma semántica en todas las búsquedas por email, sin equivalencias de proveedor (puntos, sufijos + ni reglas particulares). No alterar la contraseña. El email expuesto es el persistido normalizado.

#### Tabla identity.users

| Campo | Tipo físico propuesto | Restricción / motivo |
| --- | --- | --- |
| id | UUID | PK, NOT NULL; identidad estable generada por Identity |
| email | TEXT | NOT NULL, UNIQUE sobre valor normalizado; sin límite arbitrario ausente del contrato |
| display_name | VARCHAR(120) | NOT NULL; longitud 1–120 conforme al registro |
| password_hash | TEXT | NOT NULL; dato opaco, nunca contraseña en texto plano |
| created_at | TIMESTAMPTZ | NOT NULL; fecha de creación UTC |

#### Tabla identity.user_roles

| Campo | Tipo físico propuesto | Restricción / motivo |
| --- | --- | --- |
| user_id | UUID | NOT NULL, FK interna a identity.users.id |
| role | TEXT | NOT NULL, CHECK de ADMIN/EVENT_OWNER/CUSTOMER |

PK compuesta (user_id, role) para impedir duplicados; la FK impide roles huérfanos. No se infieren roles ni se agrega SERVICE a este dominio. No introducir cascadas, borrado lógico o estados de cuenta sin un requisito aprobado.

La FK/PK no impone por sí sola que cada usuario tenga al menos un rol. El diseño propuesto verifica el conjunto no vacío en la operación de creación y confirma usuario/roles en una única transacción. B deberá probar el rechazo de creación vacía y rollback real; no se propone un trigger ni se afirma una garantía contra escrituras SQL externas que omitan la operación del servicio. Si el equipo exige esa garantía a nivel DB, requiere una decisión adicional antes de implementar esa variante.

### ID.4 Transacciones, repositorios y restricciones

Dominio y aplicación expresan invariantes; API valida DTO y traduce errores; persistencia SQLAlchemy/Alembic queda en infraestructura. Mantener puertos mínimos para crear usuario con roles y buscar por id/email, sin clases o capas adicionales sin responsabilidad concreta.

- Crear usuario y todas las asignaciones en una sesión/transacción con un único commit; cualquier fallo provoca rollback completo.
- UNIQUE del email normalizado es la defensa definitiva ante concurrencia; una búsqueda previa no la sustituye.
- Identificar específicamente la violación de unicidad del email para traducirla al 409 de registro; no ocultar cualquier error de integridad bajo ese código.
- Duplicados de roles y roles ajenos al conjunto no se persisten; el registro público nunca recibe roles como entrada admitida.
- Registrar al menos un rol antes de confirmar la creación. No publicar un usuario parcial.
- B trata password_hash como dato opaco y usa únicamente fixtures sintéticos; no habilita registro funcional ni credenciales reales sin el hash aprobado para C.

### ID.5 Aislamiento y migraciones

Metadatos SQLAlchemy con schema identity; Alembic y su versionado propios en identity. Crear solo users/user_roles y objetos técnicos asociados a ese esquema; filtrar alcance de autogeneración. Sin FKs, joins, lecturas ni escrituras sobre events/sales. Permisos mínimos propios son objetivo de integración; no aprovisionar roles ni permisos en la DB compartida sin autorización.

Tests en PostgreSQL 17 descartable expresamente identificado: sin fallback implícito a la base local/compartida. Las pruebas de aislamiento compararán objetos antes/después y revisarán SQL/migraciones; no necesitan consultar datos ajenos. No ejecutar migraciones al importar la app ni desde liveness. Preparar el entorno antes de sugerir comandos Docker y no modificar Compose raíz.

### ID.6 Compatibilidad con Event: observado, no ratificado por implementación

| Aspecto | Consumidor Event actual | Estado para Identity |
| --- | --- | --- |
| Algoritmo | RS256 por defecto | RS256 está en el contrato propuesto |
| Issuer | ticketera-identity configurable | Valor definitivo pendiente |
| Audiencia usuario / interna | ticketera-api / ticketera-internal configurables | Ratificación pendiente |
| Claims requeridos | exp, iss, aud, sub | Contrato exacto y validación pendientes |
| Usuario | sub UUID; roles no vacíos del dominio | Compatibilidad a validar antes de D |
| Forma roles | Combina roles lista y role string | Emitir solo roles lista es recomendación, no acuerdo |
| Servicio | sub no vacío, SERVICE presente; no allowlist de nombres | Emisión y allowlist por emisor propuestas en ID.9 (ADR-022) |
| JWKS | URL configurable, selección por kid; caché 300 s, timeout 3 s por defecto | kid exigido por Jwks; valor/selección/ciclo pendientes |
| Errores del consumidor | 401 token inválido/kid desconocido; 503 JWKS/configuración indisponible | Mapeo grupal pendiente; no añadir esos 503 al contrato Identity |

Fuentes de observación: `services/event-service/app/infrastructure/auth/jwt.py`, `app/api/deps.py`, `app/core/config.py` y proveedor de token saliente configurado en `app/infrastructure/sales/service_token_provider.py`. No modificarlos. La caché puede permitir verificaciones durante una caída de JWKS; no esperar 503 en todos los casos de caída.

Jwks requiere kty/kid/alg/use y permite n/e sin hacerlos obligatorios. La propuesta incluye n/e para una clave RSA utilizable y prohíbe material privado: es una precisión de interoperabilidad a revisar, no una modificación del YAML. La presencia contractual de kid no aprueba su política de asignación ni rotación.

E probará login/JWKS reales de Identity con el verificador original de Event en proceso aislado (evitar colisión de paquetes app). Las pruebas de rol insuficiente y token de usuario en ruta interna validan el contrato del consumidor sin redefinir sus specs. Event recibe el token saliente por configuración; no implementa adquisición/renovación automática desde Identity.

### ID.7 Acuerdos pendientes y barreras de avance

| Decisión pendiente | Consecuencia / barrera |
| --- | --- |
| Algoritmo, biblioteca y parámetros de hash | Aprobar antes de C; Argon2id es recomendación, no requisito aprobado |
| Claims JWT definitivos, forma roles, iss/aud/sub | Aprobar antes de emisión y validación en D y compatibilidad E |
| TTL, tolerancia temporal y expiración/revocación | No fijar un número por defecto normativo; resolver antes de D |
| Valor/selección de kid y material de claves | kid existe en el esquema; provisión, custodia privada, permisos, rotación y solapamiento pendientes antes de D |
| Alta ADMIN/EVENT_OWNER | Definir mecanismo; sin endpoint nuevo ni usuario por defecto. Fixtures B no equivalen a provisión privilegiada |
| Autenticación interna | Claims/actores, emisión, distribución y renovación; sin endpoint de emisión implícito en login. Fuera de B/C. Ver ID.9 (ADR-022): endpoint interno propuesto, no implementado |
| Fallos operativos de DB/firma/JWKS | Acordar conducta y cobertura contractual sin inventar estados HTTP |
| Token válido con usuario inexistente | Resultado exacto de /me pendiente; no introducir 404 |
| Igualdad de mensaje/código para login inexistente/incorrecto | Mismo 401 ya contractual; respuesta pública idéntica es recomendación pendiente |

Estos pendientes no bloquean la redacción ni el diseño persistente de B, pero la aprobación documental no autoriza BUILD de B. La nueva sección requiere revisión del equipo antes de tratarse como acuerdo compartido.

### ID.8 Matriz de trazabilidad y aceptación prevista

Cada escenario S01–S57 se define en authentication/spec.md. Las tareas ID-* están en el bloque Identity de tasks.md. Las pruebas siguientes son previstas; solo A tiene evidencia histórica.

| Requisito y fuente | Escenarios | Tareas | Pruebas previstas |
| --- | --- | --- | --- |
| ID-AUTH-01; decisión email | S01–S03 | ID-B1.1, ID-B4.1, ID-C.2, ID-D.2 | Normalización antes de formato; consulta equivalente; email inválido 422 |
| ID-AUTH-02; RegisterRequest/registro | S04–S07 | ID-C.2, ID-C.3 | API 201/409/422, campos requeridos, límites 8/128 y 1/120, extra roles/id |
| ID-AUTH-03; decisión roles y User | S08–S11 | ID-B1.2, ID-B2.2, ID-B4.2 | Roles múltiples, ausencia de jerarquía, duplicado/desconocido, creación vacía rechazada |
| ID-AUTH-04; decisión persistencia | S12–S15 | ID-B2.1, ID-B3.1, ID-B4.2, ID-B5.1, ID-C.3 | Commit conjunto, rollback de rol, UNIQUE concurrente; 201/409 en C; migración aislada |
| ID-AUTH-05; seguridad y exclusión de secretos | S16–S18 | ID-C.1, ID-C.3, ID-D.5 | Hash verificable sin texto plano; User/errores/logs sin credenciales |
| ID-AUTH-06; LoginRequest/TokenResponse | S19–S22 | ID-D.1, ID-D.2 | Login 200/401/422, normalización, no trasladar límites de registro |
| ID-AUTH-07; getMe/bearerAuth | S23–S25 | ID-D.1, ID-D.3 | Perfil propio 200; sin token, expirado, firma/claims inválidos 401 |
| ID-AUTH-08; RS256 e interoperabilidad | S26–S28 | ID-D.1, ID-D.2, ID-E.1 | Firma RS256, vencimiento coherente y firma alterada rechazada |
| ID-AUTH-09; Jwks/material público | S29–S31 | ID-D.1, ID-D.4, ID-E.1 | JWKS público utilizable, metadatos y ausencia de parámetros privados; clave diferente rechazada |
| ID-AUTH-10; ErrorResponse y antecedente A | S32–S36 | ID-B5.2, ID-C.3, ID-D.5 | Contrato de errores; regresión A de correlación, 500 genérico y ERROR con WARNING sin secretos |
| ID-AUTH-11..14; ADR-022 auth interna | S37–S57 | ID-G.1–ID-G.11 | Emisión de token interno, separación de credenciales, validación/autorización por emisor, caché/renovación y fallos fail-closed |

Validación documental: OpenSpec y revisión contra YAML; no equivale a implementación ni aprobación grupal. B requiere tests unitarios, PostgreSQL descartable, regresión A y Ruff antes de revisión. No aprobar funcionalidad JWT con mocks únicamente; E distinguirá consumidor equivalente de verificador original y de integración real HTTP.

### ID.9 Autenticación interna de microservicios (ADR-022, propuesta P0)

**Estado:** diseño documental propuesto el 08/12/2026; **no implementado** y **pendiente de ratificación grupal**. Desarrolla ADR-022 sin alterar las etapas A–E ni el contrato de usuario de Identity. No autoriza P1.

#### ID.9.1 Problema y objetivo

La integración actual recibe un token interno estático (`service_token`) por configuración y el workaround `issue_service_tokens.py` firma tokens leyendo la clave privada dentro de Identity. Se propone que cada microservicio obtenga su propio JWT interno de corta duración con credenciales independientes, manteniendo la verificación local por JWKS y sin compartir la clave privada ni un token eterno.

#### ID.9.2 Flujo propuesto

1. Al iniciar una llamada a `/internal/v1/...`, el servicio emisor busca un token vigente en su caché en memoria.
2. Si no existe o está dentro del margen de renovación, llama a `POST /internal/v1/auth/service-token` con su `clientId` y `clientSecret`.
3. Identity valida el par de credenciales y emite un JWT RS256 de servicio.
4. El emisor envía el token como `Authorization: Bearer` junto con `X-Correlation-ID`.
5. El receptor valida firma/JWKS, `iss`, `aud`, `exp`, `kid`, `sub` y rol `SERVICE`, y además autoriza el `sub` para ese endpoint concreto.

#### ID.9.3 Operación de emisión

| Aspecto | Propuesta |
| --- | --- |
| Operación | `POST /internal/v1/auth/service-token` (tag `Internal`) |
| Entrada | `ServiceTokenRequest`: `clientId`, `clientSecret`; sin propiedades adicionales |
| Respuesta 200 | `ServiceTokenResponse`: `accessToken`, `tokenType=Bearer`, `expiresIn` |
| Errores | 401 credenciales inválidas; 403 cliente no habilitado; 422 entrada inválida; 503 no se puede emitir |
| Autenticación | Credenciales en el cuerpo; no acepta bearer de usuario |
| Transporte | Red interna; HTTPS/TLS fuera del entorno local aislado |

#### ID.9.4 Claims del token interno

| Claim | Valor propuesto | Uso |
| --- | --- | --- |
| `iss` | `ticketera-identity` | Emisor confiable |
| `aud` | `ticketera-internal` | Separa tokens internos de tokens de usuario (`ticketera-api`) |
| `sub` | `clientId` del servicio | Identidad del emisor; base de la autorización por endpoint |
| `roles` | `["SERVICE"]` | Marca de actor de servicio; no se agrega al dominio de roles de usuario |
| `iat` / `exp` | Emisión y vencimiento | TTL propuesto de 120 s |
| `kid` | Clave de firma | Selección de clave pública en JWKS |

No se persiste `SERVICE` en `identity.user_roles` ni se emite en login/registro. El `sub` de servicio es un string no vacío, distinto del `sub` UUID de usuario.

#### ID.9.5 Autorización por emisor en endpoints internos

La audiencia compartida `ticketera-internal` no otorga acceso por sí sola. Propuesta:

| Endpoint | Servicio receptor | `sub` permitido | Alternativa futura |
| --- | --- | --- | --- |
| `GET /internal/v1/events/{id}` | Event | `sales-service` | `scope=events:read-internal` |
| `GET /internal/v1/events/{id}/inventory-readiness` | Sales | `event-service` | `scope=inventory:read-readiness` |

Un token interno válido de otro emisor, o un token de usuario, se rechaza (401/403) sin ejecutar la operación. Identity solo entrega tokens para el `clientId` autenticado, por lo que un servicio no puede solicitar el token de otro.

#### ID.9.6 Caché, renovación y timeouts

| Aspecto | Propuesta |
| --- | --- |
| Almacenamiento | Memoria del proceso; nunca disco, logs ni artefactos |
| Reutilización | Hasta `exp - margen` (margen propuesto de 30 s) |
| Concurrencia | Lock/single-flight para una única emisión efectiva |
| Timeout de emisión | 3 s propuesto, configurable |
| Reintento | Máximo uno ante 401 por token vencido; luego fail-closed |
| Identity caído | 503 en la operación dependiente, sin mutación |
| Token expirado sin renovación | 503/401 según el punto de fallo; nunca operar con token vencido |

#### ID.9.7 Errores y protección de secretos

- Emisión: 401/403/422/503 con `ErrorResponse`; nunca devolver el `clientSecret` ni detalles de la causa interna.
- Consumo: 401 token ausente/inválido/usuario en ruta interna; 403 emisor no autorizado; 503 JWKS/configuración/Identity no disponible.
- Credenciales por entorno como secreto (`SecretStr`), comparación sin exponerlas y sin logging. `env.example` solo contiene marcadores no utilizables.
- Fallo cerrado: ningún error de autenticación interna debe habilitar una operación de negocio ni mutar datos.

#### ID.9.8 Trazabilidad

| Decisión | Contratos | Spec | Tareas |
| --- | --- | --- | --- |
| ADR-022 | `docs/contracts-etapa-1.md` §2.1/§3/§7; `docs/api/identity-openapi.yaml` | ID-AUTH-11..14 / S37–S57 | ID-G.1–ID-G.11 |

#### ID.9.9 Fuera de alcance y decisiones abiertas

- Fuera de Etapa I/P0: persistencia de credenciales de servicio, rotación automática, revocación centralizada, mTLS/SPIFFE y scopes por operación.
- Abierto a ratificación: TTL exacto (propuesto 120 s), margen de renovación (30 s), timeout (3 s), nombres de `clientId`, formato de configuración y si se usa `scope` además de `sub`.
- La aprobación documental no autoriza implementación; P1+ requiere autorización explícita.
