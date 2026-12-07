# Migraciones Identity — estado operativo B6 e historial B3

## Actualización B6 (vigente)

`b6-integration.md` documenta la ruta Compose aprobada. Comparte el constructor SQL
de BootstrapPlan y conserva `run_migration`, sus guardas y el env.py histórico.
La procedencia se comprueba directamente en Docker desde el terminal local antes
del arranque, sin capacidades por wire ni bypass del coordinador. El CLI ordinario
y el runner B3 permanecen cerrados. Las limitaciones históricas de acreditación y
artefactos B3 que siguen abajo no son requisitos de construir un broker para B6.
**B6 aprobado con pendientes:** el usuario confirmó una ejecución Docker Desktop
con PostgreSQL 17.12, setup correcto, Identity healthy y **10 passed in 3.00s**;
se eliminaron cinco contenedores, cuatro volúmenes y una red. La última suite
offline previa a la consolidación documental fue **949 passed** y controles de
calidad correctos. Proyecto, imagen y procedencia constan en `b6-integration.md`.

El baseline de setup exige upgrade/current/check/upgrade, revisión/catálogo
estables y comprobación de almacenamiento: identity.alembic_version, tablas propias,
propietarios y auxiliares TOAST vinculados con sus índices. El éxito respalda ese
recorrido del código; no se inventan OIDs o líneas de metadatos no aportadas.
Las correcciones acumuladas preservan CASE de secuencias, excepción exclusiva
UPDATE de pg_catalog.pg_settings, propiedad TOAST demostrada por catálogo y
diagnósticos sanitizados. Modelos, env.py y revisión histórica no cambiaron.

Los diez casos incluyen negativos 42501 de la **cuenta de aplicación**; no ejecutan
los escenarios de migrador sobreprivilegiado de test_postgres_privileges.py ni la
matriz B3 completa. Siguen pendientes en PostgreSQL real grants de tabla/columna,
MAINTAIN, secuencias USAGE/UPDATE, PUBLIC, membresías/herencia, propiedad ajena y
marcadores inválidos/ausentes/con propietario incorrecto. Las regresiones offline
no prueban ACL reales. No se declara validación exhaustiva de seguridad.

OpenCode no accedió a Docker. El procedimiento usa tags locales y pip desde
pyproject.toml, no el lock B3 bloqueado ni un wheelhouse B6. **Las secciones
siguientes conservan el historial B3/B4**; sus estados de preparación, fixtures
bloqueadas y propuestas no sustituyen este estado vigente. La reconciliación de
OpenSpec sigue pendiente y no se modifica en esta consolidación.

## Decisión vigente — Compose + pytest y continuidad B4

Compose + pytest es el mecanismo principal ratificado; PowerShell y broker Windows
no son requisitos. B3-B1b.4 no se versionó y se retiraron exclusivamente sus trece
archivos/cambios pendientes tras verificar que no existía trabajo ajeno. Se conserva
íntegro B3-B1b.3 en `40046fbc5332f57074320319e109e843ee55c258`.

El camino mínimo de Compose separado, PostgreSQL 17 tmpfs/red propia sin puertos y
pytest está propuesto en `development.md`. No se modifican Compose raíz, servicios
ajenos, devcontainer, coordinador, modelos ni migraciones. No se habilita ningún
inspector por datos del llamador: la adaptación de fixture/capacidades debe revisarse
explícitamente. Las propuestas Windows históricas siguientes quedan superadas como
camino obligatorio, no implementadas ni requisitos para seguir desarrollando Identity.

B4 agrega repositorio/UoW y registro de aplicación sin DDL o migraciones automáticas.
Sus cinco casos PostgreSQL se preparan en persistence_cases.py, separados de los 19
nodos B3 y bloqueados sin fixture revisado. Unitarias y API funcionan sin Docker/DB;
la falta de acceso Docker no justifica más infraestructura auxiliar ni conectar la
base persistente del Compose raíz. Ver desarrollo, decisiones y límites en
`development.md` y resultados en `bitacora.md`.

## B3-B1b.3 — infraestructura preparada offline

BUILD completo sobre `59a312d29e52ee9480223f2269b9776761997fab`.
No habilita ejecución real: el inspector migrador original y el acreditador
administrativo nuevo continúan devolviendo `provenance_unavailable`. Ningún JSON,
token, variable o booleano acredita recursos. Los recorridos positivos se prueban
exclusivamente con dobles; Docker/PostgreSQL requieren autorización posterior.

### Imagen y contexto

`integration/docker/Dockerfile` exige `BASE_IMAGE` sin default, previsto para
`python:3.12.<patch>-slim-bookworm@sha256:<digest>` sobre `linux/amd64`.
`images.json` registra **blocked_unverified**, con referencias nulas. El lock
contiene un requisito deliberadamente irresoluble: no hay una instalación vacía
que pueda aparentar éxito. No se inventaron hashes ni se usaron tags flotantes.

`requirements.in` fija Alembic 1.20.1, SQLAlchemy 2.1.9, Psycopg y psycopg-binary
3.3.9, Pydantic 2.14.4, email-validator 2.4.0 y pytest 9.2.0. Falta completar el
cierre transitivo con hashes de wheels verificados para la plataforma. El runner
comprueba Python 3.12 y las cuatro versiones de migración/driver antes de ejecutar.
No instala FastAPI, Uvicorn, HTTPX, Ruff, compiladores ni herramientas Docker.

`build_context.context_bytes(service_root)` devuelve bytes tar y SHA256 del tar:
allowlist exacta, orden estable, mtime/UID/GID cero y archivos 0444. No escribe ni
ejecuta comandos. Rechaza symlinks y archivos ausentes; nunca recorre el workspace
para incorporar extras. Incluye una copia de `.dockerignore` en la raíz del tar,
además del original del directorio Docker. Las excepciones del ignore enumeran
exactamente los archivos de la allowlist y sus directorios padre, sin reincluir
subárboles completos mediante wildcards. No admite `.env`, `.git`, `.venv`,
credenciales o caches. El hash de contexto es trazabilidad, no firma ni prueba de
procedencia. No sustituye la verificación independiente del código del runner.

La imagen ejecuta UID/GID 10001, código no escribible y HOME privado. Los comandos
puros de `container_commands.py` describen rootfs read-only, todas las capabilities
eliminadas, no-new-privileges, límites de CPU/memoria/PIDs y tmpfs HOME/tmp/results.
No contienen secretos, puertos publicados, mounts del workspace o socket Docker.
La construcción de argv de build también rechaza los artefactos bloqueados del
repositorio. Estas funciones no ejecutan Docker ni constituyen un provisionador.

### Entrada y CLI

Desde la raíz del servicio: `python -m integration.runner <comando>`.

| Comando | Entrada y salida |
| --- | --- |
| describe | Versiones reales compatibles; sin entrada secreta ni conexión |
| plan | PlanRequest público, sin secretos; selección de node IDs internos; no conecta |
| bootstrap | SetupRequest; estado preparado solo si completa todo el lifecycle |
| run | RunnerRequest; evidencia mediante integration/evidence.py |

Cada invocación CLI atiende una solicitud y termina. Entrada: un único documento
JSON UTF-8 por stdin binario, máximo 12288 bytes y EOF obligatorio; sin TTY, shell,
archivos de entrada, variables con secretos, URLs, SQL, revisiones, callbacks ni
node IDs del usuario. El framing de esta versión es documento completo + EOF,
sin una segunda envoltura binaria redundante. El host futuro debe imponer deadline
de entrega/EOF y de proceso: el límite de bytes no impide un emisor que no cierre.

PlanRequest contiene únicamente schema_version `identity-b3b-runtime-v1`, manifest
RunManifest y scenario FixtureScenario. Esos son todos los datos necesarios para
consultar la selección: no requiere ni acepta contraseñas o nonce.

RunnerRequest y SetupRequest son contratos hermanos; comparten solo PlanRequest,
que no tiene secretos. SetupRequest no hereda RunnerRequest y no se admite como
runtime migrador. Los campos secretos se declaran explícitamente en cada contrato:

