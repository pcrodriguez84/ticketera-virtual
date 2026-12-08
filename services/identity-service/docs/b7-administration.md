# B7 — Administración de roles (implementado, validado y especificación archivada)

## Estado actual — consolidación y archivado 2026-12-08

La implementación B7 corresponde al commit publicado
`9358598e6cbcf3856064e7b16c47db03e3869c89`. El **COMMIT 1 local** de cierre B6
R-01/R-04 ya realizado es `fd3d75c565ebf361c30136541056bac98d98f404`.
Este BUILD B solo consolida/archiva B7 y actualiza documentación: el **COMMIT 2
todavía no se ejecutó**, no hay staging ni PUSH.

El 2026-12-08 se ejecutó OpenSpec **2.0.0**, mediante la operación oficial
`openspec archive identity-admin-role-management --yes --json`, sin sync previo:

- Change archivado: [2026-12-08-identity-admin-role-management](../../../openspec/changes/archive/2026-12-08-identity-admin-role-management/).
- Spec principal creada: [identity-role-administration/spec.md](../../../openspec/specs/identity-role-administration/spec.md).
- Capacidad: **identity-role-administration**, **11 requisitos y 42 escenarios**.
- **14/14 tareas completas**, conservadas en el tasks.md archivado.
- Consolidación: once requisitos añadidos, cero modificados/eliminados/renombrados.
- Equivalencia normativa exacta: Purpose y cuerpos de requisitos/escenarios
  conservados; solo cambia la estructura delta a formato de spec principal.
- B7 ya no aparece entre los changes activos; no se altera etapa-1-core-ticketera.

### Integridad y validaciones del archivado

Los cinco artefactos se movieron íntegros, sin editar su redacción original. SHA256
idénticos antes/después:

| Artefacto relativo al change | SHA256 |
| --- | --- |
| .openspec.yaml | `c9658ff01ea200222055d94243e573d3c74ea9e8b35ad3ebedd3d4b8bf61e7b5` |
| proposal.md | `8974b1ba286601fc63769ee9b7fc702304bbfd76b1a7404d23aadad65a043512` |
| design.md | `44797ee97b6f3ae1cc6827e16ff2bb7ff8ca259b443ece13de24758826b94f0e` |
| tasks.md | `ec20079cd7b344bd86e7e03cf45464eddaea14bfba5e798759143b32db749f5d` |
| specs/identity-role-administration/spec.md | `a264b7a73140c2618ffe223510c66c6175c8ed1d8b703d23f78f822d62135082` |

`openspec validate identity-role-administration --type spec --strict`: correcto.
`openspec validate --archived --strict`: **1 passed, 0 failed**. El contenido de
la spec principal coincide exactamente con la previsualización validada. No se
modificaron código, contratos compartidos, Docker/Compose, migraciones ni otras
capacidades. El HEAD sigue en COMMIT 1; los cambios quedan para revisión del commit 2.
También pasaron git diff --check y la revisión de whitespace de archivos nuevos.
El hash agregado de los otros **236 archivos protegidos** coincide con el previo;
historial, enlaces locales e inventario verificados, sin patrones de secretos
identificados. Inventario lógico: cinco movimientos íntegros, una spec nueva y
cinco documentos modificados. Sin staging, Git los muestra como cinco bajas,
seis nuevos sin seguimiento y cinco modificaciones: **16 rutas**, no cambios extra.

La evidencia histórica B7 permanece en **1117 offline y 20 reales en 34,96 s**.
El cierre posterior R-01/R-04 se acredita por separado en
[b6-coordinator-review.md](b6-coordinator-review.md): 1219 offline, 24 negativos de
setup y 20 PostgreSQL/HTTP en 24,68 s. No se atribuyen esas ejecuciones al archivado.
Se mantienen los límites documentados de R-04 y del runtime B3.

## Estado y alcance del BUILD original (histórico)

Los apartados siguientes preservan decisiones, fallos, evidencias y propuesta de
commit originales. Sus referencias a pendientes, change activo o revisión previa
describen aquella etapa; el estado actual y las rutas están registrados arriba.

