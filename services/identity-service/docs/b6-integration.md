# B6 — Integración operativa y consolidación de evidencias

## Cierre vigente de R-01/R-04 — segunda integración real satisfactoria

El usuario aprobó formalizar el cierre de ambos pendientes sobre el BUILD
correctivo basado en 9358598. **R-01 y R-04 quedan cerrados dentro del alcance
acordado**, conservando los registros históricos siguientes.

| Evidencia aportada por el usuario | Resultado |
| --- | --- |
| Entorno | PostgreSQL 17 y Docker Desktop |
| Proyecto descartable | `identity-b6-393928a59df34f1390a7e77ad15da11f` |
| RUN_ID | `393928a59df34f1390a7e77ad15da11f` |
| Imagen Identity | `sha256:fd4b9b632a7adb31a5c99bf7b645311d0ab07f7f7eb2978b7e99391469c6f01e` |
| Prepare / PostgreSQL / Identity | healthy |
| Setup | Completado satisfactoriamente |
| R-01 | 24/24 R01_CASE_PASSED; R01_SECURITY_PASSED |
| Controles adicionales de setup | Cuatro positivos iniciales, 24 restauraciones y comprobación final satisfactorios |
| PostgreSQL/HTTP | **20 passed in 24.68s**, tests exit code 0 |
| Cleanup | Cinco contenedores, cuatro volúmenes y red aislada eliminados satisfactoriamente |

**1219 passed offline** y **118 passed focalizadas** son los resultados aprobados
del BUILD correctivo, con Ruff, formato, pip check y OpenSpec strict correctos;
no se ejecutaron otra vez durante este cierre documental. Los **24 negativos de
setup no son tests pytest** ni forman parte de los veinte casos PostgreSQL/HTTP.

R-01 se cierra por la ejecución real de la matriz aprobada y sus controles de
rechazo/restauración. R-04 se cierra por las regresiones offline de fallos dobles
(identidad/tipo del principal, limpieza independiente y diagnóstico sanitizado)
más el flujo normal real de permisos/comparación de señuelos satisfactorio. No se
indujeron ni se afirman fallos dobles espontáneos en PostgreSQL; tampoco se declara
ejecutada toda la matriz histórica B3. PROVENANCE_UNAVAILABLE y CLEANUP_FAILED no
se modifican ni se presentan como pendientes adicionales resueltos.

La primera ejecución R-01/R-04 falló con baseline/BASELINE; se conservan imagen,
proyecto, análisis y corrección de ACL en **b6-coordinator-review.md**. La segunda
corrida valida el BUILD corregido, no demuestra retrospectivamente cuál fue la
primera instrucción fallida. OpenCode no ejecutó ni inspeccionó Docker/PostgreSQL:
la evidencia operativa y cleanup fueron aportados por el usuario.

Este cierre no amplía contratos JWT/OpenAPI ni garantías de consumidores, no
modifica código y no sincroniza/archiva B7. Commit 1 pendiente de revisión y
autorización; el archivado B7 sigue separado. El estado de cierre anterior
prevalece sobre referencias históricas a R-01/R-04 abiertos.

## BUILD posterior R-01/R-04 — preparación previa al cierre (histórico)

Sobre el commit B7 publicado 9358598 se implementaron 24 negativos específicos del
coordinador dentro de setup, controles positivos de los cuatro dispatches y
restauración por caso, antes de aprovisionar aplicación/testing. También se corrigió
el fallo doble de finally en la comparación de señuelos y, confirmado el mismo
patrón, en la restauración de autogeneración. No cambia la prioridad CLEANUP_FAILED
del runtime B3, sus guardas de procedencia, el coordinador productivo ni las
migraciones históricas. Ver **b6-coordinator-review.md** para matriz y ejecución.

Validación nueva: **1170 passed offline**, una advertencia histórica Starlette/httpx,
301,31 s; Ruff check/formato (105 archivos) y pip check correctos. OpenSpec B7 strict
correcto; se conserva 14/14 sin sync/archive. Los 10 casos B6 y 20 casos B7 reales
de las secciones siguientes son antecedentes, no ejecución del nuevo BUILD.
**R-01 y R-04 permanecen abiertos** hasta obtener evidencia suficiente de la nueva
corrida descartable del usuario. No se ejecutó Docker/PostgreSQL desde OpenCode.

## Baseline B6 original — aprobado con pendientes (histórico)

Desde aquí se conserva el registro original B6: expresiones como "vigente" o
"permanece abierto" describen aquella etapa. El cierre posterior está arriba y
no altera los diez resultados reales, permisos o límites históricos de B6.

El baseline operativo de Identity Service B6 fue validado por el usuario mediante
Docker Desktop. Se aprueba con pendientes: **no está completamente validada la
matriz de seguridad del coordinador**. Esta sección prevalece sobre los estados
de preparación y los pendientes históricos de los intentos anteriores.

### Ejecución real confirmada por el usuario

| Evidencia | Resultado |
| --- | --- |
| Rama / HEAD base | feature/identity-service / 73409e2 |
| Código probado | Cambios B6 posteriores al respaldo, todavía sin commit |
| Proyecto descartable | `identity-b6-33047b1590514e66bf18ed971e62bad5` |
| Imagen utilizada (ID comunicado) | `sha256:e5c6a29b31d61a2c86d17b67fe6d0f2c657325b43fbbd63a71ec029e52cda0c0` |
| prepare | healthy |
| PostgreSQL | 17.12, healthy |
| setup | Completado correctamente |
| identity | healthy |
| tests | exit code 0 |
| persistence_cases.py | 5 passed |
| authentication_cases.py | 1 passed |
| functional_cases.py | 4 passed |
| Total PostgreSQL/HTTP | **10 passed in 3.00s** |
| Limpieza | Cinco contenedores, cuatro volúmenes y una red aislada eliminados |

Procedencia: resultado confirmado por el usuario en la conversación de cierre;
OpenCode no ejecutó ni inspeccionó Docker. No se adjuntaron aquí logs completos,
fecha/hora de la corrida, listado final de dependencias de la imagen ni valores
del JSON de metadatos. No se reconstruyen ni inventan esos datos. El ID identifica
la imagen comunicada; no es un digest de distribución remoto ni una prueba por
sí solo del contenido de su fuente. 73409e2 es la base, no contiene estas
correcciones sin confirmar. Conservar la salida sanitizada original si está
disponible y vincular este registro al futuro commit consolidado.

### Cobertura PostgreSQL/HTTP real de los diez casos

| Archivo / caso | Evidencia que exige el caso aprobado |
| --- | --- |
| persistence: repository_round_trip_roles_and_email | Persistencia UUID/email/roles/fecha y búsqueda normalizada; ADMIN y combinaciones explícitas sin jerarquía |
| persistence: role_failure_rolls_back_user_on_fresh_connection | CHECK de rol inválido y ausencia de usuario parcial desde otra unidad de trabajo |
| persistence: registration_hash_and_uniqueness | CUSTOMER, hash persistido verificable y conflicto de email equivalente |
| persistence: concurrent_normalized_email_has_one_winner | Dos creaciones concurrentes: un éxito y un conflicto |
| persistence: registration_http_contract_with_postgres | HTTP 201/409 y correspondencia del usuario con PostgreSQL |
| authentication: postgresql_credentials_login_and_current_profile | Credenciales, login HTTP, perfil actualizado y 401 tras eliminar usuario |
| functional: application_sql_permissions_and_decoy_isolation | SELECT/INSERT propios, 18 operaciones negativas 42501 y comparación de señuelos antes/después del caso |
| functional: catalog_permissions_and_real_constraints | Catálogo/tipos/permisos y fallos de PK/UNIQUE/FK/CHECK/NOT NULL, SQLSTATE 23505/23503/23514/23502 |
| functional: http_end_to_end | Health, registro, hash, login, JWT RS256 verificado con JWKS HTTP, perfil, 401/409/422 y correlación |
| functional: http_concurrent_normalized_email | HTTP concurrente 201/409, una cuenta y un rol CUSTOMER |

