# B7 — Informe previo al commit único

## Nota actual de trazabilidad — archivado el 2026-12-08

**Este informe se conserva como registro histórico del inventario B7 aprobado**,
implementado en `9358598e6cbcf3856064e7b16c47db03e3869c89`. Las rutas activas,
estados Git, propuesta de mensaje y lista de 41 archivos que aparecen más abajo
describen aquella revisión; **no son el inventario del futuro COMMIT 2**.

OpenSpec **2.0.0** archivó el change mediante
`openspec archive identity-admin-role-management --yes --json`, sin sync previo:

- Ruta: [openspec/changes/archive/2026-12-08-identity-admin-role-management/](../../../openspec/changes/archive/2026-12-08-identity-admin-role-management/).
- Capacidad principal: [identity-role-administration](../../../openspec/specs/identity-role-administration/spec.md).
- **11 requisitos, 42 escenarios y 14/14 tareas completas**.
- Los cinco artefactos mantienen sus hashes originales; la equivalencia normativa
  con la spec principal es exacta. Registro de hashes en b7-administration.md.
- Validación estricta de spec correcta y validación de archivados **1 passed,
  0 failed**; B7 ya no figura entre los changes activos.

El cierre posterior de los pendientes B6 R-01/R-04 está realizado en el COMMIT 1
local `fd3d75c565ebf361c30136541056bac98d98f404`. No se reescriben aquí sus estados
históricos ni las evidencias originales; el estado vigente se consulta en
b6-coordinator-review.md. Este BUILD B conserva ese HEAD e índice vacío, sin PUSH.
El COMMIT 2 documental se propondrá como
`docs(identity): consolidar y archivar especificacion de roles B7` y todavía no
se ejecutó. No se agregaron cambios funcionales ni se repitió la integración real.

## Estado final y autorización

Registro: 2026-12-08. Change `identity-admin-role-management`, schema `spec-driven`:
**14/14 tareas completas**, estado apply `all_done`. Se cierran en esta pasada
**5.1**, **8.1** y **10.2** con la tercera integración real aportada por el usuario.
El change permanece en su ubicación activa, sin archivo ni sincronización de specs.
La implementación y validación quedan listas para revisión del commit.

Esta pasada solo modifica documentación y seguimiento. No se agregó funcionalidad,
no se ejecutó Docker desde OpenCode y no se realizó staging, COMMIT ni PUSH.

## Evidencia de validación

| Evidencia | Procedencia | Resultado |
| --- | --- | --- |
| Suite offline completa después de preserve_rowcount | Ejecutada desde OpenCode en la pasada funcional anterior | **1117 passed**, 410,03 s, sin fallos/skips, una advertencia histórica Starlette/httpx |
| Regresiones nuevas de rowcount, cursor, rollback y bootstrap | Incluidas en las 1117 offline | **16 passed**; SQLAlchemy real con SQLite en memoria y cierre sintético, no PostgreSQL |
| Ruff check / formato / pip check | Pasada funcional anterior | Correctos; **100 archivos** conformes; sin dependencias rotas |
| OpenAPI | Pasada funcional anterior | Tipado, 51 referencias resueltas y contratos administrativos equivalentes |
| Tercera integración PostgreSQL/HTTP | Ejecutada por el usuario en Docker Desktop | **20 passed in 34.96s**, cero fallos, cero errores |
| OpenSpec strict y git diff --check | Ejecutados en esta revisión documental | Correctos |
| Compatibilidad del contrato anterior frente a HEAD | Comparación semántica YAML en esta revisión | Cuatro operaciones, seis esquemas y seguridad previa intactos |

La suite offline no se repitió en este cierre documental. Las dos corridas reales
fallidas se conservan en la bitácora y documentos B7 como antecedentes; no sustituyen
ni se suman al resultado final. Los veinte casos reales incluyen diez del baseline
adaptado y diez B7. No se equipara cada escenario offline con una prueba real individual.

### Identificación y estado de la tercera corrida real

- PostgreSQL **17**, Docker Desktop; no se aportó versión menor para esta corrida.
- Imagen Identity: `sha256:690dff4d0f9923d7899e8c605cb0745830afca9ea357800ffeb006cb48539b10`.
- Proyecto descartable: `identity-b6-187aefdfc1e9476b9bfba0b1a660bd14`.
- Prepare, PostgreSQL e Identity saludables; setup finalizó correctamente.
- Docker Compose informó eliminación de **cinco contenedores, cuatro volúmenes
  y la red aislada**. No se observan errores en el resultado compartido.

La evidencia operativa procede del usuario. OpenCode no inspeccionó los recursos
Docker ni reconstruyó la imagen. No se inventan logs o metadatos adicionales.

## Revisión del diff completo y alcance

Se revisaron los cambios respecto de HEAD y el contenido de los archivos nuevos,
incluidos router, casos de uso, CLI, auditoría, política de cuenta, diagnósticos,
fixture y regresiones. Los cambios corresponden al incremento B7 aprobado:

- Tres operaciones administrativas aditivas y DTO UserRoles; doble ADMIN JWT/DB,
  precedencia e invariantes de mínimo rol/ADMIN.
- Lecturas posteriores al bloqueo transaccional común `(71401, 7)` bajo READ
  COMMITTED; INSERT/DELETE de asignación específica, sin reemplazar todos los roles.
- Bootstrap independiente por UUID, sin secretos en argv/fallback; auditoría JSON
  stdout sanitizada y diagnóstico acotado; UNKNOWN ante resultado incierto.
- `preserve_rowcount=True`, conservando el rechazo si el contador no es uno y
  synchronize_session=False de DELETE; mínimo SQLAlchemy 2.0.28.