Base: feature/identity-service, HEAD cefde945d7f3ba01bbb85b2721200bcbfa8c0368.
El responsable aprobó el contrato B7 y este BUILD funcional. Los seis archivos
contractuales previos se conservaron; el change compartido no se edita ni archiva.
Implementación y validación B7 completadas: **1117 pruebas offline** y **20 casos
PostgreSQL/HTTP reales**, registrados por separado. OpenSpec: **14/14 tareas**.
Pendiente de revisión y autorización explícita del commit único.
Las 949 pruebas offline y 10 reales B6 son evidencia histórica, no resultados B7.
R-01 (negativos reales del coordinador) y R-04 (errores dobles en finally) siguen
fuera de alcance y pendientes.

### Tercera integración real B7 — satisfactoria (evidencia vigente)

Evidencia aportada por el usuario, registrada el 2026-12-08; ejecución en Docker
Desktop con PostgreSQL **17**, no ejecutada desde OpenCode:

- Imagen Identity: `sha256:690dff4d0f9923d7899e8c605cb0745830afca9ea357800ffeb006cb48539b10`.
- Proyecto descartable: `identity-b6-187aefdfc1e9476b9bfba0b1a660bd14`.
- Resultado: **20 passed in 34.96s**, cero fallos y cero errores.
- Prepare, PostgreSQL e Identity saludables; setup finalizó correctamente.
- Docker Compose informó eliminación de **cinco contenedores, cuatro volúmenes
  y la red aislada**. No se observan errores en el resultado compartido.

Los veinte casos incluyen diez del baseline adaptado y diez B7, con bootstrap,
HTTP, invariantes, concurrencia y rollback. Esta ejecución respalda el cierre de
**5.1, 8.1 y 10.2**, sin convertir los dobles offline en evidencia PostgreSQL ni
atribuir ejecución de escenarios adicionales al resumen recibido. Las corridas
fallidas siguientes se conservan como historial. Ver `b7-precommit-review.md`
para inventario completo, revisión de alcance y propuesta de commit.

### Primera integración real B7 — fallida, causa original pendiente

El usuario informó PostgreSQL 17.12, imagen identity-b6:local con código B7,
setup/health correctos y cleanup satisfactorio. Resultado: **20 recopilados,
11 passed, 2 failed, 7 errors**. Aprobaron los diez casos heredados/adaptados B6;
fallaron los dos de bootstrap inicial/concurrente y siete casos no superaron
la fixture administrator. No se proporcionaron traceback, RUN_ID o ID de imagen
de esa corrida; no se inventan ni se identifica por certeza el paso interno.

La dependencia de esos siete casos respecto de la fixture es comprobable en el
código, pero no prueba que fueran fallos independientes de HTTP, invariantes o
concurrencia. El resumen tampoco identifica qué aserción del primer caso falló.
Credencial, nombre de rol, URL y DCL son coherentes por inspección; sus valores y
ACL efectivos de aquella corrida no se pueden comprobar desde OpenCode.

Se preparó diagnóstico seguro de etapas, checks internos/estados, SQLSTATE y
ubicaciones de código, sin texto de excepción ni valores. No se alteraron permisos,
SQL de privilegios, claves de bloqueo, aislamiento o reglas de negocio por ensayo.
El negativo de cuenta aplicación ahora exige primero un bootstrap positivo y
rechazo por permisos de escritura de users: un INTERNAL_ERROR genérico ya no
cuenta como evidencia. Si persiste el fallo inicial, el reparto FAILED/ERROR puede
cambiar al eliminar esa falsa aprobación, sin demostrar por sí solo otra causa.

El análisis posterior y la corrección de rowcount se documentan al final. Ver
**b7-integration-diagnostics.md** para la
reconstrucción y ejecución diagnóstica opt-in con nuevo RUN_ID. El comando normal
de integration/compose.yaml y las guardas/cleanup no se modifican en esta corrección.

## API y autorización

