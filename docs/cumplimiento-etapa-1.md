# Matriz de cumplimiento académico — Etapa I

**Fecha de corte documental:** 10/12/2026
**Rama:** `integration/etapa-1`
**Change OpenSpec:** `etapa-1-core-ticketera` (activo, no archivado)

## Criterio de estados

- **Implementado y verificado:** existe respaldo en código/documentación y una prueba identificada para el alcance indicado.
- **Implementado con verificación parcial:** hay evidencia real o focalizada, pero faltan regresión, CI, aprobación o escenarios explícitamente acotados.
- **Pendiente:** no debe considerarse entregado ni completado.

Una casilla OpenSpec, una validación sintáctica o una prueba manual no equivalen por sí solas a aprobación grupal. Los conteos de suites antiguas se conservan como antecedentes, no como regresión final.

## Entregables formales

| Requerimiento | Estado | Archivo de respaldo | Evidencia | Pendiente |
|---|---|---|---|---|
| Etapa I Core: backend, APIs, autenticación, compra y mockups | **Implementado con verificación funcional del camino GENERAL** | `services/identity-service/`, `event-service/`, `sales-service/`, `services/web/` | Recorrido real del 09/12: registro/login, rol organizador, evento, publicación, compra `CONFIRMED`, dos UUID y stock 98/100 | Regresión final y CI; interfaz NUMBERED y administración completa no demostradas |
| OpenSpec: proposal, specs, design, tasks e implement | **Artefactos e implementación presentes; cierre en curso** | `openspec/changes/etapa-1-core-ticketera/{proposal.md,design.md,tasks.md,specs/}` | Cinco capacidades con specs; tareas A/B/C1/C2 y trazabilidad; validación estricta de C3 registrada en tasks/bitácora | Completar bloqueos C3 y revisión grupal |
| OpenSpec: archive | **Pendiente** | `openspec/changes/etapa-1-core-ticketera/` | El change permanece deliberadamente activo; no se ejecutó archive | Archivar solo después de los criterios de esta matriz |
| `CONTRIBUTE.md`: feature branches, tests y CI | **Documentado; CI pendiente de nueva ejecución** | `CONTRIBUTE.md`, `.github/workflows/ci.yml` | Flujo `test` → `feature/*`, PR, Ruff/pytest y workflow matricial; dos E501 corregidos y Ruff Identity conforme | Nueva ejecución verde de GitHub Actions y aplicación/revisión grupal del flujo |
| Changes archivados con specs, design y tasks | **Pendiente** | `openspec/changes/` y artefactos del change activo | Specs/design/tasks existen, pero todavía no hay archivado de este cierre | No marcar como entregado hasta ejecutar archive con aprobación |
| Mockups, APIs funcionales y tests unitarios | **Implementados con evidencia histórica y manual; regresión pendiente** | `services/web/index.html`, `docs/api/*.yaml`, `services/*/tests/` | Frontend funcional vía APIs reales; suites históricas 928/172/288; pruebas posteriores focalizadas | Regresión final actual; no presentar 1388 como corrida actual |
| Bitácora de documentación | **Actualizada; revisión grupal pendiente** | `docs/bitacora-documentacion.md`, `DECISIONES-consolidado.md` | Cronología, fuentes, comandos y separación de evidencia/límites | Incorporar resultados finales y acuerdos posteriores |

## Requisitos técnicos y verificación