| Proceso | Secretos necesarios y finalidad |
| --- | --- |
| Setup administrativo | administrator_password para autenticación administrativa; password del migrador para crear/configurar su rol; fixture_nonce para insertar el marcador |
| Runner migrador | Solo password del migrador y fixture_nonce para autenticar y comprobar el fixture; nunca administrator_password |
| plan | Ninguno |

SetupRequest declara además setup_id completo y distinto, cluster_database=`postgres`
y cluster_system_identifier decimal. `password` siempre significa contraseña del
migrador; nunca se reutiliza como login administrativo. El método secrets() de ambos
contratos produce exclusivamente MigratorSecrets para BootstrapPlan o la fábrica:
no transporta la contraseña administrativa. Los secretos son strings en la frontera
JSON, excluidos de repr/dumps y convertidos a SecretStr para ese contrato interno.
El control de salida de setup revisa también su contraseña administrativa.
El runner rechaza cada campo administrativo y plan rechaza todos los campos secretos.
Modelos estrictos, extras/claves duplicadas/constantes no finitas prohibidos y errores
genéricos; importar y consultar plan no acredita ni abre conexiones.

El manifiesto conserva su vigencia máxima de 15 minutos. No se renueva ni transfiere
una capacidad por wire; cada operación llama a accredit_run y consume una capacidad
nueva mediante la fábrica existente, que reinspeccionaría con frescura de 30 s.
El loader pytest solo reconoce el runtime privado activo en ContextVar. Fuera del
runner conserva `B3-B2 BLOCKED`, sin skip ni lectura de credenciales del entorno.

### Selección, ejecución y resultados

Tabla inmutable de 19 nodos / 21 operaciones. Baseline completo: 10 nodos y 12
operaciones; primero upgrade rollback/audit sobre fixture fresco, después downgrade
rollback/audit, ciclo, catálogo, aislamiento, divergencia, constraints, tipos y los
dos marcadores baseline. Las parejas son un mismo nodo, consecutivas, en un proceso,
con nuevas capacidades y conexiones por operación. No se serializa su expectativa.

Los nueve negativos tienen un run independiente por escenario y un solo permiso.
Se rechazan parejas incompletas, escenarios mezclados, permisos no cubiertos y
migraciones directas en este runner de verificaciones. Las migraciones públicas
existentes siguen siendo API separada; no se amplía el CLI con ejecución libre.

Una llamada pytest serial para los nodos exactos, `-x`, sin cache, traceback ni
addopts heredados; autoload debe estar desactivado y PYTEST_ADDOPTS/PYTEST_PLUGINS
ausentes. La colección se coteja con la secuencia autorizada. Orden incorrecto,
skip, error o resultado ausente impiden éxito. La fábrica produce cada resultado;
no se traduce texto pytest a PASSED. El resto queda BLOCKED sin checks/aserciones.

RunEvidence se serializa mediante el módulo existente: máximo 16 KiB, enums y
campos cerrados, sin SQL, filas, snapshots, traceback o logs. Pytest no publica
su salida cruda. stdout entrega un solo JSON final + newline; el newline es framing
y no forma parte del límite de evidencia. Errores previos usan un objeto `code`
cerrado; bootstrap usa `{"status":"prepared"}` solo tras cierre satisfactorio.
Códigos de proceso: 0 éxito, 2 solicitud/error controlado, 3 procedencia no disponible,
4 ejecución pytest fallida, 5 fallo al entregar la respuesta de error.

### Administración y preparación parcial

`bootstrap.py` consume el BootstrapPlan original, sin duplicar sus reglas SQL:

1. Revalida SetupRequest/selección; acreditación administrativa independiente,
   bloqueada por defecto; controla HOME/libpq/logging antes de conectar.
2. Conexión administrativa a postgres: una transacción para identidad/logging y
   TODOS los pasos ROLES, incluidos SET LOCAL y ALTER ROLE PASSWORD.
3. Tras commit, conexión distinta autocommit a postgres; revalida identidad/logging,
   exige estado IDLE y ejecuta únicamente CREATE DATABASE fuera de transacción.
4. Nueva conexión a la base destino: identidad/logging propios; una transacción
   para HARDEN, SCHEMAS, MARKER, DECOYS y escenario negativo, en orden.
5. Revalida vigencia por sentencia del plan y antes del commit final; siempre intenta
   cerrar todas las conexiones abiertas, aunque falle una de las limpiezas.

Identidad: host/hostaddr/puerto/base/administrador efectivos, PostgreSQL major 17,
session_user=current_user y system_identifier esperado. Este último no prueba
procedencia por sí solo. Logging exige no registrar sentencias/parámetros ni
duración/muestreo, `log_min_error_statement=panic` y preloads vacíos. El secreto de
ALTER ROLE se materializa solo dentro del ejecutor; jamás se exporta como evidencia.

Error implica rollback donde corresponde, interrupción de fases y fixture inválido.
No se reintenta, adopta ni reutiliza preparación parcial; un CREATE DATABASE con
resultado incierto se trata como fallo. La limpieza Docker futura elimina solamente
IDs propios, sin compensaciones SQL ni prune. Setup debe terminar y retirarse antes
de conectar el migrador. No se comparte su contraseña ni conexión con ese proceso.
Finally intenta cierre incluso ante interrupción; kill/caída de host no garantizan
cleanup. Python no garantiza borrado físico de strings secretos en memoria.

### Entrega futura de Windows y frontera de confianza

PowerShell deberá verificar antes de crear: contexto/endpoint/daemon Linux esperado,
plataforma, autorización, fuentes/contexto, digests y lock, nombres/IDs no colisionados,
subred exclusiva y plan sin puertos/mounts persistentes. Inicializará administrador,
SCRAM/HBA y logging seguros antes de enviar secretos. Transportará solicitudes por
stdin/attach sin transcripción ni secretos en argumentos/env, conservará inventario
y retirará setup antes de observar la red exacta PostgreSQL/runner.

El runner puede comprobar versiones, entorno, propiedades locales y después del
acreditador los datos del driver/servidor. Sin daemon/socket no acredita por sí solo
daemon Docker, puertos publicados, inventario global, miembros de red o digest real
de imagen. Un JSON, hash declarado, etiqueta, hostname o token fijo no lo resuelve.
ResourceObservation original describe únicamente la fase posterior a setup; no se
reinterpreta como aprobación administrativa. El futuro inspector de setup deberá
acreditar también ese contenedor y la transición de participantes.

Queda pendiente una raíz de confianza externa y canal autenticado con frescura,
anti-replay y vinculación a recursos/operaciones; firmas con claves enviadas en el
mismo payload no bastan. No se implementa criptografía aparente ni bypass. El host
deberá verificar sesiones/clientes inesperados y exclusividad real en B3-B2.

Resultados: recuperar stdout/attach acotado antes de eliminar el contenedor, validar
esquema/tamaño/IDs/operaciones/exit code y sanitizar errores del host. No depender de
tmpfs después de detener el contenedor ni publicar docker logs como evidencia.
La evidencia válida estructuralmente no es prueba criptográfica de ejecución.
No hay provisionador PowerShell en esta entrega.

### Validación pendiente real

No se construyó imagen ni se resolvieron paquetes externos. Verificar posteriormente
wheels/hashes/digests, compatibilidad real de la base y tmpfs, SCRAM/HBA/logging,
SQL/ACL/DDL, rollback, backend_pid distinto, reflexión Alembic, tiempos y cleanup.
La reproducibilidad binaria requiere además normalizar builder/timestamps/plataforma.
Estos pendientes no habilitan B3-B1b.4, B3-B2 ni B4 automáticamente.

La pasada final verifica offline los bytes/miembros exactos del tar, la equivalencia
de ambos ignores, las fuentes COPY del Dockerfile, el cierre de imports locales y
la exclusión de archivos sensibles adicionales. Esto acredita coherencia estática,
no que Docker haya interpretado/construido la receta ni reproducibilidad completa.

Estado: B3-A cerrado en `a2c88dfda96d74eed76567cd8bfabb685392130d`.
B3-B1a cerrado en `65c397469c05467358fae250d96f380d33de5e74`, exclusivamente
offline. B3-B1b.1 cerrado en `ebcda32a69f96cd41e0c69bccb13b95658559d24`.
B3-B1b.2 prepara planes administrativos y comprobaciones enumeradas, solo offline.
No autoriza conexiones reales. Los restantes incrementos de B3-B1b y B3-B2
(ejecución Docker/PostgreSQL) requieren revisión y autorización separadas.