| Operación | Ruta | Respuesta |
| --- | --- | --- |
| GET | /v1/admin/users/{userId}/roles | 200 UserRoles |
| PUT | /v1/admin/users/{userId}/roles/{role} | 200 UserRoles, incluso duplicado |
| DELETE | /v1/admin/users/{userId}/roles/{role} | 200 UserRoles, incluso rol ausente |

Sin requestBody. UserRoles contiene solo userId UUID y roles no vacíos, únicos y
ordenados ADMIN, CUSTOMER, EVENT_OWNER. Solo cambia la asignación solicitada;
email normalizado, contraseña, hash, nombre, UUID y fecha no se editan.
Registro sigue siendo CUSTOMER. ADMIN no implica EVENT_OWNER o CUSTOMER.

Precedencia (también con destino inválido):

1. JWT RS256 y actor existente: 401 UNAUTHORIZED.
2. ADMIN tanto en claims como en PostgreSQL: 403 FORBIDDEN.
3. Validar UUID/role: 422 VALIDATION_ERROR; destino válido inexistente: 404 USER_NOT_FOUND.
4. No-op si ya está asignado (PUT) o ausente (DELETE).
5. Revocar último ADMIN global: 409 LAST_ADMIN_REQUIRED, incluso si es el último rol.
6. Revocar último rol en otro caso: 409 USER_REQUIRES_ROLE.
7. Fallos técnicos: 500 INTERNAL_ERROR sanitizado, no convertidos en denegación.

La ruta recibe strings de path sin validación anticipada de UUID/enum; el caso de
uso valida después de comprobar al actor. OpenAPI generado sigue describiendo
UUID/enum, errores y correlación. Se reutilizan autenticación y ErrorResponse.
No se acepta actorId del cliente. La consulta usa la autorización al momento de
leer; no cancela retroactivamente una lectura ya autorizada.

## Transacción, invariantes y concurrencia

RoleAdministration y BootstrapAdmin abren una UoW explícita. Antes de consultas
de negocio se adquiere conexión READ COMMITTED, se verifica ese aislamiento y,
para mutaciones/CLI, se ejecuta pg_catalog.pg_advisory_xact_lock con **(71401, 7)**.
Es la constante ROLE_LOCK_KEY de admin_policy.py, idéntica en todos los caminos,
no derivada de datos ni configurable por request. Las lecturas vigentes y conteos
ocurren en sentencias posteriores al bloqueo; no se reutiliza snapshot/estado ORM
de una consulta previa. No se utilizan bloqueos de fila que requieran UPDATE.

Se hace INSERT o DELETE de una fila, nunca reemplazo de todos los roles. La PK
compuesta y CHECK conservan integridad. Las reglas de mínimo rol/ADMIN dependen
de escritores que siguen el protocolo; SQL externo privilegiado puede saltarlas.
Commit/rollback libera el bloqueo; no hay unlock de sesión ni mutex de proceso.
Errores después de intentar commit o fallos de limpieza inciertos se auditan como
UNKNOWN; no se afirma rollback confirmado ni se reejecuta SQL automáticamente.

## Permisos mínimos y bootstrap

| Cuenta PostgreSQL | Permitido | Prohibido |
| --- | --- | --- |
| Aplicación | SELECT/INSERT users y user_roles; DELETE solo user_roles | UPDATE, DELETE users, TRUNCATE, DDL, datos de otros esquemas |
| Bootstrap independiente | LOGIN, CONNECT, USAGE identity; SELECT users/user_roles, INSERT user_roles | INSERT users, UPDATE, DELETE, ownership, TEMP, CREATE, membresías y privilegios ajenos |
| Testing descartable | Inspección/preparación de datos sintéticos y observación de señuelos | No es credencial operativa de la aplicación ni de migración |

No hay nuevas tablas ni migraciones. El aprovisionamiento DCL pertenece a la
fixture descartable validada; **no se aplicó ningún GRANT en una base compartida**.
El operador de despliegue debe revisar/aplicar esos permisos por separado.
El control B6 que rechazaba DELETE user_roles se sustituye explícitamente por
DELETE positivo controlado con rollback. Los otros 17 negativos se conservan.
La aplicación no recibe credenciales CLI y no monta su secreto en Compose.