| Requerimiento | Estado | Archivo de respaldo | Evidencia | Pendiente |
|---|---|---|---|---|
| Arquitectura de tres microservicios | **Implementado y verificado en integración local real** | `services/`, `compose.integration.yaml`, ADR-005/006/009 | Identity, Event y Sales operativos con PostgreSQL/RabbitMQ en A/B y en el recorrido C2 | Ratificación grupal y regresión final |
| Comunicación REST | **Implementado y verificado** | `docs/api/`; clientes internos Event/Sales; `integration/etapa-1/smoke.py` | Login/JWKS, readiness, consulta interna de Event, catálogo, reserva y compra reales | Regresión/CI final |
| Comunicación RabbitMQ | **Implementado y verificado para publicación/consumo/deduplicación** | Outbox Event, consumidor Sales, `topology.py`, ADR-018/023 | `event.published.v1` real; Inbox/proyección y duplicado sin efectos en corrida A/B | Fallos reales específicos y DLQ real no ejercitados por smoke |
| Autenticación y autorización | **Implementado y verificado en el flujo CUSTOMER/EVENT_OWNER** | Identity JWT/JWKS; verificadores Event/Sales; ADR-012/019/022 | Registro/login, nuevo JWT con `EVENT_OWNER`, permisos de creación/publicación y compra; pruebas automatizadas de claims/roles/emisores | Regresión final, ratificación y TLS de despliegue fuera de integración |
| Roles `ADMIN`, `EVENT_OWNER`, `CUSTOMER` | **Implementados; verificación desigual por rol** | `identity-service`, `event-service`, `sales-service`; specs `authentication`, `event-management`, `ticket-inventory` | CUSTOMER y EVENT_OWNER ejercitados en navegador; roles y permisos tienen pruebas de API/seguridad | Gestión ADMIN completa no demostrada desde frontend; alcance ADMIN sobre inventario ajeno pendiente de ratificación |
| Entradas no numeradas (`GENERAL`) | **Implementado y verificado manual y automatizadamente** | Sales inventario/reservas/compras; `services/web/index.html` | GENERAL 100 → compra de dos → 98/100; replay y dos tickets en smoke | Regresión final |
| Entradas numeradas (`NUMBERED`) | **Implementado en backend con pruebas; sin demo gráfica** | `test_inventory_repository.py`, `test_reservations_api.py`, `test_purchases_api.py`, `test_expiration_worker.py` | Casos de asientos, compra, liberación y `test_concurrent_numbered_seat_has_single_owner` | Sin representación gráfica ni recorrido NUMBERED desde navegador; regresión final |
| Idempotencia de reserva y compra | **Implementado y verificado con pruebas y E2E** | `test_idempotency.py`, `test_reservations_api.py`, `test_purchases_api.py`; `smoke.py` | `Idempotency-Key`, replay de compra sin nuevos efectos y mismos tickets; concurrencia con misma clave | Regresión final de la versión actual |
| Concurrencia y prevención de doble venta | **Implementado y verificado con PostgreSQL temporal; sin prueba de carga** | `test_inventory_concurrency.py`, `test_inventory_reservation_concurrency.py`, `test_reservations_api.py`, `test_purchases_api.py` | `test_concurrent_general_capacity_does_not_oversell`, dueño único de asiento, compra concurrente consume una reserva | Regresión final; stress test fuera de Etapa I |
| Consistencia eventual | **Implementado y verificado en el flujo A/B** | `sales.inbox_messages`, `sales.published_events`, ADR-023 | Persistencia, deduplicación y no retroceso de versión; REST sigue autoritativo | Caída real commit/ACK y otros fallos no demostrados |
| Logging HTTP y medición de tiempos | **Implementado con verificación focalizada** | Middleware de los tres servicios; `event-service/tests/test_http_logging.py`; ADR-015 | Tres pruebas Event aprobadas; logging previo verificado en Identity/Sales; correlación/resultado/duración sin tokens | Regresión final y nueva CI |
| Despliegue independiente | **Implementado para Compose local; no certificado para producción** | Dockerfiles propios, servicios/workers separados en `compose.integration.yaml` | Imágenes Identity/Event/Sales/web y procesos API, Outbox, Expiration y Consumer independientes | No se validó despliegue productivo independiente, TLS externo ni orquestador |
| Pruebas unitarias | **Implementadas; última regresión completa actual pendiente** | `services/*/tests/` y bitácoras por servicio | Histórico: Identity 928, Event 172, Sales 288 (total 1388); evidencias posteriores focalizadas | Ejecutar suites finales y registrar fecha/commit/resultados |
| Pruebas de integración | **Implementadas y ejecutadas en varios niveles** | `integration/etapa-1/`, `services/event-service/integration/`, SALES-B | 71 pruebas SALES-B, integración real A/B, Inbox/deduplicación, E2E REST y compra idempotente; manual C2 | Arranque desde cero con scripts finales y regresión final; DLQ real específica |
| Frontend mínimo académico | **Implementado y verificado para GENERAL** | `services/web/index.html`, `services/web/nginx.conf`, ADR-024 | Recorrido completo del 09/12 con servicios reales | Limitaciones de historial, NUMBERED y ADMIN; no ampliar a Etapas II/III |
| Proxy same-origin, redes y loopback | **Implementado; acceso verificado; inspección final pendiente de ejecución limpia** | `services/web/nginx.conf`, `compose.integration.yaml`, `inspect_run.py` | HTTP 200 y flujo completo tras agregar `frontend` solo a `web`; único puerto 127.0.0.1:8081 | Ejecutar `up` desde cero con el inspector final |
| Reproducibilidad para los tres integrantes | **Procedimiento y scripts preparados; verificación cruzada pendiente** | `README.md`, `CONTRIBUTE.md`, runbook, `run.sh` | Credenciales/RSA efímeras, `WEB_PORT` persistido, recursos por corrida y comandos sin rutas/credenciales personales | Clonar/actualizar `test` tras PR y probar en computadoras de compañeros; Windows/WSL 2/macOS no verificados |
| CI | **Workflow implementado; ejecución final pendiente** | `.github/workflows/ci.yml`, `migration_online.py` | CI detectó dos E501; Ruff format focalizado y Ruff check Identity `All checks passed` | Nueva ejecución GitHub Actions verde |
| DLQ | **Implementada con pruebas focalizadas; validación real específica pendiente** | `test_event_published_consumer.py`, `test_event_consumer_topology.py`, ADR-023 | Rechazo sin requeue, agotamiento de reintentos y topología cubiertos con pruebas; DLQ no ejercitada en smoke real | Inyectar fallo/mensaje en entorno real o registrar aceptación grupal explícita de la limitación |