Los nombres de la tabla omiten el prefijo test_. Los diez casos no equivalen a
diez aserciones: varios agrupan verificaciones. Las 18 operaciones negativas usan
la cuenta de **aplicación**, no un migrador deliberadamente sobreprivilegiado:
seis sobre identity (UPDATE/DELETE de usuarios y roles, TRUNCATE, CREATE TABLE) y
seis en cada señuelo events/sales (SELECT de probe y alembic_version, INSERT,
UPDATE, DELETE y CREATE TABLE). Cada intento tiene su propia transacción con
rollback. La comparación acredita los metadatos/datos consultados en ese caso,
no una auditoría exhaustiva de toda la ejecución.

Setup exige upgrade/current/check/upgrade, catálogo/revisión estables, ubicación
de identity.alembic_version, tablas propias, propietarios, vínculos TOAST e índices
y ausencia de relaciones propias ajenas no justificadas antes de dar paso a la
API. Su éxito respalda ese baseline conforme al código actual; no se atribuyen
valores exactos a líneas de metadatos no aportadas. El nuevo éxito no identifica
retrospectivamente los OIDs causantes de fallos de corridas ya eliminadas.

### Evidencia offline y límites de cobertura

Última ejecución offline completa previa a esta consolidación documental:
**949 passed**, sin fallos ni skips, una advertencia Starlette/httpx. Ruff check,
formato (**83 archivos**), pip check y git diff --check correctos. Son resultados
registrados de la corrección TOAST; no una nueva ejecución durante la edición
documental. Los controles repetidos en esta consolidación se registran aparte.

| Nivel | Alcance |
| --- | --- |
| Validado con PostgreSQL real | Los diez casos anteriores y el baseline de setup; permisos negativos de aplicación y almacenamiento propio |
| Validado offline | Regresiones de estructura SQL, diagnóstico sin secretos, NULL/missing/tipos inesperados, bloqueo de Alembic/rollback ante señales simuladas; dominio, API y seguridad JWT de la suite ordinaria |
| Pendiente real del coordinador | Grants indebidos de tabla y columna (INSERT/UPDATE/REFERENCES y MAINTAIN), PUBLIC, membresías/herencia, secuencia ajena sin grants y con USAGE/UPDATE, propiedad ajena real y marcador inválido/ausente/propietario incorrecto |

Los escenarios de integration/test_postgres_privileges.py y la matriz histórica
B3 no forman parte de los diez casos Compose ejecutados. No se declaran
aprobados por existir código o por pasar dobles offline. Tampoco se acreditan
negativos manipulados de vínculos TOAST ni de escrituras no nativas en pg_settings
con una corrida baseline positiva. La PK compuesta de roles está declarada e
inspeccionada, pero un INSERT duplicado concreto de roles no está entre los diez
casos. Conservar estos límites hasta obtener evidencia real específica.

Hallazgos de auditoría que permanecen abiertos: **R-01**, negativos reales del
coordinador, y **R-04**, conservar el error original si también falla la comparación
de señuelos ejecutada en finally. R-04 es una mejora diagnóstica no bloqueante;
no se modifica ese comportamiento en las correcciones finales R-02/R-03.

### Consistencia contractual y coordinación pendiente

B6 no altera las cuatro operaciones ni los DTO/estados del contrato
docs/api/identity-openapi.yaml. Health sigue siendo técnico y no readiness.
JWT/JWKS reales del emisor fueron probados; integración HTTP/cache con Event o
Sales, credenciales internas y provisión privilegiada no quedan aprobadas por B6.

El YAML continúa en 0.1.0-propuesta; no se atribuye ratificación grupal. OpenSpec
authentication/design/tasks conserva casillas pendientes y decisiones de hash,
claims/TTL/claves y /me descritas como no resueltas, aunque B5 documenta decisiones
posteriores y existe implementación. La reconciliación de esas afirmaciones y de
la trazabilidad S01–S36 requiere coordinación y autorización posterior. No se
modifican OpenSpec ni contratos en esta consolidación y no se marca la integración
de servicios ajenos como completada. El almacenamiento TOAST es dependencia
interna de tablas propias, no acceso de negocio a datos ajenos.

### Consolidación para revisión

Se propone un único commit:
`fix(identity): consolidar seguridad de migraciones y validacion operativa B6`.
Debe incluir los cambios B6 acumulados y esta documentación, manteniendo explícito
el estado aprobado con pendientes. No hay autorización de staging, commit o push
en este BUILD. Los negativos pendientes impiden declarar cierre exhaustivo de
seguridad, no impiden respaldar honestamente el baseline validado.

### Controles de esta consolidación documental

- Solo se editaron seis documentos de Identity (incluida la aclaración B5).
- Los hashes Git de contenido de los cinco archivos de código/pruebas pendientes
  coinciden antes y después de esta pasada; se preservan las correcciones B6.
- Ruff check correcto; Ruff format --check: **83 archivos conformes**; pip check
  sin dependencias rotas; git diff --check correcto.
- Comprobación offline de fences Markdown, IDs/resultados del estado vigente y
  búsqueda de patrones de secretos en líneas documentales agregadas: correcta.
  Los IDs de imagen/proyecto son metadatos públicos, no credenciales.
- No se repitió pytest: no cambiaron fuentes/pruebas y no se encontraron tests que
  lean estos documentos. **949 passed** conserva su procedencia anterior.
- No se modificaron Event/Sales, modelos, migraciones históricas, Compose raíz,
  OpenSpec ni contratos. No se ejecutaron Docker, git add, commit o push.

### Correcciones finales de revisión R-02 y R-03

R-02: la prueba de códigos diagnósticos usa once pares literales independientes
del diccionario productivo y exige cardinalidad once. Comprueba los códigos y
failed_checks exactos; una adición, eliminación o sustitución sin actualizar el
contrato de prueba provoca fallo. No cambian OnlineMigrationError ni su política.
R-03: los pendientes de la revisión TLS se identifican localmente como históricos
y enlazan al estado vigente; los comandos operativos permanecen intactos.

Validación nueva de este BUILD: **228 passed** focalizadas y **949 passed** en
suite offline completa (421,39 segundos), sin fallos ni skips; una advertencia
preexistente Starlette/httpx. Ruff check correcto, **83 archivos conformes**,
pip check sin dependencias rotas y git diff --check correcto. Solo se editaron
la prueba indicada y este documento, preservando los demás cambios B6.
Los **10 passed in 3.00s** PostgreSQL/HTTP siguen correspondiendo a la ejecución
Docker anterior del usuario; no se ejecutó una nueva integración. R-01 y R-04
permanecen pendientes. No se realizó staging, commit ni push.

## Historial de preparación y ejecuciones anteriores

Las secciones históricas siguientes conservan evidencias parciales, errores y
pendientes tal como se registraron. No sustituyen el estado vigente anterior.
El procedimiento PowerShell permanece como guía de reproducción; un nuevo run
requiere proyecto propio nuevo y las mismas inspecciones y limpieza.