CLI instalada con el paquete app*:

```text
python -m app.cli.bootstrap_admin <UUID-del-usuario-existente>
```

Precondiciones operativas: usuario registrado por la vía pública, UUID verificado
por el operador, cuenta bootstrap limitada e independiente y destino autorizado.
Configurar externamente, sin versionar ni imprimir:

- IDENTITY_SERVICE_BOOTSTRAP_DATABASE_URL (SecretStr, host/puerto/base/credencial explícitos).
- IDENTITY_SERVICE_BOOTSTRAP_OPERATOR_ID (UUID operativo, no autorización por sí solo).

No hay .env automático ni fallback a aplicación/migraciones. Argumentos adicionales,
DSN o valores inválidos no se reflejan en stdout. El servidor comprueba permisos
efectivos antes de leer el destino, incluido SELECT de tabla/columna sobre datos
de otros esquemas (sin confundir catálogos del sistema con datos de negocio).
Una cuenta normal de aplicación falla por
INSERT users, y el migrador falla por ownership/CREATE. Se rechazan NULL, missing
y tipos inesperados. Se conservan restricciones PG*, logging privado y URL estricta.
La CLI no necesita JWT, claves privadas ni una cuenta ADMIN inicial.

Con el bloqueo común: usuario inexistente -> USER_NOT_FOUND; destino ya ADMIN ->
NO_CHANGE; sin ADMIN global -> agrega ADMIN preservando roles; existe ADMIN y
destino no es ADMIN -> BOOTSTRAP_ALREADY_INITIALIZED. Dos destinos concurrentes
no pueden inicializarse ambos. No se guarda una identidad histórica del primer
administrador: el no-op depende del estado actual y no concede privilegios.
No se crean usuarios, passwords predeterminados o endpoints de bootstrap.

Salida JSON final {code}, exit 0 APPLIED/NO_CHANGE; exit 1 VALIDATION_ERROR,
USER_NOT_FOUND, BOOTSTRAP_ALREADY_INITIALIZED o INTERNAL_ERROR. Puede haber antes
un evento JSON de auditoría. Custodiar y retirar la credencial operativa del
entorno una vez usada; no suministrarla como argumento de Python o Docker ni
publicar dumps de configuración. La CLI no se ejecutó aquí contra ninguna DB.

## Auditoría y tokens

JsonAudit escribe JSON a stdout directamente, independiente del nivel del logger
HTTP. Campos: timestamp UTC, actorId, actorType, targetUserId, action, role, result,
correlationId y operationId. El identificador de operación es UUID de intento,
no el operationId estático de OpenAPI ni una clave de idempotencia.
GET usa role null; un destino no validado usa targetUserId null. Un Bearer no
verificado solo produce el logging HTTP existente, sin identidad inventada.
CLI utiliza actorType OPERATOR y UUID operativo validado.

Acciones ROLE_READ/ROLE_ASSIGN/ROLE_REVOKE/ADMIN_BOOTSTRAP; resultados
READ/APPLIED/NO_CHANGE/DENIED/CONFLICT/VALIDATION_ERROR/ERROR/UNKNOWN. Éxitos y
no-ops se emiten después de commit y limpieza de UoW; denegaciones/conflictos al
terminar su transacción. El sink no refleja texto arbitrario ni passwords,
hashes, JWT, claves o DSN. Un fallo de stdout no cambia el commit ni reintenta SQL.
**No es auditoría durable ni atómica con PostgreSQL; eventos pueden perderse.**

TokenService permanece intacto: RS256, kid, JWKS, iss/aud/sub/roles/iat/exp, TTL
predeterminado 900 s y tolerancia Identity 30 s. Nuevo login refleja roles actuales;
token anterior conserva claims. /me lee datos actuales. Un ADMIN revocado queda
bloqueado en administración Identity; un recién promovido necesita nuevo login.
Event/Sales verifican localmente con sus propias tolerancias: no hay blacklist,
refresh, introspección ni revocación inmediata global. El verificador Event offline
existente se conserva; no se atribuye integración HTTP/cache entre servicios.