El CLI online ordinario continúa bloqueado, incluso con URL o
`config.attributes["connection"]`. Solo el coordinador puede entregar un contexto
activo ligado a una conexión acreditada y su transacción. No hay flags booleanos,
tokens fijos ni secretos hardcodeados que habiliten esa entrada. La aplicación y
`/health` no importan ni invocan migraciones.

## Uso autorizado sin conexión

Desde `services/identity-service/`, con el venv existente:

```bash
.venv/bin/python -m alembic -c alembic.ini heads
.venv/bin/python -m alembic -c alembic.ini history
.venv/bin/python -m alembic -c alembic.ini upgrade head --sql
.venv/bin/python -m alembic -c alembic.ini downgrade 0001_create_identity_tables:base --sql
```

Los comandos `--sql` imprimen SQL; no lo ejecutan. `heads` e `history` inspeccionan
archivos locales. El dialecto PostgreSQL offline no requiere URL. No canalizar la
salida a un cliente de base durante B3-B1a.

## Configuración y alcance

- Alembic usa `context.config` y rutas relativas al `alembic.ini` del servicio.
- Metadatos: exactamente `identity.users` e `identity.user_roles` de B2.
- Versionado: `identity.alembic_version`, administrado por Alembic.
- `include_schemas=True`; `include_name` excluye esquemas y tablas ajenos antes
  de reflexión. `include_object` limita también columnas/restricciones/índices.
- Se validan las claves de metadatos y destinos FK antes de generar SQL.
- El hook de autogeneración permite únicamente creación de las dos tablas y su
  reversión propia. Cualquier otra operación (incluso un cambio legítimo futuro),
  SQL libre o destino externo requiere revisar/ampliar expresamente la política.
- Los filtros no constituyen un sandbox para revisiones manuales. La revisión
  inicial se comprueba mediante SQL compilado y comparación con metadatos B2.
- No hay defaults, extensiones, triggers, cascadas ni DDL dinámico derivado de
  modelos o roles actuales dentro de la revisión histórica.

`MigrationSettings` es configuración separada para el coordinador online.
Solo lee `IDENTITY_SERVICE_MIGRATIONS_DATABASE_URL` cuando se solicita
explícitamente. No lee `.env`, `DATABASE_URL` ni `POSTGRES_*`. Exige driver
`postgresql+psycopg`, host único TCP, puerto válido explícito, usuario, contraseña y
base explícitos; no admite query parameters
en esta primera versión para impedir sustitución indirecta del destino. No hay
credenciales predeterminadas. El DSN es secreto y los errores son genéricos.
Validar una URL no acredita que la base sea descartable. El coordinador compara
host, puerto, base, usuario y driver tanto de settings como
de la URL del Engine de la conexión recibida contra un `MigrationTarget` explícito.
Nunca crea un Engine, abre conexiones ni lee el entorno automáticamente.
La validación de destino rechaza cualquier variable de entorno `PG*`, incluso
vacía y sin distinguir mayúsculas, antes de usar la conexión recibida. No modifica
el entorno. Esto es defensa en profundidad: como la conexión ya existe, no evita
un contacto anterior incorrecto. El futuro conector debe aplicar esa política
ANTES de crear Engine/abrir conexiones (criterios obligatorios más abajo).

## Bootstrap, versionado y transacciones

El esquema debe existir ANTES de que Alembic prepare su tabla de versión. La
revisión histórica no lo crea. Offline el bootstrap pertenece a `env.py`; en el
flujo online principal lo prepara previamente la cuenta administrativa efímera.

Offline, el upgrade desde base emite un único `BEGIN`, bootstrap del esquema,
versionado, DDL de ambas tablas y un único `COMMIT`. El downgrade explícito
`0001_create_identity_tables:base` no crea esquemas y elimina roles antes de
usuarios. Alembic elimina su fila de versión; conserva su tabla y el esquema.

Verificado con Alembic 1.20.1. Versiones anteriores de Alembic pueden emitir un
DROP de la tabla de versión al generar downgrade offline; las pruebas exigen
su conservación y deben pasar con cada versión resuelta antes de utilizar su
SQL. No se garantiza todo el rango declarado solo por probar una versión.

### Flujo principal online preparado en B3-B1a

1. Un futuro provisionador deberá verificar recursos Docker y obtener autorización
   ANTES de abrir conexiones. Esa acreditación externa no está implementada aquí.
2. El fixture administrativo precreará `identity` con propietario migrador. No se
   usa `SECURITY DEFINER`; el migrador no tendrá `CREATE` sobre la base.
3. El llamador entregará a `run_migration(connection, settings, target, operation)`
   una conexión ya abierta e inactiva. El coordinador rechaza transacciones previas,
   anidadas, conexiones cerradas/invalidadas y autocommit. Comprueba estado Psycopg
   sin llamar a `get_isolation_level()`, que puede emitir SQL antes del `begin()`.
4. Antes de SQL exige `echo` desactivado, `hide_parameters=True`, ausencia de
   logging SQLAlchemy efectivo INFO/DEBUG y ausencia de echo cacheado en la
   conexión. Revalida esa política al acreditar el destino. El coordinador abre
   `with connection.begin()` ANTES de ejecutar consultas.
   Comprueba identidad, esquema, permisos y marcador en esa misma conexión.
5. Fija `SET LOCAL search_path TO pg_catalog, identity`, crea un `Config` privado
   del servicio y activa una capacidad en un `ContextVar`. Vincula identidad de
   Config, conexión, transacción exacta y una operación de un enum cerrado:
   `UPGRADE` a `head`, `DOWNGRADE` a `base`, `CURRENT` o `CHECK`. No acepta Config,
   revisiones libres ni callbacks del llamador.
6. `env.py` exige esa capacidad, rechaza atributos externos, vuelve a comprobar
   destino/permisos/marcador y permite una sola entrada por invocación. Aborta si
   falta `identity` o su propietario difiere del usuario migrador. No ejecuta
   `CREATE SCHEMA` online en ninguna operación.
7. Configura Alembic con esa conexión, DDL transaccional y sin transacción por
   revisión. `context.begin_transaction()` reconoce la transacción externa.
   `CURRENT` y `CHECK` usan `dont_mutate=True` para evitar crear la tabla de versión
   durante inspecciones sobre un esquema vacío.
8. El coordinador comprueba que el entorno se ejecutó y la transacción sigue
   activa. Retira siempre la capacidad antes de salir. Solo el gestor de la
   transacción externa confirma al finalizar; cualquier excepción se propaga y
   provoca su rollback. La conexión sigue siendo propiedad del llamador.

No ejecutar primero una consulta que dispare autobegin y después intentar abrir
otra transacción. No usar autocommit ni commits para preparar el esquema. Las
operaciones de inspección/autogeneración no crean el esquema. Primero aplicar el
upgrade aprobado para comparar el catálogo con los modelos.

Las pruebas offline incluyen el `env.py` real con I/O de Alembic sustituida por
dobles y un `MigrationContext` real sobre una conexión doble para comprobar el
reconocimiento de la transacción externa. No demuestran rollback ni atomicidad
PostgreSQL efectivos; eso requiere fallos inducidos en B3-B2.

### Contrato de identidad y permisos del futuro fixture

`MigrationTarget` contiene host, puerto, base, usuario, propietario de control,
`run_id` y nonce secreto por ejecución. Es una expectativa, no una autorización
Docker. El nonce no tiene un valor predeterminado ni se incluye en `repr`.

Todas las consultas de acreditación usan la conexión que recibirá Alembic:

- PostgreSQL major 17, base exacta y coincidencia de `session_user`/`current_user`.
- Esquema `identity` existente, propiedad del migrador.
- Rol con LOGIN, CONNECT, USAGE y CREATE sobre `identity`.
- Sin superusuario, CREATEDB, CREATEROLE, REPLICATION, BYPASSRLS, membresías en
  otros roles, propiedad de bases ni privilegios CREATE/TEMP sobre la base actual.
