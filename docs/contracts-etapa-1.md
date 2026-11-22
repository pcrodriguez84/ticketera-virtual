# Ticketera Virtual — Propuesta de contratos de Etapa I

> **Estado:** BORRADOR para revisión de los tres integrantes. **No aprobado ni implementado**.
> **Fecha:** 21/11/2026. **Base:** `DECISIONES-consolidado.md` (ADR-001 a ADR-015) y `openspec/changes/etapa-1-core-ticketera/proposal.md`.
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
- **Correlación y logs:** aceptar `X-Correlation-ID` o generarlo; propagarlo a REST y logs JSON, medir duración de cada request. La propagación a mensajes RabbitMQ queda detallada en design.
- **JWT:** Identity emite RS256; Event/Sales validan localmente `iss`, `aud`, `exp`, `sub`, `kid` y roles. Valores **propuestos**: `iss=ticketera-identity`, `aud=ticketera-api` para usuarios, `aud=ticketera-internal` para tokens de servicio. Distribuir claves públicas por JWKS; clave privada solo en Identity.
- **Roles:** `ADMIN`, `EVENT_OWNER`, `CUSTOMER`. Registro público asigna exclusivamente CUSTOMER. Alta de roles privilegiados requiere mecanismo administrativo aún por definir.
- **Autorización por propiedad:** un `EVENT_OWNER` solo puede editar/publicar sus eventos; `CUSTOMER` solo puede consultar sus compras. Nunca aceptar `ownerId` o `customerId` arbitrario desde el cliente: derivarlos del JWT.
- **Comunicación interna:** autenticación de servicio independiente del JWT del usuario; timeout y manejo explícito de errores. Propuesta inicial: JWT de servicio con audiencia interna. Tiempo exacto de timeout y emisión de credenciales quedan pendientes de diseño.
- **Persistencia:** una base PostgreSQL, tres esquemas y credenciales aisladas. Sin joins, FKs ni escrituras entre esquemas; referencias cruzadas solo por UUID.
- **Documentación:** los YAML especifican el comportamiento esperado; no implican que los endpoints ya existan.

## 3. Matriz de endpoints HTTP

| Emisor | Receptor | Operación | Autorización / condición |
| --- | --- | --- | --- |
| Cliente | Identity | `POST /v1/auth/register` | Pública; solo CUSTOMER |
| Cliente | Identity | `POST /v1/auth/login` | Pública |
| Cliente | Identity | `GET /v1/users/me` | JWT válido |
| Event/Sales | Identity | `GET /.well-known/jwks.json` | Claves públicas |
| Organizador | Event | `POST /v1/events` | EVENT_OWNER/ADMIN; crea DRAFT |
| Organizador | Event | `PATCH /v1/events/{id}` | Propietario/ADMIN; solo DRAFT |
| Organizador | Event | `POST /v1/events/{id}/publish` | Propietario/ADMIN; inventario ready |
| Público | Event | `GET /v1/events` | Catálogo PUBLISHED; mine=true requiere JWT |
| Público | Event | `GET /v1/events/{id}` | PUBLISHED público; DRAFT restringido |
| Sales | Event | `GET /internal/v1/events/{id}` | Token interno; estado actual |
| Organizador | Sales | `PUT /v1/events/{id}/inventory` | Propietario/ADMIN; DRAFT |
| Público | Sales | `GET /v1/events/{id}/availability` | Informativa; reserva revalida stock |
| Cliente | Sales | `POST /v1/reservations` | CUSTOMER/ADMIN; Idempotency-Key |
| Cliente | Sales | `POST /v1/purchases` | CUSTOMER/ADMIN; Idempotency-Key |
| Cliente | Sales | `GET /v1/purchases/{id}` | Propietario/ADMIN |
| Event | Sales | `GET /internal/v1/events/{id}/inventory-readiness` | Token interno |

## 4. Estados y reglas de negocio

### Event

- `DRAFT` → `PUBLISHED` únicamente tras consultar **readiness** a Sales. Publicar nuevamente un evento ya publicado devuelve 200 sin duplicar el hecho de negocio.
- `PATCH` de evento `PUBLISHED` devuelve 409 en Etapa I. Event es dueño de metadatos y estado; Sales es dueño del inventario y los tickets.
- `GET /v1/events` muestra solo publicados, salvo consulta `mine=true` autenticada. El dueño/ADMIN puede consultar borradores.
- Reglas de fecha: `startsAt < endsAt`. Los detalles de cancelación y edición pospublicación quedan fuera del alcance inicial.

### Sales

