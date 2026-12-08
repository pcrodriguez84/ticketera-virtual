<!--
Estado: propuesta para revisión grupal. No ratificada por todo el equipo ni implementada.
Change: etapa-1-core-ticketera.
Contrato fuente: docs/api/sales-openapi.yaml; reglas transversales en docs/contracts-etapa-1.md.
Alcance: reservas, expiración, compras simuladas, tickets e idempotencia del Sales Service.
Fuera de alcance de esta implementación: el consumo de event.published.v1 por Sales queda diferido y las reservas
revalidan el evento por HTTP interno; precio, importes y cobro real no están definidos en el OpenAPI de Etapa I.
-->

## ADDED Requirements

### Requirement: Crear reserva temporal
El sistema SHALL permitir `POST /v1/reservations` a usuarios `CUSTOMER` o `ADMIN`, derivando `customerId` del JWT. SHALL exigir `Idempotency-Key` y crear la reserva en estado `HELD` con `expiresAt = createdAt + TTL`, usando un TTL configurable cuyo valor inicial propuesto es 600 segundos. `ADMIN` SHALL operar solo con su propio `customerId`.

#### Scenario: Reserva válida
- **WHEN** un cliente autenticado reserva cupos o asientos disponibles de un evento `PUBLISHED`
- **THEN** el servicio responde `201` con la reserva `HELD`, su `expiresAt` y las selecciones

#### Scenario: Selección inválida
- **WHEN** las selecciones mezclan `quantity` y `seatCodes` incorrectamente o repiten zonas/asientos
- **THEN** el servicio responde `422` sin crear la reserva

### Requirement: Validar evento antes de reservar
El sistema SHALL validar mediante `GET /internal/v1/events/{id}` que el evento existe y está `PUBLISHED` antes de abrir la transacción de reserva. Un evento inexistente SHALL responder `404 EVENT_NOT_FOUND`. Un timeout, error de conexión, respuesta inválida, error `5xx` o fallo de autenticación interna de Event SHALL responder `503 EVENT_SERVICE_UNAVAILABLE`. Ningún fallo de Event SHALL crear o modificar una reserva.

#### Scenario: Evento no publicado
- **WHEN** se intenta reservar sobre un evento `DRAFT`
- **THEN** el servicio responde `409 EVENT_NOT_PUBLISHED` sin retener inventario

#### Scenario: Evento inexistente
- **WHEN** Event responde `404` porque el evento no existe
- **THEN** el servicio responde `404 EVENT_NOT_FOUND` sin crear la reserva

#### Scenario: Event no disponible
- **WHEN** Event no responde, devuelve un error de comunicación, una respuesta inválida o falla su autenticación interna
- **THEN** el servicio responde `503 EVENT_SERVICE_UNAVAILABLE` sin crear la reserva

### Requirement: Aplicar idempotencia a reservas
El sistema SHALL identificar cada reserva por `(operación, customerId, Idempotency-Key)` y una huella canónica del cuerpo. Antes de validar Event SHALL resolver un replay: si existe una reserva creada con la misma huella, SHALL devolver su `201` y cuerpo lógico original; si la clave existe con huella diferente, SHALL responder `409 IDEMPOTENCY_KEY_REUSED`.

#### Scenario: Reintento idéntico de reserva
- **WHEN** se repite una reserva con la misma clave y el mismo cuerpo
- **THEN** el servicio devuelve la reserva ya creada sin validar Event ni duplicar inventario

#### Scenario: Reutilización de clave de reserva con otro cuerpo
- **WHEN** se reutiliza una clave de reserva con un cuerpo diferente
- **THEN** el servicio responde `409 IDEMPOTENCY_KEY_REUSED`

### Requirement: Persistir idempotencia solo para reservas exitosas
El sistema SHALL insertar la reserva y su registro idempotente en la misma transacción, y solo si la reserva se confirma. Si la creación falla, SHALL revertir ambos y no persistir la clave ni un resultado fallido; un reintento posterior SHALL reevaluar la operación. La restricción única de idempotencia SHALL resolver solicitudes concurrentes: la perdedora SHALL releer el registro ganador para reproducirlo o detectar un cuerpo distinto.

#### Scenario: Fallo al crear la reserva
- **WHEN** una reserva no puede confirmarse por falta de cupo, asiento no disponible o error transitorio
- **THEN** no queda registro idempotente ni reserva parcial, y un reintento con la misma clave vuelve a evaluar la operación

