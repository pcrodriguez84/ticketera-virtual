## ADDED Requirements

### Requirement: Publicar únicamente eventos propios con inventario preparado
El sistema SHALL implementar `POST /v1/events/{id}/publish` para el propietario autenticado o `ADMIN`. Si el evento está en `DRAFT`, SHALL consultar `GET /internal/v1/events/{id}/inventory-readiness` de Sales mediante REST autenticado con credencial de servicio y timeout. SHALL publicar solo si Sales indica `ready=true`.

#### Scenario: Publicación autorizada
- **WHEN** el propietario solicita publicar un evento `DRAFT` y Sales responde `ready=true`
- **THEN** Event persiste `status=PUBLISHED`, actualiza `publishedAt` y la versión, y responde `200` con el evento

#### Scenario: Inventario incompleto
- **WHEN** Sales responde `ready=false`
- **THEN** Event responde `409` y conserva el estado `DRAFT`

#### Scenario: Sales no disponible
- **WHEN** Sales no responde dentro del timeout o falla la comunicación
- **THEN** Event responde `503` y conserva el estado `DRAFT`

#### Scenario: Publicación sin permisos
- **WHEN** un usuario sin permisos intenta publicar un evento
- **THEN** Event responde `401` o `403`, según corresponda, y no cambia el estado

### Requirement: Evitar efectos duplicados por reintentos de publicación
El sistema SHALL tratar como idempotente la publicación de un evento que ya se encuentra en `PUBLISHED`. Repetir la solicitud SHALL responder `200` sin generar una nueva transición de negocio ni un nuevo evento de publicación por ese reintento.

#### Scenario: Repetición de solicitud
- **WHEN** se vuelve a solicitar la publicación de un evento `PUBLISHED`
- **THEN** Event responde `200` con el estado actual y no crea una nueva publicación de negocio

### Requirement: Emitir evento de dominio versionado por RabbitMQ
Al confirmar una transición de `DRAFT` a `PUBLISHED`, Event SHALL generar un mensaje `event.published.v1` conforme al esquema JSON versionado. El mensaje SHALL incluir `messageId`, `eventId`, `version`, `occurredAt` y `data` con los campos exigidos por el contrato. El productor SHALL publicar usando el exchange/routing key acordados y contemplar entrega confiable; el mecanismo específico (por ejemplo, transactional outbox) se definirá en `design.md`.

#### Scenario: Publicación del mensaje
- **WHEN** un evento pasa exitosamente a `PUBLISHED`
- **THEN** Event registra el mensaje correspondiente con identificador único y datos que validan contra `event.published.v1.schema.json`

#### Scenario: Reintento de entrega
- **WHEN** falla temporalmente el envío del mensaje después de confirmar la publicación
- **THEN** el sistema conserva la posibilidad de reintentar la entrega sin crear otra transición de negocio

### Requirement: Exponer consulta interna de eventos para Sales
El sistema SHALL implementar `GET /internal/v1/events/{id}` conforme a `InternalEvent`, protegido mediante token de servicio con audiencia interna. Un JWT de usuario final no SHALL autorizar esta operación. SHALL devolver el estado actual del evento y los datos mínimos necesarios para validar inventario y reservas.

#### Scenario: Consulta interna autorizada
- **WHEN** Sales consulta un evento existente con token de servicio válido
- **THEN** Event responde `200` con un objeto `InternalEvent`

#### Scenario: Uso de token de cliente
- **WHEN** un cliente intenta invocar la ruta interna con un JWT de usuario
- **THEN** Event rechaza la solicitud con `401` o `403`

#### Scenario: Evento interno inexistente
- **WHEN** Sales consulta un UUID inexistente con credenciales válidas
- **THEN** Event responde `404`

### Requirement: Aislar dependencias para pruebas independientes
El sistema SHALL permitir sustituir las integraciones con Sales y el publicador RabbitMQ por dobles de prueba que respeten los contratos. Las pruebas con mocks SHALL ser complementadas con pruebas de integración reales antes de considerar completada la Etapa I.

#### Scenario: Prueba de publicación con Sales simulado
- **WHEN** una prueba inyecta un cliente Sales simulado que responde `ready=true`
- **THEN** Event ejecuta la transición esperada sin requerir que Sales esté implementado
