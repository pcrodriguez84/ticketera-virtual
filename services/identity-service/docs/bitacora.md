# Bitácora local — Identity Service

## 2026-12-08 — BUILD B: capacidad de roles B7 consolidada y change archivado

Precondiciones verificadas: feature/identity-service, HEAD exacto
`fd3d75c565ebf361c30136541056bac98d98f404` (COMMIT 1 de cierre R-01/R-04), árbol e
índice limpios, OpenSpec 2.0.0, B7 activo con 14/14 tareas, validación strict
correcta, spec principal y destino de archivo ausentes. Se registraron los hashes
de los cinco artefactos y la previsualización confirmó once requisitos añadidos,
42 escenarios, ningún cambio normativo ni colisión con otras capacidades.

Se ejecutó exclusivamente la operación oficial
`openspec archive identity-admin-role-management --yes --json`, sin sync previo.
Resultado: archivado como **2026-12-08-identity-admin-role-management** en
`openspec/changes/archive/2026-12-08-identity-admin-role-management/`;
spec principal creada en `openspec/specs/identity-role-administration/spec.md`.
La capacidad **identity-role-administration** contiene **11 requisitos y 42
escenarios**. B7 salió de activos y conserva **14/14 tareas** en su archivo.
La operación reportó 11 añadidos, 0 modificados, 0 eliminados y 0 renombrados.

Los cinco hashes SHA256 coinciden antes/después; tabla de integridad en
b7-administration.md. La spec principal coincide con la previsualización y los
cuerpos normativos son idénticos a la delta. `openspec validate
identity-role-administration --type spec --strict` correcto;
`openspec validate --archived --strict`: **1 passed, 0 failed**. Se conserva
etapa-1-core-ticketera y sus capacidades sin modificaciones.

Actualizados únicamente los cinco documentos autorizados: b7-administration.md,
b7-integration-diagnostics.md, b7-precommit-review.md, README y esta bitácora.
El informe previo mantiene su inventario original B7 y se identifica como
histórico; los estados/evidencias B6, R-01/R-04 y B7 no se borran ni se suman.
Las 1117 offline/20 reales B7 y 1219 offline/24 negativos setup/20 reales del cierre
B6 conservan su procedencia: no se reejecutaron por este cambio documental.

El HEAD permanece en COMMIT 1; este BUILD B prepara el **COMMIT 2** separado,
`docs(identity): consolidar y archivar especificacion de roles B7`. No se realiza
staging, COMMIT 2 ni PUSH. Sin cambios Python, contratos compartidos, Docker,
Compose, migraciones u otros microservicios; sin ejecución Docker/PostgreSQL.
Verificación final de alcance: los otros 236 archivos mantienen su hash agregado;
cinco hashes de artefactos idénticos y spec principal igual a la previsualización.
Se comprobaron los enlaces locales, el historial original íntegro y ausencia de
patrones de secretos. git diff --check correcto, incluidos nuevos. Inventario:
cinco movimientos, una spec nueva y cinco documentos modificados; son 16 rutas
en el estado Git sin staging (cinco bajas, seis nuevos y cinco modificaciones).
El índice sigue vacío y HEAD fd3d75c intacto, pendiente de revisión del commit 2.

## 2026-12-08 — BUILD A: cierre documental R-01/R-04 autorizado

El usuario aprobó formalizar el cierre utilizando la segunda integración real
R-01/R-04, ejecutada por él en PostgreSQL 17/Docker Desktop. Proyecto descartable:
`identity-b6-393928a59df34f1390a7e77ad15da11f`; RUN_ID:
`393928a59df34f1390a7e77ad15da11f`; imagen Identity:
`sha256:fd4b9b632a7adb31a5c99bf7b645311d0ab07f7f7eb2978b7e99391469c6f01e`.
Prepare, PostgreSQL e Identity saludables; setup completado satisfactoriamente.
Se informaron 24/24 R01_CASE_PASSED y R01_SECURITY_PASSED con 24 negativos, cuatro
positivos iniciales, 24 restauraciones y comprobación final. PostgreSQL/HTTP:
**20 passed in 24.68s**, tests exit code 0. Cleanup completo informado: cinco
contenedores, cuatro volúmenes y la red aislada eliminados satisfactoriamente.
No se inventa fecha/hora de ejecución ni versión menor; la fecha del título es
la del registro documental. OpenCode no ejecutó ni inspeccionó esos recursos.

**R-01 cerrado** por la matriz real aprobada y sus controles/restauraciones;
**R-04 cerrado** por regresiones offline de errores dobles y ejecución real normal
de permisos/verificación de señuelos. No se afirman fallos dobles espontáneos o
inyectados en PostgreSQL ni ejecución exhaustiva de la matriz B3. Se mantienen
PROVENANCE_UNAVAILABLE, CLEANUP_FAILED y las fronteras de credenciales existentes.

Los **1219 passed offline**, **118 passed focalizadas** y Ruff/formato/pip/OpenSpec
correctos corresponden al BUILD correctivo ya validado; no se repiten ni se
presentan como resultados nuevos de esta edición. Se distinguen de las **24
verificaciones de setup** (no pytest) y los **20 tests PostgreSQL/HTTP**. Los
resultados B6/B7 anteriores siguen históricos y no se suman al nuevo total.

La primera corrida fallida baseline/BASELINE, su imagen/proyecto, la corrección
de aclexplode y las subetapas cerradas se conservan debajo y en
b6-coordinator-review.md. El éxito posterior acredita el BUILD corregido, no
demuestra retrospectivamente el punto exacto del primer fallo. El cierre limita
la cobertura a lo probado; no amplía auditoría stdout, revocación de JWT ni
garantías frente a operadores SQL fuera del protocolo.

Fase exclusivamente documental sobre README, b6-integration.md,
b6-coordinator-review.md, esta bitácora y development.md. Se conserva el BUILD
previo; no se cambia código/pruebas ni documentación B7 del segundo commit.
Inventario candidato del commit 1: 15 archivos Identity, 11 modificados y 4 nuevos.
Mensaje propuesto: `fix(identity): cerrar pendientes R-01 y R-04 de B6`.
Sin staging, COMMIT, PUSH ni sync/archive. B7 permanece activo con 14/14 tareas;
su archivo y el segundo commit requieren una fase separada autorizada.
Controles de BUILD A: solo cambiaron los cinco documentos autorizados; el hash
agregado de los otros 241 archivos versionados/sin seguimiento es idéntico al
inicio. Inventario acumulado 15 (11 modificados/4 nuevos), HEAD 9358598 e índice
vacío preservados. git diff --check correcto, incluidos nuevos; revisión de
secretos sin candidatos. OpenSpec strict correcto y B7 sigue activo con 14/14.

## 2026-12-08 — Corrección baseline R-01 autorizada; nueva evidencia real pendiente

El usuario informó la primera ejecución real R-01/R-04 con PostgreSQL 17 y Docker
Desktop, imagen
`sha256:fe5ac1244b1b47726eab2979328d284af94e5ff2882f30419472b01c49ad4c62`
y proyecto descartable `identity-b6-942ec0713714434d86e10e724d1b2be7`.
Prepare/PostgreSQL saludables; setup exit 1; Identity no iniciado y pruebas
PostgreSQL/HTTP no ejecutadas. Diagnóstico único aportado:
`R01_SECURITY_FAILURE case=baseline stage=BASELINE`. Compose eliminó cinco
contenedores, cuatro volúmenes y la red aislada. El código genérico no determina
si falló primero el ciclo positivo, el snapshot, los auxiliares o los flags.

Tras el PLAN, se autoriza sustituir solo el fallback inválido de ACL de columnas
por `aclexplode(a.attacl)`. NULL produce cero filas mediante la función estricta;
se conservan grants explícitos, orden, snapshot de relaciones y controles de
privilegios. El literal vacío genérico usado antes no cumple la dimensión exigida
por PostgreSQL 17. Es un defecto del harness identificado por análisis, no una
reproducción del primer fallo de esa imagen ni un defecto demostrado del coordinador.

Se agregan las 16 subetapas aprobadas (22 con las seis existentes), sin ampliar el
JSON code/case/stage ni registrar errores crudos. Las operaciones positivas,
consultas/serialización del snapshot y cuatro pasos de scaffold conservan su
etapa precisa. El snapshot inicial identifica el caso; RESTORE sigue prevaleciendo
cuando falla la restauración y se aborta. Las regresiones ejercitan _snapshot real
con transporte simulado, sin sustituirlo globalmente por una constante, y verifican
ACL ausentes/explícitas, SQL construido, fingerprint, rollback, etapas y secretos.

Solo se actualizan coordinator_security_checks.py, su módulo de pruebas,
b6-coordinator-review.md y esta bitácora. El filtro PowerShell acepta exactamente
las etapas cerradas de Python; mantiene inspección previa y cleanup. R-04,
migration_online.py, guardas/prioridades B3 y matriz de 24 negativos se preservan.
Validación de esta corrección: **88 casos R-01** (49 nuevos respecto del BUILD
previo), **118 passed** focalizadas R-01/R-04/imagen/plugin/autogeneración y
**1219 passed** en suite completa, sin fallos/skips, una advertencia histórica
Starlette/httpx, **280,35 s**. Ruff check/formato (105 archivos), pip check y
OpenSpec B7 strict correctos. Se conserva JSON de tres campos y se verifica que
el helper de clasificación no adjunta el contexto crudo lanzado por contextlib;
las pruebas iniciales detectaron y permitieron corregir ese detalle local.
R-01 no se declara resuelto y se requiere imagen reconstruida/RUN_ID nuevo. Sin Docker/PostgreSQL
desde OpenCode, staging, COMMIT, PUSH ni sync/archive B7.
Verificación final: git diff --check correcto, incluidos archivos nuevos; 24 casos
y 22 etapas coinciden con las listas PowerShell, cuyo override YAML sigue limitado
al comando tests. No se identificaron patrones de secretos en el contenido agregado.
Los ocho hashes protegidos de R-04/plugin/setup/coordinador/conexiones B3 son iguales
al inicio. Se preservan HEAD 9358598, índice vacío e inventario acumulado de 15
archivos Identity (11 modificados y 4 nuevos), sin rutas adicionales en esta pasada.

## 2026-12-08 — BUILD aprobado R-01/R-04; evidencia real pendiente

Base publicada 9358598, rama feature/identity-service. Se implementa
integration/coordinator_security_checks.py, llamado solo desde setup antes del
aprovisionamiento de aplicación/testing/bootstrap. Son 24 negativos: 21 estados
CURRENT y tres representantes UPGRADE/DOWNGRADE/CHECK. Se verifica cada efecto,
código/check específico, no despacho, transacción terminada, snapshot/restauración
y CURRENT positivo. Hay controles positivos reales preparados para las cuatro
operaciones; solo se ejecutarán en Docker Desktop por el usuario. Una restauración
fallida aborta setup sin ready ni arranque API. No se cambia migration_online.py ni
la guarda PROVENANCE_UNAVAILABLE. No se comparten secretos admin con API/tests.

R-04: finally conserva tipo/identidad del error principal, intenta limpiezas
independientes y registra solo códigos/etapas/booleanos. Si solo falla limpieza,
propaga el primer fallo. Confirmado el mismo patrón en autogeneración, se aplica
una corrección local en test_migrations_postgres.py, sin cambiar CLEANUP_FAILED.

Regresiones focalizadas preparatorias: 229 passed. Una primera suite completa
detectó la importación indebida del harness Compose desde la imagen B3 cerrada
(1 failed, 1169 passed); se retiró esa dependencia y se mantuvo el manejo pequeño
local. Focalizadas finales R-01/R-04/imagen/plugin: **59 passed**. Suite completa definitiva:
**1170 passed**, sin fallos/skips, una advertencia histórica Starlette/httpx,
**301,31 s**. Son 52 regresiones nuevas en dos archivos más un escenario adicional
de aborto del setup; se conserva la cobertura B7 previa.

Ruff check/formato (105 archivos), pip check, OpenSpec B7 strict y git diff --check
correctos. Procedimiento PowerShell con nuevo RUN_ID, imágenes reconstruidas,
inspecciones antes de arrancar, resumen R01 separado de los veinte casos reales
existentes y cleanup en b6-coordinator-review.md. No hay pwsh/parser local; revisión
documental estática, sin afirmar ejecución PowerShell. No se ejecutaron Docker,
PostgreSQL real, staging, COMMIT o PUSH. R-01/R-04 continúan abiertos hasta evidencia
real suficiente; las 1117 offline/20 reales B7 son antecedentes separados. B7
mantiene 14/14 tareas sin sync/archive. No se modifican otros microservicios.
El plugin seguro proyecta hasta cuatro diagnósticos R-04 con etapas/booleanos antes
de retirar capturas crudas. La prueba en subproceso confirma que no reenvía campos
SQL/secretos ni etapas forjadas; JSON muy anidado no causa error interno. Tras ese
ajuste se repitió la suite completa (1170 passed); la pasada previa también aprobó.
Revisión final: 15 archivos dentro de Identity (11 modificados y 4 nuevos), HEAD
9358598 e índice vacío; app productiva, runtime B3 de conexiones, allowlist Docker,
Compose, modelos, migraciones y OpenSpec iguales a HEAD. Se recopilaron 20 casos
reales con el plugin seguro sin ejecutarlos. Override documental válido y limitado
a command de tests; sus 24 nombres R01 coinciden con Python. No se identificaron
secretos reales en el contenido agregado revisado.