## Evidencia histórica y posterior (sin sumar como una única corrida)

| Evidencia | Alcance | Interpretación permitida |
|---|---|---|
| Identity: 928 pruebas | Última suite completa individual registrada en su bitácora | Antecedente de Identity, no regresión actual |
| Event: 172 pruebas | Última suite completa individual P4A | Antecedente de Event, no regresión actual |
| Sales: 288 pruebas | Última suite completa individual P3 | Antecedente de Sales, no regresión actual |
| Total histórico: 1388 | Suma de las tres ejecuciones independientes anteriores | No es una suite trilateral ni certifica el HEAD actual |
| SALES-B: 61 puras + 10 PostgreSQL | Contrato, Inbox, proyección, dedupe, versiones, ACK/retry/DLQ | Evidencia posterior focalizada, con bases temporales eliminadas |
| Event logging: 3 pruebas | Resultado/correlación/duración HTTP | Evidencia posterior focalizada |
| Integración Ubuntu A/B | Servicios reales, REST, RabbitMQ, Outbox/Inbox, dedupe, compra/replay/tickets | E2E del flujo ejecutado; no cubre DLQ real ni todos los fallos |
| Navegador 09/12 | C2 GENERAL, Nginx, JWT/rol, evento, compra, UUID, stock e historial mínimo | Validación manual real; no sustituye automatización ni regresión |

## Limitaciones y deuda técnica aceptada o pendiente de decisión

- Frontend mínimo académico; GENERAL sin mapa gráfico de asientos NUMBERED.
- Historial basado en IDs de compras del navegador y recuperación por ID; no compartido entre navegadores.
- Pagos simulados y entorno de integración/datos efímeros.
- Gestión administrativa completa no demostrada desde el frontend.
- Validación real específica de DLQ pendiente, aunque existen pruebas focalizadas.
- Contador de reintentos del consumidor volátil tras crash; DLQ sin replay automático.
- Advertencia de deprecación de Pika `BlockingConnection` y warning histórico Starlette/HTTPX.
- Recuperación de eventos PUBLISHED anteriores a Outbox sin backfill automático.
- TLS real fuera de la integración local no certificado; la excepción HTTP está limitada al entorno de prueba.
- Reproducibilidad en las computadoras de los compañeros y ratificación de decisiones por el grupo todavía pendientes.

## Pendientes imprescindibles antes de archivar

1. **Regresión final:** ejecutar las suites actuales de Identity, Event y Sales y registrar resultados sin reutilizar el total histórico como sustituto.
2. **CI:** obtener una nueva ejecución verde del workflow tras la corrección E501.
3. **Arranque limpio final:** comprobar `prepare → validate → up → smoke` con los scripts finales y la doble red, sin detener previamente la corrida operativa usada como evidencia.
4. **Revisión y ratificación grupal:** revisar diff, contratos, ADR, matriz y alcance ADMIN; decidir explícitamente si DLQ real y reproducción en todos los equipos son bloqueantes o limitaciones aceptadas.
5. **Trazabilidad final:** actualizar C3, esta matriz y la bitácora con las evidencias anteriores; revisar que no haya secretos ni archivos ajenos.
6. Recién entonces ejecutar el archivado OpenSpec y preparar/actualizar el Pull Request de `integration/etapa-1` hacia `test`. No realizar merge unilateral.