- Sin control de esquemas ajenos, propiedad de relaciones ajenas ni permisos de
  escritura sobre tablas/secuencias ajenas. Comprueba permisos de tabla
  INSERT/UPDATE/DELETE/TRUNCATE/REFERENCES/TRIGGER/MAINTAIN mediante
  `has_table_privilege`, y permisos por columna INSERT/UPDATE/REFERENCES mediante
  `has_any_column_privilege`. Ambas comprobaciones abarcan relaciones ordinarias,
  particionadas, vistas, vistas materializadas y tablas foráneas
  (`relkind r/p/v/m/f`); las secuencias tienen una comprobación independiente.
  Las funciones son de PostgreSQL 17, usan el usuario actual y aceptan listas con
  semántica OR. Consideran permisos efectivos, incluidos PUBLIC y herencia, no
  solo grants directos. Su semántica efectiva aún requiere pruebas reales.
  Sin propiedad de funciones ajenas o
  ejecución de funciones `SECURITY DEFINER` no pertenecientes a `pg_catalog` fuera
  de Identity.
- `identity_fixture.marker` debe ser una tabla con exactamente una fila y columnas
  `run_id`/`nonce`, ambas texto. Su esquema y tabla deben pertenecer al propietario
  de control esperado, distinto del migrador. El fixture concederá al migrador
  únicamente USAGE del esquema y SELECT de esa tabla.

La consulta del marcador compara `m.nonce COLLATE pg_catalog."C" = :expected_nonce`
dentro de PostgreSQL, sin depender de una collation por defecto no determinista,
y devuelve exclusivamente `marker_matches` (booleano), `run_id` y propietarios;
no devuelve el nonce. Se usa un parámetro enlazado, nunca interpolación ni SQL
literal con el secreto. Se exige `marker_matches is True`; NULL/false no acreditan
el fixture. La igualdad SQL no se presenta como comparación de tiempo constante.

Los fallos de execute/fetch del marcador se convierten en un error genérico,
levantado fuera del bloque except para no conservar cadena de excepción, `orig`
ni parámetros de la excepción del driver. El error sigue provocando rollback;
no se descarta ni se convierte en éxito. Esta sanitización no elimina la necesidad
de controlar logs de driver, servidor, hooks y captura de variables locales.

El fixture administrativo deberá revocar también los permisos TEMP públicos de
la base y CREATE públicos de esquemas si existen. No se implementan roles,
marcador ni otros fixtures en B3-B1a: solo sus verificaciones y dobles.

La capacidad en memoria previene activaciones accidentales; no es un sandbox
contra código Python malicioso. La URL del Engine tampoco prueba el endpoint
físico o la procedencia Docker. Esas garantías corresponden al provisionador y a
la futura red exclusiva. Las consultas de privilegios preparadas deben validarse
en PostgreSQL 17 real; no se afirma aislamiento efectivo a partir de los dobles.

### Condiciones obligatorias de conexión y logging para B3-B1b

La apertura de conexiones no está implementada en B3-B1a. B3-B1b deberá preparar
y probar offline estos controles antes de autorizar B3-B2:

1. Proceso cliente aislado, con entorno controlado antes de importar/conectar con
   libpq. Rechazar todas las variables `PG*`: PGHOSTADDR, PGHOST, PGPORT, PGSERVICE,
   PGSERVICEFILE, PGSYSCONFDIR, PGPASSFILE, PGPASSWORD, PGDATABASE, PGUSER, PGOPTIONS,
   opciones SSL/GSS, balanceo y selección de sesión, entre otras. No limpiar
   temporalmente el entorno global de un proceso concurrente para conectar.
2. Aplicar `settings.validate_target(target)` antes de crear Engine/conexiones y
   construir parámetros exclusivamente del endpoint Docker previamente acreditado.
   Puerto obligatorio, host único y credenciales explícitas; sin servicios libpq,
   múltiples hosts, sockets Unix, query parameters ni connect_args arbitrarios.
   Sin fábricas `creator` o conexiones/pools reutilizados ajenos al fixture.
3. HOME/directorios de configuración aislados y sin archivos de servicio, `.pgpass`,
   configuración/certificados cliente heredados o mecanismos de autenticación
   implícita. Cualquier opción de transporte adicional debe ser fija y revisada,
   sin cambiar host/hostaddr/puerto/base/usuario. No inyectar secretos por PG*.
4. Corroborar parámetros efectivos del driver y endpoint físico contra el recurso
   acreditado (incluido hostaddr), además de los checks de base/usuario/marcador.
   La acreditación previa es indispensable: validar después no deshace un contacto.
5. Engine con `echo=False`, `echo_pool=False`, `hide_parameters=True`. SQLAlchemy
   engine/pool y Psycopg sin logging SQL/de filas DEBUG ni trazas sensibles.
   Configuración estable durante la operación; sin callbacks SQL/APM/eventos que
   capturen parámetros, resultados, DSN o variables locales. No usar showlocals
   ni publicar excepciones crudas, conninfo o dumps de entorno.
6. Errores y artefactos del futuro runner sanitizados también en conexión, rollback
   y provisión. No limitar la protección al error del marcador ni a `repr`.
7. Configurar el PostgreSQL descartable sin logging de sentencias/parámetros
   sensibles: `log_statement=none`, `log_parameter_max_length=0`,
   `log_parameter_max_length_on_error=0`, sin logging de consultas por duración o
   muestreo y sin extensiones/hooks de auditoría que revelen binds. Revisar también
   logs y detalles de error del servidor antes de recuperar/publicar resultados.
8. Pruebas B3-B2 deben demostrar que grants por columna y MAINTAIN se detectan,
   que el nonce no aparece en resultados/logs/errores y que CURRENT/CHECK no generan
   DDL/DML persistente. `dont_mutate` se verificó estáticamente en Alembic 1.20.1;
   no equivale a una transacción PostgreSQL READ ONLY.

El coordinador no puede verificar retrospectivamente cómo se creó una conexión,
si hubo trazas antes de recibirla o cómo está configurado el servidor. Esas
condiciones son criterios de aceptación obligatorios, no garantías ya comprobadas.

### Atomicidad del esquema precreado y prueba complementaria

El flujo principal comprobará rollback de tablas y versionado, conservando el
esquema previamente confirmado por el administrador. Un upgrade fallido desde
base debe dejar `identity` vacío; no se espera que desaparezca ese esquema.

La creación transaccional del esquema desde cero queda como prueba complementaria
separada: una segunda base descartable y cuenta de bootstrap no superusuario con
CREATE sobre esa base, una transacción externa que cree el esquema y ejecute DDL
y versionado, fallo inducido y comprobación desde otra conexión. No utiliza
`SECURITY DEFINER` ni amplía la entrada principal, que siempre exige el esquema
precreado. Ese escenario no está implementado ni ejecutado en B3-B1a.

## Ejecución de recursos y B3-B2 pendientes de autorización

No se crea todavía una herramienta de gestión Docker ni un Compose adicional.
Los planes SQL y casos de B3-B1b.2 no ejecutan ni provisionan esos recursos.
Antes de implementarlos, confirmar disponibilidad y modo de acceso desde el
entorno de desarrollo. Recursos propuestos:

- Imagen PostgreSQL 17, registrar tag y digest resueltos.
- Contenedor y red exclusivos por ejecución, etiquetas con ID y token aleatorios.
- Base `identity_b3_test_<id>`, datos en tmpfs, sin volumen persistente ni montajes
  del workspace. Sin redes del Compose raíz ni recurso `ticketera-postgres`.
- Runner Python 3.12 y PostgreSQL en la red exclusiva, sin puertos publicados.
- Secretos efímeros inyectados sin incluirlos en Git, DSN de logs o argumentos.
- Cuenta administrativa solo para bootstrap del fixture; migrador no superusuario
  con privilegios propios. Señuelos `events`/`sales` propiedad de otra cuenta,
  creados exclusivamente en esa base de prueba.

El desarrollo usa VS Code y Docker Desktop; OpenCode está dentro del devcontainer
y no tiene acceso Docker confirmado. La ejecución futura se iniciará desde
PowerShell en Windows, sin montar el socket en el devcontainer ni cambiar Compose
raíz. Provisionador, Dockerfile, runner y fixtures quedan para B3-B1b; preflight,
construcción y ejecución Docker/PostgreSQL, para B3-B2 tras revisar host/comandos.