## 2026-12-08 — B7 validado, cierre de tareas y revisión previa al commit

El usuario aportó la tercera integración real satisfactoria con PostgreSQL **17**
en Docker Desktop, imagen Identity
`sha256:690dff4d0f9923d7899e8c605cb0745830afca9ea357800ffeb006cb48539b10`
y proyecto descartable `identity-b6-187aefdfc1e9476b9bfba0b1a660bd14`.
Resultado: **20 passed in 34.96s**, cero pruebas fallidas y cero errores. Prepare,
PostgreSQL e Identity saludables; setup finalizó correctamente. Compose informó
eliminación de cinco contenedores, cuatro volúmenes y la red aislada. No se observan
errores en el resultado compartido; la evidencia procede del usuario, sin Docker
desde OpenCode ni inspecciones independientes de esos recursos.

Se cierran 5.1 (bootstrap), 8.1 (PostgreSQL/HTTP y concurrencia) y 10.2 (ejecución
operativa y cleanup): **14/14 tareas completas**. Las **1117 pruebas offline**
(410,03 s, una advertencia histórica Starlette/httpx) son evidencia distinta de
los **20 casos reales** (diez baseline adaptado y diez B7). Las dos corridas
fallidas se conservan como historial, no como estado final. R-01 y R-04 de B6
permanecen pendientes independientes.

Esta pasada solo actualiza documentación/evidencia. Revisión del diff completo,
incluidos archivos nuevos, y propuesta de commit único en `b7-precommit-review.md`.
Controles de cierre correctos: OpenSpec strict y git diff --check; cuatro
operaciones/seis esquemas previos y seguridad equivalentes. Inventario verificado:
41 archivos previstos (18 modificados, 23 nuevos), rama feature/identity-service,
HEAD cefde945 y staging vacío. Se conserva la suite offline anterior sin repetirla
por cambios exclusivamente documentales.
Sin staging, COMMIT, PUSH, archivo o sincronización OpenSpec.

## B7 — corrección aprobada de rowcount (histórico, antes de la tercera corrida)

Segunda corrida informada por el usuario: PostgreSQL 17.12, **10 passed, 3 failed,
7 errors**, cleanup correcto. La traza segura BOOTSTRAP_EXECUTION/PersistenceError
sin SQLSTATE ubica el rechazo `rowcount != 1` en `_change_role():99`, después del
retorno de execute. No se observó el valor exacto del contador en esa imagen.

Se agrega `preserve_rowcount=True` a la sentencia, conservando la comprobación y
`synchronize_session=False`; mínimo SQLAlchemy >=2.0.28. Dieciséis regresiones con
SQLAlchemy real/SQLite en memoria y cursor de cierre sintético prueban el control
sin preservación, INSERT/DELETE, contadores inválidos, rollback y bootstrap/no-op.
No representan evidencia PostgreSQL, ACL ni concurrencia real.

Validación completa: **1117 passed**, una advertencia histórica Starlette/httpx,
410,03 s; Ruff check/formato (100 archivos), pip check y OpenSpec strict correctos.
OpenAPI tipado, 51 refs resueltas, respuestas/security administrativas equivalentes
y contratos previos intactos. Falta nueva integración con imagen reconstruida y
RUN_ID nuevo; 5.1/8.1/10.2 siguen abiertas. Ver b7-integration-diagnostics.md.

## B7 — primera integración real fallida y diagnóstico seguro

El usuario informó 20 recopilados, 11 passed, 2 failed y 7 errors con PostgreSQL
17.12, setup/health correctos y limpieza satisfactoria. Los diez heredados B6
aprobaron. No aportó traceback, RUN_ID ni ID de la imagen identity-b6:local de esa
corrida; no se inventan. Los siete errores corresponden a consumidores de la
fixture administrator, sin demostrar fallos independientes de cada operación.

Se revisaron generación/rol/URL/SecretStr/DCL, READ COMMITTED, advisory lock, UoW,
bootstrap y dependencias. No hay evidencia suficiente para modificar ACL o reglas
por ensayo. Confirmado por código/regresión: el negativo de cuenta aplicación
aceptaba cualquier INTERNAL_ERROR, incluso CLI totalmente rota. Ahora exige
bootstrap positivo y rechazo por permisos de users. La salida de hijo se proyecta
por vocabularios cerrados y sus etapas llegan a la aserción, sin stderr crudo.

Se instrumentan etapas de conexión/aislamiento/bloqueo/política, checks fallidos
con estados tipados, SQLSTATE y ubicaciones internas. La CLI mantiene stdout y
exit codes; los detalles sanitizados van a stderr, también ante 500 del API B7.
El plugin opt-in conserva FAILED/ERROR/exit status y separa setup/call/teardown,
sin mensajes, SQL, locales o capturas sensibles. No cambia el comando normal de
Compose ni los GRANT, modelos, migraciones, JWT o reglas de roles. R-01/R-04 siguen
separados. La causa funcional sigue abierta hasta recibir metadatos reales.

Las regresiones sintéticas probaron 152 casos focalizados; no son integración
PostgreSQL. La suite final terminó con **1101 passed**, sin fallos ni skips, una
advertencia histórica Starlette/httpx, 416,16 s. Ruff correcto, 99 archivos
conformes, pip check sin dependencias rotas, OpenSpec strict, OpenAPI tipado,
ocho ejemplos y compatibilidad previa correctos. Colección con plugin: 20 casos,
sin ejecución real. El YAML del override solo cambia argv tests; no hay pwsh para
validar sintaxis PowerShell y no se ejecutó Compose. 5.1 se reabre y 8.1/10.2
siguen pendientes. Sin acceso Docker, staging,
COMMIT o PUSH; procedimiento para el usuario en b7-integration-diagnostics.md.

---

## BUILD funcional B7 — implementación y preparación de validación

El responsable aprobó contrato y BUILD integral sobre cefde945 en
feature/identity-service. Al iniciar solo existían el YAML Identity modificado y
los cinco archivos del change identity-admin-role-management. Se leyeron completos;
se preservan proposal/design/spec y las operaciones/esquemas previos.

Implementados: casos de uso/rutas de roles, doble ADMIN y precedencia, aislamiento
READ COMMITTED y bloqueo transaccional (71401, 7), CLI con credencial independiente,
auditoría sanitizada postcommit y resultado UNKNOWN. TokenService, modelos y
migraciones históricas permanecen intactos. DELETE de user_roles se prepara en la
fixture y se sustituye su negativo B6 por positivo; no se aplica GRANT fuera de
esta preparación. Sin cambios Event/Sales, Compose raíz o change compartido.

La batería PostgreSQL/HTTP/CLI/concurrencia se prepara para Docker Desktop sin
ejecutarla aquí. `docs/b7-administration.md` contiene trazabilidad de los 11
requisitos/42 escenarios, instrucciones y límites. Los resultados offline nuevos
quedaron en **1083 passed** finales, sin fallos ni skips, una advertencia Starlette/httpx,
234,44 s. La pasada intermedia tuvo 1078, seguida por cinco regresiones de lectura
ajena de la cuenta bootstrap y una repetición completa. Ruff check correcto,
94 archivos conformes, pip check sin dependencias
rotas, sintaxis Bash correcta y 20 casos reales recopilados sin ejecución. OpenSpec
strict y comparación contractual pasaron: cuatro operaciones/seis esquemas previos
intactos, tres operaciones implementadas equivalentes y 51 referencias resueltas.
Las 949 offline y 10 reales B6 son históricos, no resultados de esta pasada.
R-01/R-04 siguen pendientes fuera de B7. No se hizo staging/commit/push.

---

## Consolidación documental B6 — aprobado con pendientes

### Base, autorización y procedencia

- Rama verificada: feature/identity-service; HEAD inicial y final de esta
  consolidación: 73409e228579344f5576d5d9e108808ba77a17df.
- Se preservan los seis archivos B6 modificados al inicio. Esta pasada solo edita
  documentación Identity; no autoriza git add/commit/push ni ejecución Docker.
- La evidencia real siguiente fue confirmada por el usuario desde Docker Desktop,
  no ejecutada ni inspeccionada por OpenCode. No se recibió fecha/hora operativa
  ni se incorporan logs completos, valores de configuración o secretos.

### Resultado operativo comunicado

- Proyecto: identity-b6-33047b1590514e66bf18ed971e62bad5.
- Imagen: sha256:e5c6a29b31d61a2c86d17b67fe6d0f2c657325b43fbbd63a71ec029e52cda0c0.
- Prepare healthy; PostgreSQL 17.12 healthy; setup completado; Identity healthy;
  tests exit 0.
- persistence_cases.py: 5 passed; authentication_cases.py: 1 passed;
  functional_cases.py: 4 passed. **10 passed in 3.00s**.
- Limpieza: cinco contenedores, cuatro volúmenes y una red aislada eliminados.
- Base 73409e2 más correcciones todavía sin confirmar; no atribuir la fuente de
  esta imagen al HEAD sin esos cambios. El ID comunicado no es digest remoto.

### Alcance y pendientes

La corrida acredita el baseline PostgreSQL/HTTP de registro, hashing, login,
perfil, JWKS/RS256, rollback, concurrencia y negativos de la cuenta de aplicación.
Setup exige migraciones y almacenamiento propio/TOAST comprobados; no se inventan
los OIDs de fallos anteriores ni contadores de metadatos no aportados.

**No se declara completamente validada la matriz del coordinador.** Pendientes
reales: grants indebidos de tabla/columna y MAINTAIN, secuencias sin grants y con
USAGE/UPDATE, PUBLIC, membresías/herencia, propiedad ajena y marcador inválido,
ausente o de propietario incorrecto. Test_postgres_privileges.py y los escenarios
B3 no están incluidos en los diez casos. Ver matriz exacta y límites en
b6-integration.md. Integración HTTP/cache Event/Sales, identidad interna y alta
privilegiada no quedan aprobadas por esta evidencia.

### Consolidación y revisión

Se actualizan b6-integration.md, README, development.md, migrations.md y esta
bitácora. B5 recibe solo una aclaración posterior para que su pendiente histórico
no se interprete como vigente. Se conserva el historial de errores TLS, secuencias,
pg_settings y propiedad TOAST; no se modifican código funcional, modelos ni
migraciones históricas. OpenSpec y YAML siguen pendientes de reconciliación/
ratificación grupal, sin edición en esta pasada.

Última validación offline completa previa: **949 passed**, una advertencia
Starlette/httpx, Ruff/formato/pip check/diff correctos. Es evidencia del BUILD
TOAST, no una nueva ejecución de pytest durante esta consolidación documental.
Controles de esta pasada: Ruff check correcto, Ruff format --check con 83 archivos
conformes, pip check sin dependencias rotas y git diff --check correcto. Se
comprobaron fences Markdown, IDs/resultados del estado vigente y patrones de
secretos en líneas documentales agregadas, sin hallazgos. Los hashes de contenido
de los cinco archivos pendientes de código/pruebas no cambiaron; no se repitió
pytest ni se atribuyó otra corrida de 949. No hay modificaciones en Event/Sales,
modelos, migraciones históricas, Compose raíz, OpenSpec o contratos.

Commit único propuesto, aún no ejecutado:
`fix(identity): consolidar seguridad de migraciones y validacion operativa B6`.
El estado aprobado con pendientes debe constar en su cuerpo. Se espera revisión
y autorización explícita antes de staging, COMMIT o push.

---

Las entradas siguientes son antecedentes históricos; sus pendientes describen
el estado de cada pasada y no sustituyen el resumen B6 vigente anterior.

## 2026-11-26 — Retiro B3-B1b.4 y BUILD único B4: persistencia y registro

### Autorización y retiro verificado

- Se ratifica Compose + pytest como mecanismo principal, sin PowerShell ni broker
  Windows obligatorios. Se autoriza retirar exclusivamente B3-B1b.4 no versionado
  y avanzar en un BUILD coherente de repositorios, transacciones, registro y API.
- Rama/HEAD confirmados: feature/identity-service,
  `40046fbc5332f57074320319e109e843ee55c258`. Asistencia OpenCode
  (`openai/gpt-6.1-sol`); sin commit ni instalación de dependencias.
- Antes de descartar se comparó mediante Git el conjunto EXACTO de trece rutas:
  diez archivos integration/powershell/, test_integration_provisioner.py y dos docs.
  Índice vacío y ausencia de cambios ajenos confirmados.
- Se borraron solo los once archivos nuevos y sus dos caches binarios identificados;
  se restauraron únicamente migrations.md y bitacora.md al HEAD mediante rutas
  explícitas. Los directorios vacíos específicos se retiraron con rmdir.
  Resultado intermedio: árbol Git limpio. No se usaron reset --hard, clean -fd ni
  eliminaciones globales. B3-B1b.3 y todos los commits anteriores se conservan.
- La decisión y el camino mínimo Compose separado + pytest quedan en development.md,
  README y migrations.md; las modificaciones actuales de docs son nuevas, no restos
  del provisionador retirado. Compose raíz, devcontainer y otros servicios intactos.

### Contratos y alcance funcional

- Se revisaron Identity OpenAPI, OpenSpec authentication/design/tasks, dominio B1,
  modelos B2 y migraciones/configuración B3. El responsable amplía el alcance de
  este B4 a registro seguro y API; no se interpreta como autorización de login/JWT.
- Se implementa exclusivamente POST /v1/auth/register: email/password/displayName,
  normalización B1, CUSTOMER, UUID/UTC, 201 User, 409 y 422 ErrorResponse. Se prohíben
  extras/roles/id; no se cambian YAML/OpenSpec ni se inventan rutas. Código local de
  conflicto EMAIL_ALREADY_REGISTERED dentro del campo code contractual libre.
