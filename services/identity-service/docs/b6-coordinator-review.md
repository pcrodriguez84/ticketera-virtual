# B6 R-01/R-04 — cierre técnico y documental validado

## Estado y alcance

Base publicada: `9358598e6cbcf3856064e7b16c47db03e3869c89`, rama
`feature/identity-service`. El usuario aprobó el BUILD y luego esta Fase A de
cierre documental. **R-01 y R-04 quedan cerrados en el alcance acordado** con la
segunda corrida real satisfactoria y las regresiones offline del BUILD correctivo.
La evidencia operativa procede del usuario; OpenCode no ejecutó ni inspeccionó
Docker/PostgreSQL. Los 1117 passed offline y 20 passed reales originales B7 siguen
siendo antecedentes distintos. B7 conserva 14/14 tareas, sin sync/archive.

## Evidencia de cierre — segunda integración real satisfactoria

Registro documental: 2026-12-08. Se conservan exactamente los metadatos aportados:

| Evidencia | Resultado |
| --- | --- |
| Entorno | PostgreSQL 17 y Docker Desktop |
| Proyecto descartable | `identity-b6-393928a59df34f1390a7e77ad15da11f` |
| RUN_ID | `393928a59df34f1390a7e77ad15da11f` |
| Imagen Identity | `sha256:fd4b9b632a7adb31a5c99bf7b645311d0ab07f7f7eb2978b7e99391469c6f01e` |
| Prepare / PostgreSQL / Identity | healthy |
| Setup | Completado satisfactoriamente |
| R-01 | **24/24 R01_CASE_PASSED**, R01_SECURITY_PASSED |
| Positivos iniciales | **4** |
| Restauraciones por caso | **24**, satisfactorias |
| Comprobación final | Satisfactoria |
| PostgreSQL/HTTP | **20 passed in 24.68s**, tests exit code 0 |
| Cleanup completo informado | Cinco contenedores, cuatro volúmenes y red aislada eliminados |

Tres niveles de evidencia que no deben sumarse ni intercambiarse:

1. **1219 passed offline**, 118 focalizadas: código correctivo y regresiones,
   con Ruff/formato/pip check/OpenSpec strict correctos. Resultados del BUILD
   anterior, no una nueva ejecución durante este cierre documental.
2. **24 negativos R-01 en setup**, cuatro positivos iniciales, 24 restauraciones
   y comprobación final: PostgreSQL real. No son casos pytest.
3. **20 tests PostgreSQL/HTTP** de la batería existente, en 24,68 s: ejecución
   real distinta de la matriz de setup y de las corridas B6/B7 históricas.

### Criterios de aceptación satisfechos y límites

- **R-01 cerrado:** todos los casos de la matriz aprobada acreditan el efecto de
  la perturbación, rechazo específico, ausencia de despacho indebido, estado
  transaccional correcto y restauración; resumen final satisfactorio y setup
  habilitando Identity. No se declara exhaustividad de todas las políticas y
  combinaciones posibles del coordinador ni de la matriz B3 histórica completa.
- **R-04 cerrado:** regresiones offline acreditan identidad/tipo del fallo
  principal, errores secundarios sanitizados, intentos de limpieza independientes
  y fallo ante errores no resueltos. La corrida real aprueba el flujo normal de
  permisos/comparación de señuelos de functional_cases. No se afirman fallos
  dobles espontáneos ni inyección de esos fallos en PostgreSQL; el camino B3 de
  autogeneración conserva su evidencia offline, no se presenta como ejecutado real.
- La allowlist y guardas B3, PROVENANCE_UNAVAILABLE y prioridad CLEANUP_FAILED
  permanecen intactas. Las credenciales administrativas siguen restringidas a setup.
- Se conservan las limitaciones existentes: stdout no durable, claims de JWT
  anteriores y garantías de invariantes para escritores que respetan el protocolo.
- El éxito de la segunda corrida valida el BUILD corregido, **no identifica
  retrospectivamente la primera instrucción fallida** en baseline/BASELINE.

La fecha/hora de ejecución y versión menor no se reconstruyen. El cleanup es el
resultado aportado por el usuario, sin una inspección independiente de OpenCode.

### Alcance de BUILD A y propuesta de commit 1

Esta fase actualiza únicamente cinco documentos: README, b6-integration.md,
b6-coordinator-review.md, bitacora.md y development.md. Conserva código, pruebas,
procedimientos operativos y evidencias históricas. Los apartados de preparación
siguientes registran el estado anterior: sus referencias a pendientes o próxima
corrida no prevalecen sobre este cierre. El procedimiento A/B/C se mantiene para
futuras reproducciones y no como requisito de otra corrida para cerrar R-01/R-04.

El candidato del commit 1 incluye los **15 archivos Identity** del BUILD acumulado
(11 modificados/4 nuevos), con implementación, pruebas y documentación ya revisadas.
Mensaje: `fix(identity): cerrar pendientes R-01 y R-04 de B6`. Pendiente de revisión
y autorización de staging/commit; no se ejecuta publicación. La consolidación y
el archivo B7 pertenecen a la Fase B y al segundo commit, todavía no ejecutados.

