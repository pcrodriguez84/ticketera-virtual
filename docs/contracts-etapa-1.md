# Ticketera Virtual — Propuesta de contratos de Etapa I

> **Estado:** BORRADOR para revisión de los tres integrantes. **No aprobado ni implementado**. Las actualizaciones de Sales y de autenticación interna (ADR-022) son **propuestas para revisión grupal** y no decisiones ratificadas por todo el equipo.
> **Fecha:** 08/12/2026. **Base:** `DECISIONES-consolidado.md` (ADR-001 a ADR-022) y `openspec/changes/etapa-1-core-ticketera/proposal.md`.
> **Objetivo:** permitir desarrollo paralelo con contratos verificables, sin acceso cruzado a bases de datos.

## 1. Alcance y archivos

| Servicio | Contrato | Responsabilidad |
| --- | --- | --- |
| Identity | `docs/api/identity-openapi.yaml` | usuarios, login, roles, JWT RS256, JWKS |
| Event | `docs/api/events-openapi.yaml` | CRUD de eventos, catálogo, publicación |
| Sales | `docs/api/sales-openapi.yaml` | inventario, reservas, compras, tickets |
| Event → Sales (RabbitMQ) | `docs/events/event.published.v1.schema.json` | evento asíncrono versionado |

Los OpenAPI YAML son la **fuente de verdad propuesta** para HTTP; este Markdown explica las reglas transversales. Los tres servicios son Python 3.12 + FastAPI, usan PostgreSQL 17 con esquemas propios (`identity`, `events`, `sales`) y se comunican mediante REST y RabbitMQ 4. **No hay gateway obligatorio.**

## 2. Reglas transversales propuestas

- **Versionado:** rutas públicas `/v1/...`; rutas internas `/internal/v1/...`. Evitar romper contratos v1: agregar campos opcionales es preferible a renombrar o eliminar. Cambios incompatibles exigen acuerdo y nueva versión.
- **Identificadores:** UUID (cadena estándar). **Fechas:** ISO 8601 con zona horaria, persistencia UTC. **JSON:** camelCase en campos y códigos estables en errores.
- **Error uniforme:** `{ "code": "EVENT_NOT_FOUND", "message": "...", "correlationId": "...", "details": {} }`; `details` opcional. Códigos HTTP 400, 401, 403, 404, 409, 422 y 503 según operación. Evitar filtrar secretos.
- **Correlación y logs:** aceptar `X-Correlation-ID` o generarlo; propagarlo a REST y logs JSON, medir duración de cada request. La propagación a mensajes RabbitMQ queda detallada en design. El `correlationId` no forma parte de la huella idempotente: se registra por intento y, en un replay, la respuesta de error rehidrata el valor actual.
- **Errores de dependencia Event:** en las operaciones de Sales que validan Event por HTTP, un `404` de Event se propaga como `404 EVENT_NOT_FOUND`; timeout, error de conexión, respuesta inválida, `5xx` o fallo de autenticación interna se responden como `503 EVENT_SERVICE_UNAVAILABLE` sin mutar datos.
- **JWT:** Identity emite RS256; Event/Sales validan localmente `iss`, `aud`, `exp`, `sub`, `kid` y roles. Valores **propuestos**: `iss=ticketera-identity`, `aud=ticketera-api` para usuarios, `aud=ticketera-internal` para tokens de servicio. Distribuir claves públicas por JWKS; clave privada solo en Identity.
- **Autenticación interna (ADR-022, propuesta):** los microservicios obtienen un JWT interno de corta duración con credenciales propias mediante `POST /internal/v1/auth/service-token`. El token lleva `aud=ticketera-internal`, `sub=<clientId>`, `roles=["SERVICE"]`, `iat`/`exp` y `kid`; **no** se agrega `SERVICE` al dominio de roles de usuario ni se emite en login. Cada endpoint interno autoriza además el `clientId` emisor permitido; la audiencia compartida no otorga acceso por sí sola. Ver §2.1.
- **Roles:** `ADMIN`, `EVENT_OWNER`, `CUSTOMER`. Registro público asigna exclusivamente CUSTOMER. Alta de roles privilegiados requiere mecanismo administrativo aún por definir.
- **Autorización por propiedad:** un `EVENT_OWNER` solo puede editar/publicar sus eventos; un `CUSTOMER` solo puede consultar sus compras; un `ADMIN` puede consultar compras de otros clientes conforme al contrato OpenAPI. Para reservar o comprar, `CUSTOMER` y `ADMIN` operan únicamente con su propio `customerId`. Nunca aceptar `ownerId` o `customerId` arbitrario desde el cliente: derivarlos del JWT.
- **Comunicación interna:** autenticación de servicio independiente del JWT del usuario; timeout y manejo explícito de errores. Propuesta ADR-022: credenciales por servicio y JWT interno de corta duración; detalles, TTL y timeout en §2.1, sujetos a ratificación.
- **Persistencia:** una base PostgreSQL, tres esquemas y credenciales aisladas. Sin joins, FKs ni escrituras entre esquemas; referencias cruzadas solo por UUID.
- **Documentación:** los YAML especifican el comportamiento esperado; no implican que los endpoints ya existan.