- Puertos aplicación para repositorio y UoW; búsqueda por UUID/email y alta con roles.
  Adapter SQLAlchemy de las tablas B2 existentes, carga explícita de roles y salida
  de dominio sin hashes ni ORM. Se revalida conjunto de roles antes de guardar.
- Una sesión/transacción y commit explícito conjunto; rollback/cierre ante errores,
  omisión de commit o interrupción. Repositorio no reutilizable tras terminar.
  Solo IntegrityError 23505 de uq_users_email en identity.users es duplicado de email;
  otras restricciones/fallos no se convierten en 409. Sin SELECT previo de unicidad.
- Database de aplicación lazy, URL SecretStr IDENTITY_SERVICE_DATABASE_URL explícita,
  sin fallback, query overrides o PG* heredado; echo apagado, parámetros ocultos,
  logging SQL/driver controlado y dispose en lifespan. Import/health no conectan
  ni migran. No create_all, DDL automático ni conexiones compartidas para tests.
- No hay bibliotecas Argon2/bcrypt/pwdlib/passlib instaladas. Para completar el hash
  seguro sin instalaciones se implementa PBKDF2-HMAC-SHA256 de Python/OpenSSL:
  600.000 iteraciones, salt CSPRNG 16 bytes, digest 32 bytes y formato identificable.
  Parser de hash acotado y comparación hmac.compare_digest. No se cambia contraseña
  por trim/truncamiento ni se añade complejidad no acordada. Decisión local de este
  BUILD para revisión integral, no algoritmo supuestamente aprobado en OpenSpec.
- DB no configurada/fallida conserva 500 técnico de A, sin nuevo estado contractual.
  Commit de resultado incierto y fallo de cierre después de commit no se presentan
  como rollback confirmado ni se reintentan automáticamente. Logs del servidor y
  desempeño del hash deberán validarse antes de uso real.

### Pruebas e integración

- Unitarias/API con puertos y transacciones dobles, SQL compilado PostgreSQL y
  hashing real. Se mantienen errores/correlación/logging A; se actualiza solo la
  expectativa de rutas de su test OpenAPI para incluir el registro.
- Cinco casos PostgreSQL preparados en persistence_cases.py: round-trip de roles/
  UUID/email, fallo de rol con rollback observado desde nueva unidad, hash almacenado
  y unicidad, concurrencia y API con almacenamiento real. Fixture explícitamente
  bloqueado, sin URL/flag habilitador. Colección/importación comprobadas en hijo con
  Engine/Psycopg/socket interceptados; intento de ejecución produce B4 PostgreSQL
  BLOCKED. No se alteran ni amplían silenciosamente los 19 nodos B3.
- El Compose raíz tiene PostgreSQL persistente y no sirve para tests destructivos.
  Se inspeccionó Compose Event como referencia, sin modificar/reutilizar sus
  volúmenes/redes compartidas. Se propone Compose propio efímero con tmpfs/red
  interna/no puertos y fixture pytest revisado, sin implementarlo en esta pasada.
  Adaptación de procedencia/contexto pendiente explícita, no bypass del inspector.

### Validación final

Desde services/identity-service/, con el venv existente:

| Comando/control | Resultado |
| --- | --- |
| `.venv/bin/python -m pytest tests/test_registration.py tests/infrastructure/test_passwords.py tests/infrastructure/test_user_repository.py` | **78 passed, 1 warning**, 77.99 s |
| `.venv/bin/python -m pytest` | **749 passed, 1 warning**, 227.75 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **69 files already formatted** |
| `python -m pip --python .venv/bin/python check` | **No broken requirements found.** |
| `git diff --check` | Sin errores |

Se conservan las 671 pruebas de B3-B1b.3 y se agregan 78. No hay skips PowerShell:
ese trabajo fue retirado. Solo persiste el warning histórico Starlette/HTTPX.
Los primeros checks corrigieron formato/imports y dos lambdas de test que capturaban
una variable de bucle, antes de las corridas finales. No hubo fallos funcionales en
las corridas focalizadas/final. No se ejecutó PostgreSQL, Docker, instalación o descarga.

Alcance del BUILD: 22 archivos (15 nuevos y 7 modificados), todos dentro del servicio.
Modelos B2, dominio B1, migraciones históricas, coordinador/acreditadores B3, contratos
compartidos/OpenSpec, Compose raíz, devcontainer y otros microservicios intactos.

Se detiene para una revisión integral del BUILD, sin commit, push, merge o cambio
de rama. Persistencia/rollback/concurrencia y matriz B3 reales quedan pendientes
de la infraestructura Docker disponible y del fixture descartable revisado.

## 2026-11-26 — B3-B1b.3: pasada final y cierre autorizado

El responsable aprobó el BUILD general y autorizó una única pasada de ajustes,
validación y commit local condicionado a controles satisfactorios. Rama y HEAD
de partida verificados: feature/identity-service,
`59a312d29e52ee9480223f2269b9776761997fab`.

### Ajustes finales

- PlanRequest contiene solo schema_version, manifiesto y escenario. `plan` no
  requiere secretos y rechaza contraseña migradora, nonce y campos administrativos.
- RunnerRequest y SetupRequest son contratos hermanos: heredan únicamente esos
  campos públicos, sin herencia de credenciales entre procesos. Setup declara
  explícitamente contraseña administrativa para conectar, contraseña migradora
  para configurar el rol y nonce para insertar el marcador. Runner recibe solo
  contraseña migradora y nonce. Ambos conservan la conversión a MigratorSecrets
  para la fábrica/BootstrapPlan; nunca incluyen en ella el login administrativo.
- El runtime rechaza SetupRequest. Pruebas adicionales verifican cada campo
  administrativo prohibido en runner, errores sanitizados, repr/dumps sin los tres
  secretos y control de salida que también detecta la contraseña administrativa.
- Ignore endurecido con excepciones literales exactamente iguales a la allowlist,
  más directorios padre. Pruebas cotejan contenido del tar, copia raíz del ignore,
  fuentes COPY del Dockerfile, cierre de imports locales y exclusión de extras
  sensibles. Sin Docker: esto demuestra coherencia estática, no reproducibilidad
  completa ni interpretación efectiva de Docker/BuildKit.
- images.json y requirements.lock conservan sus bloqueos explícitos por digests,
  artefactos y hashes no verificados. No se habilitaron acreditadores ni conexiones.

### Validación final

Desde services/identity-service/, sin instalar ni descargar dependencias:

| Comando | Resultado |
| --- | --- |
| `.venv/bin/python -m pytest tests/infrastructure/test_integration_runner.py tests/infrastructure/test_integration_bootstrap.py tests/infrastructure/test_integration_image.py` | **69 passed**, 48.95 s |
| `.venv/bin/python -m pytest` | **671 passed, 1 warning**, 190.70 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **54 files already formatted** |
| `python -m pip --python .venv/bin/python check` | **No broken requirements found.** |
| `git diff --check` | Sin errores |

El warning es el histórico Starlette/HTTPX. Se agregan once casos respecto del
BUILD inicial: total de 69 pruebas nuevas sobre las 602 previas. Se corrigió un
orden de imports detectado por Ruff antes de estos controles finales.

### Alcance y cierre

Se mantienen los mismos veinte archivos de B3-B1b.3: quince nuevos y cinco
modificados, todos en integration/, tests/infrastructure/ y los dos documentos.
Los componentes protegidos están intactos. La autorización contempla git add
explícito, revisión íntegra del diff staged, cached --check y commit local con
mensaje `feat(identity): preparar infraestructura segura de integracion docker`.
El hash resultante y estado final se informan en la entrega, sin autoreferenciar
el hash de este documento dentro de su propio commit.

Permanecen pendientes la verificación externa de digests/wheels, construcción y
verificación de imagen, raíz de confianza y canal Windows–runner, y validaciones
Docker/PostgreSQL reales. No se ejecutaron infraestructura, instalaciones,
descargas, push, merge o cambios de rama. El cierre no autoriza avanzar a
B3-B1b.4, B3-B2 o B4.

## 2026-11-26 — B3-B1b.3: infraestructura de integración, BUILD completo offline

### Autorización y alcance

- El responsable aprobó el PLAN y autorizó implementar B3-B1b.3 en un solo ciclo,
  sin subdividirlo. B3-B1b.2 cerrado en el commit local
  `59a312d29e52ee9480223f2269b9776761997fab`.
- Rama/HEAD confirmados, árbol inicialmente limpio. Asistencia de OpenCode
  (`openai/gpt-6.1-sol`). Sin Docker, Compose, conexiones reales, descargas,
  instalación de dependencias ni operaciones Git de escritura.
- Se crean quince archivos: siete módulos integration (runtime_contracts,
  selection, bootstrap, runtime, runner, build_context, container_commands),
  cinco artefactos integration/docker (Dockerfile, .dockerignore, requirements.in,
  requirements.lock, images.json) y tres tests infrastructure (integration_runner,
  integration_bootstrap, integration_image).
- Se modifican conftest de integración, dos regresiones de infraestructura
  (integration_connections e integration_fixture), migrations.md y esta bitácora.
  Las regresiones previas solo ajustan timeout de hijos y traceback corto del
  caso bloqueado. Total: veinte archivos, todos dentro del alcance autorizado.

### Implementación

- Contratos estrictos separados de setup/runner y entrada JSON binaria acotada a
  12 KiB + EOF. Sin URLs, SQL, rutas/node IDs libres o secretos por argv/env.
  Campos secretos excluidos de repr/dumps; wrappers SecretStr para la fábrica.
- Selección inmutable de 19 nodos/21 operaciones, permisos exactos y perfiles
  negativos independientes. Parejas rollback/audit indivisibles y al inicio del
  baseline, upgrade sobre fixture fresco; mismo proceso y capacidades nuevas.
- CLI describe/plan/bootstrap/run, adaptador pytest serial, runtime ContextVar
  retirado en finally, comprobación de colección/orden y resultados de la fábrica.
  Fallos/skips/operaciones ausentes no producen éxito; remanentes BLOCKED sin
  aserciones ficticias. Salida RunEvidence por el serializador existente, no logs.
- Ejecutor administrativo usa BootstrapPlan sin replicar reglas SQL. ROLES en
  una conexión/transacción; CREATE DATABASE en conexión autocommit separada y sin
  transacción; nueva conexión destino con identidad/logging propios y una
  transacción para todas las fases de destino. Revalida vigencia por sentencia.
  Siempre intenta cerrar todas las conexiones; cualquier preparación parcial
  invalida el fixture, sin reintentos/adopción ni compensaciones SQL destructivas.
- Identidad efectiva del driver, PostgreSQL 17, base/administrador/system_identifier,
  logging de sentencias/binds/duración/muestreo y preloads comprobados mediante
  consultas fijas. El system_identifier no acredita Docker por sí solo.
- El inspector migrador original no se modificó. El acreditador administrativo
  nuevo también falla por defecto con provenance_unavailable. Dobles positivos
  solo en tests, sin flags/tokens/variables ni callbacks públicos habilitadores.
- Dockerfile Python 3.12 con base externa obligatoriamente pendiente de verificación,
  usuario 10001, código no escribible y pip --require-hashes/only-binary. Contexto
  tar allowlist estable, sin symlinks, archivos sensibles ni workspace; política
  .dockerignore copiada además a la raíz del tar. Constructores Docker puros,
  rootfs read-only, tmpfs y privilegios mínimos, sin socket ni puertos publicados.

### Bloqueos explícitos y límites

- No hay digests registry ni hashes de wheels verificados localmente. images.json
  contiene referencias nulas y status blocked_unverified; requirements.lock
  deliberadamente no es instalable. Dockerfile verifica el estado antes de pip;
  el constructor de argv build también rechaza los artefactos pendientes.
  No se inventaron hashes ni se sustituyeron por referencias flotantes.
- requirements.in fija Alembic 1.20.1, SQLAlchemy 2.1.9, Psycopg/psycopg-binary 3.3.9,
  Pydantic 2.14.4, email-validator 2.4.0 y pytest 9.2.0. Falta lock transitivo con
  artefactos reales y validación de plataforma/base antes de construir imagen.
- stdin + EOF es transporte, no acreditación. Windows deberá imponer deadlines y
  resolver canal autenticado/raíz de confianza, frescura, replay, inventario y
  transición setup/runner. Sin acceso al daemon el runner no verifica de manera
  independiente puertos publicados, daemon, imágenes o miembros globales de red.
- Windows recuperará salida final acotada por attach/stdout sin mounts del
  workspace; validar estructura no equivale a autenticar ejecución. No se depende
  de recuperar tmpfs tras detener el contenedor. PowerShell no se implementó.
- PostgreSQL real, HBA/SCRAM/logging efectivo, SQL/ACL/DDL, rollback, collation,
  reflexión, exclusividad/sesiones, filesystem/tmpfs y cleanup real siguen para
  validación autorizada posterior. Finalmente no garantiza cierre frente a kill
  o caída de host, ni Python borrado físico de secretos en memoria.

### Validación real de esta sesión

Desde services/identity-service/, usando el venv existente:

| Comando | Resultado final |
| --- | --- |
| `.venv/bin/python -m pytest tests/infrastructure/test_integration_runner.py tests/infrastructure/test_integration_bootstrap.py tests/infrastructure/test_integration_image.py` | **58 passed**, 86.36 s |
| `.venv/bin/python -m pytest` | **660 passed, 1 warning**, 184.25 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **54 files already formatted** |
| `python -m pip --python .venv/bin/python check` | **No broken requirements found.** |
| `git diff --check` | Sin errores |

