# Bitácora de documentación — Ticketera Virtual

## Propósito y criterio

Registrar la evolución de los entregables documentales y distinguir **implementación**, **verificación** y **aprobación grupal**. Las entradas históricas resumen artefactos versionados y evidencias ya documentadas; no atribuyen ratificación a los tres integrantes ni convierten resultados históricos en una regresión actual.

## Registro cronológico

| Fecha | Hito documental | Archivos de respaldo | Estado / límite registrado |
|---|---|---|---|
| 16–17/11/2026 | Registro inicial de infraestructura, Git, Docker, Dev Container y criterios de decisión. | `DECISIONES-consolidado.md`, ADR-001–004; `README.md` | Infraestructura local; no acredita negocio ni reproducción en otros equipos. |
| 20–22/11/2026 | Consolidación de arquitectura, contratos Contract First, OpenAPI y change OpenSpec; antecedentes Event y pruebas aisladas. | `docs/contracts-etapa-1.md`, `docs/api/`, `docs/events/`; `openspec/changes/etapa-1-core-ticketera/`; ADR-005–020 | Contratos y ADR sujetos a revisión; integración histórica con dobles claramente diferenciada. |
| 24/11–02/12/2026 | Ampliaciones de Identity y Sales: autenticación, inventario, reservas, compras, concurrencia e idempotencia. | `specs/authentication`, `ticket-inventory`, `ticket-purchasing`; `design.md`; bitácoras de servicio | Implementación y evidencia por servicio; ratificación grupal pendiente. |
| 08/12/2026 | P0 de autenticación interna y posterior registro P1–P4A de emisión/consumo JWT interno. | ADR-022; `docs/api/identity-openapi.yaml`; ID.9 e ID-G de OpenSpec; bitácoras Identity/Event/Sales | Se documentan credenciales por servicio, TTL, caché, autorización por emisor y límites TLS. |
| 09/12/2026 | Cierre real de integración A: tres servicios, PostgreSQL, RabbitMQ, workers y smoke REST/Outbox. | ADR-018/020/022; `integration/etapa-1/README.md`; tareas 7.3–7.7 | Evidencia Ubuntu real, sin presentarla como suite trilateral de regresión. |
| 09/12/2026 | Bloque B: consumidor Sales, Inbox, proyección versionada, deduplicación, reintentos y DLQ; integración real A/B. | ADR-023; SALES-B de `proposal.md`, `design.md`, `tasks.md` y `event-publication-integration/spec.md` | 71 pruebas focalizadas y smoke real; DLQ real específica queda pendiente. |
| 09/12/2026 | C1: `CONTRIBUTE.md`, workflow CI, alineación contractual y logging HTTP Event. | `CONTRIBUTE.md`, `.github/workflows/ci.yml`, ADR-015, tareas C1 | Tres pruebas de logging aprobadas; CI aún sin ejecución exitosa registrada en ese corte. |
| 09/12/2026 | C2 inicial: mockup estático convertido a frontend real same-origin y acción `organizer`. | `services/web/index.html`, `services/web/nginx.conf`, `compose.integration.yaml`, `run.sh`, tareas C2 | Controles estáticos iniciales; la evidencia de navegador se registró después por separado. |
| 09/12/2026 | Corrección manual de acceso web: segunda red bridge `frontend` exclusiva de `web` y publicación loopback. | `compose.integration.yaml`; ADR-024; runbook | Solo se recreó `web`, sin reconstruir microservicios ni borrar datos; resultado HTTP 200. |
| 09/12/2026 | Validación funcional C2.4 desde Windows mediante túnel SSH a Ubuntu, puerto 8081. | ADR-024; runbook; tarea C2.4 | Registro/login, rol `EVENT_OWNER`, Fiesta de la Cerveza, GENERAL 100, publicación/catálogo, comprador, compra de dos unidades `CONFIRMED`, dos UUID, stock 98/100 y Mis entradas. Servicios/PostgreSQL/RabbitMQ reales. |
| 09/12/2026 | Corrección de los dos E501 detectados por GitHub Actions en Identity. | `services/identity-service/app/infrastructure/db/migration_online.py`; bitácora C2/ADR-024 | Ruff format focalizado y Ruff check de Identity: `All checks passed`; nueva CI pendiente. |
| 10/12/2026 | Cierre documental, reproducibilidad y compatibilidad estática de la doble red. | `README.md`, `CONTRIBUTE.md`, ADR-024, runbook, `run.sh`, `inspect_run.py`, OpenSpec C2/C3, matriz y esta bitácora | `WEB_PORT` queda persistido por corrida; inspección de ambas redes/puertos. Sin Docker, suites, reinicios, commits, push, PR ni archivado durante este cierre. |

## Evidencias de pruebas y su alcance

- **Suites completas individuales históricas:** Identity 928, Event 172 y Sales 288; suma 1388. Fuentes: `services/identity-service/docs/bitacora.md`, `services/event-service/integration/README.md` y `services/sales-service/docs/p3-autenticacion-interna.md`. No se presentan como regresión final de la versión actual.
- **Evidencias posteriores focalizadas:** 71 pruebas SALES-B (61 puras y 10 con PostgreSQL temporal), 3 de logging HTTP Event y las regresiones específicas documentadas en cada bitácora.
- **Integración E2E real A/B:** consumidor RabbitMQ, Inbox, proyección local, deduplicación por `messageId`, no regresión de versión, compra y replay idempotente, Outbox y tickets. Detalle y salidas en `integration/etapa-1/README.md` y ADR-023.
- **Validación manual C2:** recorrido del navegador descrito en la tabla y ADR-024. Complementa las pruebas automatizadas; no prueba interfaz `NUMBERED`, administración completa, carga, DLQ real ni todos los fallos de infraestructura.

## Validación estática del cierre documental del 10/12/2026

- `openspec validate etapa-1-core-ticketera --strict` → `Change 'etapa-1-core-ticketera' is valid`.
- `git diff --check` → conforme, sin salida. La primera pasada detectó un espacio final en `proposal.md`; se corrigió y la repetición quedó limpia.
- `bash -n integration/etapa-1/run.sh` → conforme, sin salida.
- Parseo con `ast.parse` de `integration/etapa-1/inspect_run.py` mediante Python 3 → conforme, sin salida y sin escribir bytecode.

No se ejecutaron Docker/Compose, contenedores, bases de datos, suites completas, pruebas focalizadas adicionales, Ruff, CI, `run.sh up` ni `run.sh down`. La compatibilidad de red/puerto quedó revisada estáticamente; el arranque limpio final permanece en C3.7.

## Pendientes documentados

1. Ejecutar y registrar la regresión final de Identity, Event y Sales sobre la versión que se integrará.
2. Obtener una nueva ejecución verde de GitHub Actions tras la corrección E501.
3. Probar desde cero los scripts finales, incluida la inspección de `frontend`, y comprobar la reproducción en las computadoras de los compañeros.
4. Ratificar grupalmente contratos y ADR, incluidos los límites aceptados; revisar el PR sin afirmar aprobación anticipada.
5. Mantener abiertas la validación real específica de DLQ, la deuda de Pika `BlockingConnection`, el contador volátil de reintentos y el reprocesamiento manual de DLQ.
6. Archivar el change únicamente después de cumplir los criterios C3; el archivado no forma parte de esta actualización.

La matriz requisito–estado–respaldo–evidencia–pendiente está en [`cumplimiento-etapa-1.md`](cumplimiento-etapa-1.md).
