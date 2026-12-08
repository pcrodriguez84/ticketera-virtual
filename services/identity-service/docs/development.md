# Desarrollo Identity — estado B6 e historial B4

## R-01/R-04 posteriores a B7 — cerrados en el alcance aprobado

La subfase setup del coordinador ejecuta 24 negativos explícitos, controles
positivos y restauración, sin credenciales administrativas en API/tests. R-04
preserva el error principal frente a errores secundarios sanitizados de finally.
La imagen B3 conserva su allowlist y el contrato CLEANUP_FAILED. Se formaliza el
cierre con **1219 passed offline**, 118 focalizadas y, por separado, segunda
ejecución real aportada por el usuario: **24/24 negativos de setup**, cuatro
positivos iniciales, 24 restauraciones/comprobación final y **20 passed in 24.68s**
PostgreSQL/HTTP, tests exit 0. Setup correcto, servicios saludables y eliminación
informada de cinco contenedores, cuatro volúmenes y la red aislada.

Proyecto `identity-b6-393928a59df34f1390a7e77ad15da11f`, PostgreSQL 17/Docker Desktop;
imagen, RUN_ID y trazabilidad en `b6-coordinator-review.md`. R-04 acredita errores
dobles mediante regresiones offline y el flujo normal real satisfactorio, no una
inyección de fallos dobles en el servidor. La matriz histórica B3 completa no se
declara ejecutada. Se conserva la primera corrida fallida y no se atribuye por
certeza su causa exacta a partir del resultado posterior.

Esta fase solo actualiza documentos: no se repiten las validaciones del código ni
se ejecuta Docker desde OpenCode. Commit 1 pendiente de revisión/autorización.
No se modificaron contratos B7 ni se sincronizó/archivó su change; la fase B7 de
consolidación y archivo continúa separada.
El resumen B7 siguiente se conserva como registro de su cierre original; sus
referencias a R-01/R-04 pendientes no sustituyen el cierre posterior de arriba.

## B7 (vigente para el código)

Administración de roles implementada sobre el contrato aprobado, con doble ADMIN,
precedencia de errores, bloqueo asesor transaccional (71401, 7), bootstrap CLI
independiente y auditoría JSON stdout. `b7-administration.md` describe arquitectura,
credenciales, permisos y pruebas. La nueva batería PostgreSQL/HTTP está preparada
en el mismo Compose descartable, sin ejecución Docker desde OpenCode.
El permiso DELETE de user_roles y su positivo explícito sustituyen la expectativa
B6 de denegación para esa tabla; se conservan los demás negativos. B7 completó su
validación: **1117 pruebas offline** y, separadamente, **20 passed in 34.96s** reales
en PostgreSQL 17/Docker Desktop, ejecutadas por el usuario. Ver
`b7-precommit-review.md` para imagen, proyecto, cleanup y propuesta de commit.
R-01/R-04 siguen pendientes independientes; la evidencia histórica B6 se conserva.

## Actualización B6 original (histórico)

Este apartado conserva el baseline anterior al cierre R-01/R-04; no sustituye el
estado actual del comienzo ni amplía retrospectivamente lo acreditado entonces.

El procedimiento actual está en `b6-integration.md`: Compose independiente,
inspección local pequeña, bootstrap SQL compartido y coordinador Alembic existente.
Los seis casos B4/B5 tienen fixture restringida a ese entorno y cuatro casos
adicionales cubren catálogo/permisos/HTTP. **B6 aprobado con pendientes:** el usuario
confirmó PostgreSQL 17.12, setup correcto, Identity healthy, **10 passed in 3.00s**
y limpieza completa en Docker Desktop. La última suite offline previa a esta
consolidación fue **949 passed**, con controles de calidad correctos. Los IDs y
la matriz de cobertura están en el estado vigente de `b6-integration.md`.

OpenCode no ejecutó Docker ni verificó por su cuenta esos recursos. El baseline
acredita persistencia, rollback, concurrencia, HTTP/JWT/JWKS y negativos SQL de
aplicación; no la matriz completa de rechazo del coordinador (grants de tabla o
columna, secuencias, PUBLIC/herencia/membresías, propiedad ajena y marcadores).
OpenSpec y la ratificación del contrato siguen pendientes de coordinación, sin
cambios de documentos compartidos en esta consolidación. No equivale a Event/Sales
integrados ni autoriza funciones posteriores.

El build usa pyproject.toml y PyPI, sin wheelhouse manual. El procedimiento
PowerShell de Docker Desktop y la opción Bash están documentados; no se habilita
el runner histórico B3 ni se introduce un broker. **Desde la sección siguiente se
conserva el contexto histórico B4**: sus fixtures bloqueadas, propuestas y
pendientes describen aquella etapa; el estado vigente es este resumen y B6.