Verificaciones de BUILD A: cambian exactamente los cinco documentos autorizados;
los otros 241 archivos versionados/sin seguimiento conservan su hash agregado.
Inventario acumulado 15 (11 modificados/4 nuevos), rama/HEAD preservados e índice
vacío. git diff --check y revisión de whitespace de nuevos correctos; búsqueda de
patrones de secretos sin candidatos. OpenSpec strict correcto, B7 activo 14/14.
Estos controles documentales son nuevos; pytest/Ruff/pip conservan la evidencia
aprobada del BUILD correctivo, sin atribuirles una ejecución en esta fase.

## Historial de implementación y validación anterior al cierre

### Primera ejecución real R-01/R-04 — setup fallido

Evidencia aportada por el usuario sobre PostgreSQL **17**, Docker Desktop:

- Imagen: `sha256:fe5ac1244b1b47726eab2979328d284af94e5ff2882f30419472b01c49ad4c62`.
- Proyecto: `identity-b6-942ec0713714434d86e10e724d1b2be7`.
- Prepare y PostgreSQL saludables; **setup exit 1**; Identity no iniciado y
  pruebas PostgreSQL/HTTP no ejecutadas.
- `R01_SECURITY_FAILURE case=baseline stage=BASELINE`.
- Compose eliminó cinco contenedores, cuatro volúmenes y la red aislada.

Ese código genérico no identifica el primer punto fallido: puede corresponder al
ciclo positivo, snapshot, auxiliares o flags. No se recibió un SQLSTATE ni una
subetapa; no se atribuye retrospectivamente la causa exacta a esta imagen. No hay
evidencia aportada de negativos aprobados y los veinte casos HTTP no se ejecutaron.

### Corrección acotada autorizada después del diagnóstico

El snapshot de columnas usaba `aclexplode(COALESCE(a.attacl,'{}'::aclitem[]))`.
El literal genérico vacío tiene dimensión cero, mientras PostgreSQL 17 exige una
ACL unidimensional en aclexplode/check_acl. Se sustituye **únicamente** esa
expresión por `aclexplode(a.attacl)`. Al ser una función estricta, NULL no produce
filas y ARRAY conserva una lista vacía; una ACL explícita conserva sus entradas.
La normalización de ACL de relaciones con acldefault permanece intacta.

Es un defecto semántico identificado en el harness y la hipótesis principal para
el snapshot, **no una reproducción de PostgreSQL real desde OpenCode ni prueba de
que fuera el primer error de la corrida fallida**. La siguiente imagen debe
superar ese punto y acreditar la matriz completa sin retirar ningún control.

El diagnóstico sigue conteniendo solo code/case/stage. Se agregan 16 subetapas:

| Área | Etapas nuevas permitidas |
| --- | --- |
| Positivos | POSITIVE_DOWNGRADE, POSITIVE_UPGRADE, POSITIVE_CURRENT, POSITIVE_CHECK |
| Snapshot | SNAPSHOT_RELATIONS, SNAPSHOT_SCHEMAS, SNAPSHOT_COLUMNS, SNAPSHOT_CONSTRAINTS, SNAPSHOT_MEMBERSHIPS, SNAPSHOT_DATA, SNAPSHOT_HASH |
| Auxiliares | SCAFFOLD_ROLE, SCAFFOLD_SEQUENCE, SCAFFOLD_OWNER, SCAFFOLD_ACL |
| Flags | BASELINE_FLAGS |

Se mantienen BASELINE/PREPARE/EFFECT/REJECTION/STATE/RESTORE: **22 etapas cerradas**.
No se agregan mensajes, tipos de excepción, SQLSTATE, SQL, DSN ni valores de datos
al diagnóstico. El snapshot inicial conserva el nombre del caso y no inicia una
perturbación si falla. Una subetapa precisa se conserva en el recorrido de error;
RESTORE sigue prevaleciendo si falla la restauración, con aborto del setup.

Solo se añadieron clasificación local y seguimiento de etapa, sin cambiar la
coordinación productiva, transacciones, matriz de 24 controles ni R-04. Las nuevas
regresiones ejecutan la función _snapshot real con transporte simulado y verifican
el SQL construido, ACL ausentes/explícitas, fingerprints, rollback y clasificación.
No interpretan SQL con un motor PostgreSQL y no se presentan como evidencia real.

Definiciones originales: `b6-integration.md`, líneas históricas 77–94. R-01 pide
negativos reales del coordinador, no solo los negativos de la cuenta aplicación.
R-04 pide conservar el error principal cuando también falla la comparación de
señuelos del finally. No modifica la prioridad CLEANUP_FAILED del runtime B3.

## R-01 — matriz implementada

`integration/coordinator_security_checks.py` se invoca desde setup tras el baseline
de migraciones y **antes de crear/conceder permisos a aplicación/testing/bootstrap**.
No cambia Compose, mounts, servicios ni `migration_online.py`. La guarda B3
PROVENANCE_UNAVAILABLE permanece intacta: no se usan manifiestos o capabilities
inventados. La procedencia Docker sigue a cargo del operador y las inspecciones
del launcher; las comprobaciones internas no la sustituyen.

