# B7 — Reejecución diagnóstica segura desde Docker Desktop

## Estado actual — B7 consolidado y archivado el 2026-12-08

Capacidad principal: [identity-role-administration](../../../openspec/specs/identity-role-administration/spec.md),
**11 requisitos y 42 escenarios**. Change:
[2026-12-08-identity-admin-role-management](../../../openspec/changes/archive/2026-12-08-identity-admin-role-management/),
con sus cinco artefactos íntegros y **14/14 tareas completas**.

OpenSpec **2.0.0** completó `archive identity-admin-role-management --yes --json`,
sin sync previo. Validación estricta de la capacidad correcta; validación de
archivados **1 passed, 0 failed**; equivalencia normativa exacta y hashes de los
cinco artefactos conservados. Registro de hashes y alcance en b7-administration.md.

El cierre R-01/R-04 corresponde al COMMIT 1 local
`fd3d75c565ebf361c30136541056bac98d98f404`; evidencia y límites en
b6-coordinator-review.md. Este archivado es un BUILD documental separado y queda
pendiente del **COMMIT 2**, sin staging ni PUSH. No se ejecutaron Docker/PostgreSQL
ni nuevas pruebas funcionales por efecto del archivado.

Se conserva a continuación el procedimiento y la evidencia originales B7 para
trazabilidad y futuras reproducciones. Las afirmaciones sobre R-01/R-04 pendientes
describen el cierre histórico de B7, no su estado posterior al COMMIT 1. Las cifras
1117 offline/20 reales B7 no se sustituyen por los resultados posteriores de B6.

## Propósito y límites del procedimiento original (histórico)

**Estado final:** tercera integración real satisfactoria, ejecutada por el usuario
con PostgreSQL 17 en Docker Desktop: **20 passed in 34.96s**, cero fallos/errores.
Imagen Identity:
`sha256:690dff4d0f9923d7899e8c605cb0745830afca9ea357800ffeb006cb48539b10`.
Proyecto: `identity-b6-187aefdfc1e9476b9bfba0b1a660bd14`.
Prepare, PostgreSQL e Identity saludables; setup correcto. Compose informó la
eliminación de cinco contenedores, cuatro volúmenes y la red aislada, sin errores
observados en el resultado compartido. Se cierran 5.1, 8.1 y 10.2 con esta evidencia
aportada por el usuario. Las **1117 pruebas offline** son una validación separada.
R-01/R-04 de B6 siguen pendientes independientes. No se ejecutó Docker desde
OpenCode. El procedimiento siguiente se conserva para futuras corridas; ya no es
un bloqueo de B7. Informe e inventario: `b7-precommit-review.md`.

La primera ejecución informó 11 passed, 2 failed y 7 errors sobre 20 casos.
La segunda corrida informó **10 passed, 3 failed y 7 errors**. Su traza segura
identificó el rechazo del contador en `_change_role():99`, después de retornar
`execute()`, en BOOTSTRAP_EXECUTION, sin SQLSTATE. Se aplicó la corrección aprobada
`preserve_rowcount=True` (SQLAlchemy >=2.0.28), conservando `rowcount != 1` y las
opciones DELETE. No se registró el valor exacto del contador en la imagen fallida.
En esa etapa se solicitó reconstruir la imagen y usar nuevo RUN_ID con los bloques
siguientes. Los 7 errores de fixture de las corridas fallidas no acreditaban sus cuerpos de
prueba. No se modificaron ACL para forzar el resultado.

CLI conserva stdout y exit codes; en errores técnicos agrega a stderr un JSON
B7_SAFE_DIAGNOSTIC con etapas CONFIGURATION, ADMIN_CONNECTION, ADMIN_ISOLATION,
ADMIN_LOCK, BOOTSTRAP_PRIVILEGES_QUERY/REJECTED, BOOTSTRAP_ACCESS_QUERY/REJECTED,
BOOTSTRAP_EXECUTION o DATABASE_CLOSE. Checks solo muestran nombres internos y
estados true/false/null/missing/unexpected/mismatch, no valores ni usuarios/DSN.
El API B7 conserva ErrorResponse y agrega la misma proyección privada ante 500.

La proyección recorre causas/contextos disponibles aunque estén suprimidos para
tracebacks normales, pero solo emite tipos/SQLSTATE de listas cerradas y hasta
cuatro ubicaciones de código por excepción (ruta relativa fija, función y línea).
No emite SQL, mensajes/args, parámetros, objetos de configuración, locales,
passwords, hashes, JWT o claves. Un diagnóstico no disponible no autoriza a
inferir la causa. Se mantienen los límites de memoria/contextos disponibles;
no se reactivan cadenas descartadas deliberadamente por otros componentes.

