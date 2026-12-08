# identity-role-administration Specification

## Purpose
Definir la administración de roles de usuarios existentes de Identity Service, con autorización vigente, invariantes transaccionales, bootstrap controlado y compatibilidad de sus tokens con los servicios consumidores.

## Requirements

### Requirement: B7-AUTH Autorizar administradores vigentes
Identity SHALL exigir un JWT válido con ADMIN y una asignación ADMIN vigente en PostgreSQL para las tres operaciones administrativas. Un actor inexistente SHALL producir 401 UNAUTHORIZED; un actor existente que incumpla cualquiera de las dos condiciones ADMIN SHALL recibir 403 FORBIDDEN.

#### Scenario: A01 Administrador válido
- **WHEN** un usuario existente con ADMIN en JWT y PostgreSQL solicita una operación administrativa
- **THEN** se permite continuar con la validación del destino sin inferir otros roles

#### Scenario: A02 Autenticación inválida
- **WHEN** falta Bearer o el JWT está expirado, malformado, tiene firma/issuer/audience inválidos o su actor no existe
- **THEN** se responde 401 UNAUTHORIZED con ErrorResponse sin consultar ni revelar el destino

#### Scenario: A03 Rol insuficiente o promoción posterior al token
- **WHEN** el actor existe pero su JWT no contiene ADMIN, incluso si fue promovido en PostgreSQL después de emitirlo
- **THEN** se responde 403 FORBIDDEN y debe obtener otro JWT mediante login para administrar

#### Scenario: A04 Administrador revocado
- **WHEN** el JWT contiene ADMIN pero la comprobación actual ocurre después de confirmar su revocación en PostgreSQL
- **THEN** se responde 403 FORBIDDEN y no se realiza la operación administrativa

### Requirement: B7-ORDER Respetar precedencia de errores
Identity SHALL aplicar autenticación, autorización vigente, validación de userId/role y consulta del destino, y finalmente reglas de negocio, en ese orden. Los errores SHALL reutilizar ErrorResponse y correlationId; los fallos técnicos SHALL producir 500 INTERNAL_ERROR sanitizado, sin convertir fallos operativos en denegaciones o éxitos.

#### Scenario: P01 Sin token y destino inválido
- **WHEN** una petición administrativa carece de autenticación y también contiene un UUID o rol inválido
- **THEN** se responde 401, no 422 ni 404

#### Scenario: P02 Actor no autorizado y destino inválido
- **WHEN** un actor autenticado existente sin doble ADMIN envía un UUID o rol inválido o apunta a una cuenta inexistente
- **THEN** se responde 403 antes de validar o consultar el destino

#### Scenario: P03 Entrada inválida tras autorizar
- **WHEN** un ADMIN autorizado envía un userId no UUID o un role distinto de ADMIN, EVENT_OWNER o CUSTOMER
- **THEN** se responde 422 VALIDATION_ERROR antes de consultar el usuario destino

#### Scenario: P04 Destino inexistente
- **WHEN** un ADMIN autorizado utiliza parámetros válidos y el usuario destino no existe
- **THEN** se responde 404 USER_NOT_FOUND tanto en GET como en PUT y DELETE

#### Scenario: P05 Fallo de dependencia
- **WHEN** una lectura o escritura requerida falla por indisponibilidad de PostgreSQL
- **THEN** se responde 500 INTERNAL_ERROR sin revelar detalles, sin emitir JWT ni afirmar un rollback si el commit es incierto

### Requirement: B7-READ Consultar roles actuales
Identity SHALL exponer GET /v1/admin/users/{userId}/roles y responder 200 UserRoles para un destino existente autorizado. UserRoles SHALL contener solo userId UUID y roles válidos, distintos, no vacíos y ordenados lexicográficamente: ADMIN, CUSTOMER, EVENT_OWNER.

#### Scenario: Q01 Consulta actual
- **WHEN** un ADMIN autorizado consulta una cuenta con CUSTOMER y EVENT_OWNER
- **THEN** recibe 200 con su userId y roles [CUSTOMER, EVENT_OWNER], sin credenciales ni propiedades adicionales

