# Design

## Context

Ver proposal.md para motivación y specs/identity-role-administration/spec.md para el comportamiento normativo. La base es B6 cefde945, aprobado con pendientes (949 offline y 10 PostgreSQL/HTTP comunicados), no una aprobación retrospectiva de su matriz negativa.

Observado en el código: Role/User y la PK compuesta admiten roles múltiples; el repositorio solo crea y consulta; require_roles usa exclusivamente claims; la UoW confirma y desactiva repositorios, y los errores de limpieza posteriores al commit pueden tener resultado incierto. El log HTTP no es auditoría de negocio y su nivel INFO puede filtrarse. La aplicación B6 solo tiene SELECT/INSERT y sus verificaciones rechazan DELETE de user_roles.

El contrato fuente es docs/api/identity-openapi.yaml. No tiene health de negocio; el código mantiene /health técnico. El change compartido contiene exclusiones históricas de endpoints administrativos y tareas sin actualizar: este change separado amplía ese alcance sin editarlo ni archivarlo. La revisión contractual grupal sigue pendiente y precede al BUILD funcional.

## Goals / Non-Goals

**Goals:** implementar posteriormente una gestión de asignaciones pequeña, con autorización vigente en la misma transacción, invariantes serializadas, bootstrap sin HTTP y auditoría sanitizada. Preservar fronteras de capas y reutilizar las tablas sin migración.

**Non-Goals:** autenticación interna, refresh/logout, listados/búsquedas generales o edición/borrado de cuentas, cambios en Event/Sales, revocación global de tokens, auditoría durable o correcciones R-01/R-04 de B6. La infraestructura nueva se limita a código de Identity y adaptación de su fixture existente.

## Decisions

### D1. Contrato aditivo y orden observable

Operaciones propuestas:

| Operación | operationId | Éxito | Errores |
| --- | --- | --- | --- |
| GET /v1/admin/users/{userId}/roles | getUserRoles | 200 UserRoles | 401/403/404/422/500 |
| PUT /v1/admin/users/{userId}/roles/{role} | assignUserRole | 200 UserRoles | 401/403/404/422/500 |
| DELETE /v1/admin/users/{userId}/roles/{role} | revokeUserRole | 200 UserRoles | 401/403/404/409/422/500 |

PUT/DELETE no tienen requestBody; los parámetros son el recurso completo. UserRoles solo contiene userId y roles únicos/no vacíos en orden lexicográfico ADMIN, CUSTOMER, EVENT_OWNER. Es distinto de User y no expone email o credenciales. No se sustituyen los esquemas antiguos.

Orden obligatorio para peticiones que coinciden con estas rutas:

1. Verificar Bearer/RS256/claims y actor existente: 401 UNAUTHORIZED si falla.
2. Verificar ADMIN en claims y DB: 403 FORBIDDEN si falta alguno.
3. Validar userId UUID y role enum (cuando existe), después consultar destino: 422 VALIDATION_ERROR antes de 404 USER_NOT_FOUND.
4. Resolver no-op si el rol ya existe (PUT) o está ausente (DELETE).
5. Si DELETE quitaría el último ADMIN global: 409 LAST_ADMIN_REQUIRED.
6. Si la eliminación deja al destino sin roles: 409 USER_REQUIRES_ROLE.
7. Confirmar y devolver 200; fallos técnicos: 500 INTERNAL_ERROR sanitizado.

FastAPI puede validar parámetros tipados antes de completar dependencias. La futura API debe recibir segmentos crudos para estas rutas, autenticar/autorizar y validar después de la comprobación vigente. La documentación OpenAPI conserva UUID/enum aunque el adaptador haga esa validación explícita. No utilizar un 422 automático que adelante sintaxis de destino a un 401/403. Este orden no redefine 404/405 del enrutador ni obliga a continuar cuando PostgreSQL falla: ante imposibilidad de autorizar, corresponde 500 y ningún cambio.

Alternativa descartada: reemplazar toda la lista mediante PATCH/PUT de usuario; amplía mass assignment y hace menos clara la idempotencia. El efecto idempotente no promete repetir el HTTP si cambiaron actor, destino o permisos (por ejemplo, autosupresión de ADMIN seguida de 403).

