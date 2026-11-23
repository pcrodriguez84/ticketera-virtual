# Diseño técnico — Etapa I: Event Service

> **Estado:** propuesta técnica de trabajo, pendiente de revisión por el equipo.
> **Cambio OpenSpec:** `etapa-1-core-ticketera`.
> **Alcance de este documento:** diseño detallado de `event-service` y de sus fronteras con Identity y Sales. El `proposal.md` general también contempla los otros dos servicios, cuyos diseños internos corresponden a sus responsables.
> **Fuentes contractuales:** `docs/contracts-etapa-1.md`, `docs/api/events-openapi.yaml`, `docs/api/sales-openapi.yaml`, `docs/api/identity-openapi.yaml`, `docs/events/event.published.v1.schema.json` y las capacidades `event-management` / `event-publication-integration` de este cambio.

## 1. Contexto, objetivos y límites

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