#### Scenario: Q02 Rol no jerárquico
- **WHEN** se consulta una cuenta cuyo único rol explícito es ADMIN
- **THEN** la respuesta contiene únicamente ADMIN, sin agregar CUSTOMER o EVENT_OWNER

### Requirement: B7-GRANT Asignar un rol explícito
Identity SHALL exponer PUT /v1/admin/users/{userId}/roles/{role} sin request body. Una asignación válida SHALL confirmarse y responder 200 UserRoles actualizado; si ya existe, SHALL responder 200 sin duplicación ni modificación. ADMIN SHALL asignarse por esta vía solo mediante un administrador autenticado y vigente.

#### Scenario: G01 Asignación múltiple
- **WHEN** un ADMIN autorizado agrega EVENT_OWNER a un CUSTOMER
- **THEN** se confirman ambos roles, se responde 200 ordenado y no se agregan otros roles

#### Scenario: G02 Repetición
- **WHEN** el mismo ADMIN autorizado repite la asignación del mismo rol
- **THEN** recibe 200 sin otra fila ni efecto de negocio y se audita el resultado sin cambio

#### Scenario: G03 Delegación administrativa
- **WHEN** un ADMIN vigente y autenticado asigna ADMIN a otra cuenta existente
- **THEN** se confirma esa asignación explícita sin alterar credenciales, identidad ni los demás roles

### Requirement: B7-REVOKE Revocar sin vaciar roles ni administradores
Identity SHALL exponer DELETE /v1/admin/users/{userId}/roles/{role} sin request body. SHALL responder 200 UserRoles si revoca o si el rol está ausente en una cuenta existente. Si la revocación elimina el último ADMIN SHALL responder 409 LAST_ADMIN_REQUIRED; después SHALL comprobar el último rol y responder 409 USER_REQUIRES_ROLE si corresponde.

#### Scenario: R01 Revocación válida
- **WHEN** un ADMIN autorizado revoca EVENT_OWNER de una cuenta CUSTOMER y EVENT_OWNER
- **THEN** se confirma únicamente la eliminación solicitada y se responde 200 con CUSTOMER

#### Scenario: R02 Rol ausente
- **WHEN** se revoca un rol permitido que el usuario existente no posee
- **THEN** se responde 200 sin modificarlo y no se aplican conflictos de una eliminación que no ocurre

#### Scenario: R03 Último rol
- **WHEN** la revocación dejaría sin roles al usuario y no eliminaría el último ADMIN global
- **THEN** se responde 409 USER_REQUIRES_ROLE sin cambios ni reemplazos implícitos

#### Scenario: R04 Último administrador y precedencia
- **WHEN** se intenta eliminar el último ADMIN global, incluso si además es el único rol del destino
- **THEN** se responde 409 LAST_ADMIN_REQUIRED antes de USER_REQUIRES_ROLE y no se modifica la cuenta

#### Scenario: R05 Cambios sobre la propia cuenta
- **WHEN** un ADMIN solicita una modificación de sus roles que respeta el mínimo de roles y deja otro ADMIN
- **THEN** la operación puede responder 200; si se revoca ADMIN, sus siguientes operaciones administrativas se rechazan aunque conserve el JWT anterior

### Requirement: B7-INVARIANTS Preservar identidad y registro público
Identity SHALL conservar ADMIN/EVENT_OWNER/CUSTOMER sin jerarquía y permitir múltiples asignaciones distintas. El registro público SHALL seguir asignando exclusivamente CUSTOMER, manteniendo trim/minúsculas del email y unicidad. La administración SHALL modificar solo asignaciones del UUID destino, sin cambiar usuarios ni credenciales.

#### Scenario: I01 Sin escalamiento por registro
- **WHEN** se intenta incluir roles administrativos en el registro público
- **THEN** se mantiene el rechazo 422 existente y no se asignan privilegios

#### Scenario: I02 Identidad estable
- **WHEN** se confirma una asignación o revocación administrativa
- **THEN** el UUID, email normalizado, displayName, createdAt y password_hash del usuario permanecen inalterados