Antes del SQL: autorización para esa ejecución, inspección del ID Docker,
imagen, etiquetas, tmpfs, redes, endpoint y ausencia de almacenamiento persistente.
El endpoint debe derivarse del recurso recién creado, no de una URL arbitraria.
Un nombre `test` o una variable booleana no bastan.

Antes del DDL: corroborar por SELECT PostgreSQL major 17, base/usuario esperados,
marcador aleatorio del fixture y permisos. Esto requiere consultas: no se afirma
que puedan verificarse propiedades internas sin enviar SQL. Usar la misma
conexión verificada para Alembic.

Secuencia prevista: upgrade, inspección de catálogo, current, check sin diff,
segundo upgrade sin cambios, downgrade a base, segundo downgrade sin cambios,
nuevo upgrade. Además: fallos transaccionales inducidos, integridad con fixtures
sintéticos, collation real y comparación de catálogos externos antes/después.
No consultar filas de los señuelos. Capturar SQL distinguiendo reflexión de
catálogos de acceso a tablas de negocio. Limpiar exclusivamente los IDs creados,
sin `prune` ni comandos contra recursos compartidos.

Solo PostgreSQL real puede acreditar ejecución de restricciones, collation e
igualdad Unicode, permisos, idempotencia operacional, aislamiento real y rollback.
Autogeneración contra catálogo real también queda pendiente. El mínimo de un rol,
repositorio y commit conjunto son B4; concurrencia y clasificación de errores de
integridad, B5. Hash y endpoints de negocio corresponden a etapas posteriores.

## B3-B1b.1 — contratos, preconexión y evidencia offline

Soporte en `integration/`, fuera del paquete productivo `app`. No incluye runner,
Dockerfile, provisionador, aprobaciones PowerShell ni fixture real. No modifica
el coordinador B3-B1a ni habilita el CLI Alembic ordinario.

### Contratos cerrados

`contracts.py` usa modelos Pydantic estrictos, congelados, con extras prohibidos,
revalidación y errores sin representación de inputs. Los puntos de entrada de
wire/API reemplazan errores originales por errores genéricos sin encadenamiento.
No exportar `.errors()` de Pydantic ni serializar directamente datos sin validar.

| Contrato | Finalidad y límites |
| --- | --- |
| `RunManifest` | Versión de esquema, run/correlación públicos distintos, hashes de código/daemon, recursos, destino y operaciones enum; UTC, vigente, vida máxima 15 minutos |
| `ExpectedDestination` | IPv4 privada RFC1918 canónica, puerto entero 5432, base/usuario/propietario con nombres derivados exactamente del run ID |
| `ResourceSet` | IDs completos distintos de PostgreSQL/runner/red e identidades inmutables de imágenes SHA256 |
| `ResourceObservation` | Hechos esperados del inspector: daemon/código/recursos/correlación, IPv4/subred, bridge interno, solo PostgreSQL/runner, sin puertos publicados y solo tmpfs permitidos |
| `MigratorSecrets` | Run ID y dos SecretStr explícitos, distintos, 32–128 caracteres ASCII imprimibles; contraseña y nonce excluidos de repr y dumps |
| `CaseResult`, enums y `RuntimeVersions` | Nombres de caso/check, estados/códigos cerrados, duración 0–600000 ms y versiones acotadas; Python 3.12 |
| `RunEvidence` | Solo correlación/IDs/hashes, versiones y hasta cinco resultados únicos; no campos libres para mensajes, SQL, trazas, dumps o filas |

Run ID/correlación tienen 32 caracteres hex y los IDs/hashes 64. El manifiesto JSON
admite hasta 8192 bytes, sin claves duplicadas, NaN/Infinity, tipos implícitos o
campos desconocidos. La subred bridge admitida tiene prefijo /16 a /29 y el host
no puede ser dirección de red/broadcast. Estas restricciones preparan el fixture
futuro; no prueban que exista un recurso Docker ni que el host sea descartable.

### Frontera de confianza: acreditación sin adaptador operativo

`accredit_run(manifest)` exige inspección mediante el punto privado
`_inspect_created_resources`. Ese punto **siempre falla** con
`provenance_unavailable` en esta entrega. No llama a Docker ni lee una aprobación.
Un manifiesto válido, ResourceObservation construido por el llamador, diccionario,
flag, token fijo o constructor de la capacidad no habilitan una conexión.

Solo después de una futura inspección confiable coincidente se registraría una
capacidad privada en memoria, ligada al manifiesto validado y de un solo uso.
`execute_migration` consume la capacidad por identidad del objeto, revalida el
manifiesto, limita la operación y exige otra inspección fresca (máximo 30 segundos)
antes del Engine. No acepta callbacks, URLs, conexiones o kwargs del llamador.
Los tests positivos sustituyen únicamente el inspector y transporte internos por
dobles; no son pruebas de acreditación Docker.

El adaptador pendiente debe acreditar independientemente daemon, inventario de
creación, imagen/código, red, mounts, ausencia de puertos y aprobación operacional.
El canal PowerShell host → runner debe autenticar el origen de esa evidencia;
recibir JSON por stdin no basta. Una capacidad local no se transfiere por JSON.
El runner no tendrá acceso al daemon ni socket montado. Esta integración entre
procesos queda por diseñar/implementar/revisar en los incrementos siguientes;
hasta entonces no hay ruta operativa para obtener la capacidad.

La privacidad de símbolos Python previene usos accidentales, no la ejecución de
código malicioso dentro del mismo proceso. Los contratos de resultados tampoco
constituyen una firma o prueba de que las verificaciones declaradas ocurrieron.

### Fábrica cerrada y entrega al coordinador

`execute_migration(capability, secrets, operation)` es la entrada de
migración. B3-B1b.2 añade `execute_verification` sobre el mismo ciclo de conexión,
para grupos enumerados descritos más abajo. Ninguna devuelve una conexión:
la primera entrega internamente la conexión nueva al
`run_migration` aprobado de B3-B1a y devuelve un CaseResult solo tras cleanup
satisfactorio. No existe entrada administrativa; sus credenciales/modos no forman
parte del contrato y el usuario migrador se deriva del run ID.

Orden preparado, probado únicamente con dobles:

1. Consumir capacidad registrada; revisar vigencia, operación e inspección fresca.
2. Ejecutar `reject_libpq_environment()` antes de cualquier Engine/conexión.
3. Exigir proceso Linux con HOME exactamente `/run/identity-home`, directorio
   vacío, propio del UID, sin permisos de grupo/otros ni symlinks en su ruta.
   Rechazar USERPROFILE/APPDATA/LOCALAPPDATA/XDG_CONFIG_HOME y overrides de
   OpenSSL/Kerberos contemplados; no cambiar `os.environ` ni crear/borrar HOME.
4. Rechazar logging efectivo INFO/DEBUG de los loggers engine/pool/Psycopg usados.
5. Validar secretos del mismo run y que no aparezcan como datos públicos del
   manifiesto. Construir URL mediante `URL.create`, sin aceptar una URL externa.
6. Validar settings/target y resolver localmente `create_connect_args` del dialecto:
   exactamente host, port entero, dbname, user y password esperados, sin args
   posicionales u overrides. No se crea un Engine para esta comprobación.
7. Crear Engine propio con NullPool, echo=False, echo_pool=False,
   hide_parameters=True y nombres de logging fijos. Sin creator/pool/kwargs libres.
8. Las únicas opciones de transporte son constantes: connect_timeout=5,
   sslmode=disable, gssencmode=disable y channel_binding=disable. Evitan heredar
   negociación/configuración de transporte. Se restringen al futuro PostgreSQL
   descartable en red privada exclusiva; no son configuración de producción.
9. Tras conectar, comprobar propiedades Psycopg host/hostaddr/port/dbname/user
   contra el target, sin emitir SQL para esa comprobación. El coordinador mantiene
   todas sus verificaciones de transacción, versión, esquema, privilegios y nonce.
10. Intentar siempre close y dispose, aun si falla una de las dos limpiezas. Un
    error de cleanup impide devolver éxito. Errores ordinarios se publican solo
    mediante ErrorCode cerrado, sin cadena, DSN, parámetros u orig. Una interrupción
    conserva su semántica y ejecuta finally; un kill del proceso no puede garantizarlo.