### Estado inicial de evidencia (histórico)

Base: `feature/identity-service`, HEAD `d9b5ea7269030dadbfa4b544660aadd5ed4f57f7`.
Al iniciar esta revisión había 17 archivos pendientes, 883 pruebas offline y 46
focalizadas aprobadas; nueve casos reales recopilados, aún sin ejecutar.

El usuario verificó desde `C:\Proyectos\Ticketera\ticketera-virtual`:

- Docker Desktop 4.99.0, Engine/CLI 29.9.3, API 1.56, Compose 5.7.0.
- Contexto `desktop-linux`, servidor Linux/AMD64 y cliente Windows/AMD64.
- `docker version`, `docker compose version`, listado e inspección de imágenes.

| Tag local verificado por el usuario | ID local comunicado |
| --- | --- |
| `postgres:17` | `sha256:0d938e975177bef9f1f61f3f9dbcf2e0aa0a139568f66d3415ed8892eb97f6ac` |
| `python:3.12-slim` | `sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b` |

Son IDs locales, **no digests de distribución remota acreditados**. OpenCode no
tiene Docker CLI/daemon accesibles en su devcontainer. No ejecutó Docker,
instalaciones o descargas en esta revisión. No se declara B6 validado end-to-end.

## Simplificación de imagen y dependencias

`Dockerfile` usa directamente `FROM python:3.12-slim`. La construcción convencional
instala `.[dev]` desde **pyproject.toml**, comprueba Python 3.12, ejecuta `pip check`
y registra `pip freeze --all` en la imagen. Se conservan PyJWT 2.15.1 y cryptography
48.0.1. No hay una segunda lista B6 de 38 dependencias ni wheelhouse obligatorio.
El lock B6 anterior se retiró; los artefactos históricos B3 no se alteraron.

El build posterior del usuario **necesita conectividad a PyPI y sus hosts de
distribución**, también para el backend setuptools. Puede fallar si la red o un
wheel de la plataforma no están disponibles; no se sustituye criptografía real ni
se instala un nuevo gestor. Los rangos de las demás dependencias se resuelven al
construir: registrar los paquetes efectivamente instalados y el ID de la imagen.
No se promete reproducibilidad binaria a partir de tags y rangos de versiones.

`--pull=false` prioriza la imagen base local; no se requiere otro tag/patch/digest.
El builder puede consultar metadatos del registro. Si intenta descargar una imagen
base diferente pese a la caché local, detener y revisar ese comportamiento antes
de autorizar una descarga de imagen. La descarga Python sí queda autorizada para
la construcción posterior por el usuario, no para OpenCode en esta revisión.

`.dockerignore` excluye Git, venv, secretos, PEM, caches y archivos temporales por
allowlist. No se modifican las dependencias del entorno OpenCode.

## Compose, orden de arranque y secretos

El Compose es **solo** `integration/compose.yaml`, nunca el raíz. Cinco servicios:

1. `prepare`: sin red; genera credenciales distintas y RSA efímera 2048/65537.
   Publica health cuando acaba y mantiene vivos sus mounts tmpfs hasta cleanup.
2. `postgres-integration`: imagen local `postgres:17`, arranca tras prepare healthy.
   PGDATA explícito en `/var/lib/postgresql/data` tmpfs (256 MiB), sin volumen
   anónimo ni persistente de datos y sin puertos publicados.
3. `setup`: espera PostgreSQL healthy, prepara base/roles/esquema y aplica Alembic.
   Debe terminar con exit 0 antes de arrancar Identity.
4. `identity`: Uvicorn real, sin overrides; carga credenciales/claves de prueba,
   valida las claves al arrancar y dispone de healthcheck HTTP local.
5. `tests`: usa PostgreSQL real y HTTP TCP a `identity:8001`, sin mocks de PostgreSQL
   ni dependency overrides. Se arranca solo tras Identity healthy.

Un proyecto `identity-b6-<32 hex>`, una red `internal` propia, sin redes externas,
workspace, Docker socket, container_name fijo o puertos publicados. `pull_policy:
never` evita pulls durante ejecución. Imagen B6 única para jobs/API/test.

Cuatro volúmenes de secretos usan driver local **type=tmpfs**, UID/GID 10001 y
modo 0755. Contienen archivos 0600; solo el password de bootstrap es 0444 para
que el UID PostgreSQL pueda leerlo desde su mount exclusivo. No son almacenamiento
persistente: deben inspeccionarse sus Options y retirarse con `down --volumes`.

| Servicio | Material montado |
| --- | --- |
| prepare | admin, application, testing, keys (escritura) |
| PostgreSQL | admin (solo lectura) |
| setup | admin/application (lectura), testing (escritura para ready) |
| Identity | application/keys (solo lectura) |
| tests | application/testing (solo lectura); sin privada ni credenciales admin |

`prepare` permanece vivo porque el último unmount de un volumen tmpfs borra sus
contenidos: un generador one-shot podría perderlos entre jobs. No tiene red/API ni
es un broker. Los procesos de aplicación/pruebas usan UID 10001, rootfs read-only,
capabilities eliminadas y no-new-privileges. La imagen PostgreSQL usa su entrypoint
oficial para preparar PGDATA y cambiar a su UID propio. Esa interacción y los
permisos efectivos fueron ejercitados en el baseline exitoso comunicado; sus
negativos exhaustivos siguen pendientes según la matriz vigente.

La frontera de confianza es el operador local, el Compose revisado y su daemon;
no un JSON/flag de autorización. No se aceptan DSN externos. Las guardas dentro
del contenedor exigen mounts tmpfs, endpoint fijo y cuentas/base del run. Un run
parcial no se adopta: limpiar y generar nuevo GUID.

## Migraciones y diez casos reales

Se comparte el constructor SQL B3 sin fabricar manifiestos de recursos. Se crean
administrador, migrador, aplicación y pruebas separados. El migrador es dueño de
identity sin privilegios administrativos; la aplicación recibe SELECT/INSERT y
las pruebas añaden UPDATE/DELETE sobre datos sintéticos y lectura explícita de los
señuelos locales events/sales para comparar objetos y datos antes/después. La cuenta
de aplicación no recibe permisos sobre esos señuelos. Se conservan marcador,
controles de destino/versión/permisos/transacción y el coordinador `run_migration`.

UPGRADE → CURRENT → CHECK → UPGRADE, con comparación de catálogo/revisión tras
cada operación, y verificación de PK, FK, UNIQUE, CHECK y nulabilidad. No se cambia
env.py, revisiones históricas o modelos; no hay create_all/stamp/simulación SQL.
Los señuelos B3 events/sales se crean únicamente dentro de esta base descartable,
sin contactar servicios o datos de otros integrantes. El runner histórico B3
permanece cerrado y su matriz completa no se declara ejecutada.

Los nueve casos originales conservan sus nombres y objetivos B4/B5/B6; un décimo
acredita permisos SQL con la cuenta de aplicación, rechazos 42501 en transacciones
independientes y señuelos intactos mediante una cuenta observadora de solo lectura
sobre esos objetos. El E2E carga roles explícitamente con selectinload, conservando
lazy="raise" en el modelo. Los dos casos HTTP
B4/B5 pasan ahora por Uvicorn real (se retiraron TestClient/overrides). El rollback
inyecta un rol inválido mediante un evento en una sesión ORM real de pruebas;
PostgreSQL ejecuta el CHECK y el repositorio/UoW reales revierten la transacción.
No se sustituye PostgreSQL por un doble. Los dobles quedan solo en la suite offline.

