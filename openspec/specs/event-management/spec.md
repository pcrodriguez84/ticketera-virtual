# event-management Specification

## Purpose
Definir la creación, edición y visibilidad de los eventos y la autoridad del organizador sobre sus metadatos públicos.

## Requirements

### Requirement: Crear eventos en estado borrador
El sistema SHALL permitir a usuarios autenticados con rol `EVENT_OWNER` o `ADMIN` crear un evento mediante `POST /v1/events`, utilizando el esquema `EventCreate` del contrato OpenAPI. El servicio SHALL obtener `ownerId` del JWT validado, generar un UUID, asignar `status=DRAFT`, `version=1` y registrar `createdAt` y `updatedAt` en UTC. No SHALL aceptar un `ownerId` suministrado por el cliente.

#### Scenario: Creación válida
- **WHEN** un organizador autenticado envía un `EventCreate` válido
- **THEN** el servicio responde `201` con un `Event` que contiene `id`, `ownerId`, `status=DRAFT`, `version=1` y marcas temporales

#### Scenario: Creación sin autenticación
- **WHEN** se solicita crear un evento sin JWT válido
- **THEN** el servicio responde `401` sin persistir ningún evento

#### Scenario: Rol sin permisos
- **WHEN** un usuario con rol `CUSTOMER` intenta crear un evento
- **THEN** el servicio responde `403` sin persistir ningún evento

### Requirement: Validar datos y fechas
El sistema SHALL validar los campos obligatorios y límites definidos en `EventCreate`, `EventPatch` y `Venue`, así como la regla `startsAt < endsAt`. Las fechas SHALL incluir información de zona horaria y almacenarse normalizadas a UTC.

#### Scenario: Intervalo temporal inválido
- **WHEN** se envía un evento con `startsAt` igual o posterior a `endsAt`
- **THEN** el servicio responde `422` y no guarda cambios

#### Scenario: Datos incompletos
- **WHEN** faltan campos obligatorios o se exceden los límites del contrato
- **THEN** el servicio responde `422` y no guarda cambios

### Requirement: Editar solamente borradores propios
El sistema SHALL permitir `PATCH /v1/events/{id}` solo al propietario o a un administrador, y únicamente cuando el evento esté en estado `DRAFT`. SHALL aplicar cambios parciales conforme a `EventPatch`, revalidar el resultado y aumentar la versión del evento al modificarlo exitosamente.

#### Scenario: Edición autorizada
- **WHEN** el propietario modifica un campo válido de su evento `DRAFT`
- **THEN** el servicio responde `200` con los cambios persistidos y una versión incrementada

#### Scenario: Edición por otro organizador
- **WHEN** un organizador intenta editar un evento que pertenece a otro usuario
- **THEN** el servicio responde `403` sin alterar datos

#### Scenario: Edición después de publicar
- **WHEN** se intenta editar un evento `PUBLISHED`
- **THEN** el servicio responde `409` sin alterar datos

### Requirement: Exponer catálogo público paginado
El sistema SHALL implementar `GET /v1/events` con `page` desde 1 y `pageSize` entre 1 y 100. Por defecto SHALL incluir únicamente eventos `PUBLISHED` y responder con el esquema `EventList` (`items`, `page`, `pageSize`, `total`). Cuando `mine=true`, SHALL requerir autenticación y devolver los eventos del usuario autenticado, incluidos borradores.

#### Scenario: Catálogo público
- **WHEN** un cliente no autenticado solicita `GET /v1/events`
- **THEN** el servicio responde `200` y no expone eventos `DRAFT`

#### Scenario: Eventos propios
- **WHEN** un organizador autenticado solicita `GET /v1/events?mine=true`
- **THEN** el servicio responde `200` con sus propios eventos, incluidos los `DRAFT`

#### Scenario: Consulta privada sin token
- **WHEN** se solicita `mine=true` sin JWT válido
- **THEN** el servicio responde `401`

### Requirement: Consultar eventos con control de visibilidad
El sistema SHALL implementar `GET /v1/events/{id}`. Los eventos `PUBLISHED` SHALL ser públicos; los `DRAFT` SHALL ser visibles solo para su propietario o un administrador. Un UUID inexistente SHALL producir `404`.

#### Scenario: Consulta pública de evento publicado
- **WHEN** un visitante consulta un evento `PUBLISHED`
- **THEN** el servicio responde `200` con un objeto `Event`

#### Scenario: Consulta de borrador ajeno
- **WHEN** un usuario autenticado distinto del propietario y sin rol `ADMIN` consulta un `DRAFT`
- **THEN** el servicio responde `403` sin exponer los datos del borrador

#### Scenario: Evento inexistente
- **WHEN** se consulta un UUID que no existe
- **THEN** el servicio responde `404`

### Requirement: Mantener propiedad exclusiva de los datos de eventos
El sistema SHALL persistir sus datos de negocio exclusivamente en el esquema PostgreSQL `events`, sin leer ni escribir tablas de los esquemas `identity` o `sales`. Las referencias a usuarios y recursos externos SHALL representarse mediante UUID y contratos de comunicación.

#### Scenario: Persistencia de evento
- **WHEN** se crea o actualiza un evento
- **THEN** el cambio se persiste dentro del esquema `events` sin acceso directo a datos de otros servicios

### Requirement: Responder errores de forma uniforme
El sistema SHALL devolver errores de aplicación con `code`, `message` y `correlationId`, y opcionalmente `details`, siguiendo `ErrorResponse`. SHALL aceptar `X-Correlation-ID` o generar uno para correlacionar solicitudes y logs, sin registrar tokens ni credenciales.

#### Scenario: Error de validación
- **WHEN** una solicitud viola las reglas de datos
- **THEN** el servicio devuelve un error `422` con código estable y `correlationId`