### Requirement: B7-CONCURRENCY Serializar cambios de roles
Asignación, revocación y bootstrap SHALL compartir un bloqueo asesor transaccional PostgreSQL. La autorización vigente, lecturas e invariantes de cada mutación SHALL evaluarse después de adquirirlo y antes del commit. Los cambios SHALL ser atómicos; el bloqueo SHALL liberarse al confirmar o revertir.

#### Scenario: C01 Asignaciones concurrentes duplicadas
- **WHEN** dos ADMIN autorizados asignan simultáneamente el mismo rol al mismo usuario
- **THEN** ambas solicitudes pueden responder 200 y queda exactamente una asignación

#### Scenario: C02 Revocación concurrente del último rol
- **WHEN** administradores vigentes distintos del destino intentan eliminar CUSTOMER y EVENT_OWNER de una cuenta que solo posee esos dos roles simultáneamente
- **THEN** una puede confirmarse y la otra recibe 409 USER_REQUIRES_ROLE, conservando al menos un rol

#### Scenario: C03 Revocación cruzada de administradores
- **WHEN** dos usuarios con ADMIN y CUSTOMER intentan revocarse ADMIN mutuamente de forma concurrente
- **THEN** un orden serial permite un cambio y la petición del actor ya revocado recibe 403; nunca desaparecen ambos ADMIN

#### Scenario: C04 Autorrevocación concurrente de los dos administradores
- **WHEN** los únicos dos ADMIN, ambos también CUSTOMER, intentan revocarse a sí mismos simultáneamente
- **THEN** una operación responde 200 y la otra 409 LAST_ADMIN_REQUIRED con su actor todavía autorizado, conservando un administrador

#### Scenario: C05 Fallo de escritura
- **WHEN** falla una escritura antes de confirmar la transacción
- **THEN** se revierten las modificaciones de esa operación y no se registra un evento de éxito

### Requirement: B7-BOOTSTRAP Inicializar ADMIN mediante CLI controlada
Una CLI operativa SHALL promover por UUID a una cuenta existente cuando no hay ADMIN, preservando sus roles. Repetir sobre un destino que ya tiene ADMIN SHALL ser un éxito sin cambio; un destino sin ADMIN SHALL rechazarse si ya hay algún ADMIN. SHALL usar credenciales operativas independientes y mínimas, sin secretos/DSN por argumentos ni endpoint de bootstrap.

#### Scenario: B01 Primera inicialización
- **WHEN** un operador autorizado solicita promover un CUSTOMER existente y no hay ADMIN
- **THEN** se confirma ADMIN además de CUSTOMER, sin crear otra cuenta ni cambiar contraseñas

#### Scenario: B02 Repetición sin cambios
- **WHEN** se repite la CLI sobre el usuario que ya posee ADMIN
- **THEN** termina correctamente sin otra asignación; la idempotencia depende del estado actual, no de un historial de quién fue el primer administrador

#### Scenario: B03 Otra cuenta tras inicializar
- **WHEN** se solicita promover una cuenta sin ADMIN mientras ya existe algún ADMIN
- **THEN** la CLI rechaza con código operativo BOOTSTRAP_ALREADY_INITIALIZED y no cambia roles

#### Scenario: B04 Bootstrap concurrente
- **WHEN** dos ejecuciones inicializan distintas cuentas cuando inicialmente no hay ADMIN
- **THEN** solo una asigna ADMIN y la otra se rechaza después de observar el commit ganador

#### Scenario: B05 UUID o cuenta inválidos
- **WHEN** el operador envía un UUID inválido o un UUID que no identifica una cuenta existente
- **THEN** la CLI termina sin cambios con código VALIDATION_ERROR o USER_NOT_FOUND, respectivamente, y salida sanitizada

#### Scenario: B06 Custodia operativa
- **WHEN** se ejecuta la CLI de bootstrap
- **THEN** no se crean cuentas/passwords predeterminados ni se aceptan secretos por argumentos, y la autorización procede de la credencial operativa, no de un endpoint público