### D2. Doble autorización dentro del caso de uso

Reutilizar authenticated/TokenService y el sub UUID, no aceptar actorId del cliente. Un caso de uso verifica actor, roles firmados y roles persistidos antes de leer destino. No basta require_roles ni una consulta previa en otra UoW. GET realiza comprobación y lectura dentro de su transacción; la autorización se considera al momento de esa comprobación, sin cancelar retroactivamente lecturas ya autorizadas.

Las mutaciones realizan la comprobación después del bloqueo D3. La autorización no se cachea entre requests. Token ADMIN antiguo + actor revocado produce 403; actor borrado produce 401; promoción con token CUSTOMER produce 403 hasta nuevo login. ADMIN puede asignar ADMIN, administrar su propia cuenta y agregar EVENT_OWNER explícitamente, sin jerarquía implícita.

Alternativa descartada: autorizar solo con JWT; prolongaría la administración después de una revocación aunque Identity tiene el estado vigente disponible.

### D3. Una transacción y un bloqueo asesor compartido

Reservar una constante interna de dos enteros para el namespace de administración de roles y usar pg_advisory_xact_lock con exactamente la misma clave en asignación, revocación y bootstrap. La clave no se deriva del usuario ni se configura por request/entorno. Documentar el par elegido al implementar y comprobar igualdad en todos los caminos.

Usar READ COMMITTED y consultas separadas después de adquirir el bloqueo. No precargar el conteo o autorización en un snapshot anterior al bloqueo; no reutilizar un snapshot REPEATABLE READ adquirido mientras se esperaba. El bloqueo vive hasta commit/rollback, no mediante un mutex de proceso, una conexión separada o un unlock manual.

Dentro de la UoW: bloqueo, lectura vigente de actor, validación de parámetros/destino, roles/conteo de ADMIN, decisión, INSERT/DELETE específico, representación de respuesta y commit. Una sola eliminación de fila, no delete/reinsert de todo el conjunto. El mínimo de roles y último ADMIN son garantías de operaciones del servicio; SQL de un operador que omita el protocolo queda fuera de esa garantía.

Alternativas descartadas: conteo sin serialización (carrera del último ADMIN), solo PK (no protege mínimos), SELECT FOR UPDATE como solución base (requeriría privilegios UPDATE que hoy no se necesitan). Serializar estas operaciones infrecuentes es un coste aceptable sin refactorizar el resto de las transacciones.

### D4. Bootstrap por estado actual y credencial independiente

CLI propuesta dentro de app/cli/bootstrap_admin.py, instalada con el paquete actual app*. Recibe únicamente el UUID destino como argumento obligatorio. Una cuenta ya registrada permite reutilizar normalización/hashing sin introducir otra creación de usuarios.

Configuración externa propuesta, no argumentos: IDENTITY_SERVICE_BOOTSTRAP_DATABASE_URL como secreto, IDENTITY_SERVICE_BOOTSTRAP_OPERATOR_ID como UUID operativo no secreto. La URL debe seguir la validación estricta de destino/driver, logging privado y ausencia de overrides PG*; no tiene fallback a la URL de aplicación ni a la de migraciones. El operador es responsable de seleccionar el destino autorizado fuera del entorno B6; en integración se conserva la acreditación del run descartable.

La cuenta operativa es distinta de la aplicación y del migrador: LOGIN, CONNECT, USAGE de identity, SELECT users/user_roles e INSERT user_roles. Sin superuser, CREATE DB/ROLE/SCHEMA, TEMP, UPDATE, DELETE, ownership ni acceso a datos ajenos. El UUID operativo identifica al operador en la auditoría (actorType OPERATOR), no simula un usuario autenticado ni sustituye la autorización de la credencial. Verificar la identidad del destino por un canal del operador; no promover automáticamente por email o por un dato no comprobado.