| Casos (nombres JSON) | Operación | Perturbación efectiva / rechazo exigido |
| --- | --- | --- |
| table_insert, table_update, table_references, table_maintain | CURRENT | Grant de tabla efectivo; PRIVILEGE_POLICY_REJECTED / foreign_table_write |
| column_insert, column_update, column_references | CURRENT | Grant de columna efectivo sin grant equivalente de tabla; foreign_column_write |
| public_table, public_column | CURRENT | ACL con grantee PUBLIC y permiso efectivo; foreign_table_write o foreign_column_write |
| membership_noinherit | CURRENT | Membresía real INHERIT FALSE/SET FALSE, sin escritura heredada; memberships |
| membership_inherit | CURRENT | Membresía INHERIT TRUE/SET FALSE y escritura heredada efectiva; memberships + foreign_column_write |
| sequence_usage, sequence_update | CURRENT | Permiso efectivo de secuencia; foreign_sequence_write |
| owner_table, owner_sequence | CURRENT | Propietario real ajeno igual al migrador; foreign_relation_owner |
| marker_nonce | CURRENT | Nonce esperado distinto y comparación falsa; MARKER_MISMATCH |
| marker_empty, marker_absent | CURRENT | Cero filas o tabla temporalmente renombrada; MARKER_READ_FAILED |
| marker_table_owner, marker_schema_owner | CURRENT | Propietario ajeno comprobado; MARKER_MISMATCH |
| pg_settings_insert | CURRENT | INSERT efectivo fuera de la excepción nativa UPDATE; foreign_table_write |
| dispatch_upgrade, dispatch_downgrade, dispatch_check | UPGRADE, DOWNGRADE, CHECK | El mismo grant INSERT de tabla; rechazo antes del despacho |

Son **24 negativos**: 21 estados mediante CURRENT y tres representantes de los
otros dispatches. No se repite el producto de todos los estados por cuatro:
`run_migration()` comparte los controles de destino antes de bifurcar operaciones.

Controles positivos:

- Comprueba PostgreSQL 17, base/usuario administrativo esperado, logging privado,
  transacción administrativa inicialmente ociosa y **ausencia de usuarios/roles de
  negocio** antes del ciclo DOWNGRADE/UPGRADE positivo.
- Ejecuta realmente DOWNGRADE, UPGRADE, CURRENT y CHECK. El snapshot de referencia
  se toma después de recrear las tablas, para no confundir OIDs nuevos con corrupción.
- Verifica flags permitidos/prohibidos estrictamente booleanos; secuencia ajena sin
  USAGE/UPDATE aceptada y UPDATE nativo de pg_catalog.pg_settings permitido. El baseline
  posee TOAST propio legítimo y se vuelve a validar con validate_identity_storage.
- El observador SQLAlchemy detecta `SET LOCAL search_path TO pg_catalog, identity`,
  inmediatamente anterior al despacho del coordinador. Cada positivo exige una
  detección; cada negativo exige cero. No reemplaza PostgreSQL, Alembic ni sus comandos.

Cada GRANT/ALTER se confirma en una unidad administrativa antes de abrir una
conexión nueva del migrador. Se verifica el efecto por consultas independientes y
por la señal de política; se exige OnlineMigrationError con código/check específico,
conexión sin transacción pendiente y ningún despacho. Un error SQL genérico o
ausencia de conexión no cuenta como rechazo correcto.

Los snapshots privados comparan catálogo/propietarios, ACL normalizadas, columnas,
constraints, membresías, versión y datos sintéticos propios/de señuelos. No imprimen
valores ni huellas. NULL/default ACL y ACL explícitas equivalentes se normalizan.
Tras el intento negativo se exige igualdad con el estado perturbado; después de
restaurar, igualdad con el baseline y CURRENT positivo. También se retiran la
secuencia y el grupo auxiliares, se verifica el snapshot global y CHECK final.
Un fallo de restauración aborta setup; no se escribe ready ni se inicia la API.

Salida segura: R01_CASE_PASSED por caso **solo después de restaurar/verificar** y
R01_SECURITY_PASSED final con negative_cases=24, initial_positive_dispatches=4,
restoration_checks=24, final_check=true y restored=true. Son contadores propios de
setup, **no 24 tests pytest ni parte de los veinte casos HTTP**. Ante fallo se emite
R01_SECURITY_FAILURE con case/stage cerrados, sin excepción/SQL/DSN/nonce/filas.
Si falla una precondición inicial puede no haber un registro R01: el setup sigue
fallando y no se puede atribuir una causa no registrada.

## R-04 — fallo principal y limpieza independiente