integration.safe_diagnostics es un plugin **opt-in** de pytest: distingue setup,
call y teardown, conserva FAILED/ERROR/exit code y reemplaza representaciones
arbitrarias y capturas por metadatos. El helper de CLI revalida incluso su JSON
de hijo; nunca reenvía stderr/stdout crudo. Un fallo del propio formateador se
reduce a UNKNOWN_STAGE, no a un traceback interno de pytest.

No usar -s, --showlocals, -vv o --tb=short/long; no imprimir env, PEM o inspecciones
Config.Env. --disable-warnings oculta contenido de la sección de warnings, no
desactiva tests ni convierte sus fallos en aprobaciones. Un test offline en un
subproceso prueba mensajes, capturas, warnings e IDs sintéticos sensibles y
conserva 2 failed/1 error sin revelar esos valores. No es evidencia PostgreSQL.

## 1. Reconstrucción e imágenes (usuario, no OpenCode)

Desde la raíz del servicio en PowerShell, repetir las comprobaciones del bloque A
de b6-integration.md (contexto Linux/AMD64, imágenes locales e IDs), sin pulls
automáticos. Conservar $PgId y $PythonId. No reutilizar contenedores o secretos.
Este documento no cambia el Compose raíz ni el comando normal de tests.

```powershell
Set-Location 'C:\Proyectos\Ticketera\ticketera-virtual\services\identity-service'
$ErrorActionPreference = 'Stop'
$env:DOCKER_BUILDKIT = '1'
$env:IDENTITY_B6_IMAGE = 'identity-b6:local'
$env:IDENTITY_B6_POSTGRES_IMAGE = 'postgres:17'
$CaPath = 'C:\Certificados\ca-corporativa.pem'
if (-not (Test-Path -LiteralPath $CaPath -PathType Leaf)) { throw 'Falta PEM de CA publica corporativa' }
docker build --pull=false --platform linux/amd64 --progress=plain --secret "id=corporate_ca,src=$CaPath" -t $env:IDENTITY_B6_IMAGE -f Dockerfile .
if ($LASTEXITCODE -ne 0) { throw 'Fallo build; no continuar' }
$B6ImageId = docker image inspect $env:IDENTITY_B6_IMAGE --format '{{.Id}}'
if ($LASTEXITCODE -ne 0) { throw 'Fallo inspeccion de imagen reconstruida' }
```

En una red sin CA corporativa, utilizar el build sin --secret del bloque B
existente. No desactivar TLS. El secret anterior es CA pública, no credencial.
Registrar el nuevo ID de imagen y fuente/diff; identity-b6:local por sí solo no
demuestra qué código está ejecutándose. No se construyó ninguna imagen aquí.

## 2. Nuevo RUN_ID y override temporal sin secretos

Este reemplaza **solo la preparación de variables/ComposeArgs del bloque C**.
El override es un archivo temporal fuera del repositorio y solo cambia argv de
tests. El usuario lo crea explícitamente; no se modifica integration/compose.yaml.
Se siguen creando exactamente cinco contenedores y usando los mismos mounts,
red, usuarios, privilegios y ausencia de puertos.

```powershell
$env:IDENTITY_B6_RUN_ID = [guid]::NewGuid().ToString('N')
$env:IDENTITY_B6_PROJECT = "identity-b6-$($env:IDENTITY_B6_RUN_ID)"
$DiagnosticOverride = Join-Path ([IO.Path]::GetTempPath()) "identity-b7-diag-$($env:IDENTITY_B6_RUN_ID).yaml"
$RepoRoot = git rev-parse --show-toplevel
if ($LASTEXITCODE -ne 0) { throw 'Fallo comprobacion del repositorio' }
$RepoPrefix = [IO.Path]::GetFullPath($RepoRoot.Trim()).TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
if ([IO.Path]::GetFullPath($DiagnosticOverride).StartsWith($RepoPrefix, [StringComparison]::OrdinalIgnoreCase)) { throw 'El override debe quedar fuera del repositorio' }
$DiagnosticYaml = @'
services:
  tests:
    command:
      - python
      - -m
      - pytest
      - -o
      - addopts=
      - -q
      - --tb=no
      - --show-capture=no
      - --disable-warnings
      - -p
      - no:cacheprovider
      - -p
      - integration.safe_diagnostics
      - integration/persistence_cases.py
      - integration/authentication_cases.py
      - integration/functional_cases.py
      - integration/administration_cases.py
'@
# CreateNew evita sobrescribir un archivo ajeno, incluso ante una colision.
$Stream = [IO.File]::Open($DiagnosticOverride, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
try {
    $Bytes = [Text.Encoding]::UTF8.GetBytes($DiagnosticYaml)
    $Stream.Write($Bytes, 0, $Bytes.Length)
} finally {
    $Stream.Dispose()
}
$ComposeArgs = @('--env-file', 'integration/compose.env', '-f', 'integration/compose.yaml', '-f', $DiagnosticOverride, '-p', $env:IDENTITY_B6_PROJECT)
```

