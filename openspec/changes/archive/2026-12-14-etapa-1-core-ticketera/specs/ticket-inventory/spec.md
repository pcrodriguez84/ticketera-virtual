<!--
Estado: propuesta para revisión grupal. No ratificada por todo el equipo ni implementada.
Change: etapa-1-core-ticketera.
Contrato fuente: docs/api/sales-openapi.yaml; reglas transversales en docs/contracts-etapa-1.md.
Alcance: zonas, asientos, cupos, disponibilidad y readiness del Sales Service.
Decisión pendiente C1: «ADMIN propietario» y «dueño o ADMIN» no son equivalentes. La implementación actual permite
a ADMIN configurar inventario de eventos ajenos; C1 no altera esa política ni la presenta como ratificada.
-->

## ADDED Requirements

### Requirement: Configurar inventario de un evento DRAFT
El sistema SHALL permitir `PUT /v1/events/{id}/inventory` solo a usuarios `EVENT_OWNER` o `ADMIN` propietarios del evento. SHALL rechazar el reemplazo si existe cualquier reserva previa para el evento, para preservar el historial. El inventario SHALL persistirse completo o revertirse completo.

#### Scenario: Configuración válida
- **WHEN** el propietario envía zonas y asientos válidos para su evento `DRAFT` sin reservas
- **THEN** el servicio responde `200` con el inventario persistido y `ready=true`

#### Scenario: Evento publicado
- **WHEN** se intenta configurar inventario sobre un evento `PUBLISHED`
- **THEN** el servicio responde `409` sin modificar el inventario

#### Scenario: Inventario con reservas
- **WHEN** se intenta reemplazar el inventario de un evento que ya tiene reservas
- **THEN** el servicio responde `409` y conserva zonas, asientos e historial

### Requirement: Validar Event al configurar inventario
El sistema SHALL validar el evento mediante `GET /internal/v1/events/{id}` antes de modificar el inventario, exigiendo que exista, que el actor sea su dueño o `ADMIN`, y que esté en estado `DRAFT`. Un evento inexistente SHALL responder `404 EVENT_NOT_FOUND`. Un timeout, error de conexión, respuesta inválida, error `5xx` o fallo de autenticación interna de Event SHALL responder `503 EVENT_SERVICE_UNAVAILABLE`. Ningún fallo de Event SHALL modificar datos.

#### Scenario: Evento inexistente
- **WHEN** Event responde `404` porque el evento no existe
- **THEN** el servicio responde `404 EVENT_NOT_FOUND` sin modificar el inventario

#### Scenario: Event no disponible
- **WHEN** Event no responde, devuelve un error de comunicación, una respuesta inválida o falla su autenticación interna
- **THEN** el servicio responde `503 EVENT_SERVICE_UNAVAILABLE` sin modificar datos

### Requirement: Validar zonas y asientos
El sistema SHALL exigir códigos de zona únicos por evento. Para zonas `GENERAL` SHALL aceptar `capacity >= 1` y no SHALL aceptar `seats`. Para zonas `NUMBERED` SHALL exigir que la cantidad de asientos sea igual a `capacity` y que los códigos de asiento sean únicos dentro de la zona.

#### Scenario: Zona GENERAL válida
- **WHEN** se envía una zona `GENERAL` con capacidad positiva y sin asientos
- **THEN** el inventario se crea correctamente

#### Scenario: Zona NUMBERED inconsistente
- **WHEN** se envía una zona `NUMBERED` cuya cantidad de asientos no coincide con `capacity`
- **THEN** el servicio responde `422` y no persiste el inventario

#### Scenario: Códigos duplicados
- **WHEN** se repiten códigos de zona o de asiento dentro de una zona
- **THEN** el servicio responde `422` y no persiste cambios

### Requirement: Cargar asientos por lotes
El sistema SHALL insertar los asientos `NUMBERED` mediante operaciones por lotes configurables, dentro de una transacción. Un fallo durante la carga SHALL revertir el inventario completo y no dejar asientos parciales.

#### Scenario: Carga masiva
- **WHEN** se configuran miles de asientos para una zona
- **THEN** el servicio los inserta por lotes y confirma el inventario completo

#### Scenario: Fallo durante la carga
- **WHEN** falla una inserción de asientos
- **THEN** la transacción se revierte y no queda inventario parcial