## Procedimiento Docker Desktop (por el usuario; conservar para futuras corridas)

No ejecutar sobre la DB persistente raíz. Se reutilizan exclusivamente los cinco
servicios y cuatro mounts tmpfs del procedimiento B6, sin servicios nuevos.
Se conservan el prefijo identity-b6, las variables IDENTITY_B6_* y el inspector
porque son identificadores de aislamiento, no una declaración de evidencia B6.

Desde PowerShell en services/identity-service:

```powershell
$ErrorActionPreference = 'Stop'
$env:IDENTITY_B6_IMAGE = 'identity-b6:local'
$env:IDENTITY_B6_POSTGRES_IMAGE = 'postgres:17'
# Ejecutar primero las inspecciones de imagen/plataforma del bloque A de b6-integration.md.
# Construir con el Dockerfile actual; para CA corporativa usar el secret del bloque B.
docker build --pull=false --platform linux/amd64 --progress=plain -t $env:IDENTITY_B6_IMAGE -f Dockerfile .
if ($LASTEXITCODE -ne 0) { throw 'Fallo build; no continuar' }
$B6ImageId = docker image inspect $env:IDENTITY_B6_IMAGE --format '{{.Id}}'
if ($LASTEXITCODE -ne 0) { throw 'Fallo inspeccion de imagen B7' }
$env:IDENTITY_B6_RUN_ID = [guid]::NewGuid().ToString('N')
$env:IDENTITY_B6_PROJECT = "identity-b6-$($env:IDENTITY_B6_RUN_ID)"
$ComposeArgs = @('--env-file', 'integration/compose.env', '-f', 'integration/compose.yaml', '-p', $env:IDENTITY_B6_PROJECT)
```

Continuar con los bloques C/D de b6-integration.md, **completos**, incluyendo
preflight de colisiones, creación detenida, inspección de mounts/red/IDs/permisos,
arranque de Identity y tests, catch sanitizado y finally de limpieza. No copiar
solo un comando up omitiendo las guardas. Los comandos centrales ya preparados son:

```powershell
docker compose @ComposeArgs create --no-build --pull never
# Inspecciones obligatorias antes del arranque, dentro del try/finally del bloque D.
docker compose @ComposeArgs up -d --no-recreate --no-build --pull never --wait --wait-timeout 180 identity
docker compose @ComposeArgs up --no-deps --no-recreate --no-build --pull never --abort-on-container-exit --exit-code-from tests tests
# El finally documentado ejecuta down --volumes y comprueba cero recursos propios restantes.
```

Compose incluye ahora administration_cases.py además de los tres módulos B6.
Prepare genera una credencial CLI distinta dentro de TESTING/bootstrap.json;
solo setup/tests la montan. Setup prepara esa cuenta sin modificar el migrador;
tests invoca la CLI real en un subproceso con variables de entorno, no secretos
por argv. Sin claves privadas JWT ni credencial administrativa PostgreSQL en tests.

La fixture B7 restaura CUSTOMER antes de quitar ADMIN en usuarios sintéticos para
aislar los escenarios de conteo cero. Es preparación de fixture, no una operación
de API aprobada ni una garantía de invariantes ante SQL externo. Se ejecuta solo
después de acreditar el run B6 descartable. La batería no usa TestClient ni dobles
de PostgreSQL; el rollback induce un CHECK real mediante un evento local de SQL.
Registrar versión de PostgreSQL, fuente/diff, IDs, totales reales y cleanup.
La colección actual contiene 20 casos (10 del baseline adaptado y 10 B7). El
resultado satisfactorio fue aportado por el usuario en la tercera corrida: 20 passed.

## Trazabilidad