## 3. Preflight y ejecución protegida

Conservar el mismo RUN_ID y ComposeArgs del paso 2. El bloque siguiente reproduce
las inspecciones y ejecución del bloque D de B6, después del preflight, y añade
solo la gestión del archivo temporal. No volver a ejecutar las asignaciones C
antiguas, que perderían el override.

```powershell
$ExecutionEntered = $false
$ExecutionFinished = $false
try {
    docker compose @ComposeArgs config --quiet
    if ($LASTEXITCODE -ne 0) { throw 'Configuracion diagnostica invalida' }
    $OldContainers = @(docker container ls -aq --filter "name=$($env:IDENTITY_B6_PROJECT)")
    if ($LASTEXITCODE -ne 0) { throw 'Fallo preflight contenedores' }
    $OldNetworks = @(docker network ls -q --filter "name=$($env:IDENTITY_B6_PROJECT)")
    if ($LASTEXITCODE -ne 0) { throw 'Fallo preflight redes' }
    $OldVolumes = @(docker volume ls -q --filter "name=$($env:IDENTITY_B6_PROJECT)")
    if ($LASTEXITCODE -ne 0) { throw 'Fallo preflight volumenes' }
    if ($OldContainers.Count + $OldNetworks.Count + $OldVolumes.Count -ne 0) { throw 'Colision; no adoptar ni limpiar recursos existentes' }

    $ExecutionEntered = $true
    try {
        docker compose @ComposeArgs create --no-build --pull never
        if ($LASTEXITCODE -ne 0) { throw 'Fallo create B7' }
        $Ids = @(docker compose @ComposeArgs ps -aq)
        if ($LASTEXITCODE -ne 0 -or $Ids.Count -ne 5) { throw 'Se esperaban cinco contenedores' }
        $Containers = docker inspect @Ids | ConvertFrom-Json
        if ($LASTEXITCODE -ne 0) { throw 'Fallo inspeccion de contenedores' }
        $NetworkIds = @(docker network ls -q --filter "label=com.docker.compose.project=$($env:IDENTITY_B6_PROJECT)")
        if ($LASTEXITCODE -ne 0 -or $NetworkIds.Count -ne 1) { throw 'Se esperaba una sola red' }
        $Network = docker network inspect $NetworkIds[0] | ConvertFrom-Json
        if ($LASTEXITCODE -ne 0 -or -not $Network[0].Internal -or $Network[0].Driver -ne 'bridge' -or
            $Network[0].Name -ne "$($env:IDENTITY_B6_PROJECT)_isolated" -or
            $Network[0].Labels.'com.docker.compose.project' -ne $env:IDENTITY_B6_PROJECT) { throw 'Red interna propia requerida' }
        $FullIds = @($Containers | ForEach-Object { $_.Id })
        foreach ($participant in $Network[0].Containers.PSObject.Properties.Name) {
            if ($participant -notin $FullIds) { throw 'Participante ajeno en red' }
        }
        $VolumeNames = @('admin', 'application', 'testing', 'keys') | ForEach-Object { "$($env:IDENTITY_B6_PROJECT)_$_" }
        $ActualVolumes = @(docker volume ls -q --filter "label=com.docker.compose.project=$($env:IDENTITY_B6_PROJECT)")
        if ($LASTEXITCODE -ne 0 -or @(Compare-Object $VolumeNames $ActualVolumes).Count -ne 0) { throw 'Volumenes inesperados' }
        $Volumes = docker volume inspect @VolumeNames | ConvertFrom-Json
        if ($LASTEXITCODE -ne 0) { throw 'Fallo inspeccion de volumenes' }
        foreach ($v in $Volumes) {
            if ($v.Labels.'com.docker.compose.project' -ne $env:IDENTITY_B6_PROJECT -or
                $v.Labels.'com.docker.compose.volume' -notin @('admin', 'application', 'testing', 'keys') -or
                $v.Driver -ne 'local' -or $v.Options.type -ne 'tmpfs' -or $v.Options.device -ne 'tmpfs' -or
                $v.Options.o -ne 'size=2m,uid=10001,gid=10001,mode=0755') { throw 'Volumen no efimero o ajeno' }
        }
        $ExpectedServices = @('prepare', 'postgres-integration', 'setup', 'identity', 'tests')
        $SeenServices = @($Containers | ForEach-Object { $_.Config.Labels.'com.docker.compose.service' })
        if (@(Compare-Object $ExpectedServices $SeenServices).Count -ne 0) { throw 'Servicios inesperados' }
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
            if ($null -ne $c.HostConfig.PortBindings -and @($c.HostConfig.PortBindings.PSObject.Properties).Count -gt 0) { throw 'Puertos publicados prohibidos' }
            if (@($c.Mounts | Where-Object { $_.Type -eq 'bind' }).Count -ne 0) { throw 'Bind mounts prohibidos' }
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
            if ($ActualMounts.Count -ne $ExpectedMounts[$Service].Count) { throw 'Faltan mounts' }
            $ExpectedImage = if ($Service -eq 'postgres-integration') { $PgId } else { $B6ImageId }
            if ($c.Image -ne $ExpectedImage) { throw 'Imagen distinta de la inspeccionada' }
            if ($Service -eq 'prepare') {
                if ($c.HostConfig.NetworkMode -ne 'none') { throw 'Prepare debe estar sin red' }
            } elseif (@($c.NetworkSettings.Networks.PSObject.Properties.Name).Count -ne 1 -or $c.NetworkSettings.Networks.PSObject.Properties.Name -ne "$($env:IDENTITY_B6_PROJECT)_isolated") { throw 'Red ajena' }
            if ($Service -eq 'postgres-integration') {
                if ($c.HostConfig.Tmpfs.PSObject.Properties.Name -notcontains '/var/lib/postgresql/data') { throw 'PGDATA debe ser tmpfs' }
                if (@($c.Mounts | Where-Object { $_.Destination -eq '/var/lib/postgresql/data' -and $_.Type -ne 'tmpfs' }).Count -gt 0) { throw 'PGDATA persistente prohibido' }
            } elseif ($c.Config.User -ne '10001:10001' -or -not $c.HostConfig.ReadonlyRootfs -or
                'ALL' -notin $c.HostConfig.CapDrop -or
                'no-new-privileges:true' -notin $c.HostConfig.SecurityOpt) { throw 'Privilegios de job inesperados' }
        }
        docker compose @ComposeArgs up -d --no-recreate --no-build --pull never --wait --wait-timeout 180 identity
        if ($LASTEXITCODE -ne 0) { throw 'Fallo arranque/health' }
        docker compose @ComposeArgs up --no-deps --no-recreate --no-build --pull never --abort-on-container-exit --exit-code-from tests tests
        if ($LASTEXITCODE -ne 0) { throw 'Fallaron pruebas; revisar B7_DIAGNOSTIC' }
    } catch {
        docker compose @ComposeArgs ps -a
        docker compose @ComposeArgs logs --no-color --tail 100 prepare postgres-integration setup identity tests
        throw
    } finally {
        docker compose @ComposeArgs down --volumes --timeout 10
        if ($LASTEXITCODE -ne 0) { throw 'Fallo cleanup; conservar proyecto para revision' }
        $LeftContainers = @(docker container ls -aq --filter "label=com.docker.compose.project=$($env:IDENTITY_B6_PROJECT)")
        if ($LASTEXITCODE -ne 0) { throw 'Fallo verificacion final de contenedores' }
        $LeftNetworks = @(docker network ls -q --filter "label=com.docker.compose.project=$($env:IDENTITY_B6_PROJECT)")
        if ($LASTEXITCODE -ne 0) { throw 'Fallo verificacion final de redes' }
        $LeftVolumes = @(docker volume ls -q --filter "label=com.docker.compose.project=$($env:IDENTITY_B6_PROJECT)")
        if ($LASTEXITCODE -ne 0) { throw 'Fallo verificacion final de volumenes' }
        if ($LeftContainers.Count + $LeftNetworks.Count + $LeftVolumes.Count -ne 0) { throw 'Quedan recursos propios sin limpiar' }
    }
    $ExecutionFinished = $true
} finally {
    # Este finally exterior solo elimina el override propio creado con CreateNew.
    if (-not $ExecutionEntered -or $ExecutionFinished) {
        Remove-Item -LiteralPath $DiagnosticOverride -ErrorAction Stop
    } else {
        Write-Host "Conservar override para diagnostico/cleanup excepcional: $DiagnosticOverride"
    }
}
```

