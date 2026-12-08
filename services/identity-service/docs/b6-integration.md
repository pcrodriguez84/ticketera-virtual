# B6 — Preparación final para Docker Desktop / PowerShell

## Estado de evidencia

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

#### Entorno local reproducible para pruebas offline B6

El runner B6 (`integration/runner.py`) verifica versiones exactas antes de
cualquier ejecución: Python 3.12 y `alembic==1.20.1`, `SQLAlchemy==2.1.9`,
`psycopg==3.3.9`, `psycopg-binary==3.3.9`. Las pruebas offline de
`tests/infrastructure/` importan ese runner, por lo que un venv resuelto solo
desde `pyproject.toml` puede fallar con `invalid_contract` si PyPI entrega un
patch posterior (por ejemplo SQLAlchemy 2.1.10). No se debe relajar esa
comprobación: es una garantía de procedencia del runtime B6.

`integration/docker/requirements.in` es la fuente de verdad de esas versiones.
No se puede pasar directamente como constraints (`pip install -c ...`): pip 26
rechaza las declaraciones con extras (`ERROR: Constraints cannot have extras`)
por `psycopg[binary]==3.3.9`. La alternativa reproducible mínima, sin duplicar
la lista de versiones, es instalar las dependencias del servicio y luego aplicar
ese archivo como requirements:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install '.[dev]'
.venv/bin/python -m pip install -r integration/docker/requirements.in
.venv/bin/python -m pip check
.venv/bin/python - <<'PY'
from importlib.metadata import version
print((version("alembic"), version("sqlalchemy"), version("psycopg"), version("psycopg-binary")))
PY
```

Debe imprimir `('1.20.1', '2.1.9', '3.3.9', '3.3.9')`. Desde la raíz del
servicio, las pruebas offline se ejecutan con ese intérprete:

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" .venv/bin/python -m pytest -ra -p no:cacheprovider
```

En PowerShell, sustituir `.venv/bin/python` por `.venv\Scripts\python.exe`. No
se instala nada global ni se modifican las versiones declaradas en
`pyproject.toml`.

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
permisos efectivos aún necesitan validación Docker Desktop real.

La frontera de confianza es el operador local, el Compose revisado y su daemon;
no un JSON/flag de autorización. No se aceptan DSN externos. Las guardas dentro
del contenedor exigen mounts tmpfs, endpoint fijo y cuentas/base del run. Un run
parcial no se adopta: limpiar y generar nuevo GUID.

## Migraciones y nueve casos reales

Se comparte el constructor SQL B3 sin fabricar manifiestos de recursos. Se crean
administrador, migrador, aplicación y pruebas separados. El migrador es dueño de
identity sin privilegios administrativos; la aplicación recibe SELECT/INSERT y
las pruebas añaden UPDATE/DELETE sobre datos sintéticos. Se conservan marcador,
controles de destino/versión/permisos/transacción y el coordinador `run_migration`.

UPGRADE → CURRENT → CHECK → UPGRADE, con comparación de catálogo/revisión tras
cada operación, y verificación de PK, FK, UNIQUE, CHECK y nulabilidad. No se cambia
env.py, revisiones históricas o modelos; no hay create_all/stamp/simulación SQL.
Los señuelos B3 events/sales se crean únicamente dentro de esta base descartable,
sin contactar servicios o datos de otros integrantes. El runner histórico B3
permanece cerrado y su matriz completa no se declara ejecutada.

Los nueve casos conservan los nombres y objetivos B4/B5/B6. Los dos casos HTTP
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
una ejecución de los nueve casos. Compartir ese listado junto con el resultado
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