Se conservan 602 pruebas y se agregan 58. Los tests nuevos cubren cada nodo/perfil,
permisos incompletos/incompatibles/vencidos, secretos y contratos, bloqueo real de
ambas entradas antes del conector, fases/transacciones/errores administrativos,
validación de driver/identidad/logging, materialización del plan existente, contexto
determinista y comandos puros. Un intérprete hijo bloquea Engine/Psycopg/socket,
importa los módulos nuevos, coteja los 19 node IDs reales y ejecuta el adaptador
pytest con resultados dobles de los 10 nodos baseline/12 operaciones. Eso no prueba
PostgreSQL ni acredita ejecución real de las aserciones SQL.

Durante los ciclos iniciales se corrigieron formato/imports detectados por Ruff.
La primera suite completa excedió su timeout global de 360 s; otras corridas
detectaron timeouts históricos de 30/60 s en intérpretes hijos. Se amplió el límite
de esos tests a 180 s manteniendo los bloqueos y aserciones, y se acotó el traceback
del caso explícitamente bloqueado. La corrida completa final pasó todos los casos.
Persiste solo el warning histórico Starlette/HTTPX.

### Detención

No se modificaron coordinador/config/env B3-B1a, ORM B2, revisiones históricas,
pyproject, OpenSpec, Compose, devcontainer ni otros servicios. Rama y HEAD iniciales
conservados; sin staging, commit, push, merge o cambio de rama. B3-B1b.3 queda para
revisión integral y autorización del commit local. No se avanza a B3-B1b.4, B3-B2 o B4.

## 2026-11-24 — Etapa A

### Autorización y asistencia

- Implementación asistida por OpenCode (modelo `openai/gpt-6.1-sol`).
- El integrante autorizó BUILD exclusivamente para Etapa A: liveness, factoría,
  configuración propia, errores, correlación, logging y pruebas.
- Revisión humana del resultado pendiente. No se avanzó a Etapa B.
- Archivos limitados a `services/identity-service/`; sin cambios en contratos,
  OpenSpec compartido, otros servicios ni infraestructura raíz.

### Decisiones de implementación

- `create_app()` con settings inyectables y sin dependencias externas al arrancar.
- Configuración prefijada, sin carga del `.env` raíz.
- Middleware ASGI para correlación, duración monotónica y logs JSON a stdout.
- Plantillas de rutas en logs; nunca query string ni cuerpo ni autorización.
- Correlación acotada a ASCII seguro; valores inválidos se reemplazan por UUID.
- Errores de validación genéricos: no se serializa `exc.errors()`, que puede
  contener contraseñas. Excepciones HTTP tampoco reflejan detalles arbitrarios.
- Un fallo inesperado anterior al inicio de respuesta devuelve 500 sanitizado.
- Las rutas auxiliares para probar fallos no se incorporan a la app desplegable.

### Entorno y problemas encontrados

- Rama verificada: `feature/identity-service`; árbol inicialmente limpio.
- Python 3.12.16.
- La creación de venv en `/tmp/opencode/identity-stage-a-venv` falló por permisos.
- Se creó `.venv/` dentro del servicio (ignorado por Git). La preparación inicial
  y una instalación superaron el timeout; la instalación se completó al reintentar
  usando `python -m pip --python services/identity-service/.venv/bin/python install`
  con las dependencias declaradas. Ese comando apunta al venv, no instala globalmente.
- Versiones verificadas en la instalación: FastAPI 0.165.0, Starlette 1.10.0,
  Pydantic 2.14.4, pydantic-settings 2.16.3, Uvicorn 0.54.0,
  pytest 9.2.0, HTTPX 0.28.1 y Ruff 0.17.6.
- El primer format check detectó dos archivos; se corrigió el formato y se
  ejecutaron nuevamente los controles finales.

### Evidencia real

Directorio de ejecución: `services/identity-service/`.

| Comando | Resultado |
| --- | --- |
| `.venv/bin/python -m pytest` | **10 passed, 1 warning**, 26.14 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **10 files already formatted** |

Casos verificados: salud y rutas OpenAPI, configuración/prefijo y `.env` no cargado,
409 de aplicación, 401 HTTP, 500 inesperado, 404, 422 sin reflejar contraseña/campos
extra, correlación recibida/generada, logging estructurado sin secretos,
ruta desconocida sanitizada, correlación inválida y 405.

Warning observado: `StarletteDeprecationWarning: Using httpx with
starlette.testclient is deprecated; install httpx2 instead.` Se conserva HTTPX,
coherente con la convención existente del repositorio. No hubo pruebas fallidas.

### Limitaciones y revisión requerida

- Pruebas en memoria con TestClient; no se ejecutó un servidor de red ni Docker.
- Sin migraciones ni acceso a bases compartidas/persistentes.
- Sin pruebas de negocio/JWT/JWKS: esas funciones aún no están implementadas.
- OpenSpec Identity y acuerdos de email, roles privilegiados, TTL, claves y
  tokens internos pendientes para etapas posteriores.
- No se realizaron commit, push, merge ni cambios de rama.
- Sugerencia de commit, sujeta a decisión humana:
  `feat(identity): agregar base tecnica y pruebas de etapa A`.

## 2026-11-24 — Corrección mínima de diagnóstico de excepciones

El integrante autorizó corregir exclusivamente el logging de excepciones
inesperadas antes de revisar el cierre definitivo de Etapa A.

- Se agregó un registro JSON a nivel ERROR con `timestamp` UTC,
  `correlation_id`, `exception_type`, `module`, `function` y `line`.
- La ubicación corresponde al último frame de la excepción capturada. Solo se
  consultan metadatos de código; no se serializan mensajes, variables locales,
  cuerpos, headers ni la traza completa. No se utiliza `exc_info`.
- El diagnóstico pasa el filtro WARNING aunque el registro HTTP INFO se omita.
  Un nivel CRITICAL filtra ERROR conforme a la semántica estándar de logging.
- Se conserva exactamente la respuesta 500 genérica y su correlación. Si la
  respuesta ya comenzó, se registra el diagnóstico y se propaga el fallo, como
  antes; no se puede reemplazar una respuesta que ya está transmitiéndose.
- Se agregaron dos casos parametrizados (INFO/WARNING) que comprueban nivel
  ERROR, campos exactos, ubicación de origen, timestamp UTC, correlación,
  respuesta 500 intacta y ausencia de un secreto ficticio enviado en cuerpo y
  autorización y usado también como variable local y mensaje de excepción.
- Archivos ajustados: `app/core/logging.py`, `tests/test_stage_a.py` y esta bitácora.

### Resultados reales

Desde `services/identity-service/`, con `.venv/` aislado:

| Comando | Resultado final |
| --- | --- |
| `.venv/bin/python -m pytest` | **12 passed, 1 warning**, 25.91 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **12 files already formatted** |

La primera ejecución obtuvo 12 pruebas satisfactorias y Ruff señaló una línea
larga en el test; se corrigió y se repitieron todos los controles anteriores.
Persiste el warning de deprecación Starlette/HTTPX ya documentado.
No se amplió el alcance a negocio, JWT, persistencia ni Etapa B. No se realizaron
operaciones Git de integración. Revisión y aprobación definitiva pendientes.

## 2026-11-24 — Etapa B1: dominio, roles y email

### Autorización, alcance y asistencia

- Etapa A cerrada formalmente por el responsable y registrada en `8ca46e9`;
  documentación OpenSpec registrada en `5ac4abb`, pendiente de ratificación grupal.
  Las referencias a revisión pendiente anteriores son antecedentes históricos.
- Autorización explícita de BUILD solo para ID-B1.1/ID-B1.2: normalización y
  validación sintáctica de email, roles y User inmutable, unitarias y regresión A.
- Asistencia de OpenCode (`openai/gpt-6.1-sol`); revisión de B1 pendiente.
- Rama verificada `feature/identity-service`, árbol inicialmente limpio. No se
  modificaron OpenSpec ni sus casillas: la autorización prohíbe editarlos.

### Decisiones implementadas

- `app/domain/email.py`: `normalize_and_validate_email` exige string y devuelve
  exactamente `strip().lower()` después de validación sintáctica. No adopta el
  valor normalizado por la biblioteca (por ejemplo NFC/IDNA), no modifica puntos
  o sufijos + ni aplica reglas de proveedores. No convierte otros tipos a string.
- `email-validator>=2.2,<3.0` es la única dependencia directa agregada. Se usa con
  `check_deliverability=False` y sin admitir display names dentro del email.
  Los errores de biblioteca se traducen a `InvalidEmailError("Invalid email")`,
  sin incluir el valor original ni encadenar el mensaje de biblioteca al usuario.
- `app/domain/user.py`: `Role` es StrEnum con ADMIN/EVENT_OWNER/CUSTOMER.
  User es dataclass frozen, slots y argumentos por nombre. No importa FastAPI,
  SQLAlchemy ni componentes de infraestructura.
- id exige objeto UUID, sin convertir strings ni imponer versión o prohibición
  del UUID nulo. display_name exige string de 1–120 caracteres y se conserva
  exactamente, incluidos espacios; no agrega políticas de contenido.
- El constructor recibe roles mediante lista o tupla explícita para detectar
  duplicados antes de construir la tupla inmutable. Admite Role o sus strings
  exactos, convirtiéndolos a Role; rechaza duplicados, vacíos, desconocidos y
  contenedores ambiguos como un string o set. Copia defensiva de listas.
- No hay roles por defecto, jerarquía ni asignación automática de CUSTOMER.
  El registro público exclusivo CUSTOMER se implementará en C.
- created_at exige datetime con offset efectivo, se convierte a UTC preservando
  el instante y rechaza fechas que desborden al convertir. No genera UUID ni
  obtiene la hora actual automáticamente.
- `InvalidUserError` usa mensajes de invariantes sin reflejar entradas; el dominio
  no define estados HTTP ni depende de AppError. No incluye password/password_hash.

### Instalación aislada y problemas

Se usó el venv existente del servicio, sin instalaciones globales:

```text
python -m pip --python services/identity-service/.venv/bin/python install "email-validator>=2.2,<3.0"
```

Instalados email-validator 2.4.0 y dependencia transitiva dnspython 2.9.2; idna
3.20 ya estaba en el venv. dnspython es dependencia del paquete, pero la aplicación
no ejecuta comprobaciones DNS/MX. Las pruebas interceptan resolución DNS y
conexiones comunes para fallar si la validación intenta acceder a red.

Primera ejecución: 99 passed, 1 warning, 24.53 s. Ruff detectó líneas largas y
formato en los dos tests nuevos; se corrigieron y se repitió toda la suite y Ruff.

### Resultados reales finales

Directorio: `services/identity-service/`. 87 casos de dominio más 12 de Etapa A.

| Comando | Resultado |
| --- | --- |
| `.venv/bin/python -m pytest` | **99 passed, 1 warning**, 19.11 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **17 files already formatted** |
| `python -m pip --python .venv/bin/python check` | **No broken requirements found.** |

Warning existente: deprecación Starlette/HTTPX TestClient, sin cambios en esa
integración. No hubo pruebas fallidas. Se verificaron límites, tipos inválidos,
UUID, timezone efectivo, conversión UTC, inmutabilidad, copia defensiva de roles,
ausencia de roles implícitos, idempotencia y conservación de Unicode sin adoptar
normalización adicional de la biblioteca.

### Trazabilidad OpenSpec y cobertura pendiente

| Escenario | Cobertura de B1 | Pendiente fuera de B1 |
| --- | --- | --- |
| S01 | Normaliza antes del formato y conserva email normalizado en User | Persistir y devolver por API |
| S02 | Variantes equivalentes producen la misma clave de consulta | Repositorio y login reales |
| S03 | Error de dominio por tipo/formato inválido tras normalizar | Traducción HTTP 422 y ausencia de efectos externos |
| S08 | Conserva múltiples roles explícitos en memoria | Persistencia y round-trip |
| S09 | Ningún rol implica otros | Verificación persistente |
| S10 | Rechaza roles duplicados y desconocidos | Restricciones de integridad DB |
| S11 | Rechaza construcción sin roles | Operación transaccional sin commit parcial |

Las invariantes unitarias de B1 están verificadas. Los escenarios completos que
hablan de HTTP/persistencia quedan parcialmente cubiertos; no se marca ninguna
tarea OpenSpec ni se afirma completar B2/B4/C/D.

### Límites y decisiones pendientes

- No se implementaron bases, migraciones, repositorios, HTTP de negocio, hash,
  autenticación, JWT/JWKS ni alta privilegiada; no se inició B2.
- La sintaxis admitida corresponde a email-validator con los flags indicados;
  no demuestra existencia de buzón. La biblioteca aplica criterios sintácticos
  propios sobre Unicode y dominios especiales. Su resultado de normalización
  no es nuestra clave: solo strip/lower está autorizado. Esto puede conservar
  distintas representaciones Unicode de aspecto similar como identidades distintas.
- Unicidad global y atomicidad requieren PostgreSQL en etapas posteriores.
- Hash, claims, TTL, custodia/rotación de claves e identidad interna siguen pendientes.
- Solo se ajustaron archivos del servicio: pyproject, paquete domain, sus tests
  y esta bitácora. No se realizaron commit, push, merge ni cambios de rama.
- Solicitar revisión antes del cierre de B1; no avanzar automáticamente.

