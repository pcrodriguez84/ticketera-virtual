# Tasks

Un único incremento funcional B7. El responsable usuario aprobó explícitamente contrato, decisiones y BUILD funcional en la solicitud posterior al BUILD Contract First, sobre HEAD cefde945. No autoriza Docker, COMMIT ni PUSH. Leer design.md D1–D8 y los escenarios de la spec; solo se marcan tareas con evidencia verificada, sin confundir preparación con PostgreSQL real.

## 1. Contrato y autorización de inicio

- [x] 1.1 Obtener revisión/aprobación explícita del YAML aditivo, reglas y escenarios B7; registrar responsable/decisión en el change y autorización posterior del BUILD funcional. Verificar que las cuatro operaciones y esquemas antiguos siguen equivalentes y que el change compartido permanece intacto.

## 2. Casos de uso e invariantes

- [x] 2.1 Implementar consulta/asignación/revocación y errores administrativos en application/administration.py/ports/errors, reutilizando Role/User. Verificar pruebas de A01–A04, Q01–Q02, G01–G03, R01–R05 e I01–I02; documentar mínimos de roles y prioridad LAST_ADMIN_REQUIRED en docs/b7-administration.md.

## 3. Repositorio y transacción

- [x] 3.1 Extender mínimamente repositorio/UoW con lectura vigente, conteo ADMIN, INSERT/DELETE específico y bloqueo asesor transaccional común. Verificar que autorización/conteos se leen después del bloqueo en READ COMMITTED, que la misma clave se usa en todos los caminos y que los tests de commit/rollback no exponen credenciales; documentar el par interno elegido.

## 4. Autorización administrativa y API

- [x] 4.1 Implementar doble ADMIN dentro del caso de uso y registrar el nuevo router/DTO UserRoles sin cambiar TokenService ni los contratos antiguos. Verificar P01–P05 con combinaciones token ausente/insuficiente y destino inválido, incluyendo 401 antes de 422 y 403 antes de 404; no adelantar validación tipada de path en FastAPI.
- [x] 4.2 Implementar las tres operaciones sin requestBody y respuesta ordenada/única/no vacía, idempotencia y errores sanitizados. Validar automáticamente ejemplos/respuestas/OpenAPI generado frente al YAML fuente, incluidos ambos 409 y ausencia de propiedades sensibles; actualizar documentación de uso.

## 5. CLI de primer ADMIN

- [x] 5.1 Implementar app/cli/bootstrap_admin.py con configuración secreta independiente, UUID operativo y bloqueo compartido; no crear usuarios ni recibir secretos por argumentos. Verificar B01–B06, account/UUID inválidos, credencial sin fallback, no-op sobre ADMIN y rechazo de otra inicialización; documentar permisos, ejecución, custodia y exit codes sin secretos.

5.1 se reabrió tras la primera integración fallida. Se cierra con los casos CLI de
la tercera integración real satisfactoria aportada por el usuario (20 passed),
sumados a las pruebas offline de configuración/UUID/salida y custodia. La evidencia
final de imagen, proyecto, health y cleanup figura más abajo.

## 6. Auditoría

- [x] 6.1 Implementar sink JSON stdout para GET/mutaciones/CLI con claves y códigos internos de D7. Verificar U01–U05, éxitos posteriores al commit, errores/UNKNOWN, no-op, null donde corresponda, ausencia de secretos y entrega no durable incluso con logging HTTP WARNING; documentar límites sin tabla nueva ni migración.

## 7. Privilegios mínimos y fixture

- [x] 7.1 Preparar el aprovisionamiento revisado de DELETE exclusivamente en user_roles para la aplicación y cuenta CLI independiente SELECT/INSERT limitada. Adaptar validate_application_privileges y reemplazar explícitamente el negativo B6 de DELETE de roles por positivo, conservando UPDATE/TRUNCATE, DELETE users y señuelos denegados; verificar D01–D02 en tests offline y documentar la diferencia con el baseline B6.

## 8. Pruebas de persistencia, seguridad y concurrencia

- [x] 8.1 Preparar integration/administration_cases.py y su inclusión explícita en el Compose existente, sin nuevo servicio ni acceso de OpenCode a Docker. Aislar estados/usuarios de los escenarios; probar con PostgreSQL y HTTP reales C01–C05 y B04, revocaciones cruzadas/autorreferidas, PK/rollback y 401/403/409 deterministas; la colección offline no cuenta como ejecución.
- [x] 8.2 Preparar regresión J01–J03: JWT emitido después del cambio contiene roles nuevos; token anterior conserva claims; /me refleja DB y administración rechaza ADMIN revocado. Verificar RS256/JWKS y consumidor Event offline existente sin modificar Event/Sales ni prometer red/cache real.

8.1 se cierra con la tercera ejecución PostgreSQL/HTTP comunicada: **20 passed in
34.96s**, diez baseline adaptado y diez B7, incluidos bootstrap y carreras reales.
La primera corrida (11 passed, 2 failed, 7 errors) y la segunda (10 passed, 3 failed,
7 errors) quedan como antecedentes; las carreras de memoria no sustituyen la nueva
evidencia real. Procedimiento conservado en docs/b7-integration-diagnostics.md.

## 9. Documentación y evidencia integral