### 2.1 Autenticación interna de microservicios (ADR-022, propuesta pendiente de ratificación)

- **Emisión:** `POST /internal/v1/auth/service-token` en Identity, con `ServiceTokenRequest` `{clientId, clientSecret}`. No acepta bearer de usuario. Solo red interna; fuera del entorno local aislado exige HTTPS/TLS.
- **Respuesta:** `ServiceTokenResponse` `{accessToken, tokenType: Bearer, expiresIn}` con JWT RS256: `iss=ticketera-identity`, `aud=ticketera-internal`, `sub=<clientId>`, `roles=["SERVICE"]`, `iat`, `exp`, `kid`.
- **TTL y renovación:** TTL propuesto de **120 s** (configurable, acotado y pendiente de ratificación). Los clientes cachean el token en memoria, lo renuevan con margen antes de `exp` (propuesto 30 s) y no lo persisten en disco ni lo registran en logs.
- **Credenciales:** independientes por servicio (`event-service`, `sales-service`), provistas por entorno como secreto (`SecretStr`), nunca versionadas. Un servicio solo obtiene tokens para su propio `clientId`; no hay impersonación.
- **Autorización por emisor:** además de `aud`/rol `SERVICE`, cada endpoint interno valida que `sub` sea el llamador permitido. Propuesta: Event acepta solo `sales-service` en `GET /internal/v1/events/{id}`; Sales acepta solo `event-service` en `GET /internal/v1/events/{id}/inventory-readiness`. No se habilita un permiso amplio por audiencia compartida.
- **Fallos:** emisión 401 (credenciales inválidas), 403 (cliente no habilitado), 422 (entrada inválida), 503 (Identity no puede emitir). Consumidores: 401 (token ausente/inválido o de usuario en ruta interna), 403 (emisor no autorizado), 503 (Identity/JWKS/configuración no disponible). Política fail-closed y sin mutación.
- **Alcance:** sin migración ni persistencia de credenciales en P0/P1; rotación automática, revocación y mTLS quedan fuera de Etapa I.

## 3. Matriz de endpoints HTTP

| Emisor | Receptor | Operación | Autorización / condición |
| --- | --- | --- | --- |
| Cliente | Identity | `POST /v1/auth/register` | Pública; solo CUSTOMER |
| Cliente | Identity | `POST /v1/auth/login` | Pública |
| Cliente | Identity | `GET /v1/users/me` | JWT válido |
| Event/Sales | Identity | `GET /.well-known/jwks.json` | Claves públicas |
| Event/Sales | Identity | `POST /internal/v1/auth/service-token` | Credenciales propias de servicio; red interna/TLS |
| Organizador | Event | `POST /v1/events` | EVENT_OWNER/ADMIN; crea DRAFT |
| Organizador | Event | `PATCH /v1/events/{id}` | Propietario/ADMIN; solo DRAFT |
| Organizador | Event | `POST /v1/events/{id}/publish` | Propietario/ADMIN; inventario ready |
| Público | Event | `GET /v1/events` | Catálogo PUBLISHED; mine=true requiere JWT |
| Público | Event | `GET /v1/events/{id}` | PUBLISHED público; DRAFT restringido |
| Sales | Event | `GET /internal/v1/events/{id}` | Token interno con `sub=sales-service`; estado actual |
| Organizador | Sales | `PUT /v1/events/{id}/inventory` | Propietario/ADMIN; DRAFT |
| Público | Sales | `GET /v1/events/{id}/availability` | Informativa; reserva revalida stock |
| Cliente | Sales | `POST /v1/reservations` | CUSTOMER/ADMIN; Idempotency-Key |
| Cliente | Sales | `POST /v1/purchases` | CUSTOMER/ADMIN; Idempotency-Key |
| Cliente | Sales | `GET /v1/purchases/{id}` | Propietario/ADMIN |
| Event | Sales | `GET /internal/v1/events/{id}/inventory-readiness` | Token interno con `sub=event-service` |

