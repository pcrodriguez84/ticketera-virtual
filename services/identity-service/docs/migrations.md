# Migraciones Identity — B3-A y coordinación offline B3-B1a

Estado: B3-A cerrado en `a2c88dfda96d74eed76567cd8bfabb685392130d`.
B3-B1a implementa exclusivamente coordinación y verificaciones probadas offline.
No autoriza conexiones reales: B3-B1b (provisionador/runner) y B3-B2 (ejecución
Docker/PostgreSQL) requieren revisión y autorización separadas.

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

## B3-B1b / B3-B2 pendientes de autorización

No se crea todavía una herramienta de gestión Docker ni un Compose adicional.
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