| Requisito / escenarios | Evidencia offline | Casos reales de la batería aprobada |
| --- | --- | --- |
| B7-AUTH A01–A04 | test_administration: precedencia, actor revocado/borrado/promovido | role_http_identity_jwt_and_precedence |
| B7-ORDER P01–P05 | matriz GET/PUT/DELETE, errores técnicos y correlación | precedencia HTTP con DB real |
| B7-READ Q01–Q02 | respuesta exacta, ADMIN sin jerarquía | consulta de roles HTTP |
| B7-GRANT G01–G03 | CRUD/no-op/identidad estable | CRUD y duplicate concurrente |
| B7-REVOKE R01–R05 | último rol/ADMIN, prioridad, autosupresión | both_invariants y concurrencia self/cross |
| B7-INVARIANTS I01–I02 | dominio/registro B5 conservados y pruebas de roles | snapshot de users antes/después |
| B7-CONCURRENCY C01–C05 | carreras de memoria (no prueba de PG), SQL/aislamiento/rollback | cuatro carreras TCP y CHECK real |
| B7-BOOTSTRAP B01–B06 | casos de uso, CLI/configuración/salida/privilegios simulados | CLI primera/repetida/rechazada/concurrente |
| B7-JWT J01–J03 | login real RS256 en proceso, token previo intacto, /me; test Event previo | login/JWKS HTTP, roles nuevos/viejos |
| B7-AUDIT U01–U05 | JSON completo, sanitización, UNKNOWN y fallos de sink | aserciones de eventos CLI y ERROR en rollback; no se aportó un archivo integral de logs API |
| B7-ISOLATION D01–D02 | guardas de cuenta CLI y compilación SQL; fixture revisada | DELETE limitado positivo y restantes negativos |

Los nombres de casos reales omiten el prefijo test_. Las pruebas sintéticas de
ACL/filas verifican flujo, no semántica PostgreSQL. La tercera corrida acredita
los casos reales de esta batería; la matriz relaciona escenarios con cobertura
combinada, no afirma que cada escenario offline tenga una prueba real individual.
No hacer COMMIT ni PUSH antes de la revisión autorizada.

## Resultados offline del BUILD funcional inicial (históricos)

| Control ejecutado | Resultado |
| --- | --- |
| pytest ordinario completo final | **1083 passed**, sin fallos ni skips, 234,44 s |
| Advertencias | Una deprecación preexistente Starlette/httpx |
| Ruff check | Correcto |
| Ruff format --check | **94 archivos conformes** |
| pip check | No broken requirements found |
| bash -n integration/run_compose.sh | Correcto |
| Colección explícita de los cuatro módulos reales | **20 casos**, sin ejecución |
| OpenSpec strict | Correcto |
| YAML/OpenAPI y compatibilidad | 51 referencias locales, tres operaciones implementadas equivalentes y cuatro operaciones/seis esquemas previos intactos |

