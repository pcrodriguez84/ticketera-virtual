# authentication Specification

## Purpose
Definir la identidad de usuarios, el registro, la autenticación, la publicación de claves públicas de Identity Service y la emisión de tokens internos de servicio (ADR-022, propuesta pendiente de ratificación grupal), con persistencia propia y compatibilidad verificable con sus consumidores.

## Requirements

### Requirement: ID-AUTH-01 Normalizar la identidad por email
Identity SHALL aplicar trim y minúsculas al email antes de validar su formato, persistirlo o consultarlo. SHALL almacenar y devolver el valor normalizado. La normalización no SHALL admitir un formato inválido ni aplicar equivalencias particulares de proveedores.

#### Scenario: S01 Registro con email normalizable
- **WHEN** se registra un email válido con mayúsculas y espacios externos
- **THEN** se valida, almacena y devuelve el email sin esos espacios y en minúsculas

#### Scenario: S02 Consulta mediante una variante equivalente
- **WHEN** se busca una cuenta durante el login con una variante que difiere solo en capitalización o espacios externos
- **THEN** se consulta la misma identidad por su email normalizado

#### Scenario: S03 Formato inválido después de normalizar
- **WHEN** el email de registro o login sigue siendo inválido después de trim y minúsculas
- **THEN** la operación responde 422 sin crear un usuario ni emitir un token

### Requirement: ID-AUTH-02 Registrar exclusivamente clientes públicos
Identity SHALL implementar `POST /v1/auth/register` conforme a `RegisterRequest` y responder 201 con `User` tras persistirlo, asignando únicamente CUSTOMER. SHALL responder 409 por email normalizado existente y 422 por entrada inválida, con `ErrorResponse`.

#### Scenario: S04 Registro válido
- **WHEN** se envían email nuevo válido, contraseña de 8–128 caracteres y displayName de 1–120 caracteres
- **THEN** se responde 201 con id UUID, email normalizado, displayName, roles igual a CUSTOMER y createdAt con formato date-time

#### Scenario: S05 Email normalizado existente
- **WHEN** el email de registro normalizado ya está registrado
- **THEN** se responde 409 con ErrorResponse sin crear otra cuenta

#### Scenario: S06 Campos requeridos o límites inválidos
- **WHEN** falta email, password o displayName, o se incumplen los límites de RegisterRequest
- **THEN** se responde 422 sin persistir cambios

#### Scenario: S07 Intento de asignar roles o propiedades adicionales
- **WHEN** el registro incluye roles, id u otra propiedad no permitida
- **THEN** se responde 422 sin crear un usuario ni asignar privilegios

### Requirement: ID-AUTH-03 Mantener roles explícitos y no vacíos
Identity SHALL admitir ADMIN, EVENT_OWNER y CUSTOMER sin jerarquía implícita. Un usuario creado exitosamente SHALL tener al menos un rol y podrá tener múltiples roles distintos. No SHALL persistir roles duplicados o ajenos a ese conjunto.

#### Scenario: S08 Múltiples roles explícitos
- **WHEN** una creación de usuario recibe dos roles distintos permitidos por una vía autorizada para pruebas de persistencia
- **THEN** ambos se conservan sin añadir roles implícitos

#### Scenario: S09 Ausencia de jerarquía
- **WHEN** se persiste un usuario cuya única asignación explícita es ADMIN
- **THEN** no se agregan EVENT_OWNER ni CUSTOMER automáticamente

#### Scenario: S10 Rol duplicado o desconocido
- **WHEN** se intenta persistir una asignación duplicada o un rol fuera del conjunto permitido
- **THEN** la integridad impide guardar esa asignación inválida

#### Scenario: S11 Creación sin roles
- **WHEN** se intenta completar una creación de usuario sin roles
- **THEN** no se confirma la creación del usuario

### Requirement: ID-AUTH-04 Persistir usuarios y roles de forma atómica y aislada
Identity SHALL persistir usuarios y roles en PostgreSQL, exclusivamente en `identity.users` e `identity.user_roles`, con email normalizado único. La creación de usuario y roles SHALL ser transaccional y no SHALL leer ni escribir datos de events o sales.

#### Scenario: S12 Creación transaccional válida
- **WHEN** se completa correctamente la creación de un usuario con al menos un rol válido
- **THEN** el usuario y todas sus asignaciones quedan confirmados conjuntamente

#### Scenario: S13 Fallo al guardar roles
- **WHEN** falla la persistencia de un rol durante la creación
- **THEN** se revierte la transacción completa sin usuario parcial ni roles huérfanos

#### Scenario: S14 Registros concurrentes del mismo email
- **WHEN** dos registros válidos intentan crear simultáneamente el mismo email normalizado
- **THEN** se crea una sola cuenta, una solicitud responde 201 y la otra 409