`integration/functional_cases.py` conserva tipo e identidad del error principal y
ejecuta dispose y verificación de señuelos independientemente. Con solo errores de
limpieza propaga el primero; con error principal lo conserva y registra los
secundarios con R04_CLEANUP_FAILURE, stage DISPOSE/DECOY_VERIFY y primary_failed.
Nunca registra mensajes, SQL, credenciales, tokens ni representaciones arbitrarias.
Incluso si falla stderr se intentan las limpiezas restantes y se conserva el fallo.
El plugin integration.safe_diagnostics conserva hasta cuatro registros R-04 como
cleanup_failures (solo etapas permitidas y booleanos) antes de descartar las
capturas crudas. Se prueba en un subproceso que campos SQL/secretos extra, etapas
forjadas y JSON excesivamente anidado no salen ni causan error interno de pytest.

Se confirmó el mismo patrón en la restauración de autogeneración de
`integration/test_migrations_postgres.py`; se corrige localmente con stages
RESTORE/STATE_VERIFY. No importa el harness Compose dentro de la imagen B3 cerrada:
una primera validación completa detectó esa dependencia indebida y se retiró.
Se mantienen la allowlist de imagen y CLEANUP_FAILED del runtime B3.

La restauración que no pudo verificarse nunca se considera exitosa. El caso B3
de autogeneración no se agrega a la batería Compose ni se presenta como ejecutado
con PostgreSQL por estas pruebas unitarias; su precedente de fallo doble sí se
ejercita offline mediante el módulo real y errores sintéticos.

## Validación offline

Las regresiones focalizadas cubren el inventario de estados/dispatches, efectos
booleanos estrictos, rechazos específicos, detección de ejecución indebida, control
positivo del observador, restauración/aborto, orden de setup, fallos combinados R-04
y salida sin secretos. Resultados definitivos al final de este documento.

## Docker Desktop — ejecución por el usuario

Ejecutar en la misma sesión PowerShell desde services/identity-service. No ejecutar
sobre Compose raíz, PostgreSQL compartido o un proyecto anterior. No usar prune ni
publicar env, inspect completo, PEM o salidas crudas de excepciones. Los bloques
siguientes preservan inspección antes del arranque, cinco servicios, mounts tmpfs,
red interna y cleanup. No fueron ejecutados ni parseados con pwsh desde OpenCode.

### A. Imágenes locales y reconstrucción

```powershell
$ErrorActionPreference = 'Stop'
docker version
if ($LASTEXITCODE -ne 0) { throw 'Docker no disponible' }
docker compose version
if ($LASTEXITCODE -ne 0) { throw 'Compose no disponible' }
$DaemonPlatform = docker info --format '{{.OSType}}/{{.Architecture}}'
if ($LASTEXITCODE -ne 0 -or $DaemonPlatform -notin @('linux/x86_64','linux/amd64')) { throw 'Revisar daemon Linux AMD64' }
$PgId = docker image inspect postgres:17 --format '{{.Id}}'
if ($LASTEXITCODE -ne 0) { throw 'Falta PostgreSQL local; no hacer pull automatico' }
$PythonId = docker image inspect python:3.12-slim --format '{{.Id}}'
if ($LASTEXITCODE -ne 0) { throw 'Falta Python local; no hacer pull automatico' }
foreach ($Image in @('postgres:17','python:3.12-slim')) {
    $Platform = docker image inspect $Image --format '{{.Os}}/{{.Architecture}}'
    if ($LASTEXITCODE -ne 0 -or $Platform -ne 'linux/amd64') { throw 'Imagen local no aprobada para Linux AMD64' }
}
# Conservar ambos IDs como evidencia; revisar si difieren de las imagenes aprobadas.
Write-Host "PostgreSQL: $PgId; Python base: $PythonId"
$env:DOCKER_BUILDKIT = '1'
$env:IDENTITY_B6_IMAGE = 'identity-b6:local'
$env:IDENTITY_B6_POSTGRES_IMAGE = 'postgres:17'
# Con CA corporativa publica: definir su ruta local; en otra red usar $null.
$CaPath = $null
$BuildArgs = @('build','--pull=false','--platform','linux/amd64','--progress=plain')
if ($CaPath) {
    if (-not (Test-Path -LiteralPath $CaPath -PathType Leaf)) { throw 'Falta CA publica' }
    $BuildArgs += @('--secret', "id=corporate_ca,src=$CaPath")
}
$BuildArgs += @('-t',$env:IDENTITY_B6_IMAGE,'-f','Dockerfile','.')
docker @BuildArgs
if ($LASTEXITCODE -ne 0) { throw 'Fallo build; no continuar' }
$B6ImageId = docker image inspect $env:IDENTITY_B6_IMAGE --format '{{.Id}}'
if ($LASTEXITCODE -ne 0) { throw 'Fallo inspeccion de imagen reconstruida' }
$Platform = docker image inspect $env:IDENTITY_B6_IMAGE --format '{{.Os}}/{{.Architecture}}'
if ($LASTEXITCODE -ne 0 -or $Platform -ne 'linux/amd64') { throw 'Imagen reconstruida incompatible' }
Write-Host "Identity: $B6ImageId"
```

### B. RUN_ID nuevo y comando diagnóstico opt-in