## Procedimiento PowerShell copiable

Ejecutar los bloques en **la misma sesión PowerShell**. No se requiere Bash, WSL,
Python instalado en Windows, un .ps1 ni un broker. Las barras Linux del Compose
son destinos internos del contenedor, no paths host a copiar en PowerShell.

### A. Directorio e imágenes locales

```powershell
Set-Location 'C:\Proyectos\Ticketera\ticketera-virtual\services\identity-service'
$ErrorActionPreference = 'Stop'
docker version
if ($LASTEXITCODE -ne 0) { throw 'Docker no disponible' }
docker compose version
if ($LASTEXITCODE -ne 0) { throw 'Compose no disponible' }

$PgId = docker image inspect postgres:17 --format '{{.Id}}'
if ($LASTEXITCODE -ne 0) { throw 'Falta postgres:17 local; no hacer pull automatico' }
$PythonId = docker image inspect python:3.12-slim --format '{{.Id}}'
if ($LASTEXITCODE -ne 0) { throw 'Falta python:3.12-slim local; no hacer pull automatico' }
if ($PgId -ne 'sha256:0d938e975177bef9f1f61f3f9dbcf2e0aa0a139568f66d3415ed8892eb97f6ac' -or
    $PythonId -ne 'sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b') {
    throw 'Los tags locales cambiaron respecto del informe; revisar antes de continuar'
}
docker image inspect postgres:17 python:3.12-slim --format '{{.Id}} {{.Os}}/{{.Architecture}}'
if ($LASTEXITCODE -ne 0) { throw 'No se pudieron inspeccionar las imagenes' }
```

Las dos plataformas deben ser linux/amd64. Los IDs se comparan por trazabilidad
local, sin interpretarlos como RepoDigests de un registro remoto.

### B. Construir y registrar dependencias efectivas

```powershell
$env:IDENTITY_B6_IMAGE = 'identity-b6:local'
$env:IDENTITY_B6_POSTGRES_IMAGE = 'postgres:17'
docker build --pull=false --platform linux/amd64 --progress=plain -t $env:IDENTITY_B6_IMAGE -f Dockerfile .
if ($LASTEXITCODE -ne 0) { throw 'Fallo la construccion B6; no continuar' }
$B6ImageId = docker image inspect $env:IDENTITY_B6_IMAGE --format '{{.Id}}'
if ($LASTEXITCODE -ne 0) { throw 'No se encontro la imagen B6 construida' }
Write-Host "Base local: $PythonId; PostgreSQL local: $PgId; B6: $B6ImageId"
docker run --rm --network none --read-only --entrypoint python $env:IDENTITY_B6_IMAGE -m pip list --format=freeze --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { throw 'No se pudieron obtener versiones instaladas' }
```

Este `docker run` solo lista paquetes, sin mounts/credenciales/base de datos. No es
una ejecución de los diez casos actuales. Compartir ese listado junto con el resultado
final; PyJWT/cryptography deben seguir en 2.15.1/48.0.1.

#### Construcción detrás de una CA corporativa (TLS)

La primera construcción real llegó a `pip install '.[dev]'` pero falló consultando
`https://pypi.org/simple/setuptools/` con `SSLCertVerificationError: self-signed
certificate in certificate chain`. Esa ausencia aparente de setuptools es un
fallo de confianza TLS, no evidencia de incompatibilidad de dependencias. El
usuario confirmó que la base local y COPY funcionaron; el build no terminó.

Solicitar al área de IT un archivo **PEM de certificados CA públicos**, con las
raíces/intermedias necesarias para la inspección TLS corporativa. No es el
certificado cliente ni una clave privada. Guardarlo **fuera del repositorio y del
contexto de build**, por ejemplo `C:\Certificados\ca-corporativa.pem`. No se exporta
automáticamente el almacén de Windows ni se confía en un certificado recibido de
una conexión no verificada.

El Dockerfile admite el secret BuildKit opcional `corporate_ca`. En el mismo RUN
de pip combina las CA públicas Debian con ese PEM en un mount tmpfs. Valida la
lectura del PEM y exporta `PIP_CERT`, `REQUESTS_CA_BUNDLE` y `SSL_CERT_FILE` solo en
ese shell. Los subprocesos de pip, incluida la instalación aislada del backend de
construcción/setuptools, heredan esas variables y ven el mismo bundle temporal.
La validación TLS permanece habilitada. Sin secret, el bundle conserva solo las CA
públicas normales. No se usa trusted-host ni se cambia HTTPS por HTTP.

No hay COPY de la CA, update-ca-certificates sobre la imagen, ARG/ENV permanente
de confianza o escritura del bundle fuera de tmpfs. BuildKit no incorpora el
secret ni el contenido de tmpfs a las capas resultantes. Esto no modifica la
confianza TLS de Docker Desktop para obtener imágenes: el ajuste es solo para
Python/pip durante este paso de construcción.

Reemplazar únicamente el comando `docker build` del bloque B por:

```powershell
$env:DOCKER_BUILDKIT = '1'
$env:IDENTITY_B6_IMAGE = 'identity-b6:local'
$CaPath = 'C:\Certificados\ca-corporativa.pem'
if (-not (Test-Path -LiteralPath $CaPath -PathType Leaf)) { throw 'No se encontro el PEM de CA corporativa' }
docker build --pull=false --platform linux/amd64 --progress=plain --secret "id=corporate_ca,src=$CaPath" -t $env:IDENTITY_B6_IMAGE -f Dockerfile .
if ($LASTEXITCODE -ne 0) { throw 'Fallo build B6 con CA corporativa; no continuar con Compose' }
```

El archivo puede estar en una ruta con espacios: el argumento completo de
`--secret` está entre comillas. No imprimir su contenido ni copiarlo al proyecto.
Al rotar la CA, añadir `--no-cache` si se necesita repetir un RUN que ya había
terminado: el contenido de secrets no participa en la clave de caché BuildKit.
No hace falta para invalidar el paso fallido de esta primera construcción.