- [x] 9.1 Consolidar README, docs/b7-administration.md y bitácora con trazabilidad requisito/escenario/test/evidencia, política de bootstrap, privilegios y tokens antiguos. Separar pruebas offline y reales; conservar B6 aprobado con pendientes y R-01/R-04 fuera de B7, sin marcar escenarios no ejecutados ni cerrar el change compartido.

## 10. Validación final y preparación de revisión

- [x] 10.1 Ejecutar pytest ordinario completo, Ruff check/format, pip check, validación OpenAPI y `openspec validate identity-admin-role-management --strict`; verificar diff de alcance/secretos y ausencia de migraciones estructurales o cambios en otros servicios. Registrar resultados reales, no reutilizar los números B6 como evidencia B7.
- [x] 10.2 Tras autorización operativa, el usuario ejecuta Docker Desktop en proyecto B7 descartable con las inspecciones/cleanup existentes. Conservar resultados PostgreSQL/HTTP, migraciones sin cambios de estructura y cleanup completo; repetir controles offline solo si hay cambios funcionales/fallos que lo justifiquen.
- [x] 10.3 Presentar diff y evidencia B7 para revisión y propuesta de un commit único. No ejecutar staging/commit/push sin autorización específica; comprobar que todas las casillas marcadas tengan evidencia y que el contrato haya sido aprobado antes del código.

Evidencia del BUILD funcional inicial: 1083 pruebas offline aprobadas (sin fallos/skips, una advertencia histórica), Ruff/pip check correctos y 94 archivos conformes; OpenSpec strict, OpenAPI tipado, ocho ejemplos, tres operaciones implementadas equivalentes y compatibilidad de cuatro operaciones/seis esquemas previos correctos. Se recopilaron 20 casos reales sin ejecutarlos desde OpenCode. Después, el usuario informó la primera corrida B7 fallida. Docs/b7-administration.md contiene trazabilidad y b7-integration-diagnostics.md el nuevo procedimiento opt-in.

Corrección diagnóstica posterior: 1101 pruebas offline aprobadas (sin fallos/skips, una advertencia), 152 focalizadas, Ruff/pip correctos y 99 archivos conformes. El plugin mantiene resultados y separa setup/call/teardown sin contenidos sensibles; las reglas y ACL no cambian. Se corrige el negativo que aceptaba cualquier INTERNAL_ERROR. Causa operativa aún no confirmada; 5.1 reabierta, 8.1 y 10.2 pendientes de nueva evidencia PostgreSQL/HTTP. Sin staging/COMMIT/PUSH ni cambios en migraciones, TokenService, Event/Sales o el change compartido.

Corrección posterior aprobada de rowcount: segunda corrida del usuario **10 passed,
3 failed, 7 errors**, con traza BOOTSTRAP_EXECUTION/PersistenceError sin SQLSTATE
en el rechazo de `rowcount != 1` posterior a execute. Se aplica
`preserve_rowcount=True`, se conserva la comprobación y synchronize_session=False,
y se eleva SQLAlchemy mínimo a 2.0.28. **1117 passed** offline (16 regresiones nuevas
de cursor/resultados reales SQLAlchemy con SQLite en memoria, rollback y bootstrap
idempotente), una advertencia histórica, 410,03 s; Ruff/formato (100 archivos), pip
check, OpenSpec strict y validación contractual correctos. El contador exacto de
la imagen fallida no fue observado. **5.1, 8.1 y 10.2 permanecen abiertas** hasta
reconstrucción y nueva ejecución PostgreSQL/HTTP satisfactoria con RUN_ID nuevo.

## Cierre de validación B7 — evidencia vigente

Registrado el 2026-12-08 a partir de evidencia aportada por el usuario. Tercera
integración real: PostgreSQL **17** en Docker Desktop, **20 passed in 34.96s**,
cero fallos y cero errores. Imagen Identity:
`sha256:690dff4d0f9923d7899e8c605cb0745830afca9ea357800ffeb006cb48539b10`.
Proyecto descartable: `identity-b6-187aefdfc1e9476b9bfba0b1a660bd14`.
Prepare, PostgreSQL e Identity saludables; setup correcto. Compose informó
eliminación de cinco contenedores, cuatro volúmenes y la red aislada, sin errores
observados en el resultado compartido. Sin Docker desde OpenCode.

Esta evidencia cierra 5.1, 8.1 y 10.2: **14/14 tareas completas**. Las **1117 pruebas
offline** permanecen separadas de los veinte casos reales. Las referencias previas
a tareas abiertas describen las etapas anteriores a esta corrida satisfactoria.
Sin cambios de estructura ni revisiones Alembic en el diff B7. R-01 (negativos
reales del coordinador) y R-04 (errores dobles en finally) de B6 siguen pendientes
independientes; no se presentan como resueltos por esta batería.

Informe previo al commit e inventario completo:
`services/identity-service/docs/b7-precommit-review.md`. El change queda completo
en tareas, sin archivar ni sincronizar, a la espera de revisión y autorización
explícita de staging/COMMIT/PUSH.

## Workflow follow-up

- La solicitud posterior al BUILD Contract First autorizó la implementación funcional; la tercera integración real satisfactoria aportada por el usuario respalda el cierre de validación. El trabajo actual termina en revisión y propuesta de commit, sin ejecutarlo.
- Publicación del commit B6, reconciliaciones adicionales o archivo/sincronización OpenSpec requieren instrucciones separadas; no son efectos secundarios de B7.