```powershell
$env:IDENTITY_B6_RUN_ID = [guid]::NewGuid().ToString('N')
$env:IDENTITY_B6_PROJECT = "identity-b6-$($env:IDENTITY_B6_RUN_ID)"
$DiagnosticOverride = Join-Path ([IO.Path]::GetTempPath()) "identity-r01-r04-$($env:IDENTITY_B6_RUN_ID).yaml"
$RepoRoot = git rev-parse --show-toplevel
if ($LASTEXITCODE -ne 0) { throw 'Fallo localizacion del repositorio' }
$RepoPrefix = [IO.Path]::GetFullPath($RepoRoot.Trim()).TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
if ([IO.Path]::GetFullPath($DiagnosticOverride).StartsWith($RepoPrefix,[StringComparison]::OrdinalIgnoreCase)) { throw 'Override debe estar fuera del repositorio' }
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
$Stream = [IO.File]::Open($DiagnosticOverride,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
try {
    $Bytes = [Text.Encoding]::UTF8.GetBytes($DiagnosticYaml)
    $Stream.Write($Bytes,0,$Bytes.Length)
} finally { $Stream.Dispose() }
$ComposeArgs = @('--env-file','integration/compose.env','-f','integration/compose.yaml','-f',$DiagnosticOverride,'-p',$env:IDENTITY_B6_PROJECT)
```

### C. Inspección completa, matriz setup, tests y cleanup