Comandos desde services/identity-service:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python -B -m pytest -p no:cacheprovider
.venv/bin/ruff check --no-cache .
.venv/bin/ruff format --check --no-cache .
.venv/bin/python -m pip check
PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python -B -m pytest -p no:cacheprovider --collect-only integration/persistence_cases.py integration/authentication_cases.py integration/functional_cases.py integration/administration_cases.py
bash -n integration/run_compose.sh
```

Desde la raíz: `openspec validate identity-admin-role-management --strict` y
`git diff --check`. La comparación contractual usa el parser YAML existente de
OpenSpec y OpenAPI generado, sin instalar dependencias. Los tests nuevos prueban
reglas/API/RSA y flujo con memoria/dobles SQL; no sustituyen los 20 casos reales.
La prueba de rutas A se amplió aditivamente; se corrigió el orden de roles del doble
para representar al repositorio real. La nueva ejecución completa pasó después
de esos ajustes. Una pasada intermedia tuvo 1078 aprobadas; después se añadieron
cinco regresiones para la prohibición de lecturas ajenas de la cuenta bootstrap
y se repitió la suite completa. No se ejecutaron Docker, PostgreSQL/HTTP TCP ni CLI real contra
una DB desde OpenCode. No se atribuyen a B7 los 10 passed históricos B6.

## Validación de la corrección diagnóstica (anterior a preserve_rowcount)

- **1101 passed** offline, sin fallos ni skips, una advertencia histórica
  Starlette/httpx; 416,16 s. Los 18 casos nuevos son regresiones de diagnóstico y
  de falsa aprobación, no simulaciones presentadas como ACL reales.
- Focalizadas B7/CLI/almacenamiento/diagnóstico: **152 passed**.
- Ruff check correcto; Ruff format --check: **99 archivos conformes**; pip check
  sin dependencias rotas; sintaxis Bash y git diff --check correctos.
- OpenSpec strict correcto; YAML/OpenAPI tipado, ocho ejemplos, 51 refs y tres
  operaciones implementadas equivalentes; cuatro operaciones/seis esquemas
  anteriores intactos. El override documental parsea como YAML y modifica solo
  command de tests.
- Plugin opt-in + colección: 20 casos, sin ejecución real desde OpenCode. No hay
  pwsh/parser PowerShell en este entorno; el procedimiento se revisó estáticamente
  y conserva las guardas del flujo previo, no se declara validación Docker/Compose.

En esa etapa, la integración B7 seguía fallida/no aprobada. Se
reabre 5.1 y quedan pendientes 8.1/10.2 hasta obtener diagnóstico y nueva ejecución
satisfactoria. No se retiraron checks, cambiaron ACL ni alteraron mínimo de roles,
doble ADMIN o bloqueo; el fallo original no se atribuye a una causa sin evidencia.

## Corrección aprobada de rowcount — validación offline vigente

La segunda corrida del usuario sobre PostgreSQL 17.12 terminó con **10 passed,
3 failed, 7 errors**, cleanup correcto. La traza segura muestra
`BOOTSTRAP_EXECUTION`, `PersistenceError`, SQLSTATE null y `_change_role():99`:
`execute()` retornó y se rechazó `result.rowcount != 1`, no fue la captura de una
excepción SQL. El bootstrap había superado la preparación, política y lecturas.
No se recibió el valor exacto del contador ni las versiones de la imagen fallida.

SQLAlchemy puede cerrar un cursor INSERT sin RETURNING antes de consultar su
contador; psycopg reinicia ese contador al cerrar. Se aplica
`statement.execution_options(preserve_rowcount=True)` antes de ejecutar, para
memoizarlo antes del cierre. Se conserva estrictamente el rechazo de todo contador
distinto de uno y `synchronize_session=False` del DELETE. La dependencia mínima
es ahora `sqlalchemy>=2.0.28,<3.0`, primera versión con esta opción.

`tests/infrastructure/test_role_rowcount.py`: **16 passed**. Procesamiento real de
resultados SQLAlchemy con SQLite en memoria y cursor sintético que reinicia el
contador a -1 al cerrar: control sin preservación, INSERT/DELETE preservados,
opciones acumuladas, rechazo de 0/2/-1/None con rollback y bootstrap APPLIED seguido
de NO_CHANGE sin otro INSERT. Ante contador inválido no se hace commit ni se emite
éxito. Este adaptador no verifica ACL, bloqueos o concurrencia PostgreSQL.

Suite completa: **1117 passed**, sin fallos ni skips, una advertencia histórica
Starlette/httpx, **410,03 s**. Ruff check correcto; formato: **100 archivos**;
pip check correcto. OpenSpec strict correcto; OpenAPI tipado, **51 refs** resueltas,
contratos de respuesta/security de las tres operaciones administrativas equivalentes
y operaciones/esquemas previos intactos. El YAML contractual no se modificó en esta
corrección. Versiones locales: SQLAlchemy 2.1.9 y psycopg 3.3.9.

En esa etapa quedaba pendiente reconstruir la imagen y repetir los 20 casos con
nuevo RUN_ID; 5.1, 8.1 y 10.2 continuaban abiertas. La tercera integración real
registrada al inicio satisface ese pendiente; la evidencia offline por sí sola no
lo cerraba. R-01/R-04 de B6 no se resolvieron con esta ejecución.