## 4. Estados y reglas de negocio

### Event

- `DRAFT` → `PUBLISHED` únicamente tras consultar **readiness** a Sales. Publicar nuevamente un evento ya publicado devuelve 200 sin duplicar el hecho de negocio.
- `PATCH` de evento `PUBLISHED` devuelve 409 en Etapa I. Event es dueño de metadatos y estado; Sales es dueño del inventario y los tickets.
- `GET /v1/events` muestra solo publicados, salvo consulta `mine=true` autenticada. El dueño/ADMIN puede consultar borradores.
- Reglas de fecha: `startsAt < endsAt`. Los detalles de cancelación y edición pospublicación quedan fuera del alcance inicial.

### Sales

- **Inventario:** `GENERAL` por zona con cupo y contador `available`; `NUMBERED` con una fila por asiento identificado por `code`. El `PUT` solo aplica a eventos `DRAFT`, valida propiedad y estado por HTTP interno a Event, y se rechaza si ya existe cualquier reserva para preservar el historial. La carga de asientos se realiza por lotes. Event inexistente = `404 EVENT_NOT_FOUND`; timeout, respuesta inválida, `5xx` o fallo de autenticación interna = `503 EVENT_SERVICE_UNAVAILABLE`; ningún fallo de Event modifica datos.
- **Disponibilidad informativa:** no reserva nada. `GENERAL` se informa desde el contador; `NUMBERED` desde el estado de sus asientos. La creación de reserva resuelve primero el replay idempotente, valida el estado del evento por HTTP **antes** de abrir la transacción y controla la capacidad **dentro** de la transacción.
- **Concurrencia:** para cupos `GENERAL`, actualización condicional atómica (`available >= cantidad`); para asientos `NUMBERED`, bloqueo `FOR UPDATE` y restricción de unicidad. Toda reserva es todo-o-nada y nunca permite sobreventa. No se usa RabbitMQ para proteger inventario. Las compras y el worker compiten por la misma reserva mediante transiciones condicionales atómicas: solo una transición puede ganar. Se usa `READ COMMITTED` y transacciones cortas; las guardas de expiración usan `clock_timestamp()` para no validar una reserva vencida tras esperar un lock.
- **Reservas:** estado inicial `HELD`; luego `EXPIRED`, `CONSUMED` o `CANCELLED`. **TTL inicial propuesto: 600 segundos, configurable y pendiente de ratificación.** La expiración se realiza mediante un worker periódico que es el único responsable de la transición `HELD → EXPIRED`; libera stock en la misma transacción y solo si la transición condicional afectó una fila.
- **Idempotencia de reservas:** `POST /v1/reservations` requiere `Idempotency-Key`, con alcance lógico `(operación, customerId, clave)` y huella canónica del cuerpo. Un replay de una reserva creada con la misma huella devuelve su `201` original antes de consultar Event. La reserva y su registro idempotente se confirman en la misma transacción; si la creación falla, no se persiste la clave y un reintento reevalúa. Misma clave con cuerpo diferente = `409 IDEMPOTENCY_KEY_REUSED`. La unicidad resuelve reintentos concurrentes sin duplicar inventario.
- **Idempotencia de compras:** `POST /v1/purchases` requiere `Idempotency-Key` con el mismo alcance y huella. Se persisten como resultados terminales `201 CONFIRMED`, `409 PAYMENT_DECLINED`, `409 RESERVATION_EXPIRED` y `409 RESERVATION_NOT_HELD`; el replay reproduce exactamente el estado HTTP y cuerpo lógico original, rehidratando el `correlationId` actual, sin repetir transición, liberación, tickets ni compra. Los demás errores no generan un resultado terminal reutilizable.
- **Compra:** solo desde reserva `HELD` y vigente del mismo `customerId`; un `ADMIN` no compra reservas ajenas. El resultado del pago **simulado por configuración del servidor**, sin I/O externo y nunca mediante un campo del cliente, se determina antes de reclamar la reserva. La compra ejecuta una única transición condicional dentro de una transacción: `HELD → CONSUMED` si se aprueba, o `HELD → CANCELLED` si se rechaza; no se encadena una transición con la otra. Solo la solicitud que afecta una fila continúa: la aprobación confirma la compra y emite tickets; el rechazo produce `409 PAYMENT_DECLINED` y libera el inventario. Si la reserva está vencida o ya fue consumida/cancelada, responde `409 RESERVATION_EXPIRED` o `409 RESERVATION_NOT_HELD` según corresponda; el worker es el único que ejecuta `HELD → EXPIRED`.
- **Atomicidad:** la transición de la reserva, la compra, los tickets, el cambio de asientos `HELD → SOLD`, la liberación de inventario y el registro idempotente se confirman o revierten juntos. Un fallo posterior revierte toda la transacción.
- **Tickets e historial:** un ticket por unidad `GENERAL` y uno por asiento `NUMBERED`; la cantidad de tickets debe ser igual a `quantity` o a la cantidad de `seatCodes`. El `id` UUID es su identificador único en Etapa I. El asiento conserva solo su estado actual (`AVAILABLE`, `HELD`, `SOLD`); reservas, compras y tickets permiten reconstruir el historial sin borrado físico.
- **Cupos:** se mantiene `0 <= available <= capacity`; cada decremento corresponde a una reserva confirmada y cada incremento a una liberación válida y única. No se liberan asientos `SOLD`.
- **Retención:** en Etapa I no se ejecutan purgas automáticas de reservas, compras, tickets ni resultados terminales de idempotencia. La política de retención queda pendiente de ratificación.