Este nuevo intento sigue pendiente de ejecución por el usuario. OpenCode no
descargó paquetes ni recibió/versionó el certificado corporativo.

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
    if ($LASTEXITCODE -ne 0 -or -not $Network[0].Internal -or $Network[0].Driver -ne 'bridge') { throw 'La red B6 debe ser bridge interna' }
    $VolumeNames = @('admin', 'application', 'testing', 'keys') | ForEach-Object { "$($env:IDENTITY_B6_PROJECT)_$_" }
    $Volumes = docker volume inspect @VolumeNames | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0) { throw 'Fallo inspeccion de volumenes B6' }
    foreach ($v in $Volumes) {
        if ($v.Labels.'com.docker.compose.project' -ne $env:IDENTITY_B6_PROJECT -or
            $v.Driver -ne 'local' -or $v.Options.type -ne 'tmpfs' -or $v.Options.device -ne 'tmpfs' -or
            $v.Options.o -ne 'size=2m,uid=10001,gid=10001,mode=0755') { throw 'Volumen no efimero o ajeno a B6' }
    }
    foreach ($c in $Containers) {
        if ($c.Config.Labels.'com.docker.compose.project' -ne $env:IDENTITY_B6_PROJECT -or $c.State.Running -or $c.HostConfig.Privileged) { throw 'Contenedor ajeno, activo o privilegiado' }
        if ($null -ne $c.HostConfig.PortBindings -and @($c.HostConfig.PortBindings.PSObject.Properties).Count -gt 0) { throw 'No se permiten puertos publicados' }
        if (@($c.Mounts | Where-Object { $_.Type -eq 'bind' }).Count -ne 0) { throw 'No se permiten bind mounts host' }
        $Service = $c.Config.Labels.'com.docker.compose.service'
        $ExpectedImage = if ($Service -eq 'postgres-integration') { $PgId } else { $B6ImageId }
        if ($c.Image -ne $ExpectedImage) { throw 'Imagen distinta de la inspeccionada' }
        if ($Service -eq 'prepare') {
            if ($c.HostConfig.NetworkMode -ne 'none') { throw 'Prepare debe estar sin red' }
        } elseif (@($c.NetworkSettings.Networks.PSObject.Properties.Name).Count -ne 1 -or $c.NetworkSettings.Networks.PSObject.Properties.Name -ne "$($env:IDENTITY_B6_PROJECT)_isolated") { throw 'Red ajena al proyecto' }
        if ($Service -eq 'postgres-integration') {
            if ($c.HostConfig.Tmpfs.PSObject.Properties.Name -notcontains '/var/lib/postgresql/data') { throw 'PGDATA no es tmpfs' }
            if (@($c.Mounts | Where-Object { $_.Destination -eq '/var/lib/postgresql/data' -and $_.Type -ne 'tmpfs' }).Count -gt 0) { throw 'PGDATA persistente/anonimo no permitido' }
        } elseif ($c.Config.User -ne '10001:10001' -or -not $c.HostConfig.ReadonlyRootfs) { throw 'Permisos de job inesperados' }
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

Resultado esperado, **todavía no obtenido**: setup exit 0, Identity healthy,
`9 passed`, tests exit 0 y cero recursos restantes. No repetir `up` sobre los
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

## Riesgos pendientes de ejecución real

El usuario intentó el primer build: base y COPY funcionaron, pero pip falló por TLS.
No se completó la imagen. El reintento con CA BuildKit, parser Compose 5.7.0,
entrypoint PostgreSQL, healthchecks, mounts tmpfs, permisos SQL, Alembic y HTTP de
Uvicorn siguen pendientes. La revisión es estática y las pruebas offline no
sustituyen esas comprobaciones. Si aparece un
fallo real, revisar su fase con la salida sanitizada antes de ajustar el código;
no debilitar restricciones, usar bases compartidas o falsear un resultado aprobado.

No se modifica Event, Sales, Compose raíz, devcontainer, OpenAPI/OpenSpec,
migraciones históricas ni funcionalidades productivas de Identity.

## Resultados de esta revisión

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

No se ejecutaron PowerShell, parser Compose, build, PostgreSQL ni Uvicorn real
desde OpenCode. No se instalaron/descargaron dependencias o imágenes. Los nueve
casos reales siguen pendientes hasta que el usuario complete el procedimiento
Docker Desktop y comparta sus resultados.