- Aprovisionamiento limitado dentro de la fixture descartable: DELETE solo en
  user_roles para la aplicación y cuenta bootstrap SELECT/INSERT de roles.
- El único Compose modificado es `services/identity-service/integration/compose.yaml`:
  se añade administration_cases.py al comando de tests, sin servicio nuevo.

No hay cambios en Event Service, Sales Service, Compose raíz, modelos ORM,
migraciones históricas, TokenService ni el change compartido
`etapa-1-core-ticketera`. El único contrato modificado es el YAML Identity aditivo
previamente aprobado; las cuatro operaciones y seis esquemas antiguos permanecen
equivalentes. No se identificaron secretos reales en el contenido revisado; los
ejemplos/tests usan datos sintéticos y los secretos de integración se generan
durante la ejecución, no se versionan.

El YAML contractual, proposal y design conservan redacción de su fase Contract
First (por ejemplo, «propuesta no implementada»). Se preservan esos artefactos
aprobados: tasks.md y los documentos B7 registran la autorización posterior,
implementación y validación final. No se reinterpretan como una ratificación
grupal adicional ni se actualizan contratos por efecto de este cierre.

## Estado Git y propuesta

- Rama: `feature/identity-service`, **ahead 1** respecto de origin.
- HEAD: `cefde945d7f3ba01bbb85b2721200bcbfa8c0368`, commit local B6 previo.
- Índice vacío; **41 archivos previstos**: 18 modificados y 23 nuevos sin seguimiento.
- El commit propuesto agrega B7 sobre ese HEAD; la publicación del commit B6
  previo y cualquier PUSH requieren autorización separada.

Mensaje propuesto, consistente con el historial:

```text
feat(identity): implementar administracion de roles y bootstrap seguro B7
```

### Inventario exacto previsto para el commit

`M`: archivo modificado respecto de HEAD. `N`: archivo nuevo, actualmente sin
seguimiento. Este inventario es una propuesta; no se ejecutó git add.

#### Contrato y OpenSpec (6)

```text
M docs/api/identity-openapi.yaml
N openspec/changes/identity-admin-role-management/.openspec.yaml
N openspec/changes/identity-admin-role-management/design.md
N openspec/changes/identity-admin-role-management/proposal.md
N openspec/changes/identity-admin-role-management/specs/identity-role-administration/spec.md
N openspec/changes/identity-admin-role-management/tasks.md
```

#### Implementación Identity (14)

```text
N services/identity-service/app/api/routes/administration.py
M services/identity-service/app/api/schemas.py
N services/identity-service/app/application/administration.py
M services/identity-service/app/application/errors.py
M services/identity-service/app/application/ports.py
N services/identity-service/app/cli/__init__.py
N services/identity-service/app/cli/bootstrap_admin.py
N services/identity-service/app/infrastructure/audit.py
N services/identity-service/app/infrastructure/db/admin_policy.py
M services/identity-service/app/infrastructure/db/database.py
M services/identity-service/app/infrastructure/db/repository.py
M services/identity-service/app/infrastructure/db/unit_of_work.py
N services/identity-service/app/infrastructure/diagnostics.py
M services/identity-service/app/main.py
```

#### Configuración y dependencias (2)

```text
M services/identity-service/env.example
M services/identity-service/pyproject.toml
```

#### Integración (6)

```text
N services/identity-service/integration/administration_cases.py
M services/identity-service/integration/compose.yaml
M services/identity-service/integration/compose_runtime.py
N services/identity-service/integration/diagnostic_support.py
M services/identity-service/integration/functional_cases.py
N services/identity-service/integration/safe_diagnostics.py
```

#### Pruebas offline (7)

```text
N services/identity-service/tests/infrastructure/test_administration_storage.py
N services/identity-service/tests/infrastructure/test_b7_diagnostics.py
M services/identity-service/tests/infrastructure/test_compose_integration.py
N services/identity-service/tests/infrastructure/test_role_rowcount.py
N services/identity-service/tests/test_administration.py
N services/identity-service/tests/test_bootstrap_cli.py
M services/identity-service/tests/test_stage_a.py
```

#### Documentación (6)

```text
M services/identity-service/README.md
N services/identity-service/docs/b7-administration.md
N services/identity-service/docs/b7-integration-diagnostics.md
N services/identity-service/docs/b7-precommit-review.md
M services/identity-service/docs/bitacora.md
M services/identity-service/docs/development.md
```

## Límites y pendientes residuales

- **B6 R-01:** negativos reales del coordinador, pendiente independiente.
- **B6 R-04:** diagnóstico de errores dobles en finally, pendiente independiente.
  Los 20 passed B7 no resuelven ninguno de los dos.
- Auditoría stdout no durable ni atómica con PostgreSQL; puede perder eventos.
- Tokens previos conservan claims; la doble comprobación vigente protege la
  administración Identity, no impone revocación inmediata en consumidores.
- Las invariantes dependen de escritores que respetan el bloqueo/protocolo;
  operadores SQL privilegiados pueden saltarlas. El bloqueo global serializa
  mutaciones administrativas y no representa una prueba de carga.
- Permisos y custodia de credenciales en un despliegue compartido deben seguir el
  procedimiento operativo existente; esta corrida valida un entorno descartable.
- Subsiste la advertencia histórica Starlette/httpx. No se añade corrección en B7.

**Punto de detención:** revisión del informe e inventario y autorización explícita
para el siguiente paso Git. No ejecutar staging, COMMIT, PUSH, archive ni sync
como consecuencia automática de tener todas las tareas completas.