```powershell
$ExecutionEntered = $false
$ExecutionFinished = $false
try {
    docker compose @ComposeArgs config --quiet
    if ($LASTEXITCODE -ne 0) { throw 'Compose invalido' }
    $OldContainers = @(docker container ls -aq --filter "name=$($env:IDENTITY_B6_PROJECT)")
    if ($LASTEXITCODE -ne 0) { throw 'Fallo preflight contenedores' }
    $OldNetworks = @(docker network ls -q --filter "name=$($env:IDENTITY_B6_PROJECT)")
    if ($LASTEXITCODE -ne 0) { throw 'Fallo preflight redes' }
    $OldVolumes = @(docker volume ls -q --filter "name=$($env:IDENTITY_B6_PROJECT)")
    if ($LASTEXITCODE -ne 0) { throw 'Fallo preflight volumenes' }
    if ($OldContainers.Count + $OldNetworks.Count + $OldVolumes.Count -ne 0) { throw 'Colision; no adoptar ni limpiar recursos previos' }
    $ExecutionEntered = $true
    try {
        docker compose @ComposeArgs create --no-build --pull never
        if ($LASTEXITCODE -ne 0) { throw 'Fallo create' }
        $Ids = @(docker compose @ComposeArgs ps -aq)
        if ($LASTEXITCODE -ne 0 -or $Ids.Count -ne 5) { throw 'Se esperaban cinco contenedores' }
        $Containers = docker inspect @Ids | ConvertFrom-Json
        if ($LASTEXITCODE -ne 0) { throw 'Fallo inspeccion de contenedores' }
        $NetworkIds = @(docker network ls -q --filter "label=com.docker.compose.project=$($env:IDENTITY_B6_PROJECT)")
        if ($LASTEXITCODE -ne 0 -or $NetworkIds.Count -ne 1) { throw 'Se esperaba una red propia' }
        $Network = docker network inspect $NetworkIds[0] | ConvertFrom-Json
        if ($LASTEXITCODE -ne 0 -or -not $Network[0].Internal -or $Network[0].Driver -ne 'bridge' -or
            $Network[0].Name -ne "$($env:IDENTITY_B6_PROJECT)_isolated" -or
            $Network[0].Labels.'com.docker.compose.project' -ne $env:IDENTITY_B6_PROJECT) { throw 'Red no aislada o ajena' }
        $FullIds = @($Containers | ForEach-Object { $_.Id })
        foreach ($Id in $Network[0].Containers.PSObject.Properties.Name) {
            if ($Id -notin $FullIds) { throw 'Participante ajeno en red' }
        }
        $VolumeNames = @('admin','application','testing','keys') | ForEach-Object { "$($env:IDENTITY_B6_PROJECT)_$_" }
        $ActualVolumes = @(docker volume ls -q --filter "label=com.docker.compose.project=$($env:IDENTITY_B6_PROJECT)")
        if ($LASTEXITCODE -ne 0 -or @(Compare-Object $VolumeNames $ActualVolumes).Count -ne 0) { throw 'Volumenes inesperados' }
        $Volumes = docker volume inspect @VolumeNames | ConvertFrom-Json
        if ($LASTEXITCODE -ne 0) { throw 'Fallo inspeccion de volumenes' }
        foreach ($v in $Volumes) {
            if ($v.Labels.'com.docker.compose.project' -ne $env:IDENTITY_B6_PROJECT -or
                $v.Labels.'com.docker.compose.volume' -notin @('admin','application','testing','keys') -or
                $v.Driver -ne 'local' -or $v.Options.type -ne 'tmpfs' -or $v.Options.device -ne 'tmpfs' -or
                $v.Options.o -ne 'size=2m,uid=10001,gid=10001,mode=0755') { throw 'Volumen ajeno o persistente' }
        }
        $ExpectedServices = @('prepare','postgres-integration','setup','identity','tests')
        if (@(Compare-Object $ExpectedServices @($Containers | ForEach-Object { $_.Config.Labels.'com.docker.compose.service' })).Count -ne 0) { throw 'Servicios inesperados' }
        $ExpectedMounts = @{
            'prepare' = @{admin=$false; application=$false; testing=$false; keys=$false}
            'postgres-integration' = @{admin=$true}
            'setup' = @{admin=$true; application=$true; testing=$false}
            'identity' = @{application=$true; keys=$true}
            'tests' = @{application=$true; testing=$true}
        }
        foreach ($c in $Containers) {
            if ($c.Config.Labels.'com.docker.compose.project' -ne $env:IDENTITY_B6_PROJECT -or $c.State.Running -or $c.HostConfig.Privileged) { throw 'Contenedor ajeno, activo o privilegiado' }
            if (@($c.HostConfig.CapAdd).Count -gt 0 -and $null -ne $c.HostConfig.CapAdd) { throw 'Capabilities adicionales' }
            if ($c.HostConfig.PidMode -eq 'host' -or $c.HostConfig.IpcMode -eq 'host') { throw 'Namespaces host prohibidos' }
            if ($null -ne $c.HostConfig.PortBindings -and @($c.HostConfig.PortBindings.PSObject.Properties).Count -gt 0) { throw 'Puertos publicados' }
            if (@($c.Mounts | Where-Object { $_.Type -eq 'bind' }).Count -ne 0) { throw 'Bind mounts prohibidos' }
            $Service = $c.Config.Labels.'com.docker.compose.service'
            if ($Service -notin $ExpectedServices) { throw 'Servicio ajeno' }
            $ActualMounts = @{}
            foreach ($mount in $c.Mounts) {
                if ($mount.Type -eq 'tmpfs') {
                    if ($mount.Destination -notin @('/tmp','/var/lib/postgresql/data')) { throw 'tmpfs inesperado' }
                    continue
                }
                $Prefix = "$($env:IDENTITY_B6_PROJECT)_"
                if ($mount.Type -ne 'volume' -or -not $mount.Name.StartsWith($Prefix)) { throw 'Mount persistente o ajeno' }
                $Key = $mount.Name.Substring($Prefix.Length)
                if (-not $ExpectedMounts[$Service].ContainsKey($Key) -or
                    $mount.Destination -ne "/run/identity-$Key" -or
                    (-not $mount.RW) -ne $ExpectedMounts[$Service][$Key] -or $ActualMounts.ContainsKey($Key)) { throw 'Separacion de secretos incorrecta' }
                $ActualMounts[$Key] = -not $mount.RW
            }
            if ($ActualMounts.Count -ne $ExpectedMounts[$Service].Count) { throw 'Faltan mounts' }
            $ExpectedImage = if ($Service -eq 'postgres-integration') { $PgId } else { $B6ImageId }
            if ($c.Image -ne $ExpectedImage) { throw 'Imagen distinta de la inspeccionada' }
            if ($Service -eq 'prepare') {
                if ($c.HostConfig.NetworkMode -ne 'none') { throw 'Prepare debe estar sin red' }
            } elseif (@($c.NetworkSettings.Networks.PSObject.Properties.Name).Count -ne 1 -or
                      $c.NetworkSettings.Networks.PSObject.Properties.Name -ne "$($env:IDENTITY_B6_PROJECT)_isolated") { throw 'Red ajena' }
            if ($Service -eq 'postgres-integration') {
                if ($c.HostConfig.Tmpfs.PSObject.Properties.Name -notcontains '/var/lib/postgresql/data') { throw 'PGDATA debe ser tmpfs' }
                if (@($c.Mounts | Where-Object { $_.Destination -eq '/var/lib/postgresql/data' -and $_.Type -ne 'tmpfs' }).Count -gt 0) { throw 'PGDATA persistente' }
            } elseif ($c.Config.User -ne '10001:10001' -or -not $c.HostConfig.ReadonlyRootfs -or
                      'ALL' -notin $c.HostConfig.CapDrop -or 'no-new-privileges:true' -notin $c.HostConfig.SecurityOpt) { throw 'Privilegios inesperados' }
        }
        # Se amplian a 600 s por la matriz nueva, sin relajar ningun control.
        docker compose @ComposeArgs up -d --no-recreate --no-build --pull never --wait --wait-timeout 600 identity
        if ($LASTEXITCODE -ne 0) { throw 'Fallo setup/matriz/health; no ejecutar tests' }
        docker compose @ComposeArgs up --no-deps --no-recreate --no-build --pull never --abort-on-container-exit --exit-code-from tests tests
        if ($LASTEXITCODE -ne 0) { throw 'Fallo bateria PostgreSQL/HTTP' }
    } finally {
        # Leer evidencia antes de borrar contenedores; solo se proyecta JSON propio.
        try {
        $Lines = @(docker compose @ComposeArgs logs --no-color --no-log-prefix setup)
        if ($LASTEXITCODE -ne 0) { Write-Host 'No se pudo recuperar evidencia setup; no inferir exito R-01' }
        $CaseNames = @('table_insert','table_update','table_references','table_maintain','column_insert','column_update','column_references','public_table','public_column','membership_noinherit','membership_inherit','sequence_usage','sequence_update','owner_table','owner_sequence','marker_nonce','marker_empty','marker_absent','marker_table_owner','marker_schema_owner','pg_settings_insert','dispatch_upgrade','dispatch_downgrade','dispatch_check')
        $R01Stages = @('BASELINE','PREPARE','EFFECT','REJECTION','STATE','RESTORE','POSITIVE_DOWNGRADE','POSITIVE_UPGRADE','SNAPSHOT_RELATIONS','SNAPSHOT_SCHEMAS','SNAPSHOT_COLUMNS','SNAPSHOT_CONSTRAINTS','SNAPSHOT_MEMBERSHIPS','SNAPSHOT_DATA','SNAPSHOT_HASH','SCAFFOLD_ROLE','SCAFFOLD_SEQUENCE','SCAFFOLD_OWNER','SCAFFOLD_ACL','POSITIVE_CURRENT','POSITIVE_CHECK','BASELINE_FLAGS')
        foreach ($Line in $Lines) {
            try { $Record = $Line | ConvertFrom-Json -ErrorAction Stop } catch { continue }
            if ($Record.code -eq 'R01_CASE_PASSED' -and $Record.case -in $CaseNames -and
                $Record.operation -in @('upgrade','downgrade','current','check') -and $Record.restored -eq $true) {
                Write-Host "R01_CASE_PASSED case=$($Record.case) operation=$($Record.operation) restored=true"
            } elseif ($Record.code -eq 'R01_SECURITY_PASSED' -and $Record.negative_cases -eq 24 -and
                      $Record.initial_positive_dispatches -eq 4 -and $Record.restoration_checks -eq 24 -and
                      $Record.final_check -eq $true -and $Record.restored -eq $true) {
                Write-Host 'R01_SECURITY_PASSED negative_cases=24 initial_positive_dispatches=4 restoration_checks=24 final_check=true restored=true'
            } elseif ($Record.code -eq 'R01_SECURITY_FAILURE' -and $Record.case -in ($CaseNames + @('baseline')) -and
                      $Record.stage -in $R01Stages) {
                Write-Host "R01_SECURITY_FAILURE case=$($Record.case) stage=$($Record.stage)"
            }
        }
        } catch {
            Write-Host 'No se pudo proyectar evidencia; no inferir exito R-01'
        } finally {
        docker compose @ComposeArgs down --volumes --timeout 10
        if ($LASTEXITCODE -ne 0) { throw 'Fallo cleanup; conservar proyecto/override para revision' }
        $LeftContainers = @(docker container ls -aq --filter "label=com.docker.compose.project=$($env:IDENTITY_B6_PROJECT)")
        if ($LASTEXITCODE -ne 0) { throw 'Fallo verificacion final contenedores' }
        $LeftNetworks = @(docker network ls -q --filter "label=com.docker.compose.project=$($env:IDENTITY_B6_PROJECT)")
        if ($LASTEXITCODE -ne 0) { throw 'Fallo verificacion final redes' }
        $LeftVolumes = @(docker volume ls -q --filter "label=com.docker.compose.project=$($env:IDENTITY_B6_PROJECT)")
        if ($LASTEXITCODE -ne 0) { throw 'Fallo verificacion final volumenes' }
        if ($LeftContainers.Count + $LeftNetworks.Count + $LeftVolumes.Count -ne 0) { throw 'Quedan recursos propios' }
        }
    }
    $ExecutionFinished = $true
} finally {
    if (-not $ExecutionEntered -or $ExecutionFinished) {
        Remove-Item -LiteralPath $DiagnosticOverride -ErrorAction Stop
    } else {
        Write-Host "Conservar override para revision/cleanup excepcional: $DiagnosticOverride"
    }
}
```