### Requirement: Exponer disponibilidad informativa
El sistema SHALL implementar `GET /v1/events/{id}/availability`. Para `GENERAL` SHALL informar `capacity` y `available` desde su contador. Para `NUMBERED` SHALL informar `capacity`, la cantidad disponible y `availableSeats`. La consulta no SHALL reservar ni modificar stock.

#### Scenario: Disponibilidad GENERAL
- **WHEN** se consulta un evento con una zona `GENERAL`
- **THEN** el servicio devuelve la capacidad y el cupo disponible actual

#### Scenario: Disponibilidad NUMBERED
- **WHEN** se consulta un evento con una zona `NUMBERED`
- **THEN** el servicio devuelve los asientos actualmente disponibles

### Requirement: Prevenir sobreventa
El sistema SHALL controlar la concurrencia de forma transaccional. Para `GENERAL` SHALL decrementar `available` con una actualización condicional que exija cupo suficiente. Para `NUMBERED` SHALL bloquear los asientos seleccionados con `FOR UPDATE` y verificar que estén `AVAILABLE`. Una reserva SHALL ser todo-o-nada.

#### Scenario: Cupo concurrente
- **WHEN** dos reservas compiten por el último cupo `GENERAL`
- **THEN** solo una reserva se confirma y la otra recibe `409 INSUFFICIENT_CAPACITY`

#### Scenario: Asiento concurrente
- **WHEN** dos reservas intentan el mismo asiento `NUMBERED`
- **THEN** solo una lo retiene y la otra recibe `409 SEAT_UNAVAILABLE`

### Requirement: Mantener invariantes de cupo
El sistema SHALL mantener `0 <= available <= capacity` para cada zona `GENERAL`. Cada decremento SHALL corresponder a una reserva confirmada y cada incremento a una liberación válida de una reserva `HELD` que pasa a `CANCELLED` o `EXPIRED`. El sistema no SHALL liberar asientos `SOLD` ni incrementar un cupo por encima de su `capacity`.

#### Scenario: Liberación única
- **WHEN** una reserva `GENERAL` se cancela o expira
- **THEN** `available` aumenta exactamente una vez y nunca supera `capacity`

#### Scenario: Asiento vendido
- **WHEN** un asiento está `SOLD`
- **THEN** ninguna cancelación o expiración posterior lo devuelve a `AVAILABLE`

### Requirement: Informar readiness para publicación
El sistema SHALL implementar `GET /internal/v1/events/{id}/inventory-readiness` protegido con JWT de servicio de audiencia interna. SHALL responder `ready=true` solo si el inventario existe y es consistente. Si el evento no tiene inventario configurado SHALL responder `200` con `ready=false` y `reasons`; no SHALL usar `404` para ese caso. No SHALL exponer disponibilidad vendible en esta ruta.

#### Scenario: Inventario preparado
- **WHEN** Event consulta un evento con inventario válido
- **THEN** el servicio responde `200` con `ready=true`

#### Scenario: Sin inventario
- **WHEN** Event consulta un evento sin inventario configurado
- **THEN** el servicio responde `200` con `ready=false` y una razón

### Requirement: Autenticar ruta interna de readiness
El sistema SHALL aceptar en `GET /internal/v1/events/{id}/inventory-readiness` solo un JWT de servicio con audiencia interna. Un JWT de usuario SHALL rechazarse con `401` o `403` y no SHALL revelar disponibilidad vendible.

#### Scenario: Token de usuario en ruta interna
- **WHEN** se invoca readiness con un JWT de usuario en lugar de un token de servicio
- **THEN** el servicio responde `401` o `403`

### Requirement: Conservar historial de ocupación
El sistema SHALL persistir el estado actual de cada asiento como `AVAILABLE`, `HELD` o `SOLD`. SHALL conservar las reservas, sus ítems, las compras y los tickets para reconstruir el historial de ocupación. No SHALL eliminar físicamente asientos con historial.

#### Scenario: Reconstrucción de historial
- **WHEN** se consultan las reservas y compras de un asiento
- **THEN** es posible reconstruir sus períodos de retención y venta

#### Scenario: Reemplazo bloqueado con historial
- **WHEN** existe una reserva previa para el evento
- **THEN** el inventario no puede reemplazarse y el historial permanece intacto