## 5. Secuencia mínima entre servicios

1. Identity emite JWT para un organizador con rol `EVENT_OWNER`.
2. Event crea un evento `DRAFT` y devuelve su UUID.
3. Sales configura zonas/asientos de ese UUID (consulta a Event por REST interno para validar dueño y estado).
4. Event recibe solicitud de publicación y consulta `inventory-readiness` en Sales; si `ready=false`, devuelve 409; si Sales está caído, devuelve 503 sin publicar.
5. Event guarda estado `PUBLISHED`; registra y publica de forma confiable `event.published.v1` a RabbitMQ. **Transactional Outbox es opción a decidir en design**, no implementación confirmada.
6. En la primera implementación de Sales, el consumo de `event.published.v1` queda diferido; las reservas validan el estado actual del evento por HTTP interno. El consumo idempotente del mensaje permanece como objetivo posterior y el contrato no cambia.
7. El cliente consulta catálogo y disponibilidad, reserva con `Idempotency-Key` y confirma compra simulada con otra clave.

**Token interno:** antes de una llamada `/internal/v1/...`, el servicio obtiene su JWT con `POST /internal/v1/auth/service-token`, lo cachea y lo renueva según §2.1. Si no puede obtenerlo o validarlo, la operación dependiente falla cerrada (503) sin mutar datos.

**Regla de seguridad:** un mensaje demorado no habilita ventas por sí solo. Sales debe consultar el estado actual de Event antes de reservar.

## 6. Evento RabbitMQ `event.published.v1`