#### Scenario: S15 Aislamiento de datos y migraciones
- **WHEN** Identity persiste datos o aplica sus migraciones en el entorno de prueba autorizado
- **THEN** solo modifica objetos de identity y no consulta ni modifica tablas de events o sales

### Requirement: ID-AUTH-05 Proteger las credenciales
Identity SHALL almacenar contraseñas únicamente mediante hash seguro verificable, sin fijar aquí un algoritmo aún no aprobado. No SHALL exponer contraseñas, hashes, tokens o claves privadas en logs ni errores; los tokens de acceso solo se entregan en la respuesta contractual de login.

#### Scenario: S16 Almacenamiento seguro
- **WHEN** se registra un usuario correctamente
- **THEN** se persiste un hash verificable y no la contraseña en texto plano

#### Scenario: S17 Representación pública sin credenciales
- **WHEN** se devuelve User en registro o perfil
- **THEN** la respuesta no contiene contraseña ni hash

#### Scenario: S18 Error con entrada sensible
- **WHEN** una solicitud contiene credenciales y produce validación fallida o excepción inesperada
- **THEN** ni la respuesta de error ni los registros reflejan esas credenciales

### Requirement: ID-AUTH-06 Autenticar conforme al contrato de login
Identity SHALL implementar `POST /v1/auth/login` conforme a `LoginRequest`, consultando el email normalizado. SHALL responder 200 con `TokenResponse` para credenciales correctas, 401 para credenciales inválidas y 422 para entrada inválida. No SHALL añadir los límites de contraseña de registro a LoginRequest.

#### Scenario: S19 Login correcto
- **WHEN** un usuario existente envía credenciales correctas
- **THEN** se responde 200 con accessToken, tokenType igual a Bearer y expiresIn entero positivo

#### Scenario: S20 Contraseña incorrecta
- **WHEN** un usuario existente envía una contraseña incorrecta
- **THEN** se responde 401 con ErrorResponse sin emitir un token

#### Scenario: S21 Usuario inexistente
- **WHEN** el email normalizado no corresponde a un usuario
- **THEN** se responde 401 con ErrorResponse sin emitir un token ni confirmar datos de otra cuenta

#### Scenario: S22 Entrada de login inválida
- **WHEN** faltan campos requeridos, el email normalizado es inválido o existen propiedades adicionales
- **THEN** se responde 422 sin emitir un token

### Requirement: ID-AUTH-07 Consultar el perfil autenticado
Identity SHALL implementar `GET /v1/users/me` con bearerAuth. Para un usuario existente autenticado SHALL responder 200 con su User, email normalizado y roles asignados. SHALL responder 401 con ErrorResponse por falta de autenticación o token inválido, sin introducir roles privilegiados para consultar el propio perfil.

#### Scenario: S23 Perfil propio válido
- **WHEN** un usuario existente con cualquier rol de dominio presenta un JWT válido
- **THEN** recibe 200 con su propio id, email normalizado, displayName, roles y createdAt

#### Scenario: S24 Perfil sin credencial
- **WHEN** se consulta el perfil sin autenticación Bearer
- **THEN** se responde 401 sin revelar un perfil

#### Scenario: S25 Perfil con token inválido
- **WHEN** el token está expirado, malformado, tiene firma inválida o no satisface emisor o audiencia acordados
- **THEN** se responde 401 sin revelar un perfil

### Requirement: ID-AUTH-08 Emitir tokens RS256 verificables
Identity SHALL emitir JWT firmados con RS256 en un login exitoso, verificables con la clave pública correspondiente publicada por Identity. expiresIn SHALL ser coherente con el vencimiento emitido. Los valores definitivos de claims, TTL, selección de kid y ciclo de claves siguen pendientes y no se fijan por este requisito.

#### Scenario: S26 Verificación del token emitido
- **WHEN** un consumidor verifica un token de login usando el material público correspondiente de Identity y los parámetros acordados
- **THEN** valida la firma RS256 y obtiene la identidad autenticada

#### Scenario: S27 Expiración coherente
- **WHEN** se emite TokenResponse
- **THEN** expiresIn expresa segundos hasta el vencimiento del token según el TTL que se apruebe

#### Scenario: S28 Firma alterada
- **WHEN** se altera la firma de un token emitido
- **THEN** la verificación no lo acepta como un token válido

### Requirement: ID-AUTH-09 Publicar únicamente claves públicas mediante JWKS
Identity SHALL implementar `GET /.well-known/jwks.json` público con respuesta 200 conforme a Jwks, incluyendo metadatos contractuales y material público RSA utilizable. No SHALL publicar parámetros privados. El esquema exige kid, pero su valor y política de selección o rotación permanecen pendientes.