#### Scenario: Reintento concurrente de reserva
- **WHEN** dos solicitudes usan la misma clave y el mismo cuerpo de reserva a la vez
- **THEN** solo una confirma reserva e idempotencia, y la otra reproduce el resultado de la ganadora sin duplicar inventario

### Requirement: Reservar sin sobreventa
El sistema SHALL controlar la concurrencia dentro de una transacción corta y con aislamiento `READ COMMITTED`. Para `GENERAL` SHALL decrementar el contador `available` de forma condicional, exigiendo cupo suficiente. Para `NUMBERED` SHALL bloquear los asientos en orden estable con `FOR UPDATE` y verificar que estén `AVAILABLE`. Si alguna selección no puede satisfacerse, la reserva completa SHALL revertirse.

#### Scenario: Cupo agotado por concurrencia
- **WHEN** dos clientes compiten por el último cupo `GENERAL`
- **THEN** solo una reserva se crea y la otra recibe `409 INSUFFICIENT_CAPACITY`

#### Scenario: Asiento ya retenido
- **WHEN** un cliente intenta reservar un asiento que ya está `HELD` o `SOLD`
- **THEN** el servicio responde `409 SEAT_UNAVAILABLE` sin retener ningún asiento de la selección

### Requirement: Determinar el pago antes de reclamar
El sistema SHALL determinar el resultado del pago simulado antes de reclamar la reserva. Según ese resultado, SHALL ejecutar una única transición condicional en una transacción: `HELD -> CONSUMED` si el pago se aprueba, o `HELD -> CANCELLED` si se rechaza. El sistema no SHALL ejecutar `HELD -> CONSUMED` para luego intentar `HELD -> CANCELLED`.

#### Scenario: Resultado de pago previo a la transición
- **WHEN** la configuración del servidor define aprobación o rechazo para la compra
- **THEN** la operación selecciona solo una de las dos transiciones posibles y no encadena ambas

### Requirement: Aplicar la transición condicional de reserva
La transición SHALL usar `UPDATE ... WHERE id = :id AND status = 'HELD' AND expires_at > clock_timestamp()` y SHALL considerarse exitosa solo si afecta exactamente una fila. La compra y el worker SHALL competir mediante esta condición para que solo una transición gane.

#### Scenario: Dos compras concurrentes con claves distintas
- **WHEN** dos solicitudes con distinto `Idempotency-Key` intentan comprar la misma reserva `HELD` vigente
- **THEN** solo una responde `201`, la otra responde `409 RESERVATION_NOT_HELD`, y se crea una sola compra con sus tickets

#### Scenario: Compra concurrente con expiración
- **WHEN** una compra y el worker compiten por la misma reserva
- **THEN** solo una transición gana: o la reserva queda `CONSUMED` con compra y tickets, o queda `EXPIRED` con el inventario liberado; nunca ambas

### Requirement: Resolver reservas no reclamables
Si la actualización condicional afecta cero filas, el sistema SHALL releer la reserva. Si está vencida o en estado `EXPIRED`, la compra SHALL responder `409 RESERVATION_EXPIRED`; si está `CONSUMED` o `CANCELLED`, SHALL responder `409 RESERVATION_NOT_HELD`. La compra no SHALL cambiar la reserva a `EXPIRED` ni liberar inventario en esos casos. El resultado terminal SHALL registrarse para la clave de compra en una transacción corta, sin mutar la reserva.

#### Scenario: Reserva expirada
- **WHEN** se intenta comprar una reserva cuya vigencia terminó
- **THEN** el servicio responde `409 RESERVATION_EXPIRED` sin emitir tickets ni liberar inventario

#### Scenario: Reserva ya consumida
- **WHEN** se intenta comprar una reserva que otra solicitud ya consumió
- **THEN** el servicio responde `409 RESERVATION_NOT_HELD` sin emitir tickets

### Requirement: Confirmar compra con pago simulado
El sistema SHALL permitir `POST /v1/purchases` a `CUSTOMER` o `ADMIN` solo desde una reserva `HELD` y vigente del mismo `customerId`. El resultado del pago SHALL decidirse por configuración del servidor antes de reclamar la reserva y nunca por un campo libre del cliente. Una aprobación SHALL crear la compra en estado `CONFIRMED` y emitir sus tickets en la misma transacción.