- **Productor:** Event. **Consumidor:** Sales. **Contrato:** `docs/events/event.published.v1.schema.json`.
- **Implementación actual:** el productor Event ya contempla outbox; el consumidor Sales se implementará en una fase posterior. El esquema y el versionado de este contrato no cambian.
- **Exchange/routing key propuestos:** `ticketera.events` (topic) / `event.published.v1`. Nombres sujetos a ratificación.
- **Envelope:** `messageId` (UUID), `eventId` (UUID), `version` (entero creciente del evento), `occurredAt` (UTC) y `data` (título, fechas, sede).
- **Fiabilidad:** confirmación de publicación y/o outbox a diseñar; consumidores idempotentes; reintentos acotados, DLQ y observabilidad a definir.
- **Evolución:** `v1` no cambia de forma incompatible; agregar `v2` cuando cambie el contrato de manera incompatible.

Ejemplo conforme al esquema:

```json
{
  "messageId": "b67ebd8d-9e1b-4b15-89a1-6cfa2f4471f0",
  "eventId": "d90cde79-94e5-4c33-bc8a-cc4c63c5f9b2",
  "version": 2,
  "occurredAt": "2026-11-21T21:00:00Z",
  "data": {
    "title": "Festival de prueba",
    "startsAt": "2026-12-05T20:00:00Z",
    "endsAt": "2026-12-06T01:00:00Z",
    "venue": {"name": "Auditorio", "city": "Bahía Blanca"}
  }
}
```

## 7. Matriz de pruebas contract-first (mínimo)

| Caso | Resultado esperado |
| --- | --- |
| Registro público con rol ADMIN enviado en body | Rechazo de campo no permitido / no elevación de rol |
| Event: crear sin JWT | 401 |
| Event: editar evento ajeno | 403 |
| Event: publicar sin inventario preparado | 409 |
| Event: Sales no responde durante publicación | 503; evento permanece DRAFT |
| Event: publicar dos veces | Sin duplicar el efecto de negocio |
| Event: catálogo público | Solo PUBLISHED |
| Sales: reservar asiento ya retenido | 409; nunca doble asignación |
| Sales: reservar cupo agotado con concurrencia | Solo reservas dentro de capacidad |
| Sales: dos compras concurrentes sobre la misma reserva | Solo una `201`; la otra `409 RESERVATION_NOT_HELD`; una compra y tickets únicos |
| Sales: compra concurrente con expiración | Solo una transición gana; nunca compra y `EXPIRED` a la vez |
| Sales: rechazo concurrente | Solo una transición; `CANCELLED` y liberación únicas |
| Sales: repetir una reserva exitosa con misma clave y body | Mismo `201` y cuerpo; sin duplicar inventario ni consultar Event de nuevo |
| Sales: reintentar una reserva que falló | No hay registro idempotente; se reevalúa la operación |
| Sales: misma clave con distinto body | 409 `IDEMPOTENCY_KEY_REUSED` |
| Sales: reintentar compra aprobada | Mismo `201 CONFIRMED` y cuerpo; sin duplicar compra ni tickets |
| Sales: reintentar pago rechazado | Mismo `409 PAYMENT_DECLINED`; sin liberar dos veces |
| Sales: reintentar compra de reserva expirada | Mismo `409 RESERVATION_EXPIRED`; sin liberar inventario |
| Sales: reintentar compra de reserva no reclamable | Mismo `409 RESERVATION_NOT_HELD`; sin repetir la operación |
| Sales: `ADMIN` consulta compra ajena | 200, conforme al contrato existente |
| Sales: `ADMIN` intenta comprar reserva ajena | 403; sin modificar la reserva |
| Sales: Event inexistente al reservar o configurar inventario | 404 `EVENT_NOT_FOUND`; sin mutación |
| Sales: timeout, respuesta inválida o fallo de auth interna de Event | 503 `EVENT_SERVICE_UNAVAILABLE`; sin mutación |
| Sales: replay con distinto `correlationId` | Mismo resultado lógico; `correlationId` actual en el error |
| Sales: comprar reserva expirada | 409 `RESERVATION_EXPIRED`; sin ticket; la compra no libera; el worker expira y libera una vez |
| Sales: readiness sin inventario configurado | 200 con `ready=false` y `reasons`; no 404 |
| Sales: `PUT` inventario con reservas existentes | 409; no se altera el historial |
| Sales: carga masiva de asientos | Inserción por lotes; inventario completo o rollback |
| Sales: pago simulado rechazado | 409 `PAYMENT_DECLINED`; reserva `CANCELLED` y stock liberado |
| Sales: expiración por worker concurrente | Una sola liberación; reserva `EXPIRED`; sin doble incremento |
| Sales: ticket emitido | `id` UUID único; uno por unidad o asiento |
| Sales: consumidor RabbitMQ diferido | La reserva sigue validando por HTTP; no se asume proyección local |
| Sales: token de cliente usado para llamada interna | 401/403 |
| Identity: emisión de token interno con credenciales válidas | 200 con JWT `aud=ticketera-internal`, `sub=clientId`, rol `SERVICE` y TTL ≤ 120 s |
| Identity: credenciales de servicio inválidas o entrada inválida | 401/422; sin token |
| Identity: cliente no habilitado para emitir | 403; sin token |
| Identity: configuración/clave no disponible al emitir | 503 fail-closed; sin token |
| Identity: login/registro no incluye rol SERVICE | Tokens de usuario sin SERVICE; SERVICE no se persiste |
| Servicio interno: token de usuario en ruta interna | 401/403; sin efecto |
| Servicio interno: token interno de un emisor no autorizado | 403; sin efecto |
| Servicio interno: token interno válido del emisor permitido | 200; efecto esperado |
| Servicio interno: token interno en endpoint de usuario | 401; sin efecto |
| Consumidor: token interno expirado o con firma/aud inválida | 401; sin efecto |
| Consumidor: Identity/JWKS no disponible sin caché | 503 fail-closed; sin mutación |
| Consumidor: caché de token vigente | Reutiliza el token sin llamar a Identity |
| Consumidor: token en caché vencido | Renueva una vez; si falla, 503 |
| Consumidor: timeout al emitir token | 503; sin mutación |
| Red interna fuera del entorno local aislado | HTTPS/TLS exigido |
| RabbitMQ: mensaje duplicado / versión antigua (objetivo posterior) | Consumo idempotente sin retroceso de estado; en esta implementación el consumidor Sales está diferido |