## Decisión y retiro de PowerShell

Docker Compose + pytest es el mecanismo principal ratificado. Identity, Event y
Sales se mantienen como los tres microservicios de negocio. No se requiere
PowerShell, servicios Windows, brokers criptográficos ni orquestadores paralelos.

B3-B1b.4 nunca se versionó. Antes de retirarlo se verificó el conjunto EXACTO de
13 archivos pendientes: 10 fuentes bajo integration/powershell/, un test Python y
dos documentos. No había otros cambios. Se borraron solo esos 11 archivos nuevos
y sus caches específicos; migrations.md/bitacora.md se restauraron al HEAD mediante
rutas explícitas. El árbol quedó limpio en
`40046fbc5332f57074320319e109e843ee55c258`, conservando íntegro B3-B1b.3 y el historial.
Los cambios documentales actuales registran esta nueva decisión y B4; no conservan
los añadidos del provisionador retirado. No se usaron reset --hard, clean o borrados
globales.

## Compose existente: inspección y camino mínimo

- compose.yaml raíz define dev/demo-api/web y PostgreSQL 17 con volumen postgres_data,
  además de RabbitMQ persistente. Ese PostgreSQL NO es descartable y no debe usarse
  para migraciones destructivas, rollback/downgrade o tests que limpien datos.
- El servicio Event tiene su propia configuración de integración, pero usa datos
  persistentes, puertos publicados y red compartida. Es una referencia de organización,
  no un recurso que Identity deba reutilizar o modificar para sus pruebas destructivas.
- El venv existente dentro del entorno de desarrollo y los modelos, Alembic,
  aserciones pytest y planes de fixture de Identity sí se reutilizan.

Camino mínimo propuesto, sin crear/modificar Compose en este BUILD:

1. Un Compose de integración propio del servicio, invocado explícitamente sin
   combinarlo con el raíz, con nombre de proyecto único por ejecución. Dos tipos
   de contenedores de test: PostgreSQL 17 efímero y jobs Python 3.12 de setup/pytest.
   Son recursos de pruebas, no un cuarto microservicio.
2. PostgreSQL sin volumen persistente, datos en tmpfs, sin puertos publicados,
   red internal propia sin enlaces a recursos compartidos. Secretos efímeros y
   separados para administración y migrador/cuenta de aplicación. Sin workspace
   o socket Docker en jobs que acceden a la base.
3. Preparación explícita del administrador antes de fixture/Alembic. Mantener
   migraciones históricas, B3-B1a y BootstrapPlan; no duplicar sus reglas SQL.
   El runner recibe solo sus credenciales limitadas y se retira setup antes de medir.
4. Ejecutar pytest ordinario sin DB; para integración, la matriz B3 existente y
   `integration/persistence_cases.py`, siempre sobre la base recién creada. Parejas
   rollback/audit en el mismo proceso, fixture fresco cuando lo exige su contrato.
5. Recoger resultados sanitizados y eliminar exclusivamente el proyecto/IDs de ese
   run, incluso ante fallo. Nunca prune ni down del Compose raíz, ni adoptar nombres
   preexistentes o usar el volumen postgres_data.

### Adaptación explícita pendiente, sin bypass

Las entradas actuales accredit_run/_inspect_created_resources, bootstrap y loader
de integración siguen bloqueadas. Una URL, label, manifiesto JSON, variable o flag
no autoriza ejecución destructiva. Este BUILD no las sustituye ni las habilita.

Se propone adaptar la responsabilidad de fixture al ciclo de vida de Compose y
pytest del entorno Docker aprobado: el controlador de ese ciclo debe verificar
directamente proyecto/daemon/IDs, imágenes, tmpfs, red/miembros y ausencia de puertos
antes de entregar conexiones al coordinador. Revisar el límite de confianza del
runner y el contrato de contexto para esa ejecución, en lugar de implementar el
broker Windows anterior. Recibir la inspección como datos autoafirmados no basta.

Si los contratos B3 actuales no permiten ese flujo simple, autorizar expresamente
su sustitución por fixtures pytest ligadas al Compose descartable, preservando
invariantes transaccionales y aislamiento; no hacer un monkeypatch operativo del
inspector ni un fallback a la base local. La implementación de esa adaptación y
las imágenes/lock aún requieren revisión y disponibilidad Docker. No bloquean B4
unitario/API: su persistencia funcional tiene una fábrica de aplicación separada,
sin DDL, sin reutilizar capacidades migradoras y con URL explícita.

## Persistencia y registro implementados