**Antecedente del primer fallo TLS:** en aquella revisión, el reintento con CA
seguía pendiente de ejecución por el usuario. El baseline posterior y sus límites
constan en [Estado vigente — aprobado con pendientes](#estado-vigente--aprobado-con-pendientes).
OpenCode no descargó paquetes ni recibió/versionó el certificado corporativo.

### C. Proyecto nuevo y validación Compose

```powershell
$env:IDENTITY_B6_RUN_ID = [guid]::NewGuid().ToString('N')
$env:IDENTITY_B6_PROJECT = "identity-b6-$($env:IDENTITY_B6_RUN_ID)"
$ComposeArgs = @('--env-file', 'integration/compose.env', '-f', 'integration/compose.yaml', '-p', $env:IDENTITY_B6_PROJECT)
Write-Host "Proyecto descartable: $env:IDENTITY_B6_PROJECT"
docker compose @ComposeArgs config --quiet
if ($LASTEXITCODE -ne 0) { throw 'Configuracion Compose invalida' }

$OldContainers = @(docker container ls -aq --filter "name=$($env:IDENTITY_B6_PROJECT)")
if ($LASTEXITCODE -ne 0) { throw 'Fallo preflight contenedores' }
$OldNetworks = @(docker network ls -q --filter "name=$($env:IDENTITY_B6_PROJECT)")
if ($LASTEXITCODE -ne 0) { throw 'Fallo preflight redes' }
$OldVolumes = @(docker volume ls -q --filter "name=$($env:IDENTITY_B6_PROJECT)")
if ($LASTEXITCODE -ne 0) { throw 'Fallo preflight volumenes' }
if ($OldContainers.Count + $OldNetworks.Count + $OldVolumes.Count -ne 0) {
    throw 'El proyecto/nombres ya existen: no adoptar ni limpiar recursos ajenos'
}
```

`integration/compose.env` solo contiene comentarios; evita cargar el .env raíz y
funciona tanto en Windows como en Linux. No guardar secretos ahí.

### D. Crear, inspeccionar, arrancar, probar y limpiar automáticamente

Ejecutar este bloque completo: el finally limpia solo el proyecto nuevo incluso
si falla setup/tests. Antes de arrancar se consulta al daemon real con Docker
nativo. No se imprimen Config.Env, contraseñas, tokens o contenidos de volúmenes.

```powershell
try {
    docker compose @ComposeArgs create --no-build --pull never
    if ($LASTEXITCODE -ne 0) { throw 'Fallo create B6' }
    $Ids = @(docker compose @ComposeArgs ps -aq)
    if ($LASTEXITCODE -ne 0 -or $Ids.Count -ne 5) { throw 'Se esperaban cinco contenedores B6' }
    $Containers = docker inspect @Ids | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0) { throw 'Fallo inspeccion de contenedores' }
    $NetworkIds = @(docker network ls -q --filter "label=com.docker.compose.project=$($env:IDENTITY_B6_PROJECT)")
    if ($LASTEXITCODE -ne 0 -or $NetworkIds.Count -ne 1) { throw 'Se esperaba una sola red B6' }
    $Network = docker network inspect $NetworkIds[0] | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or -not $Network[0].Internal -or $Network[0].Driver -ne 'bridge' -or
        $Network[0].Name -ne "$($env:IDENTITY_B6_PROJECT)_isolated" -or
        $Network[0].Labels.'com.docker.compose.project' -ne $env:IDENTITY_B6_PROJECT) { throw 'La red B6 debe ser bridge interna propia' }
    $FullIds = @($Containers | ForEach-Object { $_.Id })
    foreach ($participant in $Network[0].Containers.PSObject.Properties.Name) {
        if ($participant -notin $FullIds) { throw 'Participante ajeno en la red B6' }
    }
    $VolumeNames = @('admin', 'application', 'testing', 'keys') | ForEach-Object { "$($env:IDENTITY_B6_PROJECT)_$_" }
    $ActualVolumes = @(docker volume ls -q --filter "label=com.docker.compose.project=$($env:IDENTITY_B6_PROJECT)")
    if ($LASTEXITCODE -ne 0 -or @(Compare-Object $VolumeNames $ActualVolumes).Count -ne 0) { throw 'Conjunto de volumenes B6 inesperado' }
    $Volumes = docker volume inspect @VolumeNames | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0) { throw 'Fallo inspeccion de volumenes B6' }
    foreach ($v in $Volumes) {
        if ($v.Labels.'com.docker.compose.project' -ne $env:IDENTITY_B6_PROJECT -or
            $v.Labels.'com.docker.compose.volume' -notin @('admin', 'application', 'testing', 'keys') -or
            $v.Driver -ne 'local' -or $v.Options.type -ne 'tmpfs' -or $v.Options.device -ne 'tmpfs' -or
            $v.Options.o -ne 'size=2m,uid=10001,gid=10001,mode=0755') { throw 'Volumen no efimero o ajeno a B6' }
    }
    $ExpectedServices = @('prepare', 'postgres-integration', 'setup', 'identity', 'tests')
    $SeenServices = @($Containers | ForEach-Object { $_.Config.Labels.'com.docker.compose.service' })
    if (@(Compare-Object $ExpectedServices $SeenServices).Count -ne 0) { throw 'Servicios B6 inesperados o duplicados' }
    # Values indicate read-only mounts, matching check_compose.SECRET_MOUNTS.
    $ExpectedMounts = @{
        'prepare' = @{admin=$false; application=$false; testing=$false; keys=$false}
        'postgres-integration' = @{admin=$true}
        'setup' = @{admin=$true; application=$true; testing=$false}
        'identity' = @{application=$true; keys=$true}
        'tests' = @{application=$true; testing=$true}
    }
    foreach ($c in $Containers) {
        if ($c.Config.Labels.'com.docker.compose.project' -ne $env:IDENTITY_B6_PROJECT -or $c.State.Running -or $c.HostConfig.Privileged) { throw 'Contenedor ajeno, activo o privilegiado' }
        if (@($c.HostConfig.CapAdd).Count -gt 0 -and $null -ne $c.HostConfig.CapAdd) { throw 'Capabilities adicionales prohibidas' }
        if ($c.HostConfig.PidMode -eq 'host' -or $c.HostConfig.IpcMode -eq 'host') { throw 'Namespaces host prohibidos' }
        if ($null -ne $c.HostConfig.PortBindings -and @($c.HostConfig.PortBindings.PSObject.Properties).Count -gt 0) { throw 'No se permiten puertos publicados' }
        if (@($c.Mounts | Where-Object { $_.Type -eq 'bind' }).Count -ne 0) { throw 'No se permiten bind mounts host' }
        $Service = $c.Config.Labels.'com.docker.compose.service'
        if ($Service -notin $ExpectedServices) { throw 'Servicio ajeno' }
        $ActualMounts = @{}
        foreach ($mount in $c.Mounts) {
            if ($mount.Type -eq 'tmpfs') {
                if ($mount.Destination -notin @('/tmp', '/var/lib/postgresql/data')) { throw 'tmpfs inesperado' }
                continue
            }
            $Prefix = "$($env:IDENTITY_B6_PROJECT)_"
            if ($mount.Type -ne 'volume' -or -not $mount.Name.StartsWith($Prefix)) { throw 'Mount persistente o ajeno' }
            $Key = $mount.Name.Substring($Prefix.Length)
            if (-not $ExpectedMounts[$Service].ContainsKey($Key) -or
                $mount.Destination -ne "/run/identity-$Key" -or
                (-not $mount.RW) -ne $ExpectedMounts[$Service][$Key] -or
                $ActualMounts.ContainsKey($Key)) { throw 'Separacion de secretos incorrecta' }
            $ActualMounts[$Key] = -not $mount.RW
        }
        if ($ActualMounts.Count -ne $ExpectedMounts[$Service].Count) { throw 'Faltan mounts B6' }
        $ExpectedImage = if ($Service -eq 'postgres-integration') { $PgId } else { $B6ImageId }
        if ($c.Image -ne $ExpectedImage) { throw 'Imagen distinta de la inspeccionada' }
        if ($Service -eq 'prepare') {
            if ($c.HostConfig.NetworkMode -ne 'none') { throw 'Prepare debe estar sin red' }
        } elseif (@($c.NetworkSettings.Networks.PSObject.Properties.Name).Count -ne 1 -or $c.NetworkSettings.Networks.PSObject.Properties.Name -ne "$($env:IDENTITY_B6_PROJECT)_isolated") { throw 'Red ajena al proyecto' }
        if ($Service -eq 'postgres-integration') {
            if ($c.HostConfig.Tmpfs.PSObject.Properties.Name -notcontains '/var/lib/postgresql/data') { throw 'PGDATA no es tmpfs' }
            if (@($c.Mounts | Where-Object { $_.Destination -eq '/var/lib/postgresql/data' -and $_.Type -ne 'tmpfs' }).Count -gt 0) { throw 'PGDATA persistente/anonimo no permitido' }
        } elseif ($c.Config.User -ne '10001:10001' -or -not $c.HostConfig.ReadonlyRootfs -or
            'ALL' -notin $c.HostConfig.CapDrop -or
            'no-new-privileges:true' -notin $c.HostConfig.SecurityOpt) { throw 'Permisos de job inesperados' }
    }
    docker compose @ComposeArgs up -d --no-recreate --no-build --pull never --wait --wait-timeout 180 identity
    if ($LASTEXITCODE -ne 0) { throw 'Fallo arranque/health de B6' }
    docker compose @ComposeArgs up --no-deps --no-recreate --no-build --pull never --abort-on-container-exit --exit-code-from tests tests
    if ($LASTEXITCODE -ne 0) { throw 'Fallaron las pruebas PostgreSQL/E2E' }
} catch {
    docker compose @ComposeArgs ps -a
    docker compose @ComposeArgs logs --no-color --tail 100 prepare postgres-integration setup identity tests
    throw
} finally {
    docker compose @ComposeArgs down --volumes --timeout 10
    if ($LASTEXITCODE -ne 0) { throw 'Fallo cleanup B6; revisar recursos de este proyecto' }
    $LeftContainers = @(docker container ls -aq --filter "label=com.docker.compose.project=$($env:IDENTITY_B6_PROJECT)")
    if ($LASTEXITCODE -ne 0) { throw 'Fallo verificacion final de contenedores' }
    $LeftNetworks = @(docker network ls -q --filter "label=com.docker.compose.project=$($env:IDENTITY_B6_PROJECT)")
    if ($LASTEXITCODE -ne 0) { throw 'Fallo verificacion final de redes' }
    $LeftVolumes = @(docker volume ls -q --filter "label=com.docker.compose.project=$($env:IDENTITY_B6_PROJECT)")
    if ($LASTEXITCODE -ne 0) { throw 'Fallo verificacion final de volumenes' }
    if ($LeftContainers.Count + $LeftNetworks.Count + $LeftVolumes.Count -ne 0) { throw 'Quedan recursos B6 sin limpiar' }
}
```

Resultado de referencia, **obtenido en el baseline vigente**: setup exit 0, Identity healthy,
`10 passed`, tests exit 0 y cero recursos restantes. No repetir `up` sobre los
secretos parcialmente preparados; volver al bloque C para un GUID nuevo.

### E. Diagnóstico y limpieza excepcional

El catch anterior recoge estados/logs antes de eliminar recursos. `setup` emite
fases y tipo de error, nunca SQL/DSN/binds ni texto del error del driver. PostgreSQL
usa log_statement=none, parámetros desactivados y errores terse; pytest real usa
`--tb=no`, sin locals. Mantener logs locales y revisarlos antes de compartirlos.
No usar dumps de entorno, `docker inspect` completo por consola o lectura de PEM.

Tras kill/caída de PowerShell, con **el mismo proyecto propio conservado**:

```powershell
docker compose @ComposeArgs ps -a
docker compose @ComposeArgs logs --no-color --tail 100 prepare postgres-integration setup identity tests
docker compose @ComposeArgs down --volumes --timeout 10
if ($LASTEXITCODE -ne 0) { throw 'Cleanup B6 incompleto' }
docker container ls -aq --filter "label=com.docker.compose.project=$($env:IDENTITY_B6_PROJECT)"
docker network ls -q --filter "label=com.docker.compose.project=$($env:IDENTITY_B6_PROJECT)"
docker volume ls -q --filter "label=com.docker.compose.project=$($env:IDENTITY_B6_PROJECT)"
```

Las tres últimas salidas deben estar vacías. No usar prune, Compose raíz ni
reconstruir/adivinar un proyecto ajeno para cleanup. Ningún finally cubre un kill
forzado del host o daemon. No borrar la imagen B6 ni las imágenes base para limpiar
un run: solo sus contenedores, red y volúmenes efímeros.

## Alternativa opcional WSL/Bash

Si ya existe un terminal Linux/WSL con Docker y Python 3, permanece disponible
`bash integration/run_compose.sh` desde la raíz del servicio, con las mismas cuatro
variables IDENTITY_B6_* definidas. Usa un inspector local Python estándar y la
misma configuración/env-file; no hace falta para PowerShell y no se instala WSL.

## Riesgos pendientes tras el primer fallo TLS (histórico)

En aquel primer intento, base y COPY funcionaron, pero pip falló por TLS y no se
completó la imagen. En ese momento estaban pendientes el reintento con CA BuildKit,
parser Compose 5.7.0, entrypoint PostgreSQL, healthchecks, mounts tmpfs, permisos
SQL, Alembic y HTTP de Uvicorn. Es un estado anterior al baseline exitoso comunicado;
ver [Estado vigente — aprobado con pendientes](#estado-vigente--aprobado-con-pendientes).
La revisión de aquella pasada fue estática y sus pruebas offline no sustituían
esas comprobaciones. Para cualquier ejecución nueva, si aparece un
fallo real, revisar su fase con la salida sanitizada antes de ajustar el código;
no debilitar restricciones, usar bases compartidas o falsear un resultado aprobado.

No se modifica Event, Sales, Compose raíz, devcontainer, OpenAPI/OpenSpec,
migraciones históricas ni funcionalidades productivas de Identity.

## Resultados de la revisión TLS (históricos)

| Control offline ejecutado en OpenCode | Resultado |
| --- | --- |
| Último pytest completo, anterior al ajuste TLS | **887 passed**, sin fallos ni skips |
| Pruebas focalizadas B6 tras el ajuste TLS | **52 passed** |
| Ruff check | Correcto |
| Ruff format check | **83 archivos conformes** |
| pip check del venv existente | No broken requirements found |
| bash -n del script opcional | Correcto |
| Sintaxis shell del RUN de instalación del Dockerfile | Correcta; sin ejecutar pip |
| git diff --check | Correcto |
| Colección PostgreSQL/E2E | **9 casos**, sin ejecución |

La advertencia preexistente de Starlette/TestClient por httpx permanece en la suite
offline; los casos HTTP reales ya no usan TestClient. Las cuatro pruebas offline
adicionales respecto de 883/46 comprueban tags locales/default compatibles y la
separación de los casos reales respecto de overrides/mocks.
El ajuste TLS agrega dos verificaciones: mounts/exports no persistentes del
Dockerfile y carga real mediante OpenSSL de CA pública + CA sintética efímera,
conservando raíces públicas, CERT_REQUIRED y comprobación de hostname. Se
reejecutaron las 52 pruebas B6 y controles de calidad. No se repitió la regresión
completa porque solo cambiaron Dockerfile, documentación y esas pruebas.

En aquella revisión no se ejecutaron PowerShell, parser Compose, build,
PostgreSQL ni Uvicorn real desde OpenCode. No se instalaron/descargaron dependencias
o imágenes. Los casos reales estaban pendientes de ejecución por el usuario;
el resultado posterior es **10 passed in 3.00s**, registrado en
[Estado vigente — aprobado con pendientes](#estado-vigente--aprobado-con-pendientes).

## BUILD B6 A1–A3 — validación offline posterior al respaldo 73409e2

Cambios limitados a este documento, functional_cases.py y compose_runtime.py:
carga explícita de roles, caso real de permisos/aislamiento y observación de
señuelos con permisos SELECT exclusivos de la cuenta de pruebas. El procedimiento
PowerShell ahora comprueba el conjunto exacto de servicios/volúmenes, imágenes,
red propia sin participantes ajenos, mounts separados y privilegios de los jobs
antes de arrancar. PostgreSQL conserva el usuario/entrypoint oficial; la exigencia
UID/GID 10001 y rootfs read-only corresponde a los cuatro jobs, no al servidor.

Validación de esta pasada:

- Suite ordinaria completa: **889 passed**, una advertencia Starlette/httpx,
  sin fallos ni skips. El primer intento excedió 120 segundos; la repetición
  completa con plazo ampliado terminó en 472,32 segundos.
- Colección explícita: **10 casos reales**, sin ejecutarlos.
- Ruff check: correcto; Ruff format --check: **83 archivos conformes**.
- pip check: sin dependencias rotas; bash -n integration/run_compose.sh y
  git diff --check: correctos.
- PowerShell/pwsh no está disponible en este entorno; la revisión del bloque
  es estática, no una validación de parser ni del motor Docker.

Los resultados anteriores se conservan como antecedentes históricos. No declarar
PostgreSQL, E2E, mounts o aislamiento operativo aprobados hasta ejecutar los diez
casos mediante Docker Desktop. No hay cambios de modelos, migraciones, API ni
OpenSpec en A1–A3; no se realizó commit o push.

## Corrección SQL posterior a la primera ejecución operativa B6

Evidencia comunicada por el usuario: Compose creó cinco contenedores, prepare y
PostgreSQL 17.12 quedaron healthy, setup terminó con exit 1 después de anunciar
`Alembic upgrade`, Identity no arrancó y tests no se ejecutó. La limpieza
descartable terminó correctamente. PostgreSQL informó:
`ERROR: "marker_pkey" is not a sequence`.

La comprobación `_PRIVILEGES_SQL` del coordinador migration_online.py recibía OIDs
de pg_class y confiaba en `AND c.relkind = 'S'` para proteger
has_sequence_privilege. PostgreSQL puede reordenar predicados: el índice de la
PK del marcador no es una secuencia. El anuncio de upgrade precede a la llamada
run_migration; su verificación de destino ocurre antes de command.upgrade, y se
repite al entrar en env.py. No es necesario modificar bootstrap, marcador,
modelos ni revisión histórica para corregir este guard.

Se protege exclusivamente esa llamada mediante CASE WHEN relkind = 'S', con
ELSE false. Permanecen la exclusión de identity, USAGE,UPDATE, el alias
foreign_sequence_write y su rechazo en _FORBIDDEN_PRIVILEGES. No se ignoran
excepciones ni se eliminan comprobaciones de seguridad.

Las regresiones offline comprueban la estructura protegida y el bloqueo de las
cuatro operaciones Alembic ante una señal de secuencias True o None, con rollback
y sin ejecutar comandos Alembic. Son comprobaciones estructurales y de flujo con
dobles; no acreditan evaluación del SQL ni semántica ACL en PostgreSQL.

Se evaluó añadir una regresión de secuencias a functional_cases.py: las cuentas
application/testing carecen de CREATE sobre esquemas y de TEMP sobre la base.
La cuenta testing solo observa los señuelos; no es administradora. Crear una
secuencia ajena y conceder/revocar USAGE y UPDATE requiere preparar la fixture
con una conexión autorizada para DDL/GRANT. No se amplían esos permisos ni se
añaden estructuras de base de datos en esta corrección mínima. Se conservan los
diez casos reales A1–A3. Su setup ya ejecuta la consulta completa con los índices
PK del marcador presentes; debe superar upgrade/current/check/upgrade.

Pendiente PostgreSQL: comprobar además una secuencia ajena sin grants (sin falso
positivo) y grants separados USAGE/UPDATE (rechazo del coordinador), en una
fixture descartable preparada para ese propósito y con limpieza controlada. Los
dobles offline no sustituyen esa evidencia ni prueban la elección del optimizador.

Para repetir B6, reconstruir identity-b6 con el código corregido, registrar ID de
imagen y estado Git probado, generar nuevo GUID/proyecto y ejecutar los bloques
A–D con inspección y try/finally. No reutilizar la imagen ni los secretos de la
corrida fallida. La validación PostgreSQL sigue pendiente; B6 no está terminado.

Validación offline de esta corrección:

- Focalizadas del coordinador: **187 passed**.
- Suite completa: **898 passed**, una advertencia preexistente Starlette/httpx,
  sin fallos ni skips; 237,96 segundos.
- Ruff check: correcto; Ruff format --check: **83 archivos conformes**.
- pip check: sin dependencias rotas; git diff --check: correcto.

No se ejecutaron Docker, Compose, PostgreSQL ni pruebas E2E desde OpenCode.
Los nueve casos adicionales de la suite ordinaria son una regresión estructural
y ocho combinaciones de operación/señal del coordinador, no pruebas ACL reales.

## Segundo bloqueo operativo: diagnóstico seguro y política pg_settings

El usuario reconstruyó la imagen con CASE, ID comunicado
`sha256:dfc58e52dde946b9377c9343813c30a0bf2814d4927e86505771a7ffedca921c`.
Preflight e inspecciones pasaron; prepare y PostgreSQL 17.12 quedaron healthy.
Setup volvió a terminar con exit 1 tras anunciar Alembic upgrade, esta vez con
OnlineMigrationError y sin el error marker_pkey. Identity/tests no arrancaron y
la limpieza finalizó correctamente. No hay todavía evidencia del flag que causó
ese rechazo: pg_settings es la hipótesis mejor sustentada, no una causa operativa
confirmada mediante una consulta a esa corrida.

Evidencia externa: el código fuente oficial PostgreSQL REL_17_STABLE,
`src/backend/catalog/system_views.sql`, declara
`GRANT SELECT, UPDATE ON pg_settings TO PUBLIC` y reglas que invocan set_config.
Fuente: https://github.com/postgres/postgres/blob/REL_17_STABLE/src/backend/catalog/system_views.sql
Ese UPDATE nativo permite configuración de sesión sujeta a los controles del
servidor, no escritura general en catálogos. NOINHERIT no elimina PUBLIC y las
revocaciones sobre la base/public no revocan este grant de objeto del sistema.

La política ahora exceptúa solo UPDATE del objeto identificado simultáneamente
por esquema pg_catalog, nombre pg_settings, relkind vista y OID resuelto mediante
`'pg_catalog.pg_settings'::pg_catalog.regclass`. En esa rama se siguen rechazando
INSERT/DELETE/TRUNCATE/REFERENCES/TRIGGER/MAINTAIN a nivel tabla e INSERT/REFERENCES
a nivel columna. El ELSE conserva todas las listas originales, incluido UPDATE.
No se excluye pg_catalog ni otras vistas u objetos homónimos de esquemas ajenos;
events, sales, public e identity_fixture continúan bajo control. Se conservan
propiedad, membresías, permisos de esquema, CASE de secuencias y fail-closed para
NULL/missing/tipos inesperados. No se modifica ningún ACL del servidor.

OnlineMigrationError incorpora una proyección safe_diagnostic con código fijo y
lista de nombres internos de verificaciones fallidas, sin sus valores. El runner
B6 la emite como JSON solo para ese tipo exacto de error y conserva el mensaje
genérico posterior. Códigos internos:

- PRIVILEGE_POLICY_REJECTED (incluye failed_checks).
- IDENTITY_MISMATCH, MARKER_READ_FAILED, MARKER_MISMATCH.
- TRANSACTION_REQUIRED, CONNECTION_NOT_IDLE, DRIVER_NOT_IDLE.
- PRIVATE_LOGGING_REQUIRED, AUTHORIZATION_REQUIRED, OPERATION_REJECTED,
  ENVIRONMENT_NOT_ENTERED.
- MIGRATION_REJECTED para mensajes no reconocidos.

Ejemplo de formato, no resultado obtenido:
`{"code":"PRIVILEGE_POLICY_REJECTED","failed_checks":["foreign_table_write"]}`.
No se imprimen texto de excepción, valores ACL, SQL completo, DSN, nonce,
credenciales, parámetros GUC, entorno ni trazas. El runner no serializa atributos
arbitrarios de excepciones. Las pruebas comprueban exclusión de secretos incluso
ante mensajes y nombres de verificaciones desconocidos.

La regresión offline de SQL es estructural; las señales simuladas comprueban
rechazo y bloqueo de Alembic, no ACL reales. Pendiente en PostgreSQL: confirmar
UPDATE nativo con la cuenta migradora, capturar códigos/checks del rechazo si
persiste, comprobar baseline sin falsos positivos y mantener los negativos de
escritura ajena, PUBLIC/columnas/membresías. Reconstruir imagen, registrar nuevo ID
y usar proyecto/GUID nuevo; conservar inspección previa y limpieza try/finally.
B6 sigue pendiente de validación PostgreSQL/HTTP real; no se accedió a Docker
desde OpenCode en esta corrección.

Validación offline de diagnóstico/política:

- Focalizadas del coordinador y runner B6: **263 passed**.
- Suite ordinaria completa final: **922 passed**, sin fallos ni skips, una
  advertencia preexistente Starlette/httpx; 235,16 segundos.
- Ruff check: correcto; Ruff format --check: **83 archivos conformes**.
- pip check: sin dependencias rotas; git diff --check: correcto.

Se añadieron 24 casos offline respecto de 898: diez combinaciones de señal/tipo
para los flags de tabla/columna, un caso de filtrado de datos sensibles, once
códigos de rechazo y dos salidas del runner. Se ampliaron las dos regresiones
estructurales de ACL para comprobar exactamente la rama nativa y el ELSE completo.
Los casos PostgreSQL/HTTP no se ejecutaron. No se realizó commit ni push.

## Propiedad de auxiliares TOAST después del upgrade

Tercera evidencia operativa comunicada por el usuario, imagen
`sha256:388800712924aac0d31b5712ef878adb8ad98b99e9ffb678dd96a0916bffd5c9`:
upgrade regresó sin error y al comenzar current el coordinador rechazó
`PRIVILEGE_POLICY_REJECTED`, failed_checks=[foreign_relation_owner]. La limpieza
terminó correctamente. No se conocen todavía los OIDs de las relaciones de esa
corrida: TOAST sigue siendo la hipótesis mejor sustentada, pendiente de confirmación
en PostgreSQL real mediante la comprobación preparada aquí.

Alembic mantiene version_table_schema=identity y ambas tablas históricas se crean
con schema explícito. No se cambia env.py, alembic.ini, modelos ni migraciones.
Las columnas TEXT pueden provocar que PostgreSQL cree tablas TOAST e índices
en pg_toast, con el propietario de la tabla principal. El control anterior los
clasificaba como propiedad ajena solo por su namespace físico.

La excepción ahora exige todos los vínculos del catálogo, no nombres/prefijos:

- Tabla principal regular en identity, perteneciente al usuario migrador actual.
- Tabla auxiliar relkind t en pg_toast, mismo propietario y OID igual a
  parent.reltoastrelid.
- Dependencia INTERNAL (`pg_depend.deptype='i'`) de esa tabla TOAST hacia la
  tabla principal, con classid/refclassid pg_class y subobjetos cero.
- Para el índice: relkind i en pg_toast, mismo propietario, enlace pg_index hacia
  esa tabla TOAST, unique/primary/valid/ready/live, claves 1/2 sin expresiones ni
  predicado y dependencias AUTO (`deptype='a'`) a ambas columnas chunk_id/chunk_seq.

La dependencia del índice no se presupone INTERNAL: el código PostgreSQL 17 de
index_create registra dependencias AUTO sobre las columnas simples. La tabla
TOAST sí tiene dependencia INTERNAL hacia su tabla principal. Fuentes:
https://github.com/postgres/postgres/blob/REL_17_STABLE/src/backend/catalog/toasting.c
https://github.com/postgres/postgres/blob/REL_17_STABLE/src/backend/catalog/index.c
https://www.postgresql.org/docs/17/storage-toast.html

Solo los OIDs acreditados por ese conjunto quedan fuera del rechazo
foreign_relation_owner. Todo objeto fuera de identity sin vínculo completo sigue
rechazado, incluidos índices comunes, auxiliares de tablas ajenas y objetos en
events/sales/public/identity_fixture. No se excluye globalmente pg_toast ni se
amplían permisos. Se preservan CASE de secuencias, excepción mínima pg_settings,
diagnósticos sanitizados y comprobación estricta de booleanos.

### Comprobación real preparada después de la migración

Setup utiliza la conexión migradora ya acreditada y consulta únicamente metadatos:
después de cada operación, incluida la primera upgrade, comprueba las tres tablas
propias regulares y su propietario, la ubicación única de alembic_version propia
en identity, auxiliares TOAST y sus índices y la igualdad entre los OIDs propios
fuera de identity y el conjunto acreditado por el mismo clasificador de seguridad.
Para users/user_roles exige tabla TOAST e índice completos.

La fase se anuncia como `B6 setup: verify storage metadata`. Solo si pasa se emite
`B6 storage metadata:` seguido de contadores y un booleano de claves fijas:
identity_tables, version_in_identity, toast_tables, toast_indexes y
unexpected_foreign_owned_relations. Este último debe ser cero: no significa que
no existan auxiliares propios en pg_toast, sino que no hay propiedad ajena sin
justificar. No se imprimen nombres arbitrarios, propietarios, OIDs, contenidos,
DSN ni configuración. No se amplían permisos de aplicación/testing.

La comprobación es parte de setup antes de current, no un nuevo contenedor ni
un caso HTTP adicional. La batería sigue teniendo diez casos reales. El intento
de PostgreSQL debe reconstruir imagen, usar GUID nuevo, superar la comprobación
después de upgrade y completar current/check/upgrade, HTTP y limpieza. Si falla
un vínculo, se conserva el rechazo; no relajar dependencias para forzar el cierre.

Las pruebas offline del SQL comprueban estructura y vínculos declarados; las
señales/datos simulados comprueban fail-closed y salida acotada. No reproducen el
catálogo PostgreSQL ni confirman que TOAST causara el rechazo de la corrida previa.

Validación offline de esta corrección TOAST:

- Focalizadas del coordinador y runner: **290 passed**.
- Suite ordinaria completa: **949 passed**, sin fallos ni skips; una advertencia
  preexistente Starlette/httpx, 227,72 segundos.
- Ruff check: correcto; Ruff format --check: **83 archivos conformes**.
- pip check: sin dependencias rotas; git diff --check: correcto.

Se agregaron 27 casos offline: tres contratos estructurales de catálogo, dieciséis
combinaciones de operación/señal de propiedad y ocho escenarios del comprobador
de metadatos (datos simulados). No se ejecutaron Docker, Compose ni PostgreSQL;
no se modificaron permisos, modelos, migraciones históricas, Event/Sales u OpenSpec.
B6 no se declara finalizado y todos los cambios siguen pendientes de revisión,
sin commit ni push.