## 8. Aspectos que deben aprobar los tres integrantes

1. Campos mínimos de evento y sede; `PATCH` solo DRAFT y reglas de fecha.
2. Identificadores de zonas/asientos (`code` y `seatCodes`) y si se necesita precio por zona en Etapa I. **Esta propuesta no define precio ni cobro real**; si el enunciado requiere importes, ampliar antes de implementar Sales.
3. Ratificación del TTL de reserva (propuesto 600 s), límite de tickets por cliente y worker de expiración.
4. Mecanismo de alta de `ADMIN`/`EVENT_OWNER`, JWT TTL/issuer/audience, JWKS y autenticación interna. Ratificar ADR-022: endpoint de emisión, TTL de 120 s, credenciales por servicio, autorización por emisor, caché/renovación y política TLS.
5. Estrategia outbox, reintentos, exchange/colas RabbitMQ y manejo de fallos.
6. Reglas de autorización del administrador y de publicación, y política de cancelación futura.
7. Validación de esquemas OpenAPI/JSON Schema y pruebas de integración; responsables de revisión de PR.
8. Diferimiento del consumidor RabbitMQ de Sales en la primera implementación y conservación del contrato asíncrono.
9. Política de retención de reservas, compras, tickets e idempotencia; en Etapa I no se implementa purga automática.

## 9. Forma de trabajo y control de cambios

- Los tres revisan los contratos **antes de considerarlos ratificados**. Las objeciones se registran en PR y se resuelven por cambios explícitos en YAML y pruebas.
- Cada integrante desarrolla su servicio en rama `feature/*`. Para cumplir la consigna, la **Etapa I se gestiona como un change OpenSpec** (`etapa-1-core-ticketera`); las `specs` se separan por capacidades y `design.md`/`tasks.md` registran las responsabilidades de cada servicio. El trabajo de Event puede arrancar contra mocks de Identity/Sales; los mocks respetan el contrato y **no sustituyen** las pruebas de integración reales.
- Antes de merge a `test`, revisión por otro integrante; luego pruebas de integración y recién después considerar `main`.
- Se puede implementar Event de forma provisional contra estos contratos y mocks, registrando supuestos y pruebas; **no considerar interfaces ratificadas ni integrar cambios incompatibles a `test` sin revisión grupal**.