#### Scenario: S29 Consulta pública de claves
- **WHEN** se consulta JWKS sin autenticación
- **THEN** se responde 200 con keys y claves con kty, kid, alg igual a RS256, use igual a sig y parámetros públicos RSA n y e

#### Scenario: S30 Ausencia de material privado
- **WHEN** se inspecciona el conjunto JWKS publicado
- **THEN** no contiene clave privada ni parámetros RSA privados como d, p, q, dp, dq o qi

#### Scenario: S31 Clave pública diferente
- **WHEN** se intenta verificar un token con una clave pública que no corresponde a su firma
- **THEN** la verificación no acepta el token

### Requirement: ID-AUTH-10 Mantener errores y correlación sin filtrar secretos
Identity SHALL conservar ErrorResponse con code, message y correlationId, y details opcional, sin filtrar secretos. SHALL conservar la correlación y el diagnóstico técnico sanitizado de errores inesperados aprobado en Etapa A; su 500 genérico es comportamiento técnico existente, no una respuesta nueva del OpenAPI.

#### Scenario: S32 Error contractual uniforme
- **WHEN** registro, login o perfil devuelve uno de sus errores declarados
- **THEN** el JSON contiene code, message y correlationId, con details opcional y sin propiedades adicionales

#### Scenario: S33 Correlación recibida
- **WHEN** una solicitud incluye un X-Correlation-ID admitido por la base técnica de Etapa A
- **THEN** se conserva el mismo identificador en el header de respuesta, logs y ErrorResponse cuando corresponda

#### Scenario: S34 Correlación generada
- **WHEN** falta X-Correlation-ID o no cumple el formato técnico admitido en Etapa A
- **THEN** se genera un identificador y se usa consistentemente en respuesta y logs

#### Scenario: S35 Excepción inesperada sanitizada
- **WHEN** ocurre una excepción inesperada antes del inicio de respuesta, incluso con logging WARNING
- **THEN** se conserva el 500 genérico con correlationId y un diagnóstico ERROR con timestamp UTC, tipo, módulo, función y línea, sin mensaje de excepción, locales, credenciales ni traza completa

#### Scenario: S36 Diagnóstico sin contenido sensible
- **WHEN** una excepción contiene un valor sensible en su mensaje, variables locales o solicitud
- **THEN** ese valor no aparece en el diagnóstico estructurado ni en el error enviado al cliente

### Requirement: ID-AUTH-11 Emitir tokens internos de servicio con credenciales propias
Identity SHALL implementar `POST /internal/v1/auth/service-token` con `ServiceTokenRequest` (`clientId`, `clientSecret`) y responder 200 con `ServiceTokenResponse` y un JWT RS256 de servicio. El token SHALL incluir `iss=ticketera-identity`, `aud=ticketera-internal`, `sub=clientId`, `roles` con `SERVICE`, `iat`, `exp` y `kid`, con `expiresIn` coherente. No SHALL aceptar bearer de usuario, emitir `SERVICE` en login/registro ni persistirlo en `identity.user_roles`.

#### Scenario: S37 Emisión válida de token interno
- **WHEN** un microservicio habilitado envía su `clientId` y `clientSecret` válidos
- **THEN** se responde 200 con accessToken RS256 que contiene `iss=ticketera-identity`, `aud=ticketera-internal`, `sub=clientId`, `roles` con `SERVICE`, `iat`, `exp` y `kid`, y expiresIn coherente

#### Scenario: S38 Credenciales de servicio inválidas
- **WHEN** el `clientSecret` es incorrecto o el `clientId` no existe
- **THEN** se responde 401 con ErrorResponse sin emitir un token

#### Scenario: S39 Cliente no habilitado para emitir
- **WHEN** un cliente identificado no está habilitado para obtener token interno
- **THEN** se responde 403 con ErrorResponse sin emitir un token

#### Scenario: S40 Entrada de emisión inválida
- **WHEN** faltan `clientId` o `clientSecret`, están vacíos o se envían propiedades adicionales
- **THEN** se responde 422 sin emitir un token

#### Scenario: S41 Identity no puede emitir
- **WHEN** falta configuración de emisión o la clave/caché de firma no está disponible
- **THEN** se responde 503 fail-closed sin emitir un token ni filtrar secretos

#### Scenario: S42 TTL coherente y acotado
- **WHEN** se emite un token interno
- **THEN** expiresIn coincide con la diferencia entre `exp` e `iat` y no supera el TTL propuesto de 120 s

### Requirement: ID-AUTH-12 Proteger y separar las credenciales de servicio
Identity SHALL comparar las credenciales de servicio sin exponerlas y sin registrar `clientSecret` en logs, errores, trazas ni artefactos versionados. Las credenciales SHALL ser independientes por microservicio y SHALL provenir de configuración de entorno tratada como secreto. Un cliente no SHALL poder obtener un token para el `clientId` de otro servicio.

