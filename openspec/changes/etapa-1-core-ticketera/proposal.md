# Change: etapa-1-core-ticketera

> **Estado:** propuesta alineada con decisiones 1–10 confirmadas en conversación; implementación y aprobación grupal en repositorio pendientes.  
>> **Base:** `README.md`, `DECISIONES-consolidado.md`, `compose.yaml` y `openspec/config.yaml` compartidos por el grupo.
> **Etapa:** I — Core (backend, APIs, autenticación, compra de tickets y mockups).

> **Ampliación Identity (24/11/2026):** Etapa A técnica aprobada por su responsable y registrada en `8ca46e9`. Se incorpora la propuesta funcional `specs/authentication/spec.md` y secciones aditivas propias en design/tasks; su revisión grupal sigue pendiente. El estado histórico de las secciones de Event/Sales no se redefine por esta ampliación.

## Why

La ticketera requiere un núcleo demostrable que permita administrar eventos y comprar entradas sin sobreventa. El repositorio ya contiene un entorno Docker Compose con `dev`, `demo-api`, PostgreSQL 17 y RabbitMQ 4, así como OpenSpec/OpenCode. Sin embargo, aún no están definidos los límites de negocio, los contratos de comunicación ni los servicios funcionales. Es necesario acordarlos y especificarlos antes de generar código, respetando las ADR existentes.

## What Changes

- Incorporar autenticación y autorización para **administrador**, **event owner** y **cliente**.
- Permitir crear, editar, publicar y consultar eventos, con permisos por rol.
- Definir y gestionar entradas **numeradas** (asiento) y **no numeradas** (cupo por zona).
- Permitir consultar disponibilidad, reservar entradas y confirmar una compra con **pago simulado**, con expiración de reserva, concurrencia e idempotencia.
- Exponer APIs HTTP documentadas con OpenAPI y definir al menos un contrato de evento asíncrono sobre RabbitMQ.
- Registrar estado y duración de cada solicitud HTTP, incluidos fallos y denegaciones de autenticación.
- Producir mockups, pruebas unitarias y pruebas de integración del camino crítico.

## Proposed Microservices and Boundaries

Se **adoptan tres servicios de negocio**, sin incorporar todavía API Gateway ni servicio de pagos/notificaciones independientes:

| Servicio (propuesto) | Responsable de | Datos propios | No debe hacer |
| --- | --- | --- | --- |
| **identity-service** | Registro/inicio de sesión, identidad y roles; emisión/validación de credenciales | usuarios, credenciales, roles | gestionar eventos, inventario o ventas |
| **event-service** | Eventos, organización, publicaciones y catálogo público; estado de publicación | eventos, titulares/organizadores, metadatos | reservar asientos o descontar cupos |
| **sales-service** | Zonas y asientos, cupos, disponibilidad, reservas, expiración, compras y pago simulado | inventario, reservas, compras, claves idempotentes | modificar los datos maestros de eventos o usuarios |

**Infraestructura existente:** PostgreSQL se reutiliza; para mantener la propiedad de los datos, se proponen **tres esquemas acordados** (`identity`, `events`, `sales`) en una base PostgreSQL 17, con credenciales y permisos propios por servicio. RabbitMQ se reutiliza para comunicar publicaciones de eventos de manera asíncrona, sin incorporarlo al bloqueo transaccional de entradas. `demo-api` permanece como demostración hasta que el equipo decida retirarla. **Python 3.12 + FastAPI está ratificado para los tres microservicios.**

## Proposed Interservice Contracts — Summary

Los siguientes contratos son **borradores de acuerdo**, no interfaces implementadas:

| Emisor → Receptor | Canal | Contrato | Propósito |
| --- | --- | --- | --- |
| Cliente → identity-service | HTTP REST | `POST /v1/auth/register`, `POST /v1/auth/login`, `GET /v1/users/me` | Alta, autenticación e identidad actual |
| Cliente → event-service | HTTP REST | `POST /v1/events`, `PATCH /v1/events/{id}`, `POST /v1/events/{id}/publish`, `GET /v1/events`, `GET /v1/events/{id}` | Gestionar y consultar eventos |
| Cliente → sales-service | HTTP REST | `PUT /v1/events/{id}/inventory`, `GET /v1/events/{id}/availability`, `POST /v1/reservations`, `POST /v1/purchases`, `GET /v1/purchases/{id}` | Configurar y vender entradas |
| event-service → sales-service | HTTP REST interno | `GET /internal/v1/events/{id}/inventory-readiness` | Verificar que el inventario está listo antes de publicar |
| sales-service → event-service | HTTP REST interno | `GET /internal/v1/events/{id}` | Validar estado y datos básicos antes de crear una reserva |
| event-service → RabbitMQ → sales-service | Evento JSON versionado | `event.published.v1` | Actualizar proyección local de eventos publicados, con consumo idempotente |

La identidad se comunica con las APIs mediante **JWT firmado RS256**: los servicios validan localmente firma, expiración, audiencia, emisor y rol, sin invocar a `identity-service` por cada request. Las llamadas HTTP internas requieren autenticación de servicio y timeout. Los identificadores de usuario/evento se intercambian como referencias, **no como acceso directo a bases ajenas**. Las rutas públicas anteriores corresponden a cada servicio: no hay un gateway decidido.