## 2026-11-24 — Etapa B2: modelos ORM y metadatos offline

### Autorización y alcance

- B1 fue cerrado por el responsable y registrado en
  `5a00df5915e7b68d25bcc60f5d796e200e10f972`. Las notas de revisión pendiente
  de la sección anterior describen el estado durante su desarrollo.
- Autorización explícita de BUILD B2 solo para modelos SQLAlchemy, metadatos,
  pruebas offline y esta bitácora. Revisión de B2 pendiente.
- Asistencia de OpenCode (`openai/gpt-6.1-sol`), rama `feature/identity-service`,
  árbol inicialmente limpio. Referencias ID-B2.1/ID-B2.2 tomadas de OpenSpec,
  sin modificar documentos ni casillas compartidas.

### Modelo y decisiones implementadas

- Base DeclarativeBase con MetaData propio, schema fijo identity y convención
  de nombres compatible con la usada por Event. No importa configuración,
  modelos ni código de otro servicio.
- Se registran exclusivamente identity.users e identity.user_roles mediante
  el paquete models; no se crea ningún objeto en una base real.
- users: id UUID (objeto UUID en Python), email TEXT COLLATE "C", display_name
  VARCHAR(120), password_hash TEXT y created_at DateTime(timezone=True), que
  compila a TIMESTAMP WITH TIME ZONE. Todas las columnas son NOT NULL.
- PK pk_users, UNIQUE uq_users_email y CHECK ck_users_display_name_length
  (`char_length(display_name) BETWEEN 1 AND 120`). No se declara otro índice
  redundante para email.
- user_roles: user_id UUID, role TEXT COLLATE "C", ambos NOT NULL; PK compuesta
  pk_user_roles; FK fk_user_roles_user_id_users a identity.users.id; CHECK
  ck_user_roles_role_allowed con ADMIN/EVENT_OWNER/CUSTOMER, derivado de Role.
- Sin ON DELETE CASCADE ni ON UPDATE. Relación bidireccional uno-a-muchos con
  back_populates, lazy="raise" y cascadas solo save-update/merge, sin delete
  ni delete-orphan. Colección lista para no ocultar asignaciones duplicadas.
- Email normalizado/validado en asignaciones ORM ordinarias mediante la función
  de B1. No hay una segunda implementación de strip/lower ni equivalencias nuevas.
  Los casos Unicode conservan las mismas diferencias que el dominio.
- No hay defaults Python/servidor, generación de UUID/fecha/hash, hashing,
  validadores de contraseña ni credenciales reales en los fixtures.
- El dominio User y su código permanecen intactos e independientes de SQLAlchemy.
  password_hash solo aparece como campo opaco en infraestructura.

### Dependencia e instalación aislada

Única dependencia directa nueva: `sqlalchemy>=2.0,<3.0`, compatible con Python
3.12. Instalación dirigida al venv existente, sin paquetes globales:

```text
python -m pip --python services/identity-service/.venv/bin/python install "sqlalchemy>=2.0,<3.0"
```

Versión instalada: SQLAlchemy 2.1.9; typing-extensions ya estaba instalado.
No se instalaron Alembic ni drivers PostgreSQL.

### Verificaciones y resultados reales

Se agregaron 23 casos offline, además de los 99 existentes de A/B1. Verifican
columnas, tipos, nullability, nombres/columnas de PK/UNIQUE/FK/CHECK, collation C,
ausencia de defaults, relaciones, cascadas y normalización de email tanto en
constructor como reasignación. Una asignación inválida no cambia el valor anterior.

El DDL se compila con postgresql.dialect() y CreateTable, sin ejecutar SQL.
Las pruebas bloquean construcción de Engine/Session y accesos comunes DNS/red
durante su ejecución. Solo se construyen objetos ORM transitorios en memoria.

Primera ejecución: 122 passed, 1 warning, 29.07 s; Ruff señaló formato, longitud
de líneas e imports en dos archivos nuevos. Se corrigieron y se repitió toda
la suite y los controles.

Directorio de ejecución final: `services/identity-service/`.

| Comando | Resultado final |
| --- | --- |
| `.venv/bin/python -m pytest` | **122 passed, 1 warning**, 26.46 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **24 files already formatted** |
| `python -m pip --python .venv/bin/python check` | **No broken requirements found.** |

Persiste únicamente el warning ya conocido de Starlette/HTTPX TestClient en A.
No hubo pruebas fallidas. No se utilizó SQLite ni se afirmaron garantías de
ejecución PostgreSQL a partir de las pruebas offline.

### Garantías diferidas y límites

- Declarar PK/FK/UNIQUE/CHECK/NOT NULL no prueba su ejecución real: B3/B4 deberán
  verificarla en PostgreSQL 17 descartable autorizado, incluidos collation C,
  igualdad Unicode, round-trip UUID/fechas y aislamiento del esquema.
- El validador ORM de email no sustituye la validación de aplicación ni garantiza
  normalización ante SQL directo, operaciones masivas o hidratación desde DB
  que omitan eventos de asignación. La ruta de escritura controlada será de B4.
- La relación ORM permite objetos transitorios sin roles o con filas duplicadas;
  no equivale a una operación de creación válida. B1 protege el dominio, la PK
  compuesta protegerá duplicados en DB y B4 validará el mínimo de un rol antes
  de un único commit conjunto. Rollback/atomicidad no se probaron en B2.
- NOT NULL de password_hash no demuestra algoritmo, formato ni seguridad de un
  hash. C implementará la producción de hashes tras aprobar la política.
- TIMESTAMPTZ conserva el instante; por sí solo no fuerza la representación de
  lectura en UTC. B4 reconstruirá el dominio respetando B1.
- No se crearon engines, sesiones, conexiones, migraciones, repositorios,
  casos de uso, endpoints, hashes, JWT ni JWKS. No se avanzó a B3.
- Solo se modificaron pyproject, infraestructura DB nueva, sus pruebas y esta
  bitácora. Sin cambios OpenSpec, contratos, Event/Sales o Compose raíz.
- Sin commit, push, merge ni cambios de rama. Solicitar revisión antes de cerrar B2.

## 2026-11-24 — Etapa B3-A: migraciones y validación exclusivamente offline

### Autorización y alcance

- B2 cerrado por el responsable en `fed190f5720967ce6959b0d436aa78766e85a660`.
  La revisión pendiente registrada anteriormente es histórica.
- BUILD autorizado solo para B3-A: dependencias, Alembic, revisión inicial,
  configuración independiente, filtros, pruebas y SQL offline. B3-B no autorizado.
- Asistencia de OpenCode (`openai/gpt-6.1-sol`). Árbol inicialmente limpio.
- No se modificaron modelos B2, OpenSpec, contratos, servicios ajenos ni Compose
  raíz. No se ejecutó Docker ni se abrieron conexiones PostgreSQL. No se crearon
  herramientas automáticas de operaciones destructivas.

### Decisiones implementadas

- Alembic propio con `context.config`, rutas del servicio y metadatos exactamente
  de `identity.users`/`identity.user_roles`. Versión en `identity.alembic_version`.
- Filtros de nombres previos a reflexión, filtros de objetos y validación
  fail-closed de operaciones autogeneradas. Para B3 solo se admite creación de
  tablas propias y su reversión; otras operaciones requieren revisión explícita.
- Revisión `0001_create_identity_tables` con DDL histórico congelado, sin imports
  de aplicación/modelos/enum para definir sus operaciones. Conserva tipos,
  restricciones y collations de B2; sin defaults, cascadas ni extensiones.
- Bootstrap del esquema antes de la tabla de versión, dentro del único bloque
  transaccional SQL offline. Creación users → user_roles; borrado inverso.
- Downgrade conserva esquema y tabla de versión; Alembic elimina su fila.
- Modo online bloqueado incondicionalmente antes de leer DSN o crear Engine,
  incluso con URL o conexión externa configurada. Habilitarlo requiere B3-B.
- Configuración de migraciones separada, sin defaults, `.env` automático ni
  fallback `DATABASE_URL`/`POSTGRES_*`. DSN secreto y errores genéricos; solo
  driver psycopg con destino explícito, sin parámetros query en esta versión.
- `docs/migrations.md` documenta protocolo transaccional online propuesto,
  limitaciones, comandos offline y diseño concreto de B3-B descartable.

### Instalación aislada

Se usó exclusivamente el venv existente del servicio:

```text
python -m pip --python .venv/bin/python install "alembic>=1.13,<2.0" "psycopg[binary]>=3.2,<4.0"
```

Instalados Alembic 1.20.1, Psycopg/psycopg-binary 3.3.9, Mako 1.4.3 y
MarkupSafe 3.0.4. SQLAlchemy 2.1.9 ya estaba instalado. No instalación global.

### Resultados reales

Directorio: `services/identity-service/`.

| Comando | Resultado |
| --- | --- |
| `.venv/bin/python -m alembic -c alembic.ini heads` | `0001_create_identity_tables (head)` |
| `.venv/bin/python -m alembic -c alembic.ini history` | Única revisión desde base |
| `.venv/bin/python -m alembic -c alembic.ini upgrade head --sql` | SQL PostgreSQL; BEGIN, esquema, versión, users, user_roles, INSERT versión, COMMIT |
| `.venv/bin/python -m alembic -c alembic.ini downgrade 0001_create_identity_tables:base --sql` | BEGIN, DROP user_roles, DROP users, DELETE versión, COMMIT; sin DROP SCHEMA/version table |
| `.venv/bin/python -m pytest tests/infrastructure/test_migrations_offline.py` | **28 passed, 1 warning**, 28.33 s |
| `.venv/bin/python -m pytest` | **150 passed, 1 warning**, 33.74 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **30 files already formatted** |
| `python -m pip --python .venv/bin/python check` | **No broken requirements found.** |
| `git diff --check` | Sin errores |

La primera ejecución de las pruebas nuevas dio 27 passed/1 failed: el capturador
de metadatos del test invocaba `op.f` sin contexto Alembic. Se corrigió el doble
de prueba, sin modificar el DDL ni B2. Ruff inicial detectó formato/imports y
líneas largas; se corrigieron antes de los controles finales.
Persiste el warning histórico Starlette/HTTPX, sin fallos finales.

Las 28 pruebas nuevas bloquean construcción de Engine, conexiones SQLAlchemy,
Psycopg y accesos comunes DNS/red durante su ejecución. Verifican estructura e
historia, SQL/orden/versionado/transacción emitida, comparación del DDL histórico
con B2, restricciones/collations declaradas, filtros por esquema/tabla/columna,
rechazo de operaciones destructivas/ajenas y FKs externas, configuración sin
fallback, ausencia de secretos en salidas, bloqueo online, salud y plantilla.

### Limitaciones y revisión requerida

- SQL compilado no demuestra ejecución de PK/FK/UNIQUE/CHECK/NOT NULL, collation,
  permisos, rollback, idempotencia operacional ni aislamiento real S15.
- La autogeneración contra catálogo real está bloqueada; se probaron filtros y
  árbol de operaciones sintéticos, no una reflexión PostgreSQL.
- La coordinación online está diseñada en documentación, no habilitada ni
  comprobada. Debe usar una transacción externa única sin commits intermedios.
- Alembic 1.20.1 conserva version table en downgrade offline. Versiones antiguas
  del rango pueden emitir DROP; las pruebas exigen conservación antes de usar
  cualquier versión resuelta. No se afirma compatibilidad comprobada de todo
  el rango ni de PostgreSQL 17 a partir de compilación offline.
- B3-B requerirá aprobación separada del entorno Docker y destino concreto:
  contenedor/red propios, tmpfs, secretos efímeros, identidad corroborada antes
  del DDL y señuelos externos solo dentro de esa base descartable.
- Repositorio, mínimo un rol y atomicidad de creación son B4; concurrencia y
  clasificación de integridad/cierre integral son B5. No se avanzó a esas etapas.
- ID-B3.1 no se declara terminada: falta S15 en PostgreSQL 17 autorizado. No se
  marcaron casillas OpenSpec. No se realizó commit, push, merge ni cambio de rama.
- B3-A queda pendiente de revisión humana; detenerse antes de B3-B.

### Cierre aprobado de B3-A

- El responsable revisó y aprobó B3-A como incremento exclusivamente offline:
  150 pruebas, Ruff, compilación SQL y verificaciones de alcance satisfactorios.
- Se autoriza únicamente el commit local de los once archivos de B3-A, con el
  mensaje `feat(identity): configurar migraciones Alembic y validacion offline`.
- Esta aprobación resuelve la revisión humana pendiente del registro anterior.
  B3-B continúa sin autorización; el modo online permanece bloqueado.
- Riesgos pendientes para B3-B:
  - Atomicidad y rollback reales.
  - Comportamiento de Alembic al realizar downgrade.
  - Verificación de restricciones y collation en PostgreSQL 17.
  - Autogeneración contra catálogo real.
  - Seguridad e identificación del destino descartable.

## 2026-11-24 — Etapa B3-B1a: coordinación Alembic y verificación offline

### Autorización y alcance

- B3-A finalizado en el commit local
  `a2c88dfda96d74eed76567cd8bfabb685392130d`.
- BUILD autorizado exclusivamente para B3-B1a: coordinador, acreditación del
  destino, entrada Alembic restringida, pruebas con dobles y documentación.
- Rama confirmada `feature/identity-service`, árbol inicialmente limpio.
- Asistencia de OpenCode (`openai/gpt-6.1-sol`). Sin instalación de dependencias,
  conexiones reales, Docker, creación de recursos ni operaciones Git de escritura.