- Dominio B1 y modelos B2 reutilizados sin cambios. Puertos mínimos add/get_by_id/
  get_by_email y UnitOfWork; aplicación sin imports FastAPI/SQLAlchemy.
- Adaptador SQLAlchemy escoge explícitamente identity.users, carga roles antes de
  desconectar y devuelve User de dominio, sin hashes/objetos ORM en la respuesta.
- Una sesión/transacción por unidad, commit explícito de usuario+roles, rollback
  por omisión/fallo, cierre siempre intentado y repositorio inactivo tras terminar.
  Se revalida el mínimo de roles antes de agregar el grafo. No se afirma que FK/PK
  impidan usuarios sin roles escritos por SQL fuera del servicio.
- El registro no hace SELECT previo de unicidad: UNIQUE es la defensa definitiva.
  Solo IntegrityError/23505/uq_users_email/identity/users produce DuplicateEmailError.
  Otros errores, incluso otras restricciones UNIQUE, no se convierten en 409.
- POST /v1/auth/register exactamente del contrato: tres campos, sin extras,
  normalización existente, password 8–128, displayName 1–120, únicamente CUSTOMER,
  UUID/createdAt UTC, 201/409/422 y ErrorResponse/correlación existentes. No se añaden
  rutas o estados de negocio nuevos. La falta/error DB conserva el 500 técnico de A.
- IDENTITY_SERVICE_DATABASE_URL, SecretStr y sin defaults. Engine lazy y dispose
  al terminar lifespan; no conexiones en import/health, migraciones automáticas,
  create_all, SQLite como sustituto o escrituras sobre events/sales.

### Contraseñas: decisión local para revisión de este BUILD

No hay Argon2/bcrypt/pwdlib/passlib instalados y no se autorizaron instalaciones.
Se usa hashlib.pbkdf2_hmac de Python/OpenSSL: SHA256, 600.000 iteraciones, salt
CSPRNG de 16 bytes y resultado de 32 bytes. Formato propio:
`pbkdf2_sha256$600000$base64(salt)$base64(digest)`.
Hash antes de adquirir conexión; nunca password plano en repositorio/DB. Verificación
mediante hmac.compare_digest; parser con tamaño/work factor acotados, sin aceptar
costes arbitrarios del hash almacenado. No hay trim de contraseña, truncamiento,
complejidad adicional ni parámetros de coste controlados por request o entorno.
El formato permite identificar algoritmo/parámetros para una migración futura.

La sanitización probada es la de aplicación. Antes de pruebas/despliegue reales,
revisar también logs PostgreSQL: no registrar statements/binds y evitar DETAIL de
filas con hashes (por ejemplo log_error_verbosity=terse junto con la política B3).
No se afirma que el código de aplicación controle retrospectivamente logs del servidor.

Es una decisión de implementación de la autorización actual de registro seguro,
sujeta a revisión integral, no una afirmación de que OpenSpec ya ratificara este
algoritmo. No se editó OpenSpec ni el contrato. Confirmar parámetros/latencia de
despliegue y política de actualización antes de uso real. Login/JWT/TTL/kid/JWKS
siguen fuera de este BUILD, con sus decisiones pendientes.

## Evidencia y pruebas reales pendientes

Las pruebas unitarias compilan SQL PostgreSQL y usan dobles de sesión/transacción;
las de API prueban el caso de uso con persistencia de memoria y hashing real en el
caso de credenciales. No demuestran persistencia, atomicidad ni concurrencia de DB.

Cinco casos PostgreSQL preparados: round-trip UUID/email/roles, fallo de CHECK de
rol y rollback completo observado desde otra unidad, hash persistido/verificable y
unicidad, concurrencia del email, y 201/409 HTTP con almacenamiento real. El fixture
persistence_runtime está explícitamente bloqueado, sin leer URLs o activar por flags.
El módulo tiene nombre persistence_cases.py para no ampliar silenciosamente los
19 nodos B3 ni la suite ordinaria. Su colección explícita no conecta:

```bash
.venv/bin/python -m pytest --collect-only integration/persistence_cases.py
```

Hace falta implementar/revisar el fixture Compose descartable antes de ejecutarlos.
Su interfaz deberá suministrar unit_of_work() y session_factory() del run acreditado;
la segunda solo permite inspecciones internas sobre datos sintéticos de Identity.
Sin Docker en OpenCode esos tests quedan pendientes, no omitidos como aprobados.
También siguen pendientes permisos efectivos, aislamiento, migraciones, rollback
y matriz B3 real. El Dockerfile/lock reproducible B3-B1b.3 conserva sus bloqueos por
digests/hashes no verificados; no se retiraron por el cambio de metodología.