El futuro runner debe iniciar el proceso con HOME/configuración aislados en tmpfs,
sin servicios/passfiles/certificados heredados, logging estable y sin hooks/APM o
trazas de variables locales. Debe configurar HBA/autenticación y logs de servidor
según el protocolo anterior. La fábrica no certifica aislamiento de proceso,
autenticación efectiva, logging del servidor ni un contacto previo a recibir el
control. Inicialización SQL del dialecto al abrir una conexión y semántica de
Psycopg/NullPool/cierre deberán verificarse en B3-B2.

### Evidencia determinista y sin I/O

`serialize_evidence`/`parse_evidence` solo producen/consumen bytes, sin escribir
archivos. JSON ASCII/UTF-8 determinista, claves ordenadas, separadores compactos,
sin números no finitos, máximo 16384 bytes. Se valida toda la estructura antes de
serializar, incluso modelos alterados con model_copy/model_construct; no se permite
que warnings del serializador impriman inputs sensibles.

Ambas entradas exigen el contrato de secretos del run para comprobar ausencia de
contraseña/nonce conocidos, incluidos escapes JSON y formas URL-encoded comunes.
Se examina también la representación canónica para impedir ocultar un nonce hex
en un campo hash mediante escapes Unicode. Los secretos no se incluyen en el
payload. Esta defensa complementa el esquema cerrado; no se presenta como detector
universal de secretos desconocidos o canales de codificación maliciosos.

El futuro runner recopilará versiones reales y resultados; el provisionador solo
recuperará archivos de una lista cerrada, validando tamaño/esquema y sanitizando
sus propios logs y errores. No serializar excepciones, logs, filas o diccionarios
arbitrarios bajo un campo permitido. Las trazas con captura de locals quedan
prohibidas: los objetos de excepción sanitizados no protegen ese tipo de captura.

### Validación de este incremento

Las pruebas nuevas están exclusivamente en
`tests/infrastructure/test_integration_connections.py`: contratos, evidencia,
acreditación falsa/vencida, PG*, HOME, transporte, logging, identidad del driver,
coordinador simulado y cleanup ante fallos/interrupciones. Impiden construcción
de Engine/conexiones reales y accesos comunes de red; el test de importación usa
un intérprete hijo también bloqueado, sin credenciales ni inspección Docker.
No se necesitó crear los dos módulos de pruebas opcionales.

No se instalaron dependencias ni se modificó pyproject. La suite normal sigue
siendo offline. Nada de este incremento ejecuta fixture SQL, Docker o PostgreSQL;
las garantías efectivas de entorno, acreditación y base real quedan para B3-B2.

## B3-B1b.2 — plan administrativo y matriz real preparada, sin ejecución

El responsable amplió explícitamente el alcance a `integration/connections.py`,
`contracts.py` y `evidence.py` tras identificar que la entrada de migraciones no
permitía inspección/DML de prueba ni expresar la matriz completa. Los contratos
previos de migración siguen aceptándose; las nuevas operaciones son valores
enumerados distintos. No se modifican el coordinador/config/env B3-B1a, revisión
histórica, ORM, filtros o pyproject.

### Interfaz cerrada de verificaciones

`execute_verification(capability, secrets, VerificationOperation)` comparte con
`execute_migration` la acreditación, consumo de un solo uso, reinspección, validación
de destino/secretos/PG*/HOME/logging, Engine NullPool, identidad efectiva y cleanup.
No acepta SQL, callbacks, funciones, conexiones, URLs o parámetros adicionales.
El inspector permanece bloqueado con `provenance_unavailable` por defecto.

Un lock no bloqueante impide ejecutar dos operaciones de esta fábrica a la vez.
También protege los puntos de fallo fijos de las pruebas de rollback, que parchean
temporalmente Operations/MigrationContext y restauran los métodos al finalizar.
No son hooks suministrados por un llamador. El futuro runner debe ejecutar estos
casos en proceso aislado, sin otros clientes/hilos Alembic externos a la fábrica.

La autorización de un grupo incluye sus pasos internos conocidos: CURRENT como
guardia, reconstrucción de tablas cuando corresponde y migraciones del ciclo.
Todos esos pasos Alembic usan exclusivamente `run_migration` B3-B1a. No se exige
que el manifiesto otorgue aparte cada subpaso, pero debe otorgar explícitamente
el grupo entero; no se puede convertir una autorización de migración en una de
verificación ni usar operaciones libres.

Las operaciones negativas de privilegios solo consultan catálogo del fixture y
comprueban identidad antes de exigir el rechazo del coordinador; no ejecutan DML
con esos permisos excesivos. Los grupos normales se acreditan también mediante
CURRENT antes de las comprobaciones SQL. Las consultas/DML de prueba son privadas,
estáticas y limitadas a Identity y a metadatos de los señuelos del fixture.

### Plan administrativo: datos y SQL, nunca un ejecutor

`build_bootstrap_plan(manifest, secrets, scenario)` en `fixture.py` valida datos
y construye BootstrapPlan/AdminStep con fases y ámbito explícitos. No crea Engine,
conexiones, bases ni objetos. No hay método execute ni entrada administrativa
operativa. Construir un plan no acredita que el destino exista o sea descartable.

| Fase | Ámbito futuro | Operaciones preparadas |
| --- | --- | --- |
| ROLES | Conexión administrativa del clúster, transacción | SCRAM-SHA-256 local, propietarios NOLOGIN, migrador LOGIN/NOINHERIT sin flags privilegiados y contraseña explícita |
| DATABASE | Administrativo del clúster, **fuera de transacción** | CREATE DATABASE derivada del run ID, propietario administrativo, template0, UTF8, locale C/libc |
| HARDEN | Nueva base, transacción administrativa | REVOKE ALL de base a PUBLIC, CONNECT al migrador, revocar CREATE público de public |
| SCHEMAS | Nueva base, misma preparación administrativa | identity vacío del migrador; control/señuelos con propietarios NOLOGIN diferentes; revocar permisos PUBLIC |
| MARKER | Nueva base | Tabla ordinaria, propiedad de control, una inserción parametrizada, USAGE/SELECT al migrador |
| DECOYS | Nueva base | events.probe, sales.probe y tablas alembic_version ajenas; propietarios/ACL propios |
| NEGATIVE_SCENARIO | Nueva base, si está autorizado | Grant de columna, MAINTAIN, PUBLIC, membresía o propiedad incorrecta explícita |

El administrador `identity_admin_<run_id>` ya debe existir por el bootstrap del
servidor descartable. El plan no recibe su contraseña ni la entrega al migrador.
Control y señuelos tienen roles distintos. Solo los escenarios de membresía
añaden un grupo NOLOGIN; sus opciones INHERIT/SET son explícitas de PostgreSQL 17.
No se concede CREATE/TEMP sobre la base al migrador, no hay SECURITY DEFINER,
cascadas ni precreación de `identity.alembic_version`.

Identificadores mediante psycopg.sql.Identifier, nonce/run_id mediante binds del
INSERT. ALTER ROLE PASSWORD es DDL de utilidad que no admite bind de servidor:
su materialización privada utiliza psycopg.sql.Literal. El plan conserva el secreto
como SecretStr, sin incluirlo en repr/outline; el SQL materializado puede contener
la contraseña y **no es evidencia ni se debe registrar/exportar**. Ninguna función
lo ejecuta. El adaptador administrativo futuro deberá controlar logging antes de
materializar y sanitizar errores, sin volcar SQL, bindings o variables locales.

El marcador usa singleton smallint PRIMARY KEY y CHECK(singleton=1): la restricción
garantiza **como máximo** una fila. La inserción única durante bootstrap y la ausencia
de DML para el migrador preservan exactamente una en el flujo normal. No se atribuye
al CHECK capacidad para impedir un DELETE administrativo. MARKER_ABSENT omite
deliberadamente la inserción como escenario negativo; MARKER_OWNER usa el propietario
de señuelos para la tabla, manteniendo el esquema de control separado.

Cada escenario negativo exige su operación específica como único permiso del
manifiesto; no se mezcla con el baseline. Preparar cada uno en un run independiente
evita mutar ACL con credenciales administrativas durante las migraciones. El runner
futuro debe seleccionar los nodos de pytest correspondientes al manifiesto: ejecutar
toda la matriz con un único perfil negativo debe fallar, no omitir casos con skip.