- Se crean únicamente `app/infrastructure/db/migration_online.py` y
  `tests/infrastructure/test_migration_online.py`. Se modifican únicamente
  `migration_config.py`, `migrations/env.py`, `test_migrations_offline.py`,
  `docs/migrations.md` y esta bitácora.

### Decisiones implementadas

- Flujo principal con `identity` precreado por una cuenta administrativa efímera,
  propietario migrador no superusuario. La ruta online no crea el esquema; aborta
  ante ausencia o propietario inesperado. Sin funciones `SECURITY DEFINER`.
- `MigrationTarget` explicita endpoint/base/usuario, propietario del control,
  `run_id` y nonce secreto sin default ni exposición en repr. Settings y URL del
  Engine deben coincidir con ese destino. El puerto omitido equivale a 5432, pero
  un puerto explícito inválido no se convierte en el predeterminado.
- El coordinador recibe una conexión ya abierta, no crea Engine ni abre conexiones,
  no lee el entorno automáticamente y no acredita procedencia Docker.
- Rechaza conexión ocupada, anidada, cerrada/invalidada y autocommit. Inspecciona
  el estado Psycopg sin emitir SQL de aislamiento antes del `begin()` explícito.
- Una transacción externa propia por operación contiene consultas de identidad,
  `SET LOCAL search_path`, Alembic y versionado. Sin commits internos: los errores
  se propagan al gestor de la transacción para rollback.
- Verificación sobre la misma conexión de major PostgreSQL 17, base, session_user,
  current_user, esquema/propietario, privilegios limitados y marcador del fixture.
  El marcador debe residir en `identity_fixture.marker` con una única fila, y
  pertenecer a otro propietario; no se crea ese fixture en esta etapa.
- Se exige LOGIN/CONNECT/USAGE/CREATE en Identity y se rechazan flags privilegiados,
  membresías, propiedad de bases, CREATE/TEMP en base, control de esquemas ajenos,
  propiedad/escritura de relaciones ajenas y control de funciones ajenas comprobado
  por las consultas preparadas. Su eficacia real queda pendiente de PostgreSQL.
- Capacidad de una sola entrada, en un ContextVar privado, ligada a Config nuevo
  del servicio, conexión, transacción y operación enum. Solo upgrade head,
  downgrade base, current y check; sin Config/revisiones/callbacks externos.
- `env.py` vuelve a acreditar el destino antes de configurar Alembic. URL,
  `config.attributes["connection"]`, flags o tokens aislados no autorizan el CLI.
  La capacidad se retira siempre, incluso ante error, antes de cerrar la transacción.
- `current` y `check` usan `dont_mutate=True` para evitar que Alembic cree una tabla
  de versión durante inspección. Se conservan filtros y versionado independiente.
- El comportamiento offline, la revisión histórica, modelos B2 y filtros existentes
  permanecen intactos. Downgrade conserva esquema; su ejecución real está pendiente.

### Verificaciones y resultados reales

Directorio: `services/identity-service/`. Se usó el venv existente.

| Comando | Resultado final |
| --- | --- |
| `.venv/bin/python -m pytest` | **283 passed, 1 warning**, 54.57 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **32 files already formatted** |
| `python -m pip --python .venv/bin/python check` | **No broken requirements found.** |
| `git diff --check` | Sin errores |

Verificación de alcance mediante Git: exactamente los siete archivos autorizados,
índice vacío, misma rama y HEAD de B3-A. Sin archivos adicionales no ignorados.

Se conservan las 150 pruebas previas y se añaden 133 casos: 120 en el módulo nuevo
y 13 regresiones en el módulo de migraciones offline. No se eliminaron pruebas.
Los módulos de migración bloquean Engine/conexiones y accesos comunes de red.
Se ejecuta el `env.py` real con I/O Alembic doble y un MigrationContext real sobre
conexión doble para comprobar reconocimiento de la transacción externa.

Cobertura: invocaciones no autorizadas, contexto incompleto/inconsistente/expirado,
reentrada, operaciones inválidas, endpoint y driver, major/base/usuarios/esquema,
permisos faltantes o excesivos, marcador, transacción/autocommit, misma conexión,
orden begin antes de SQL, ausencia de commit interno, propagación de errores y
regresión SQL offline de upgrade/downgrade.

La primera ejecución focalizada dio 151 passed; Ruff señaló líneas largas y
formato, corregidos sin cambiar alcance. Una ejecución completa dio 282 passed;
la revisión posterior corrigió el tratamiento del puerto explícito 0 y añadió
su prueba, dando el resultado final de 283 passed. Persiste únicamente el warning
histórico Starlette/HTTPX. No se ejecutaron pruebas contra PostgreSQL.

### Limitaciones y siguiente revisión

- La capacidad Python protege contra activación accidental, no contra código
  Python malicioso. El manifiesto y procedencia Docker deben acreditarse antes de
  conectar mediante el futuro provisionador. La URL del Engine no prueba por sí
  sola el endpoint físico ni que la base sea descartable.
- Consultas de catálogo, permisos efectivos, atomicidad/rollback, restricciones,
  collation C/Unicode, tipos, downgrade/versionado, autogeneración y aislamiento
  real de señuelos siguen pendientes de PostgreSQL 17 autorizado.
- El esquema precreado está fuera de la transacción migradora: un upgrade fallido
  debe conservarlo vacío. El rollback de creación del esquema desde cero queda en
  un escenario complementario separado, no implementado ni ejecutado aquí.
- Sin provisionador PowerShell, Dockerfile, runner ni fixtures de integración.
  OpenCode no tiene acceso confirmado al daemon; el futuro flujo partirá de
  PowerShell Windows con Docker Desktop, sin socket en devcontainer, sin puertos
  publicados y sin cambios Compose raíz.
- Sin cambios OpenSpec, revisión histórica, modelos B2, Event/Sales, Compose raíz,
  devcontainer ni otras funcionalidades. Sin commit, push, merge o cambio de rama.
- B3-B1a queda pendiente de revisión humana. No se autorizaron B3-B1b, B3-B2 ni B4.

### Revisión posterior y correcciones focalizadas A–D

El responsable autorizó corregir los cuatro hallazgos de la auditoría antes del
cierre definitivo, dentro de los mismos siete archivos. Las decisiones siguientes
actualizan el tratamiento inicial del puerto y del marcador descrito arriba.
Sin autorización de commit ni de B3-B1b.

**A — Grants por columna.** `_PRIVILEGES_SQL` añade
`has_any_column_privilege(c.oid, 'INSERT,UPDATE,REFERENCES')` para relaciones
ajenas a Identity. Se conserva la comprobación de tabla y se agrega la señal
`foreign_column_write` al rechazo fail-closed. Ambas consultas cubren `r/p/v/m/f`;
secuencias conservan su comprobación separada. Las listas tienen semántica OR y
usan privilegios efectivos del usuario actual, incluidos PUBLIC/herencia.

**B — MAINTAIN.** La lista de `has_table_privilege` incorpora MAINTAIN, válido en
PostgreSQL 17. No se amplían permisos del migrador. Las pruebas inspeccionan las
funciones/listas/filtros declarados y verifican el rechazo de señales de privilegio
excesivo, sin atribuir semántica PostgreSQL real a los dobles.

**C — libpq.** La URL requiere puerto explícito válido, host TCP único, usuario,
contraseña y base explícitos. Sin query parameters, sockets ni hosts múltiples.
Se elimina la equivalencia entre puerto omitido y 5432 en la comparación del
destino. `validate_target` rechaza cualquier variable PG*, incluso vacía o con
otra capitalización, sin registrar nombres/valores ni alterar el entorno.
La resolución local de Psycopg y `create_connect_args` se prueban sin Engine ni
conexiones: puerto explícito evita fallback PGPORT, pero PGHOSTADDR puede suplir
hostaddr si no se aplica el guard previo. El coordinador recibe una conexión ya
abierta: la protección preconexión completa sigue siendo obligación de B3-B1b.

**D — Marcador y logging.** PostgreSQL comparará el nonce mediante parámetro
enlazado y collation explícita `pg_catalog."C"`; la consulta devuelve solamente
booleano `marker_matches`, run_id y propietarios, nunca el nonce. Solo True exacto
acredita la coincidencia; no se afirma tiempo constante de la igualdad SQL.
Se exigen echo desactivado, `hide_parameters=True`, ausencia de logging efectivo
SQLAlchemy INFO/DEBUG y ausencia de echo cacheado en la conexión, antes de SQL y
al reacreditar el destino. Errores de execute/fetch del marcador se sustituyen por
error genérico fuera del except, sin conservar cadena, `orig` ni parámetros del
driver; siguen provocando rollback. Se prueban con error sintético que incluye
el nonce y se verifica su ausencia en traceback convencional y logs capturados.

### Resultados finales tras correcciones

Directorio: `services/identity-service/`, venv existente, sin nuevas dependencias.

| Comando | Resultado final |
| --- | --- |
| `.venv/bin/python -m pytest` | **341 passed, 1 warning**, 58.23 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **32 files already formatted** |
| `python -m pip --python .venv/bin/python check` | **No broken requirements found.** |
| `git diff --check` | Sin errores |

Inspección final y comprobación de conjunto de rutas con Git: exactamente los
siete archivos autorizados, índice vacío, rama `feature/identity-service` y HEAD
`a2c88dfda96d74eed76567cd8bfabb685392130d` intactos.

Incremento neto de 58 casos respecto de las 283 pruebas revisadas. Se adaptaron
los dobles al resultado booleano y a la sanitización del error del marcador;
se mantuvieron las regresiones de SQL offline, CLI bloqueado y transacciones.
La ejecución focalizada inicial pasó con 218 pruebas. Una ejecución completa dio
340 passed/1 failed: el nuevo test de puerto omitido usaba URL.set(port=None),
que no elimina el puerto existente; se corrigió el doble con URL._replace.
No hubo conexiones reales. Se corrigieron import/formato señalados por Ruff.
El resultado final conserva solo el warning histórico Starlette/HTTPX.

### Riesgos residuales y aceptación obligatoria de B3-B1b

- Las comprobaciones SQL de ACL, MAINTAIN y marcador son compatibles esperadas
  con PostgreSQL 17, no ejecutadas contra servidor. Deben verificarse mediante
  grants de tabla/columna/PUBLIC/heredados y MAINTAIN reales en B3-B2.
- B3-B1b deberá controlar el proceso cliente ANTES de conectar: entorno sin PG*,
  HOME/configuración aislados, sin servicios/passfiles/configuración heredada,
  parámetros de una lista cerrada derivados del recurso Docker acreditado,
  puerto explícito y sin connect_args/creator/pools ajenos. Comparar también
  endpoint físico y parámetros efectivos del driver; la URL no acredita eso.
- Engine con echo/echo_pool desactivados y hide_parameters activo; sin logging
  SQL/de filas, hooks/eventos/APM que capturen secretos, trazas con variables
  locales ni errores crudos. Los controles actuales no certifican callbacks
  externos, logs previos ni configuración de un servidor ya contactado.
- PostgreSQL descartable sin registro de binds: log_statement=none,
  log_parameter_max_length=0 y log_parameter_max_length_on_error=0, sin consultas
  por duración/muestreo ni auditoría que revele parámetros. Revisar/sanitizar todos
  los artefactos de conexión, rollback, provisión y servidor antes de publicarlos.
- Los requisitos detallados se incorporaron como criterios obligatorios en
  `docs/migrations.md`. B3-B2 deberá demostrar ausencia del nonce en resultados,
  logs/errores y ausencia de escrituras persistentes en CURRENT/CHECK.
- Se mantienen esquema precreado, sin SECURITY DEFINER, transacción externa y
  downgrade que conserva identity. Atomicidad/rollback, autogeneración, collation,
  restricciones e aislamiento efectivos siguen pendientes del entorno real.
- Sin Docker, PostgreSQL, recursos ni fixtures/provisionador/runner implementados.
  Sin cambios de revisión histórica, modelos, filtros, OpenSpec ni servicios ajenos.
  Sin commit, push, merge o cambio de rama. Detenerse para revisión del cierre.

## 2026-11-24 — B3-B1b.1: contratos, conexiones y evidencia exclusivamente offline

### Punto de partida y autorización

- B3-B1a cerrado formalmente y registrado en el commit local
  `65c397469c05467358fae250d96f380d33de5e74`. Los apartados de revisión pendiente
  anteriores son históricos y no reabren ese incremento.
- Rama confirmada `feature/identity-service`, HEAD anterior coincidente y árbol
  inicialmente limpio. Asistencia de OpenCode (`openai/gpt-6.1-sol`).
- BUILD autorizado solo para B3-B1b.1: cuatro módulos de soporte, pruebas offline
  y documentación. Sin Docker, PostgreSQL, instalación de dependencias ni Git de
  escritura. No se autorizaron los restantes incrementos o B3-B2.
- Se crean `integration/__init__.py`, `contracts.py`, `connections.py`,
  `evidence.py` y `tests/infrastructure/test_integration_connections.py`.
  Se actualizan únicamente `docs/migrations.md` y esta bitácora. No fue necesario
  crear los dos módulos de pruebas opcionales ni otro archivo de soporte.

### Contratos y frontera de acreditación

- Modelos tipados Pydantic estrictos, congelados y sin campos extra. RunManifest
  vincula run/correlación distintos, hashes/IDs completos, destino, recursos,
  operaciones enum y ventana UTC vigente de máximo 15 minutos.