### Requirement: B7-JWT Conservar tokens y validación desacoplada
Identity SHALL mantener RS256 y los claims actuales, TTL predeterminado 900 s y tolerancia propia 30 s. Los roles actuales SHALL aparecer en el siguiente JWT; los anteriores no SHALL alterarse retroactivamente. Event/Sales SHALL poder seguir verificando localmente sin consultas por request a Identity; B7 no SHALL prometer revocación inmediata global.

#### Scenario: J01 Login posterior al cambio
- **WHEN** un usuario inicia sesión después de confirmar un cambio de roles
- **THEN** el JWT emitido contiene las asignaciones actuales y conserva iss/aud/sub/roles/iat/exp y kid, algoritmo y claves compatibles

#### Scenario: J02 Token anterior
- **WHEN** un consumidor valida un JWT emitido antes de revocar un rol
- **THEN** sus claims permanecen iguales y el consumidor puede aceptarlos hasta exp más su propia tolerancia; no se exige consultar Identity

#### Scenario: J03 Perfil y administración
- **WHEN** se consulta el perfil con un JWT válido anterior al cambio
- **THEN** /me conserva su comportamiento de leer datos actuales; eso no actualiza los claims del token ni evita la doble comprobación ADMIN en B7

### Requirement: B7-AUDIT Registrar eventos administrativos sanitizados
Identity SHALL emitir eventos JSON stdout con timestamp UTC, actorId, targetUserId, action, role, result, correlationId y operationId. Los UUID y rol SHALL ser valores validados o null si no existen para ese evento. Los éxitos SHALL emitirse después del commit. Stdout no SHALL presentarse como auditoría durable o atómica con PostgreSQL.

#### Scenario: U01 Evento de cambio o no-op
- **WHEN** se confirma una asignación, revocación o bootstrap, incluso sin cambio
- **THEN** se emite un evento con UUID válidos, rol explícito y resultado APPLIED o NO_CHANGE después del commit

#### Scenario: U02 Consulta y denegaciones
- **WHEN** termina una consulta administrativa o una petición con actor autenticado produce denegación/conflicto/validación fallida
- **THEN** se registra acción y resultado sin valores crudos inválidos; GET utiliza role null y un UUID destino no validado se representa null

#### Scenario: U03 Sin actor autenticado
- **WHEN** se rechaza un Bearer no verificable
- **THEN** se conserva el log HTTP/correlationId existente sin atribuir identidad a claims no verificados

#### Scenario: U04 Bootstrap sin JWT
- **WHEN** la CLI emite un evento de bootstrap
- **THEN** actorId identifica al operador por un UUID operativo externo y actorType OPERATOR lo distingue de un usuario autenticado; ese UUID no concede permisos

#### Scenario: U05 Exclusión de secretos y límite de entrega
- **WHEN** hay errores que contienen contraseñas, hashes, JWT, claves, DSN o parámetros sensibles
- **THEN** esos valores no aparecen en auditoría; un commit incierto se distingue de un rollback confirmado y un fallo de stdout no se presenta como rollback ni provoca reejecución automática del cambio

### Requirement: B7-ISOLATION Mantener persistencia y privilegios mínimos
B7 SHALL reutilizar identity.users/user_roles sin tabla de auditoría ni migración estructural. La aplicación SHALL requerir DELETE adicional solo en user_roles, sin UPDATE ni DELETE de users o permisos sobre otros esquemas. Bootstrap SHALL usar cuenta independiente con lectura propia e INSERT de asignaciones, sin privilegios administrativos PostgreSQL.

#### Scenario: D01 Revocación real con permisos limitados
- **WHEN** se ejecuta la futura batería PostgreSQL B7
- **THEN** DELETE de roles funciona según la operación autorizada, mientras UPDATE, DELETE de usuarios, TRUNCATE y DDL siguen prohibidos

#### Scenario: D02 Adaptación explícita del baseline
- **WHEN** se implemente el nuevo aprovisionamiento
- **THEN** el negativo B6 que esperaba 42501 para DELETE de user_roles se reemplaza explícitamente por evidencia del nuevo permiso, sin eliminar los otros controles ni aplicar GRANT durante esta fase contractual