### Matriz implementada: 19 nodos pytest / 21 operaciones cerradas

| Grupo / archivo | Aserciones previstas para B3-B2 |
| --- | --- |
| CYCLE / test_migrations_postgres.py | upgrade, current, check, upgrade repetido; downgrade dos veces; nuevo upgrade; revisión exacta, esquema conservado y catálogo ajeno igual |
| CATALOG | Tablas, tipos/NOT NULL, nombres de restricciones, tabla de versión y FK sin ON DELETE/UPDATE CASCADE |
| READ_ONLY_ISOLATION | Tras reconstruir, confirma un usuario con sus tres roles; catálogo, versión, cantidades y huellas iguales antes/después de CURRENT/CHECK; señuelos intactos |
| AUTOGENERATION_DIVERGENCE | Detecta DROP NOT NULL temporal de display_name por la ruta de autogeneración; restaura en finally, vuelve a CHECK y compara estado completo/señuelos |
| CONSTRAINTS / test_postgres_constraints.py | PK simple/compuesta, UNIQUE email, FK y borrado restringido, CHECK, VARCHAR 120/121, NOT NULL en todas las columnas; SQLSTATE esperados con savepoints |
| TYPES_COLLATION | UUID, instante TIMESTAMPTZ/microsegundos/offset, collation pg_catalog.C, emails case-sensitive, NFC/NFD y longitud Unicode por caracteres |
| UPGRADE_ROLLBACK / test_migration_transactions.py | Fixture inicialmente vacío; fallos tras users y tras versionado antes del commit; no persisten tablas ni versión |
| DOWNGRADE_ROLLBACK | Fallos tras DROP user_roles y tras borrar versión; catálogo, versión y huellas de filas sintéticas restaurados |
| Dos operaciones AUDIT | Otra capacidad/conexión/backend; compara expectativa privada previa de catálogo, restricciones, versión, huellas/cantidades y señuelos; sin origen válido no se ejecuta |
| MARKER_VALID/INVALID/ABSENT/OWNER / test_postgres_privileges.py | Aceptación del marcador normal y lectura solamente; rechazo específico de nonce aleatorio incorrecto, fila ausente o propietario diferente |
| COLUMN_INSERT/UPDATE/REFERENCES | has_any_column_privilege verdadero con grant por columna y sin grant de tabla; señal detectada y rechazo del coordinador |
| MAINTAIN | Permiso efectivo y señal de tabla; rechazo del coordinador |
| PUBLIC_COLUMN_UPDATE | Grant de columna a grantee=0 en aclexplode; permiso efectivo y rechazo |
| INHERITED_COLUMN_UPDATE / MEMBERSHIP | pg_auth_members con INHERIT/SET esperados, privilegio efectivo cuando corresponde y rechazo por membresía |

Los fallos de restricciones se aíslan con savepoints y los datos sintéticos de esos
grupos se revierten al finalizar. Los fallos de migración revierten mediante la
transacción externa del coordinador. El escenario de downgrade confirma primero
un usuario sintético con sus tres roles para poder probar restauración. El de upgrade
requiere un baseline fresco, sin tabla de versión: no borra manualmente esa tabla
para preparar el caso. Las parejas de rollback/audit necesitan ambos permisos
explícitos y deben ejecutarse en ese orden sobre el mismo run.

No se consultan filas de events/sales: se comparan metadatos de sus relaciones,
esquemas, propietarios y ACL. Las huellas de Identity se calculan en PostgreSQL
sobre datos sintéticos y permanecen internas; no se devuelven filas al API ni a
la evidencia. Igualdad antes/después acredita persistencia observada, no una
transacción declarada READ ONLY ni ausencia de todo efecto interno del servidor.

### Resultados y bloqueo explícito

El manifiesto admite hasta 32 permisos enumerados de ambas familias y la evidencia
hasta 32 casos únicos, conservando los límites de bytes de B3-B1b.1. CaseResult queda
reservado a migraciones/preconexión; VerificationResult añade aserciones enum por
grupo. PASSED exige código none, los cinco checks de ejecución/cleanup y la lista
completa de aserciones del grupo. BLOCKED no puede declarar checks/aserciones de
verificación ejecutadas. Un handler vacío no produce PASSED y un resultado de
auditoría no sustituye las aserciones del caso que induce el fallo.

Los contratos son datos, no firmas: fabricar JSON con todos esos campos no prueba
ejecución. El futuro productor confiable debe usar únicamente los resultados de
la fábrica y autenticar su canal. En este incremento no puede obtenerse capacidad
real por la ruta predeterminada; los éxitos offline provienen exclusivamente de
dobles. No se recopila evidencia de PostgreSQL ejecutado.

`integration/conftest.py` no carga archivos, flags o credenciales por entorno.
Su loader está sin implementar y produce `pytest.UsageError` con `B3-B2 BLOCKED`
si se intenta ejecutar un caso sin runtime confiable. Importar/recolectar no llama
al loader ni conecta. No se utiliza pytest.skip. `testpaths=["tests"]` ya excluye
la matriz real de la suite ordinaria; no se necesitó modificar pyproject.

### Fronteras que siguen pendientes

- Adaptador real de acreditación Docker y autenticidad del canal host–runner.
- Runtime loader del runner; selección de perfiles/nodos sin omisiones silenciosas.
- Interfaz administrativa operativa, separada de la fábrica migradora. Debe ligar
  aprobación, plan, daemon/IDs/imagen/red, cuenta administrativa y fase/ámbito;
  verificar logging/servidor antes de SQL; permitir CREATE DATABASE fuera de
  transacción y el resto de fases en sus transacciones previstas; cerrar y
  descartar credenciales antes del runner migrador. No debe reutilizar una
  capacidad migradora o aceptar que el plan se declare autorizado a sí mismo.
- La observación actual describe solo PostgreSQL/runner tras retirar setup:
  no acredita el contenedor administrativo. Esa fase necesita contrato/contexto
  independiente y revisión explícita antes de implementar su ejecución.
- Compatibilidad efectiva de SQL/ACL/DDL, grants de columna/PUBLIC/herencia/MAINTAIN,
  HBA/logs, transacciones, collation, autogeneración y cierre real del driver en
  PostgreSQL 17. Las pruebas offline y la composición SQL local no lo demuestran.
- La prueba complementaria de creación transaccional del esquema desde cero
  permanece separada y pendiente; el flujo principal conserva el esquema precreado.

No se implementan Dockerfile, lockfile, bootstrap.sh, runner ni PowerShell. No se
ejecuta Docker ni se abre conexión PostgreSQL; B3-B2 requiere autorización separada.

## Correcciones de auditoría B3-B1b.2 — H1 a H7

### H1: política ejecutable, inmutable y limitada a una ejecución

`contracts.VERIFICATION_SUBSTEPS` es una tabla MappingProxyType total y explícita,
con frozensets de permisos. No se calcula con un wildcard de MigrationOperation.
La fábrica crea un contexto privado congelado ligado a verificación, manifiesto,
conexión, settings y target. El punto común `_migrate()` comprueba ese contexto y
la política ANTES del coordinador. No hay contexto al invocar el helper directamente.

| VerificationOperation | Subpasos Alembic permitidos exactamente |
| --- | --- |
| CYCLE, READ_ONLY_ISOLATION, AUTOGENERATION_DIVERGENCE | CURRENT, DOWNGRADE, UPGRADE, CHECK |
| CATALOG, CONSTRAINTS, TYPES_COLLATION, DOWNGRADE_ROLLBACK | CURRENT, DOWNGRADE, UPGRADE |
| UPGRADE_ROLLBACK | CURRENT, UPGRADE |
| UPGRADE_ROLLBACK_AUDIT, DOWNGRADE_ROLLBACK_AUDIT | CURRENT |
| MARKER_VALID, MARKER_INVALID, MARKER_ABSENT, MARKER_OWNER | CURRENT |
| COLUMN_INSERT, COLUMN_UPDATE, COLUMN_REFERENCES, MAINTAIN, PUBLIC_COLUMN_UPDATE, INHERITED_COLUMN_UPDATE, MEMBERSHIP | CURRENT |