Los comandos de ejecución **dentro del bloque D**, no aislados de las guardas,
siguen siendo los mismos:

```powershell
docker compose @ComposeArgs create --no-build --pull never
# Inspeccion completa obligatoria antes de up.
docker compose @ComposeArgs up -d --no-recreate --no-build --pull never --wait --wait-timeout 180 identity
docker compose @ComposeArgs up --no-deps --no-recreate --no-build --pull never --abort-on-container-exit --exit-code-from tests tests
```

El finally interior ejecuta down --volumes y comprueba cero contenedores/redes/
volúmenes propios. El exterior elimina solo el archivo temporal creado si el run
termina normalmente o el preflight aborta por colisión (en ese caso no se ejecuta
D ni down). Si D lanza un error, conserva el override para que ComposeArgs siga
siendo utilizable incluso si falló la limpieza; después de comprobar cleanup se
retira manualmente con `Remove-Item -LiteralPath $DiagnosticOverride`. Si se
interrumpe la terminal, conservar proyecto/RUN_ID para la limpieza excepcional
documentada; no adivinar recursos ni usar prune. No se ejecutan estos comandos
desde OpenCode y no se cambió el procedimiento normal por cuenta del agente.

## Evidencia que devolver

- ID de imagen, nuevo proyecto y versión PostgreSQL.
- Resumen de resultados y estados/cleanup.
- Líneas `B7_DIAGNOSTIC` emitidas por pytest; incluyen `when=setup` para fixtures,
  `when=call` para aserciones del test y el paso CLI esperado/obtenido.