#### Scenario: S43 Secreto no expuesto
- **WHEN** una emisión falla o produce una excepción con la credencial en la solicitud
- **THEN** ni la respuesta ni los logs estructurados contienen el `clientSecret`

#### Scenario: S44 Secreto fuera de artefactos
- **WHEN** se inspeccionan los archivos versionados y la configuración de ejemplo
- **THEN** no contienen secretos reales de servicio, solo valores de referencia no utilizables

#### Scenario: S45 Configuración ausente o marcador de posición
- **WHEN** falta la credencial de servicio o contiene un valor de ejemplo/placeholder
- **THEN** la emisión falla cerrada con 503 o 401 según corresponda y nunca entrega un token válido

### Requirement: ID-AUTH-13 Validar tokens internos y autorizar por emisor
Event y Sales SHALL validar tokens internos con RS256/JWKS, `iss`, `aud=ticketera-internal`, `exp`, `kid`, `sub` y rol `SERVICE`. SHALL rechazar usuarios en rutas internas y tokens internos en rutas autenticadas de usuario. Cada endpoint interno SHALL autorizar el `sub` permitido (Event: `sales-service`; Sales: `event-service`), sin confiar solo en la audiencia.

#### Scenario: S46 Token interno válido del emisor permitido
- **WHEN** el emisor autorizado presenta un token interno vigente en el endpoint que le corresponde
- **THEN** la operación se autoriza y continúa con el comportamiento contractual

#### Scenario: S47 Token de usuario en ruta interna
- **WHEN** se presenta un JWT de usuario, aunque sea válido, en un endpoint `/internal/v1/...`
- **THEN** se responde 401 o 403 sin ejecutar la operación interna

#### Scenario: S48 Emisor interno no autorizado para el endpoint
- **WHEN** un token interno válido de un servicio no habilitado se presenta en un endpoint interno de otro servicio
- **THEN** se responde 403 sin ejecutar la operación

#### Scenario: S49 Token interno en ruta de usuario
- **WHEN** se presenta un token interno `aud=ticketera-internal` en un endpoint que exige autenticación de usuario
- **THEN** se responde 401 sin autenticar a un usuario

#### Scenario: Disponibilidad pública
- **WHEN** se consulta `GET /v1/events/{id}/availability` sin credenciales o con un bearer interno
- **THEN** Sales conserva el comportamiento público y no responde 401 solo por la presencia de ese bearer

#### Scenario: S50 Token interno expirado o inválido
- **WHEN** el token interno está expirado, tiene firma inválida, `kid` desconocido o audiencia incorrecta
- **THEN** se responde 401 sin ejecutar la operación

#### Scenario: S51 JWKS o configuración no disponible
- **WHEN** el consumidor no dispone de JWKS ni de configuración para validar y no tiene una clave en caché utilizable
- **THEN** se responde 503 fail-closed sin ejecutar la operación ni mutar datos

### Requirement: ID-AUTH-14 Adquirir, cachear y renovar tokens internos en los clientes
Event y Sales SHALL obtener su token con credenciales propias y reutilizarlo desde caché hasta un margen antes de `exp` (30 s propuesto). La renovación SHALL usar single-flight, timeout de emisión (3 s propuesto) y máximo un reintento ante 401 por token vencido. El token y las credenciales no SHALL persistirse ni registrarse. Ante Identity no disponible, SHALL fallar cerrada con 503 sin mutación. Fuera del entorno local aislado SHALL usarse HTTPS/TLS.

#### Scenario: S52 Reutilización de token en caché
- **WHEN** un servicio necesita una llamada interna y su token cacheado sigue vigente fuera del margen de renovación
- **THEN** reutiliza el token sin invocar la emisión en Identity

#### Scenario: S53 Renovación antes del vencimiento
- **WHEN** el token cacheado entra en el margen previo a `exp`
- **THEN** el servicio solicita un token nuevo antes de usarlo

#### Scenario: S54 Renovación concurrente controlada
- **WHEN** varias solicitudes necesitan renovar el token al mismo tiempo
- **THEN** se realiza una única emisión efectiva y las solicitudes reutilizan el resultado

#### Scenario: S55 Identity no disponible o timeout
- **WHEN** Identity no responde o supera el timeout de emisión
- **THEN** la operación dependiente responde 503 fail-closed sin mutar datos

#### Scenario: S56 Reintento único ante token vencido
- **WHEN** el consumidor recibe 401 por un token cacheado vencido
- **THEN** renueva una sola vez y reintenta; si la renovación falla, responde 503 sin mutación

#### Scenario: S57 Transporte seguro fuera del entorno local
- **WHEN** la emisión o el consumo interno ocurre fuera del entorno local aislado
- **THEN** la comunicación utiliza HTTPS/TLS y no transporta credenciales en texto plano