El manifiesto sigue autorizando el grupo; no debe enumerar cada subpaso. La tabla
es su contrato ejecutable. Un subpaso fuera del conjunto, conexión/settings distintos
o target no permitido invalida el grupo aunque el handler capture el error. Solo
MARKER_INVALID admite variar el nonce del target sin cambiar su identidad pública,
para probar el rechazo esperado. No puede cambiar host/base/usuario/propietario.

El contexto se valida contra vencimiento y se retira mediante ContextVar.reset
en finally, también con errores/KeyboardInterrupt. No puede elevar su operación
por asignación ordinaria. No se añaden callbacks o rutas de conexión. El coordinador
B3-B1a conserva sus comprobaciones y no se modifica. Como antes, la privacidad
Python no es protección frente a código hostil ejecutándose en el mismo proceso.

### H2: una divergencia realmente comparada por la configuración actual

AUTOGENERATION_DIVERGENCE es un grupo cerrado que reconstruye Identity mediante el
coordinador y confirma datos sintéticos. Primero exige CHECK limpio. Cambia solo
`identity.users.display_name` mediante DROP NOT NULL, confirmado en una transacción
de preparación; esta diferencia de nullable sí entra en la autogeneración estándar.
No altera ORM, revisión histórica, CHECK constraints ni defaults.

El CHECK divergente debe alcanzar `migration_scope.validate_operations` y rechazar
el AlterColumnOp específico de users.display_name, con existing_nullable=True y
modify_nullable=False. Se comprueban tipo/mensaje del error, procedencia del frame
del validador y contenido de la operación generada (incluido ModifyTableOps).
Un ValueError genérico con igual texto, una diferencia en otra columna, error SQL,
fallo de conexión o de acreditación no cuentan como detección satisfactoria.

En finally se intenta SET NOT NULL, luego CHECK limpio y comparación de catálogo,
versión, cantidades/huellas y señuelos con el estado previo. Si no se detecta la
diferencia, la restauración falla o quedan cambios, no hay PASSED. Ante conexión
rota no se promete reparación física: se informa fallo y el ciclo futuro debe
considerar el fixture fallido y limpiar sus recursos aprobados. El grupo completo
incluye DDL/DML de prueba; no es una operación read-only.

La ruta exacta de autogeneración se prepara para Alembic 1.20.1. Las pruebas offline
ejercitan el validador real con operaciones sintéticas, no reflexión PostgreSQL.
B3-B2 deberá confirmar la forma generada por catálogo y el rechazo específico.

### H3: CURRENT/CHECK medidos sobre datos confirmados

READ_ONLY_ISOLATION conserva su preparación CURRENT/DOWNGRADE/UPGRADE contractual.
Después inserta y confirma un usuario y ADMIN/EVENT_OWNER/CUSTOMER antes de tomar
la instantánea. Para CURRENT y CHECK compara catálogo, restricciones, tabla/fila
de versión, cantidad de usuarios/roles y huellas de contenido, además de events/sales.
Solo esos dos subpasos se evalúan como no modificadores; el grupo incluye preparación
destructiva y escritura sintética en la base descartable. No hay residuos fuera de ella.

Las huellas se calculan bajo SET LOCAL TIME ZONE UTC para que TIMESTAMPTZ se
serialice estable entre conexiones. No se cambia la configuración persistente.

### H4: expectativa privada y auditoría posterior desde otra conexión

Cada caso que induce fallos captura previamente RollbackSnapshot: hashes SHA256
de tablas/relaciones, columnas, restricciones, esquema/ACL, versión, huellas de
usuarios/roles y catálogo de señuelos, más las cantidades correspondientes. No
contiene filas, consultas, contraseñas o nonce. La ausencia de versión se distingue
de una tabla existente vacía. Tras cada fallo se compara todo el snapshot y se
exige no tener transacción abierta.

Solo si el caso completa todas las aserciones y close/dispose terminan sin error,
la fábrica publica una expectativa privada en memoria. Está ligada al run,
correlación, código, daemon, imágenes, recursos, destino y familia de rollback;
vence como el manifiesto. Un rerun fallido invalida la expectativa anterior.

La auditoría requiere esa expectativa y la consume una sola vez. Debe usar otro
objeto Connection y otro backend_pid Psycopg; confirma identidad con el coordinador
y compara todas las huellas/cantidades contra la expectativa. Cualquier diferencia,
origen ausente/fallido, contexto cambiado, reutilización o handler que no compare
impide PASSED. No basta contar filas ni ejecutar la auditoría sola.

La expectativa retiene solo hashes, cantidades, PID y una referencia débil a la
conexión de origen, nunca un Engine/Connection fuerte ni credenciales. No forma
parte de RunEvidence ni es serializable por sus APIs. Hay límite de 32 expectativas
y eliminación de vencidas. La pareja fallo/auditoría debe ejecutarse en orden,
en el mismo proceso del runner y sin operaciones intercaladas, aunque cada llamada
abra y cierre otra conexión NullPool. No se transfiere esa expectativa por JSON.

### H5: criterios obligatorios del futuro ejecutor administrativo

No se implementa el ejecutor. Antes de autorizarlo, sus pruebas con dobles deberán
demostrar agrupación por fase y B3-B2 deberá verificarla efectivamente:

1. Todos los pasos ROLES en una única conexión de clúster y una única transacción.
   SET LOCAL password_encryption y ALTER ROLE PASSWORD deben quedar dentro de ella,
   sin commit/cambio de conexión entre ambos. autocommit=False por sentencia no basta.
2. Confirmar o revertir ROLES antes de CREATE DATABASE; este último solo con autocommit
   y fuera de toda transacción activa. No extrapolar esta excepción al migrador.
3. Cambio de ámbito explícito: abrir la conexión a la nueva base y verificar endpoint,
   PostgreSQL 17, current_database y administrador antes de las fases de destino.
4. No pasar contraseña/conexión administrativa al runner migrador. Setup desconectado
   antes de migraciones, con logging y parámetros controlados antes de secretos.
5. Fallo parcial implica rollback donde corresponda, close/dispose y limpieza del
   inventario de recursos propios. No continuar etapas, registrar éxito o reutilizar
   un fixture parcialmente preparado. Las trazas de fase/identidad de transacción
   no contendrán SQL materializado, bindings, credenciales ni variables locales.

### H6: criterios verificables de exclusividad y orden

El lock protege la fábrica local, no todos los clientes del servidor. Los snapshots
usan varias transacciones y no se presentan como una instantánea MVCC única frente
a escritores concurrentes. Debe cumplirse durante preparación de datos, medición,
fallos inducidos y auditoría: ningún otro escritor y ningún cliente fuera de los
recursos aprobados. No se intercalan otras pruebas/migraciones entre una pareja.

B3-B2 deberá acreditar IDs/red/miembros exactos, ausencia de puertos o redes ajenas,
revisar las sesiones efectivas de la base mediante el control autorizado y registrar
que solo participan los clientes previstos (incluidos observadores read-only si se
autorizaran). Sesiones/escritores inesperados o un orden no respetado invalidan la
ejecución. El runner debe ser aislado y serial; la ausencia de interferencia no se
infiere solamente porque un snapshot haya coincidido o un objeto Python la declare.

### H7: límites de CHECK y cobertura complementaria

CHECK compara únicamente lo habilitado por Alembic y los filtros. No demuestra
equivalencia exhaustiva del catálogo: compare_server_default=False y el plugin
opt-in de CHECK constraints de Alembic 1.20.1 no está habilitado automáticamente.
Las consultas específicas de catálogo y las pruebas DML son complementarias.
No se atribuye a autogeneración sensibilidad a categorías que no compara.

Criterios B3-B2: CHECK limpio después del upgrade; nullable divergente detectado
por la ruta específica anterior; CHECK limpio y estado idéntico tras restaurar;
constraints/collation/tipos verificados por catálogo y DML; sin modificaciones
persistentes durante CURRENT/CHECK sobre filas existentes. Alembic online 1.20.1
conserva la tabla de versión vacía tras downgrade base; no se relajan las aserciones
para aceptar su desaparición. Rollback de un upgrade fresco debe revertir también
la creación de esa tabla. Todo esto sigue pendiente de PostgreSQL real.