- ExpectedDestination admite solo IPv4 privada canónica y puerto explícito 5432;
  base, migrador y propietario de control deben derivarse exactamente del run ID.
  No admite URLs, Docker args, connect_args ni modo/credenciales administrativas.
- ResourceObservation describe hechos del futuro inspector: red bridge interna,
  miembros exactos PostgreSQL/runner, única red para ambos, sin puertos publicados,
  mounts tmpfs cerrados, imagen/daemon/código/IP y correlación coincidentes.
- MigratorSecrets mantiene contraseña/nonce como SecretStr, fuera de repr/dumps,
  explícitos, distintos y acotados a 32–128 caracteres ASCII imprimibles. Los
  secretos deben pertenecer al mismo run y no aparecer como datos públicos.
- Un objeto de datos NO acredita Docker. `_inspect_created_resources` queda
  deliberadamente sin adaptador operativo y siempre rechaza con código
  `provenance_unavailable`. No ejecuta Docker ni lee aprobaciones PowerShell.
- Solo una futura inspección confiable permitirá registrar una capacidad privada
  por identidad del objeto, de un único uso, ligada al manifiesto. Antes del Engine
  se exigen revalidación, operación permitida y otra inspección de hasta 30 s.
  Los tests sustituyen el inspector privado por dobles. No hay flag/token fijo,
  constructor de datos ni callback público que habilite ese camino por accidente.
- El canal acreditado host PowerShell → runner queda por resolver/revisar: JSON
  por stdin no constituye prueba de origen ni transfiere una capacidad local.
  El runner seguirá sin daemon/socket. La privacidad Python no protege contra
  código malicioso dentro del mismo proceso.

### Preconexión y ciclo de vida preparados

- API cerrada `execute_migration(capability, secrets, operation)`: no acepta URL,
  Connection, creator, pool ni kwargs externos. No devuelve una conexión.
- Antes de Engine/conectar ejecuta reject_libpq_environment, exige proceso Linux
  y HOME `/run/identity-home` vacío, propio, privado, sin symlinks ni overrides
  HOME/configuración SSL/Kerberos contemplados. No altera el entorno global ni
  crea el HOME; esa preparación corresponde al futuro proceso runner aislado.
- Rechaza logging efectivo INFO/DEBUG de los loggers engine/pool/Psycopg usados.
  Deriva URL/target de contratos, valida settings y compara parámetros resueltos
  localmente por el dialecto (host, port entero, dbname, user, password) antes
  de construir Engine. Sin parámetros posicionales ni sustituciones libres.
- Engine propio por operación con NullPool, echo=False, echo_pool=False,
  hide_parameters=True y opciones de transporte constantes: timeout 5 s,
  sslmode/gssencmode/channel_binding desactivados. Esta política se limita al
  fixture privado descartable, no es configuración de producción.
- Tras conectar comprueba propiedades Psycopg host/hostaddr/port/dbname/user,
  sin SQL adicional para esa comprobación. Luego invoca obligatoriamente el
  coordinador B3-B1a intacto, que conserva todas sus verificaciones y transacción.
- Finally intenta close y dispose aunque falle una limpieza; no devuelve éxito
  si cleanup falla. Errores ordinarios se convierten en códigos cerrados fuera del
  except, sin cadena, orig, DSN ni parámetros. Se probó también cleanup al recibir
  KeyboardInterrupt; no se promete cleanup frente a kill/caída del proceso.

### Evidencia cerrada

- RunEvidence permite únicamente IDs/correlación/hashes, versiones y hasta cinco
  resultados únicos con nombres/estados/códigos/checks enum y duración acotada.
  No admite mensajes libres, SQL, entorno, trazas, dumps ni filas de negocio.
- Serialización/parseo de bytes JSON deterministas, sin I/O de archivos, máximo
  16 KiB; manifiesto máximo 8 KiB. Sin claves duplicadas, NaN/Infinity o extras.
- Revalidación previa de modelos alterados con model_copy/model_construct y
  serialización con warnings convertidos en error: ningún warning debe revelar
  inputs. Parse/serialización reemplazan errores originales por ContractError
  genérico sin cadena.
- Se exige el contrato de secretos del run para detectar contraseña/nonce conocidos
  en salida, incluidas variantes URL/JSON y representación canónica. Se probó un
  nonce hex oculto en un hash y mediante escapes Unicode. No se presenta como
  detector universal de secretos desconocidos/codificaciones maliciosas.
- El futuro runner/provisionador deberá recuperar solo archivos permitidos,
  sanitizar sus errores y no activar captura de locals/APM/trazas sensibles.

### Resultados reales

Directorio: `services/identity-service/`, venv existente, sin nuevas dependencias.

| Comando | Resultado |
| --- | --- |
| `.venv/bin/python -m pytest` | **488 passed, 1 warning**, 79.06 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **37 files already formatted** |
| `python -m pip --python .venv/bin/python check` | **No broken requirements found.** |
| `git diff --check` | Sin errores |

Inspección final y comprobación del conjunto exacto de rutas Git: cinco archivos
nuevos y solo los dos documentos modificados autorizados; índice vacío, misma
rama y HEAD `65c397469c05467358fae250d96f380d33de5e74`. Componentes protegidos intactos.

Se conservan las 341 pruebas previas y se añaden 147. Casos nuevos: contratos
incompletos/vencidos/inconsistentes, campos extra, falsos contextos, IP/red/mounts,
PG*, HOME, parámetros y logging, identidad efectiva del driver, llamada simulada
al coordinador, cierre/disposición y errores privados, límites/serialización y
ausencia de secretos. Los tests bloquean Engine/conexiones reales y red; los
caminos positivos usan dobles. Importación comprobada en intérprete hijo bloqueado.

La primera ejecución focalizada pasó 139 casos pero mostró un warning Pydantic
con input sintético al serializar un modelo manipulado. Se corrigió revalidando
antes de serializar y se añadió regresión sin warnings y contra escapes Unicode.
La siguiente ejecución focalizada pasó 145 casos; se añadieron dos pruebas de
separación de correlación/nonce y códigos cerrados antes de la suite final.
Ruff detectó import/formato/líneas largas, corregidos antes de los checks finales.
Solo persiste el warning histórico Starlette/HTTPX en la suite completa.

### Pendientes y detención

- Ninguna acreditación Docker real se implementó o simuló como garantía efectiva.
  El adaptador confiable y autenticación del canal entre procesos son condición
  obligatoria antes de permitir conexiones en B3-B2.
- HOME/tmpfs, aislamiento de red/IP/imagen/daemon, logging/hooks, HBA, parámetros
  efectivos, inicialización del dialecto y cleanup del driver requieren entorno
  real. Permisos, catálogo, rollback, collation, versionado y ausencia de escrituras
  en CURRENT/CHECK continúan pendientes de PostgreSQL 17.
- La fábrica y evidencia no certifican hechos solo porque un contrato los declare.
  No se crean provisión PowerShell, Dockerfile, runner, fixture o lockfile.
- Sin modificaciones al coordinador/config/env de B3-B1a, revisión histórica,
  modelos, filtros, pyproject, OpenSpec, Compose, devcontainer ni otros servicios.
- Sin commit, push, merge ni cambio de rama. B3-B1b.1 queda para revisión; no se
  avanzó a B3-B1b.2/.3/.4, B3-B2 ni B4.

### Cierre aprobado de B3-B1b.1

- El responsable aprueba formalmente B3-B1b.1 como incremento exclusivamente
  offline: 488 pruebas, Ruff, pip check y controles Git satisfactorios.
- Se autoriza únicamente el commit local de los siete archivos, con mensaje
  `feat(identity): preparar contratos y conexiones seguras de integracion`.
  Esta aprobación resuelve la revisión pendiente del registro anterior.
- La acreditación continúa bloqueada por defecto y las conexiones reales siguen
  sin autorización. Permanecen registrados como pendientes:
  - Acreditación real de recursos Docker.
  - Autenticidad del canal PowerShell hacia el runner.
  - Verificaciones efectivas de conexión, privilegios y aislamiento.
  - Ejecución y limpieza real en B3-B2.
- No se autoriza avanzar a B3-B1b.2/.3/.4, B3-B2 ni B4.

## 2026-11-24 — B3-B1b.2: fixture administrativo y matriz preparados offline

### Autorización y alcance

- B3-B1b.1 cerrado en `ebcda32a69f96cd41e0c69bccb13b95658559d24`.
  Rama `feature/identity-service`, HEAD coincidente y árbol inicialmente limpio.
- El responsable autorizó BUILD de B3-B1b.2, exclusivamente offline, sin ejecutar
  Docker, PostgreSQL ni migraciones reales. Asistencia OpenCode (`openai/gpt-6.1-sol`).
- Antes de escribir se informaron tres límites del API anterior: sin comprobaciones
  SQL acreditadas, evidencia limitada a cinco nombres y frontera administrativa
  diferente. Se recibió autorización explícita para ampliar únicamente
  `integration/connections.py`, `contracts.py` y `evidence.py` además del alcance.
- Se crean fixture.py, conftest.py, los cuatro módulos test_* PostgreSQL previstos
  y `tests/infrastructure/test_integration_fixture.py`. Se actualizan los tres
  módulos anteriores y docs/migrations.md + esta bitácora. Total: doce archivos.
- No se necesitó modificar pyproject: `testpaths=["tests"]` ya excluye integración.

### Interfaz y resultados cerrados

- Nueva entrada `execute_verification(capability, secrets, VerificationOperation)`
  sobre el mismo ciclo privado que execute_migration. Reutiliza acreditación,
  consumo único, reinspección, destino/PG*/HOME/logging, NullPool, identidad del
  driver y cleanup. No recibe SQL, callbacks, conexiones, URLs o kwargs libres.
- Veinte operaciones cerradas en cuatro familias de comprobación, con dispatch
  estático a código conocido. Incluyen dos auditorías de persistencia sobre una
  conexión nueva, distintas de los casos que inducen fallos.
- Todos los pasos Alembic, incluidas guardia CURRENT y reconstrucción del fixture
  de los grupos autorizados, invocan únicamente el coordinador público B3-B1a.
- Lock no bloqueante de la fábrica para evitar superposición de las operaciones
  y de los parches temporales de fallo. Cierre/disposición en finally con liberación
  del lock, incluso si falla una de las limpiezas. El futuro runner debe ser aislado
  y no ejecutar clientes Alembic externos concurrentes en ese proceso.
- El manifiesto conserva sus campos, ampliando operations a la unión explícita
  de familias enum y hasta 32 permisos. VerificationResult añade aserciones cerradas;
  la evidencia admite hasta 32 resultados únicos y conserva su máximo de 16 KiB.
- PASSED requiere checks completos de ejecución/cleanup y todas las aserciones
  del grupo. BLOCKED no declara verificaciones ejecutadas. Handler vacío o permiso
  ausente no devuelve éxito. Una auditoría sola no declara atomicidad inducida.
- `_inspect_created_resources` sigue bloqueado por defecto. Los éxitos offline
  usan dobles; no se crea una ruta real de acreditación ni un atajo administrativo.

### Preparación administrativa sin ejecución

- BootstrapPlan/AdminStep/FixtureRoles/FixtureScenario tipan fases, ámbito y material
  SQL. No hay fábrica administrativa, ejecutor ni llamadas de conexión en fixture.py.
- Cuenta administrativa esperada, derivada del run ID y creada por el futuro
  bootstrap del contenedor; no se acepta ni distribuye su contraseña al migrador.
- Propietario control y propietario de señuelos NOLOGIN separados. Migrador LOGIN,
  NOINHERIT, NOSUPERUSER/NOCREATEDB/NOCREATEROLE/NOREPLICATION/NOBYPASSRLS, sin membresías
  en baseline. Grupo NOLOGIN adicional solo para escenarios negativos de membresía.
- Roles y contraseña SCRAM se preparan en transacción administrativa; CREATE DATABASE
  es un paso separado que exige autocommit, sobre template0, UTF8 y locale C/libc.
  Las restantes fases preparan la nueva base, no una compartida.
- REVOKE ALL sobre base a PUBLIC, CONNECT explícito al migrador, revocación de CREATE
  público, identity precreado vacío del migrador y esquemas ajenos de otros dueños.
- Marcador: singleton PK/CHECK limita a una fila como máximo; una inserción única
  parametrizada y solo USAGE/SELECT del migrador preservan exactamente una en baseline.
  No se atribuye al CHECK garantía de existencia mínima ni resistencia a DELETE
  administrativo. MARKER_ABSENT omite la fila solo como perfil negativo explícito.
- Señuelos events.probe/sales.probe y sus tablas alembic_version propias. No se
  precrea identity.alembic_version, no se usa SECURITY DEFINER ni cascadas.
- Identificadores con psycopg.sql.Identifier y nonce/run_id enlazados. El DDL de
  contraseña no admite bind de servidor: su materialización privada usa Literal.
  Ese SQL puede contener secretos y no es resultado ni evidencia exportable.
- Nueve perfiles negativos, cada uno ligado a su único permiso de verificación,
  preparados antes del runner: columna I/U/REFERENCES, MAINTAIN, PUBLIC, herencia,
  membresía, marcador ausente y dueño incorrecto. Un run independiente por perfil;
  sin cambios administrativos ni credenciales administrativas en las comprobaciones.

### Matriz preparada

- 18 nodos pytest/20 operaciones: ciclo upgrade-current-check-upgrade repetido,
  downgrade repetido/nuevo upgrade; tablas/tipos/nombres de constraints/versionado;
  PK/FK/UNIQUE/CHECK/NOT NULL, límites de nombre y ausencia de cascadas.