Si el bloque de ejecución falla pero cleanup termina bien, se conserva igualmente
el override para revisión; retirarlo manualmente cuando ya no sea necesario.
No retirar ni reconstruir recursos que no pertenezcan al proyecto de ese RUN_ID.
Si se interrumpe la sesión, usar el procedimiento excepcional B6, no prune.

### Evidencia que aportar y criterio de cierre

- IDs de imagen Identity/PostgreSQL, proyecto/RUN_ID y versión PostgreSQL efectiva.
- Los 24 R01_CASE_PASSED y resumen R01_SECURITY_PASSED; setup exit 0.
- Prepare/PostgreSQL/Identity saludables; **20 passed** nuevos de pytest, cero fallos.
- B7_DIAGNOSTIC sanitizados si hay fallos; nunca stderr bruto ni variables.
- Eliminación de cinco contenedores, cuatro volúmenes, red aislada y comprobación de
  cero recursos propios restantes.

Solo con la matriz real satisfactoria y la regresión de aislamiento se puede
proponer cerrar R-01; R-04 combina evidencia offline de errores dobles y ejecución
normal real del camino corregido. No se atribuyen a esta corrida las combinaciones
sintéticas ni la matriz B3 histórica completa. Si el coordinador falla una expectativa,
detener la corrección productiva para revisión; no modificar políticas por ensayo.