#### Scenario: Compra aprobada
- **WHEN** el cliente compra una reserva `HELD` vigente y el pago simulado se aprueba
- **THEN** el servicio responde `201` con la compra `CONFIRMED` y sus tickets

#### Scenario: Reserva ajena
- **WHEN** un `CUSTOMER` o un `ADMIN` intenta comprar la reserva de otro cliente
- **THEN** el servicio responde `403` sin modificar la reserva

### Requirement: Aplicar idempotencia a compras
El sistema SHALL identificar cada compra por `(operación, customerId, Idempotency-Key)` y una huella canónica del cuerpo. Antes de reclamar la reserva SHALL buscar un resultado terminal: si existe con la misma huella, SHALL devolver exactamente el estado HTTP y cuerpo lógico persistidos, rehidratando el `correlationId` actual; si existe con huella diferente, SHALL responder `409 IDEMPOTENCY_KEY_REUSED`.

#### Scenario: Reintento de compra con otro cuerpo
- **WHEN** se reutiliza una clave de compra con un cuerpo diferente
- **THEN** el servicio responde `409 IDEMPOTENCY_KEY_REUSED`

#### Scenario: Reintento concurrente de compra
- **WHEN** dos solicitudes usan la misma clave y el mismo cuerpo de compra a la vez
- **THEN** ambas obtienen el mismo resultado terminal sin duplicar compra, tickets ni liberaciones

### Requirement: Persistir resultados terminales de compra
El sistema SHALL persistir como resultados terminales solo `201 CONFIRMED`, `409 PAYMENT_DECLINED`, `409 RESERVATION_EXPIRED` y `409 RESERVATION_NOT_HELD`. El estado HTTP y el cuerpo lógico SHALL guardarse junto con la huella y confirmarse en la misma transacción que la transición de la reserva o, cuando no haya mutación, en una transacción corta. Los demás errores no SHALL crear un resultado terminal reutilizable.

#### Scenario: Reintento de compra aprobada
- **WHEN** se repite una compra aprobada con la misma clave y el mismo cuerpo
- **THEN** el servicio devuelve el mismo `201` y cuerpo lógico, sin crear otra compra ni otros tickets

#### Scenario: Reintento de pago rechazado
- **WHEN** se repite una compra rechazada con la misma clave y el mismo cuerpo
- **THEN** el servicio devuelve el mismo `409 PAYMENT_DECLINED` sin liberar inventario dos veces

#### Scenario: Reintento de reserva expirada
- **WHEN** se repite una compra que terminó en `409 RESERVATION_EXPIRED` con la misma clave y el mismo cuerpo
- **THEN** el servicio devuelve el mismo `409 RESERVATION_EXPIRED` sin liberar inventario ni cambiar la reserva

#### Scenario: Reintento de reserva no reclamable
- **WHEN** se repite una compra que terminó en `409 RESERVATION_NOT_HELD` con la misma clave y el mismo cuerpo
- **THEN** el servicio devuelve el mismo `409 RESERVATION_NOT_HELD` sin repetir la operación

### Requirement: Rechazar pago simulado
Si el pago simulado se rechaza, el sistema SHALL reclamar la reserva mediante la transición condicional `HELD -> CANCELLED` definida en el requisito «Aplicar la transición condicional de reserva». SHALL liberar el cupo o los asientos retenidos únicamente si esa transición afectó exactamente una fila, en la misma transacción, y SHALL responder `409 PAYMENT_DECLINED` sin emitir tickets. Si la transición no afecta filas, SHALL responder según el estado de la reserva y no SHALL liberar inventario.

#### Scenario: Pago rechazado
- **WHEN** la configuración del servidor rechaza el pago de una reserva `HELD`
- **THEN** el servicio responde `409 PAYMENT_DECLINED`, deja la reserva `CANCELLED` y libera el inventario

#### Scenario: Rechazo concurrente
- **WHEN** dos solicitudes intentan procesar el rechazo de la misma reserva con claves distintas
- **THEN** solo una deja la reserva `CANCELLED` y libera inventario; la otra no libera nada

### Requirement: Confirmar efectos de compra atómicamente
En una aprobación, la transición `HELD -> CONSUMED`, la compra `CONFIRMED`, los tickets, la transición de asientos `HELD -> SOLD` y el registro idempotente SHALL confirmarse en la misma transacción. En un rechazo, la transición `HELD -> CANCELLED`, la liberación de inventario y el registro idempotente SHALL confirmarse en la misma transacción. El único responsable de la transición `HELD -> EXPIRED` SHALL ser el worker de expiración.

