# event-publication-integration Specification

## Purpose
Coordinar la preparación del inventario y comunicar la publicación sin perder el hecho de negocio ni duplicar efectos en Sales.

## Requirements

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

### Requirement: Consumir eventos publicados mediante una cola propia de Sales
Sales SHALL ejecutar un consumidor independiente de su API, con acknowledgements manuales y una cola durable propia enlazada al exchange existente mediante la routing key `event.published.v1`. Cada cuerpo recibido SHALL validarse contra `event.published.v1.schema.json`, incluidos sus formatos, antes de producir efectos. La topología SHALL conservar el contrato existente y las credenciales del consumidor SHALL limitarse a consumir su propia cola.

#### Scenario: Evento válido recibido
- **WHEN** el consumidor recibe un mensaje contractualmente válido desde su cola
- **THEN** Sales procesa el mensaje y persiste su proyección local sin acceder a tablas de otros dominios

#### Scenario: Mensaje inválido
- **WHEN** el cuerpo no es JSON UTF-8 válido, incumple el esquema o sus metadatos AMQP contradicen el contrato
- **THEN** Sales no persiste efectos de negocio y envía el mensaje a una DLQ durable sin reencolarlo indefinidamente

### Requirement: Registrar Inbox y proyectar eventos de forma atómica e idempotente
Sales SHALL persistir una Inbox propia con unicidad por `messageId` y una proyección por `eventId`. El alta de Inbox y la aplicación o descarte de la proyección SHALL confirmarse en una única transacción PostgreSQL. Un duplicado SHALL confirmarse sin repetir efectos.

#### Scenario: Primera entrega
- **WHEN** llega un `messageId` nuevo con una versión más reciente
- **THEN** la Inbox y la proyección actualizada quedan persistidas conjuntamente antes del ACK

#### Scenario: Entrega duplicada
- **WHEN** llega nuevamente un `messageId` ya registrado, incluso después de una caída entre commit y ACK
- **THEN** Sales no vuelve a proyectar ni produce otro efecto y confirma la entrega duplicada

#### Scenario: Fallo durante la transacción
- **WHEN** falla el alta de Inbox, la proyección o el commit
- **THEN** no queda una actualización parcial y el mensaje no recibe ACK como procesado

### Requirement: Impedir regresiones de versión en la proyección
Una versión entrante SHALL actualizar la proyección solo si es estrictamente mayor que la almacenada. Una versión igual o anterior con `messageId` nuevo SHALL registrarse en Inbox sin sobrescribir la proyección y SHALL confirmarse tras el commit.

#### Scenario: Versión desactualizada
- **WHEN** llega un `messageId` nuevo cuya versión es igual o menor que la proyectada
- **THEN** Sales conserva la versión y los datos más recientes y confirma el mensaje tras registrar su Inbox

### Requirement: Confirmar entregas y acotar fallos de consumo
Sales SHALL enviar ACK únicamente después del commit exitoso, incluidos duplicados y mensajes desactualizados ya registrados. Los errores transitorios SHALL reintentarse con backoff y un máximo configurable sobre la misma entrega, sin ciclos de requeue. Al agotar los reintentos, y ante errores permanentes, Sales SHALL rechazar la entrega sin requeue hacia una DLQ durable propia. Una falla entre commit y ACK SHALL quedar cubierta por la deduplicación de Inbox.

#### Scenario: Recuperación transitoria
- **WHEN** una dependencia transitoria falla y se recupera antes del máximo configurado
- **THEN** Sales reintenta, confirma la transacción y envía un único ACK

#### Scenario: Fallo transitorio agotado
- **WHEN** los reintentos acotados no recuperan la dependencia
- **THEN** Sales no entra en un ciclo infinito de reencolado y envía la entrega a la DLQ

### Requirement: Mantener REST como autoridad de las operaciones críticas
La proyección asíncrona SHALL ser una representación eventualmente consistente y no SHALL reemplazar la validación REST del estado actual del evento ni las reglas transaccionales de inventario, reserva y compra. El consumidor no SHALL crear, reemplazar ni modificar inventario, disponibilidad, reservas, compras o tickets como consecuencia del evento.

#### Scenario: Proyección disponible pero Event no autoriza la operación
- **WHEN** la proyección local contiene un evento publicado pero la validación REST vigente rechaza una operación crítica
- **THEN** Sales respeta el resultado REST y no utiliza la proyección para eludirlo

#### Scenario: Recepción sin inventario configurado
- **WHEN** Sales recibe un evento publicado para un `eventId` sin inventario local
- **THEN** persiste únicamente Inbox y proyección, sin crear inventario automáticamente