- UUID y TIMESTAMPTZ con offset/microsegundos; pg_catalog.C, mayúsculas y NFC/NFD.
  Datos sintéticos de DML dentro de transacción revertida y savepoints por error.
- Atomicidad: fallos conocidos tras crear users, tras borrar user_roles y después
  del versionado antes del commit. Parches privados y acotados, sin callbacks del
  llamador. Upgrade exige fixture fresco sin tabla de versión; no se borra esa tabla
  manualmente. Downgrade confirma primero un usuario/rol sintético para probar rollback.
- Auditorías posteriores abren otra conexión mediante otra capacidad; las parejas
  requieren ambos permisos y orden de ejecución. Auditoría de estado no reemplaza
  la prueba que induce el fallo.
- CURRENT/CHECK comparan catálogo/versión/huellas internas de datos Identity antes
  y después; CHECK exige ausencia de diferencias. Comparación de catálogo de señuelos
  incluye esquemas, propietarios, ACL, columnas y constraints, sin leer sus filas.
- Marcador positivo/read-only y rechazos específicos de nonce aleatorio incorrecto,
  ausencia y propietario inesperado. Grants reales previstos con consultas de señales
  efectivas, ACL PUBLIC grantee=0 y opciones INHERIT/SET antes del rechazo coordinador.
- Conftest no abre conexiones al importar/recolectar. Loader no operativo produce
  UsageError con `B3-B2 BLOCKED` sin runtime confiable; no se usa pytest.skip.

### Verificaciones reales de esta sesión (solo offline)

Directorio: `services/identity-service/`; venv existente, sin instalar dependencias.

| Comando | Resultado final |
| --- | --- |
| `.venv/bin/python -m pytest tests/infrastructure/test_integration_fixture.py` | **61 passed**, 105.46 s |
| `.venv/bin/python -m pytest` | **549 passed, 1 warning**, 151.44 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **44 files already formatted** |
| `python -m pip --python .venv/bin/python check` | **No broken requirements found.** |
| `git diff --check` | Sin errores |

Comprobación final de conjunto exacto mediante Git: doce archivos autorizados,
siete nuevos y cinco modificados; índice vacío, rama `feature/identity-service`
y HEAD `ebcda32a69f96cd41e0c69bccb13b95658559d24` intactos. Sin otros cambios
ni archivos sin seguimiento ajenos al alcance. Componentes protegidos intactos.

Se conservan las 488 pruebas anteriores y se añaden 61 pruebas offline. Los tests
bloquean construcción/conexiones reales y red mediante dobles; los intérpretes hijos
también están bloqueados. Se verifican importación, colección de 18 casos reales,
exclusión de la suite ordinaria y error controlado al intentar un caso sin contexto.
Los 18 casos de PostgreSQL NO se ejecutaron ni se presentan como aprobados.

La primera ejecución focalizada dio 53 passed/2 failed: un valor sintético de
inyección contenía espacios prohibidos por el contrato de secretos y el assert de
recolección esperaba el resumen que -qq oculta. Se ajustaron esos tests sin relajar
contratos. Después pasaron 202 pruebas combinadas con las regresiones de B3-B1b.1;
se añadieron seis casos antes de las ejecuciones finales. Ruff señaló imports y
formato/líneas, corregidos. Solo persiste el warning histórico Starlette/HTTPX.

### Garantías y decisiones aún pendientes

- No se ejecutó SQL PostgreSQL: composición local, planificación y dobles no prueban
  sintaxis/ACL/DDL efectiva, rollback, collation, tipos, autogeneración o aislamiento.
- Faltan acreditación Docker real, autenticación del canal host–runner y loader
  confiable. Un contrato o JSON válido sigue sin ser una prueba de procedencia/ejecución.
- La interfaz administrativa operativa requiere revisión posterior: cuenta/credencial
  separada, aprobación por fase y ámbito, acreditación del setup (no la observación
  actual solo de PostgreSQL/runner), logging/servidor validados antes de secretos,
  CREATE DATABASE fuera de transacción y limpieza garantizada. No se implementó.
- El futuro runner debe seleccionar casos según el perfil/manifiesto, preparar un
  run por escenario negativo y un fixture fresco para upgrade rollback. No se permite
  ocultar permisos faltantes o pruebas no ejecutadas mediante skips/aprobaciones.
- Continúan pendientes HBA/logging real, transporte/stdin, HOME/tmpfs, timeouts del
  entorno, recursos Docker y ejecución/limpieza en B3-B2. El escenario complementario
  de creación transaccional del esquema desde cero no forma parte del flujo principal.
- Sin cambios de app/migration_online, migration_config, migrations/env, revisión
  histórica, modelos, filtros, pyproject, OpenSpec, Compose, devcontainer o servicios
  ajenos. Sin Dockerfile, runner, bootstrap.sh, PowerShell ni lockfile.
- Sin commit, push, merge o cambio de rama. B3-B1b.2 queda para revisión; detenerse
  sin avanzar a B3-B1b.3/.4, B3-B2 ni B4.

### Correcciones autorizadas tras auditoría H1–H7

El responsable autorizó corregir H1–H4 y dejar H5–H7 con criterios verificables,
dentro de los mismos doce archivos de B3-B1b.2. Los resultados siguientes actualizan
los del BUILD inicial; no se autoriza commit ni ejecución real.

**H1 — Subpasos ejecutables.** Tabla total e inmutable VERIFICATION_SUBSTEPS, con
permisos explícitos por cada VerificationOperation. CURRENT solamente en negativos
y auditorías; CURRENT/UPGRADE en upgrade rollback; CURRENT/DOWNGRADE/UPGRADE en
reconstrucción/downgrade rollback; esos tres más CHECK en ciclo, aislamiento y
divergencia. El manifiesto autoriza el grupo, la tabla limita cada subpaso.

La fábrica crea un contexto congelado ligado a conexión, settings, target,
verificación y vigencia. `_migrate` valida antes del coordinador. Ausencia de
contexto, conexión/settings diferentes, target no permitido o subpaso adicional
provocan rechazo. La denegación invalida la ejecución aunque el handler la capture.
Solo MARKER_INVALID puede cambiar el nonce conservando toda la identidad pública.
ContextVar.reset en finally y el lock se liberan también ante KeyboardInterrupt.
No se admiten callbacks, permisos genéricos o elevación dinámica; B3-B1a intacto.

**H2 — Divergencia controlada.** Nuevo grupo AUTOGENERATION_DIVERGENCE: reconstruye,
confirma datos sintéticos y exige CHECK limpio. Modifica temporalmente nullable
de identity.users.display_name, una categoría comparada por Alembic estándar.
Acepta solo el rechazo real del validador de alcance por AlterColumnOp de esa
columna (existing_nullable True, modify_nullable False), comprobando tipo/mensaje,
frame del validador y operación. No basta un error genérico con el mismo texto.
SET NOT NULL en finally, CHECK posterior y comparación de estado completo y
señuelos. Error SQL/acreditación, diferencia de otra columna, no detección,
restauración fallida o estado cambiado impiden PASSED. No cambia ORM ni revisión.

**H3 — Datos existentes.** READ_ONLY_ISOLATION confirma un usuario y sus tres roles
antes de la primera instantánea. Compara catálogo/restricciones, versión, cantidades
y huellas después de CURRENT/CHECK, junto con events/sales. La reconstrucción y el
seed son preparación explícita; no se llama read-only al grupo completo. Las huellas
normalizan TIMESTAMPTZ mediante SET LOCAL TIME ZONE UTC por transacción.

**H4 — Auditoría persistida fuerte.** RollbackSnapshot guarda exclusivamente hashes
SHA256 de tablas/relaciones/columnas/constraints/namespace-ACL/versión, huellas de
contenido sintético y señuelos, más cantidades. El origen compara el estado tras
cada fallo y solo deja una expectativa utilizable si terminan aserciones y cleanup.
La expectativa privada se liga a run/correlación, código/daemon/imágenes/recursos y
destino, tiene vencimiento, uso único y referencia débil a la conexión original.
No contiene filas, SQL, credenciales o nonce y no es RunEvidence serializable.

La auditoría consume esa expectativa y exige otra Connection y backend_pid, con
identidad acreditada y todas las huellas/cantidades idénticas. No basta contar filas.
Origen fallido, expectativa ausente/vencida/reutilizada, estado parcial, mismo
backend/conexión o handler que no compara no producen PASSED. Se publican expectativas
solo después de close/dispose correctos; un rerun fallido invalida la anterior.
Registro limitado a 32, vencidas eliminadas. Pareja en orden, mismo proceso aislado,
sin operaciones intercaladas, conexiones NullPool distintas; no se transfiere por JSON.

### Criterios posteriores obligatorios H5–H7

- H5: futuro ejecutor administrativo debe agrupar ROLES en una conexión/transacción
  única (SET LOCAL y ALTER ROLE PASSWORD juntos); CREATE DATABASE fuera de transacción
  con autocommit; conexión y verificación explícitas de base destino, credenciales
  administrativas fuera del runner migrador, fallo seguro, rollback/cierre y limpieza
  del inventario propio ante errores parciales. No se implementa ejecutor en esta etapa.
- H6: el lock solo protege la fábrica local; las instantáneas no se presentan como
  snapshot MVCC único frente a escritores externos. B3-B2 debe verificar exclusividad
  de IDs/red/miembros/clientes/sesiones, ausencia de escritores ajenos y orden serial,
  especialmente entre fallo y auditoría. Interferencia invalida la ejecución.
- H7: CHECK no demuestra equivalencia exhaustiva: server defaults desactivados y
  plugin opt-in de CHECK constraints no habilitado automáticamente. Complementar con
  catálogo/DML. B3-B2 deberá probar el nullable divergente, rechazo específico,
  restauración y CHECK limpio posterior; no se atribuye sensibilidad a categorías
  no comparadas. Tabla de versión vacía tras downgrade online sigue siendo la
  expectativa de Alembic 1.20.1; rollback de upgrade fresco debe dejarla ausente.

Los criterios detallados y la política exacta se registraron en docs/migrations.md.
No se afirma que las verificaciones offline hayan demostrado comportamiento real
de PostgreSQL o autenticidad de los recursos Docker.

### Resultados reales después de las correcciones

Directorio: services/identity-service/, venv existente, sin nuevas dependencias.

| Comando | Resultado final |
| --- | --- |
| `.venv/bin/python -m pytest tests/infrastructure/test_integration_fixture.py` | **114 passed**, 107.54 s |
| `.venv/bin/python -m pytest` | **602 passed, 1 warning**, 153.90 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **44 files already formatted** |
| `python -m pip --python .venv/bin/python check` | **No broken requirements found.** |
| `git diff --check` | Sin errores |

Verificación final del conjunto exacto mediante Git: los doce archivos autorizados
de B3-B1b.2 (siete nuevos/cinco modificados), índice vacío y componentes protegidos
intactos. Misma rama feature/identity-service y HEAD
`ebcda32a69f96cd41e0c69bccb13b95658559d24`, sin otros archivos ajenos sin seguimiento.

Incremento neto de 53 casos sobre las 549 pruebas del BUILD inicial. La matriz real
queda en 19 nodos/21 operaciones cerradas. Solo se recolectó: no se ejecutaron casos
contra PostgreSQL. Los tests verifican en intérpretes hijos bloqueados importación,
colección, exclusión ordinaria y fallo explícito sin contexto, sin aprobado ni skip.

Las pruebas nuevas cubren tabla de permisos, contexto ausente/falso/expirado,
denegación no suprimible, limpieza ante interrupción, conexión/settings/target
ligados, divergencia específica y restauración ante errores, seed confirmado,
comparación de todos los componentes de rollback, origen válido obligatorio,
conexión/backend nuevos, uso único y vencimiento de expectativas y privacidad.

La primera ejecución rápida dio 101 passed/2 failed: el doble de dispatch todavía
exigía la operación de auditoría mientras se preparaba su origen obligatorio. Se
corrigió el doble sin relajar los controles. Posteriormente pasaron 108 y luego
111 casos rápidos; los tres tests con intérpretes hijos se incluyeron en las
ejecuciones completas finales. Ruff señaló imports/formato y un assert genérico
de excepción, reemplazado por tipos específicos. Persiste solo Starlette/HTTPX.

### Límites y detención

- Acreditación real y canal PowerShell–runner, runtime loader y ejecutor administrativo
  siguen pendientes de revisión. `_inspect_created_resources` continúa bloqueado.
- La expectativa es privada del proceso; no sustituye acreditación ni permite cargar
  un estado esperado externo. La privacidad Python no resiste código malicioso en
  el mismo proceso. JSON válido no es prueba criptográfica de ejecución.
- B3-B2 deberá confirmar reflexión nullable y forma de operaciones en Alembic 1.20.1,
  restauración física, transacciones/cierre real, backend_pid nuevo, igualdad de
  huellas UTC y ausencia de modificaciones persistentes. Si la conexión o restauración
  falla no se afirma reparación: la ejecución falla y debe limpiarse el fixture.
- Siguen pendientes exclusividad/aislamiento reales, HBA, logs y transporte, ACL,
  tipos/collation/versionado y prueba complementaria del esquema desde cero.
- No hubo Docker, PostgreSQL, conexiones reales, instalación, commit, push, merge o
  cambio de rama. Sin archivos fuera de los doce autorizados; componentes protegidos
  intactos. Detenerse para revisión antes de cierre/commit y sin avanzar de incremento.