- JSON `B7_SAFE_DIAGNOSTIC` de CLI/API, ya proyectados dentro de los anteriores
  o en logs del servicio. No compartir stderr bruto de hijos, env ni inspecciones
  completas: el helper deliberadamente los descarta.

Ejemplo de significado, no salida obtenida: BOOTSTRAP_ACCESS_REJECTED más un check
interno indica rechazo de la política; ADMIN_CONNECTION apunta a apertura de
conexión; ADMIN_ISOLATION/ADMIN_LOCK separan aislamiento y bloqueo; query stages
con ProgrammingError/SQLSTATE sitúan la consulta original sin mostrar SQL. Un
UNKNOWN_STAGE o ausencia de datos no justifica atribuir causa ni modificar ACL.
El negativo de cuenta de aplicación ahora tiene su propio control positivo de
bootstrap, sin depender de login/JWT, y exige la causa concreta de rechazo. Si
ese control sigue fallando, será FAILED en lugar de la antigua aprobación genérica;
los consumidores de administrator pueden seguir mostrando ERROR de fixture.

## Validación offline de la instrumentación (anterior a preserve_rowcount)

Suite completa: **1101 passed**, sin fallos/skips, una advertencia histórica
Starlette/httpx; 416,16 s. Focalizadas B7/diagnóstico: **152 passed**. Ruff check,
formato (99 archivos), pip check, OpenSpec strict y git diff --check correctos.
OpenAPI tipado/equivalencia y ocho ejemplos validados; YAML del override válido
y limitado al comando tests. Colección con plugin: 20 casos, no ejecución real.
No hay parser pwsh en OpenCode; no se ejecutaron PowerShell, Docker, PostgreSQL
ni servicios externos. No se declara corregida la causa operativa sin sus datos.

## Validación vigente de preserve_rowcount

**1117 passed**, una advertencia histórica Starlette/httpx, 410,03 s. Las **16**
regresiones nuevas usan SQLAlchemy real con SQLite en memoria y cursor de cierre
sintético: reproducen pérdida de contador sin preservación, validan INSERT/DELETE,
rollback de contadores inválidos y bootstrap transaccional/idempotente. No prueban
PostgreSQL ni sus permisos. Ruff check/formato (100 archivos), pip check y OpenSpec
strict correctos; OpenAPI tipado, 51 refs y compatibilidad contractual verificados.
Las tareas 5.1, 8.1 y 10.2 quedaron pendientes entonces y se cierran con la tercera
integración real documentada al inicio. El comando
opt-in, las guardas y el cleanup anteriores siguen siendo el procedimiento de
reejecución; no se ejecutaron desde OpenCode.