Después del mismo bloqueo D3: validar UUID/cuenta, leer roles, devolver no-op si el destino ya posee ADMIN; en otro caso, si hay algún ADMIN rechazar BOOTSTRAP_ALREADY_INITIALIZED; si no hay, insertar ADMIN preservando los demás roles. No se almacena una identidad histórica de primer administrador: repetir sobre un ADMIN actual no inicializa otro ni concede nada. Un usuario sin ADMIN nunca se promueve por CLI después de existir un administrador.

Salida: exit 0 APPLIED/NO_CHANGE, exit 1 con código fijo VALIDATION_ERROR, USER_NOT_FOUND, BOOTSTRAP_ALREADY_INITIALIZED o INTERNAL_ERROR. Sin HTTP, passwords/DSN en argv, defaults, secrets en logs ni emisión de tokens. Dos CLI para destinos distintos solo inicializan uno. Tras perder ADMIN, la CLI no es una vía de recuperación mientras otro ADMIN exista.

Alternativa descartada: endpoint público, administrador fijo o seed en una migración. La credencial operativa se custodia aparte y no se distribuye a la API.

### D5. Permisos y datos existentes

No crear revisión Alembic, tabla de auditoría, columnas de sesión, triggers o nuevos roles de dominio. La PK compuesta y CHECK siguen siendo las defensas de integridad, sin afirmar que por sí solos imponen el último rol o último ADMIN.

Aplicación: conservar SELECT/INSERT propios y añadir DELETE exclusivamente en identity.user_roles. Sin UPDATE en ninguna tabla, DELETE en users, TRUNCATE, DDL o acceso a otros esquemas. La cuenta CLI no necesita DELETE. Los permisos son DCL de aprovisionamiento revisado y aplicado en la fase posterior autorizada, no cambios de la revisión histórica.

La fixture B6 hoy concede SELECT/INSERT sobre ambas tablas y validate_application_privileges rechaza DELETE de roles. Adaptar ambos y reemplazar expresamente el negativo DELETE de user_roles por un positivo controlado; conservar UPDATE/TRUNCATE, DELETE users y señuelos denegados. No quitar indiscriminadamente la comprobación. Registrar que el baseline histórico de 10 casos es anterior a esta ampliación de permisos.

### D6. JWT sin revocación global nueva

Conservar iss=ticketera-identity, aud=ticketera-api, sub UUID, roles lista, iat/exp enteros y kid, RS256 y el JWKS actual. Defaults 900/30 s de Identity y configuración temporal B5 permanecen. Nuevo login consulta roles nuevos; token anterior conserva sus claims. Los consumidores deciden su leeway; no atribuirles automáticamente 30 s ni exigir consultas por request. /me sigue leyendo roles actuales y no reescribe tokens.

Alternativa descartada: tokenVersion/blacklist/introspección para todos los consumidores; cambiaría el contrato y la arquitectura más allá de B7.

### D7. Auditoría stdout, entrega no durable

Emitir eventos de negocio JSON por un logger/sink de auditoría de Identity distinto del HTTP, con nivel que preserve eventos aun si el logging HTTP se configura WARNING. Utilizar claves fijas timestamp, actorId, targetUserId, action, role, result, correlationId, operationId y actorType; timestamp UTC, identificadores UUID/correlationId validados, nunca cuerpos completos ni texto de errores.

Acciones: ROLE_READ, ROLE_ASSIGN, ROLE_REVOKE, ADMIN_BOOTSTRAP. Resultados: READ, APPLIED, NO_CHANGE, DENIED, CONFLICT, VALIDATION_ERROR, ERROR, UNKNOWN. role es null en GET; targetUserId es null si no pudo validarse. Los eventos REST parten de un actor autenticado (sub verificado); un JWT no verificable solo genera el log HTTP existente, sin identidad inventada. Para bootstrap actorId procede del UUID operativo configurado y actorType=OPERATOR; un contexto operativo inválido falla sin cambio y sin registrar una identidad falsa.

operationId identifica cada ejecución de intento (UUID generado), no es el operationId estático de OpenAPI ni una Idempotency-Key; correlationId usa la política existente, generado para CLI. Auditoría permite reconstruir actor/destino/acción/rol/resultado sin email, contraseña, hash, JWT, PEM, DSN o valores de configuración.