**Contrato de compra:** toda petición `POST /v1/reservations` y `POST /v1/purchases` usa `Idempotency-Key`. Reservar un asiento numerado exige exclusión mutua efectiva en PostgreSQL; reservar cupos no numerados exige decremento atómico controlado por capacidad. Una compra solo se confirma desde una reserva vigente; el pago se simula. El resultado repetido con la misma clave y el mismo cuerpo es estable; reutilizar la clave con otro cuerpo devuelve conflicto. La reserva expirada libera capacidad. El broker **no** sustituye el control transaccional de inventario.

**Contrato asíncrono:** el mensaje `event.published.v1` contiene `messageId`, `eventId`, `version`, `occurredAt` y datos mínimos publicados. El consumidor descarta duplicados y versiones antiguas; un retraso del mensaje nunca autoriza a vender un evento no publicado (la creación de reservas sigue validando el estado actual mediante HTTP). La publicación confiable mediante outbox se evaluará en el diseño.

Los contratos con ejemplos JSON, errores, reglas de autorización, temporización y matrices de integración se detallan en el documento de trabajo complementario **`docs/contracts-etapa-1.md`**. Su ratificación y versionado como OpenAPI/esquemas de eventos será tarea de `design` y `tasks`, no de este `proposal` por sí solo.

## Capabilities

### New Capabilities

- `authentication`: identidad, registro, login, perfil propio, roles, credenciales y JWT/JWKS mediante las cuatro operaciones existentes de `docs/api/identity-openapi.yaml`, sin endpoints adicionales.
- `event-management`: administración, publicación y catálogo.
- `ticket-inventory`: zonas, asientos, cupos y disponibilidad.
- `ticket-purchasing`: reservas, expiración, confirmación simulada, concurrencia e idempotencia.
- `http-request-logging`: resultado, correlación y duración de requests.
- `event-publication-integration`: consulta de preparación y publicación/consumo de evento `event.published.v1`.

### Modified Capabilities

- Ninguna; no existen especificaciones funcionales previamente implementadas que se deban modificar.

## Impact

- **Código:** nuevos servicios bajo `services/`, sujetos a revisión del grupo; no sustituir automáticamente `services/demo-api`.
- **Docker:** extender `compose.yaml` solo después de validar nombres, configuración, puertos y healthchecks; conservar PostgreSQL, RabbitMQ, volúmenes y Dev Container.
- **Datos:** esquemas independientes y restricciones transaccionales dentro de PostgreSQL; cada servicio migra únicamente sus objetos.
- **Contratos:** definir y versionar OpenAPI para endpoints HTTP y un esquema JSON para `event.published.v1`; agregar tests de contrato e integración.
- **Seguridad:** JWT, controles por rol, autenticación interna, secretos vía variables de entorno y bitácora sin contraseñas/tokens.
- **Documentación:** mockups, `DECISIONES.md` con nuevas ADR ratificadas, `CONTRIBUTE.md`, bitácora y pruebas de evidencia.

## Out of Scope

- Recomendaciones personalizadas y estrategias de cache (Etapa II).
- Sala de espera/colas masivas, devoluciones, búsqueda avanzada y stress test (Etapa III).
- Integración con pasarela de pago real y servicios separados de pagos/notificaciones.
- API Gateway como componente obligatorio de la Etapa I; Saga o transacciones distribuidas sin necesidad comprobada.

## Decisions Confirmed and Details to Specify

**Confirmado:** Python 3.12 + FastAPI; exactamente tres microservicios (`identity`, `event`, `sales`); PostgreSQL 17 con esquemas `identity`, `events`, `sales`; Contract First con YAML OpenAPI; REST + RabbitMQ desde Etapa I; JWT RS256 con RBAC; combinación de bloqueos/actualizaciones atómicas e idempotencia; simulación de pagos dentro de Sales; bitácora HTTP en middleware con JSON a stdout y `correlation_id`; pytest + Ruff + pruebas de integración/contrato + GitHub Actions y PR revisados.

**Pendiente de precisar en `specs`/`design` (sin reinterpretar los ADR):**

1. Contratos HTTP concretos y su validación respecto de OpenAPI; autenticación de llamadas internas.
2. Esquema JSON/versionado de `event.published.v1`, reintentos y garantía de publicación, incluida evaluación de outbox.
3. Política de alta de administradores/event owners, TTL y expiración de reservas, estados de compra y límites de cantidad.
4. Modelo de datos, migraciones, permisos PostgreSQL por servicio y errores de simultaneidad.
5. Detalles de JWT (expiración, audiencias, rotación de claves, revocación), retención de logs y workflow CI.
6. Revisión grupal y aplicación de los documentos en Git; ninguna decisión confirma una implementación existente.

### Acuerdos de Identity para esta propuesta

Confirmados por su responsable, sujetos a revisión de esta documentación compartida por el equipo: normalizar email con trim/minúsculas antes de validar formato, persistir o consultar; no admitir formatos inválidos; almacenar y devolver el email normalizado. Roles ADMIN/EVENT_OWNER/CUSTOMER sin jerarquía implícita; registro público solo CUSTOMER; múltiples roles sin duplicados y al menos uno por usuario creado exitosamente. PostgreSQL, esquema identity, tablas users y user_roles, con creación transaccional de usuario y roles.

El OpenAPI Identity conserva su estado `0.1.0-propuesta`. Claims JWT definitivos, TTL, valor/política de kid, custodia de claves privadas, rotación, alta privilegiada, hash concreto y autenticación interna siguen pendientes; las observaciones del consumidor Event no los ratifican. Las tareas Identity futuras no se consideran implementadas ni autorizadas por la incorporación documental. No se amplía el alcance de Event/Sales ni se modifica su contrato.