## Resultados offline del BUILD anterior a la corrección baseline (histórico)

| Control | Resultado |
| --- | --- |
| Suite completa final, incluida proyección R-04 | **1170 passed**, 301,31 s, sin fallos ni skips |
| Advertencias | Una histórica Starlette/httpx |
| Focalizadas preparatorias | **229 passed** |
| Focalizadas finales R-01/R-04/imagen B3/plugin | **59 passed**, 64,97 s |
| Regresiones nuevas | 52 en dos módulos; además un escenario de aborto de setup |
| Ruff check | Correcto |
| Ruff format --check | **105 archivos** conformes |
| pip check | Sin dependencias rotas |
| OpenSpec B7 strict | Correcto; 14/14 tareas conservadas, sin sync/archive |
| git diff --check | Correcto |
| Colección explícita PostgreSQL/HTTP con plugin seguro | **20 casos**, sin ejecución |
| Override PowerShell documental | YAML válido, solo reemplaza command de tests; coincide con los cuatro módulos existentes |
| Revisión de alcance | 15 archivos Identity; app productiva, guardas/allowlist B3, Compose, modelos, migraciones y OpenSpec intactos |

La lista PowerShell de 24 nombres coincide exactamente con la matriz Python.
No se identificaron patrones de claves privadas/tokens reales en las líneas
agregadas y archivos nuevos. No hay pwsh/parser instalado: la revisión del
procedimiento es estática y la validación del override no acredita su ejecución.

Una primera suite completa falló en el control de cierre de imports de la imagen
B3 (1 failed, 1169 passed). Se eliminó la dependencia sobre functional_cases desde
el módulo B3; la corrección de finally quedó local y la repetición completa aprobó.
El intento focalizado inicial con timeout de 120 s no se considera una aprobación;
se repitió con timeout suficiente. No se relajan tests ni allowlists.

Estos resultados preceden a la primera ejecución real R-01/R-04 fallida y a la
corrección de baseline descrita al inicio. No acreditan la matriz PostgreSQL nueva.
R-01/R-04 siguen abiertos; la siguiente ejecución exige **imagen reconstruida y
RUN_ID nuevo** mediante los bloques A/B/C completos anteriores, sin reutilizar el
proyecto eliminado. No hay autorización de commit/push ni sync/archive B7.

## Validación offline del BUILD correctivo (conservada, anterior al cierre documental)

| Control ejecutado en esta pasada | Resultado |
| --- | --- |
| Regresiones R-01 | **88 casos** en el módulo, 49 adicionales respecto del BUILD previo |
| Focalizadas R-01/R-04/imagen B3/plugin/autogeneración | **118 passed**, 46,24 s |
| Suite completa final | **1219 passed**, sin fallos/skips, **280,35 s** |
| Advertencias | Una histórica Starlette/httpx |
| Ruff check / formato | Correctos; **105 archivos** conformes |
| pip check | Sin dependencias rotas |
| OpenSpec B7 strict | Correcto; 14/14 tareas preservadas, sin sync/archive |
| git diff --check | Correcto |

Las regresiones iniciales detectaron que contextlib puede asociar la excepción
activa al diagnóstico incluso al elevarlo fuera del except del generador. Se
eliminó ese contexto implícito en el helper local; las pruebas verifican ausencia
de cadena cruda además del JSON cerrado. No cambia el manejo R-04 ni la política
productiva de errores. La suite completa final aprobó después de ese ajuste.

Se actualizan cuatro rutas del BUILD existente: el módulo R-01, sus pruebas, este
documento y bitácora. El inventario acumulado sigue siendo de 15 archivos Identity,
sin staging. Los archivos R-04, el coordinador productivo, conexiones B3, Compose,
modelos, migraciones y OpenSpec se conservaron. No se ejecutó PostgreSQL real.
Los hashes de R-04, plugin seguro, setup, coordinador productivo y conexiones B3
coinciden con los tomados al iniciar esta pasada. El inventario acumulado sigue
en 11 modificados/4 nuevos; HEAD 9358598 e índice vacío. La revisión de patrones
sensibles y whitespace pasó también sobre los archivos sin seguimiento. Se validó
el YAML del override (solo command de tests) y la paridad exacta 24 casos/22 etapas
con PowerShell. No hay pwsh/parser disponible: no se afirma ejecución del script.

### Pendiente anterior a la segunda corrida — satisfecho por la evidencia de cierre

El siguiente requerimiento se conserva como estado histórico previo:

> Repetir A/B/C completos con **nueva imagen y RUN_ID nuevo**; el filtro reconoce las
> 22 etapas y conserva únicamente code/case/stage. Se deben aportar los 24 resultados
> R01, controles positivos/restauración y los veinte casos PostgreSQL/HTTP nuevos.
> R-01 no está resuelto; el fallo inicial no queda explicado de forma concluyente
> por los resultados offline y todavía pueden aparecer fallos posteriores distintos.