Éxitos mutantes y no-ops se emiten después del commit; GET confirma/cierra correctamente su transacción de lectura antes del evento READ. Denegación/conflicto se auditan tras terminar la transacción. Una excepción de commit/cierre con resultado incierto usa UNKNOWN, no afirma rollback. Un fallo del sink no revierte un commit confirmado ni provoca reintento automático de SQL. Stdout puede perder eventos y no es atómico con PostgreSQL: no se crea tabla/outbox ni se promete una auditoría durable.

Alternativa descartada: auditoría persistente transaccional, expresamente fuera de la decisión aprobada para B7.

### D8. Archivos y verificación posteriores

Reutilizar app/api/auth.py, schemas.py, application/ports.py, errors.py, db/repository.py y unit_of_work.py; registrar router en main.py. Agregar application/administration.py, api/routes/administration.py, infrastructure/audit.py y app/cli/bootstrap_admin.py. Añadir solo reglas de dominio pequeñas si son necesarias, sin refactorizar login/registro/token.

Tests nuevos de aplicación/API/repositorio/bootstrap y integration/administration_cases.py. Reutilizar Compose B6 y su job setup para preparar usuarios sintéticos y cuenta CLI independiente; secretos efímeros solo en mounts correspondientes, sin privada JWT en tests ni nuevo servicio. La ejecución real queda a cargo del usuario en Docker Desktop; preparar fixtures que aíslen escenarios de conteos/administradores para evitar dependencia del orden de tests. No presentar B6 ni R-01/R-04 como ejecutados de nuevo por crear esta batería.

## Risks / Trade-offs

- [Autorización TOCTOU] → Releer actor y conteos después del bloqueo en la misma transacción mutante; probar revocación cruzada con conexiones distintas.
- [Validación FastAPI adelantada] → Parámetros crudos y pruebas 401/403 frente a UUID/rol inválidos; conservar UUID/enum en OpenAPI.
- [Último ADMIN/rol por SQL externo] → Documentar que las garantías son de los escritores que siguen el protocolo; no ampliar credenciales de operador.
- [Serialización global] → Mantener solo operaciones administrativas bajo ese bloqueo, liberado por transacción; medir contención sin crear infraestructura nueva.
- [Tokens antiguos] → Revocación vigente solo para administración Identity; documentar ventana de consumidores y nuevo login para roles añadidos.
- [Auditoría no durable] → Aceptar el límite stdout y probar sanitización/fallos; no afirmar atomicidad.
- [Permisos B6 incompatibles con DELETE] → Aprovisionar la nueva matriz explícitamente y actualizar los negativos relevantes, conservando el resto.
- [Historial OpenSpec desactualizado] → Relacionar este change separado con B5/B6, sin editar/archivar la propuesta compartida ni atribuir ratificación grupal.

## Migration Plan

1. Revisar y aprobar esta propuesta contractual; la CLI/spec y el YAML todavía no son implementación.
2. Implementar un único incremento con pruebas offline y documentación de permisos/bootstrap.
3. En entorno autorizado, aprovisionar cuenta CLI y DELETE limitado de aplicación. No aplicar DDL ni reutilizar PostgreSQL compartido como fixture.
4. Ejecutar la batería descartable desde Docker Desktop, incluido bootstrap concurrente y negativos administrativos; conservar evidencias.
5. Desplegar el código aprobado y ejecutar bootstrap controlado cuando haya cero ADMIN. Roles asignados requieren nuevo login para reflejarse en JWT.
6. Si se retira B7, deshabilitar sus rutas/CLI y retirar únicamente DELETE adicional y credencial operativa según el procedimiento revisado. No eliminar usuarios/roles ni pretender invalidar JWT emitidos mediante un rollback de código.

No hay decisiones funcionales nuevas pendientes: se requiere revisión contractual y autorización posterior de implementación. El par numérico del bloqueo y los identificadores de cuentas de despliegue son detalles internos a registrar al implementar, manteniendo las invariantes aquí fijadas.