- Inventario `GENERAL` por zona (cupo) y `NUMBERED` por asiento identificado por código; `PUT` solo para eventos DRAFT, con validación HTTP a Event.
- La disponibilidad informativa no reserva nada. La creación de reserva vuelve a validar estado de evento y capacidad **dentro de transacciones**.
- Para asientos numerados, bloqueo y restricción de unicidad; para cupos generales, decremento condicional atómico. No se usa RabbitMQ para proteger sobreventa.
- Reserva inicial `HELD`; luego `EXPIRED`, `CONSUMED` o `CANCELLED`. **TTL propuesto: 10 minutos, pendiente de aprobación.** Expiración libera stock en transacción.
- `POST /v1/reservations` y `POST /v1/purchases` requieren `Idempotency-Key`. Misma clave + mismo cuerpo + mismo alcance lógico devuelve el resultado anterior; misma clave con cuerpo diferente = 409.
- Compra solo desde reserva `HELD` y vigente. Pago **simulado por configuración del servidor**, nunca mediante un campo del cliente. Rechazo = error estable `PAYMENT_DECLINED` y liberación de stock según política acordada.

## 5. Secuencia mínima entre servicios

1. Identity emite JWT para un organizador con rol `EVENT_OWNER`.
2. Event crea un evento `DRAFT` y devuelve su UUID.
3. Sales configura zonas/asientos de ese UUID (consulta a Event por REST interno para validar dueño y estado).
4. Event recibe solicitud de publicación y consulta `inventory-readiness` en Sales; si `ready=false`, devuelve 409; si Sales está caído, devuelve 503 sin publicar.
5. Event guarda estado `PUBLISHED`; registra y publica de forma confiable `event.published.v1` a RabbitMQ. **Transactional Outbox es opción a decidir en design**, no implementación confirmada.
6. Sales consume idempotentemente el mensaje, ignorando `messageId` duplicados o versiones anteriores del mismo `eventId`.
7. El cliente consulta catálogo y disponibilidad, reserva con `Idempotency-Key` y confirma compra simulada con otra clave.

**Regla de seguridad:** un mensaje demorado no habilita ventas por sí solo. Sales debe consultar el estado actual de Event antes de reservar.

## 6. Evento RabbitMQ `event.published.v1`

- **Productor:** Event. **Consumidor:** Sales. **Contrato:** `docs/events/event.published.v1.schema.json`.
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
| Sales: repetir misma Idempotency-Key y body | Misma respuesta lógica |
| Sales: misma clave con distinto body | 409 |
| Sales: comprar reserva expirada | 409; sin ticket |
| Sales: token de cliente usado para llamada interna | 401/403 |
| RabbitMQ: mensaje duplicado / versión antigua | Consumo idempotente sin retroceso de estado |

## 8. Aspectos que deben aprobar los tres integrantes

1. Campos mínimos de evento y sede; `PATCH` solo DRAFT y reglas de fecha.
2. Identificadores de zonas/asientos (`code` y `seatCodes`) y si se necesita precio por zona en Etapa I. **Esta propuesta no define precio ni cobro real**; si el enunciado requiere importes, ampliar antes de implementar Sales.
3. TTL de reserva (propuesto 10 minutos), límite de tickets por cliente y mecanismo de expiración.
4. Mecanismo de alta de `ADMIN`/`EVENT_OWNER`, JWT TTL/issuer/audience, JWKS y autenticación interna.
5. Estrategia outbox, reintentos, exchange/colas RabbitMQ y manejo de fallos.
6. Reglas de autorización del administrador y de publicación, y política de cancelación futura.
7. Validación de esquemas OpenAPI/JSON Schema y pruebas de integración; responsables de revisión de PR.

## 9. Forma de trabajo y control de cambios

- Los tres revisan los contratos **antes de considerarlos ratificados**. Las objeciones se registran en PR y se resuelven por cambios explícitos en YAML y pruebas.
- Cada integrante desarrolla su servicio en rama `feature/*`. Para cumplir la consigna, la **Etapa I se gestiona como un change OpenSpec** (`etapa-1-core-ticketera`); las `specs` se separan por capacidades y `design.md`/`tasks.md` registran las responsabilidades de cada servicio. El trabajo de Event puede arrancar contra mocks de Identity/Sales; los mocks respetan el contrato y **no sustituyen** las pruebas de integración reales.
- Antes de merge a `test`, revisión por otro integrante; luego pruebas de integración y recién después considerar `main`.
- Se puede implementar Event de forma provisional contra estos contratos y mocks, registrando supuestos y pruebas; **no considerar interfaces ratificadas ni integrar cambios incompatibles a `test` sin revisión grupal**.