#### Scenario: Fallo posterior a la transición
- **WHEN** falla la creación de la compra, de un ticket, la liberación de inventario o el registro idempotente después de reclamar la reserva
- **THEN** toda la transacción se revierte, la reserva permanece en su estado anterior y no quedan compras, tickets ni liberaciones parciales

### Requirement: Emitir tickets auditables
El sistema SHALL emitir un ticket por cada unidad comprada de una zona `GENERAL` y uno por cada asiento `NUMBERED`. Cada ticket SHALL tener un `id` UUID único, referenciar evento y zona, e incluir `seatCode` cuando corresponda. La cantidad de tickets SHALL ser igual a `quantity` para `GENERAL` o a la cantidad de `seatCodes` para `NUMBERED`. Los tickets, la compra y la reserva SHALL conservarse para auditoría.

#### Scenario: Tickets de asientos
- **WHEN** se confirma la compra de una reserva con asientos numerados
- **THEN** se emite un ticket UUID por cada asiento comprado y ninguno adicional

#### Scenario: Tickets de cupo general
- **WHEN** se confirma la compra de una reserva con cantidad en una zona `GENERAL`
- **THEN** se emite un ticket UUID por cada unidad comprada y ninguno adicional

### Requirement: Expirar reservas mediante worker
El sistema SHALL ejecutar un worker periódico que detecte reservas `HELD` con `expiresAt <= clock_timestamp()` usando `SELECT ... FOR UPDATE SKIP LOCKED`. En una transacción SHALL reclamar cada reserva con `UPDATE ... SET status = 'EXPIRED', updated_at = clock_timestamp() WHERE id = :id AND status = 'HELD' AND expires_at <= clock_timestamp() RETURNING id`. La operación SHALL ser idempotente y no SHALL borrar reservas, compras ni tickets.

#### Scenario: Expiración normal
- **WHEN** el worker procesa una reserva vencida
- **THEN** libera su inventario y deja la reserva en `EXPIRED`

#### Scenario: Ejecución concurrente
- **WHEN** dos instancias del worker procesan la misma reserva
- **THEN** solo una transición afecta una fila y libera el inventario; la otra no duplica la liberación

### Requirement: Liberar inventario al expirar de forma atómica
El sistema SHALL liberar el cupo `GENERAL` o los asientos `NUMBERED` únicamente si la transición a `EXPIRED` afectó exactamente una fila. La transición, la liberación de inventario y cualquier actualización asociada SHALL confirmarse o revertirse juntas. El worker no SHALL liberar inventario de reservas que no haya expirado en esa transacción.

#### Scenario: Fallo al liberar inventario
- **WHEN** falla la liberación posterior a la transición a `EXPIRED`
- **THEN** la transacción se revierte y la reserva permanece `HELD` para un nuevo intento

### Requirement: Consultar compra propia o como ADMIN
El sistema SHALL implementar `GET /v1/purchases/{id}` para el cliente propietario de la compra o un `ADMIN`. Un `CUSTOMER` no SHALL poder consultar compras ajenas. El `ADMIN` SHALL poder consultar compras de otros clientes conforme al contrato existente.

#### Scenario: Consulta autorizada
- **WHEN** el cliente propietario consulta su compra
- **THEN** el servicio responde `200` con la compra y sus tickets

#### Scenario: Consulta ajena de CUSTOMER
- **WHEN** un `CUSTOMER` consulta una compra de otro cliente
- **THEN** el servicio responde `403`

#### Scenario: Consulta de ADMIN
- **WHEN** un `ADMIN` consulta la compra de otro cliente
- **THEN** el servicio responde `200` con la compra y sus tickets, conforme al contrato existente

### Requirement: Conservar registros e idempotencia
El sistema SHALL conservar reservas, compras, tickets y resultados terminales de idempotencia para auditoría y reproducción. En Etapa I no SHALL ejecutar purgas automáticas de estos registros. La política de retención queda pendiente de ratificación.

#### Scenario: Sin purga automática
- **WHEN** transcurre el tiempo después de una compra o expiración
- **THEN** el servicio no elimina reservas, compras, tickets ni resultados terminales de idempotencia
