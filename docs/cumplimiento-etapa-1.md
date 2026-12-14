# Matriz de cumplimiento académico — Etapa I

**Corte documental:** 10/12/2026 · **Rama:** `integration/etapa-1` · **Change OpenSpec:** `etapa-1-core-ticketera` (activo).

El núcleo de Etapa I quedó verificado en dos niveles: la regresión por servicio en CI y el flujo de publicación y compra entre servicios reales en Ubuntu. La demostración previa en navegador aporta evidencia adicional de la experiencia del comprador.

## Regresión por servicio

El [workflow](../.github/workflows/ci.yml) completó la [corrida de GitHub Actions 48453368109](https://github.com/pcrodriguez84/ticketera-virtual/actions/runs/48453368109) sobre `180c2e7` en **45 segundos**.

| Servicio | Pruebas aprobadas | Ruff |
|---|---:|---|
| Identity Service | 931 | Aprobado |
| Event Service | 175 | Aprobado |
| Sales Service | 334 | Aprobado |
| **Total** | **1440** | **3 de 3** |

**0 fallidas y 0 omitidas.** Las 1388 pruebas consignadas anteriormente procedían de suites individuales históricas; no se suman a este resultado.

## Validación integrada en Ubuntu con Docker Compose

**Última corrida:** `etapa1-daab106afa199e837edc82cd44a8c314` · **Compra validada:** `fc888bb3-ed43-434c-acb8-088338e12de7`.

| Requisito | Resultado observado | Respaldo técnico |
|---|---|---|
| Despliegue y aislamiento B6 | Se construyeron las cuatro imágenes (Identity, Event, Sales y web). Solo el frontend publicó un puerto, en `127.0.0.1:8081`. PostgreSQL y RabbitMQ quedaron operativos, con migraciones y permisos independientes por dominio. | [Compose](../compose.integration.yaml), [inspector](../integration/etapa-1/inspect_run.py) |
| Identidad y autorización REST | Registro de clientes y autorización de organizadores con JWT reales y verificación mediante JWKS. | [OpenAPI Identity](api/identity-openapi.yaml) |
| Inventario y publicación | Se comprobó que el evento no estaba listo para publicar antes de crear inventario y que sí lo estaba después. El organizador pudo publicarlo. | [OpenAPI Event](api/events-openapi.yaml), [contratos internos](contracts-etapa-1.md) |
| Entrega asíncrona | El Outbox enrutó `event.published.v1` mediante RabbitMQ real. Sales persistió el mensaje y su proyección; el duplicado no repitió los efectos. | [Esquema del mensaje](events/event.published.v1.schema.json), ADR-018 y ADR-023 en [Decisiones](../DECISIONES-consolidado.md) |
| Venta e idempotencia | La reserva y el pago simulado produjeron dos tickets persistidos. Repetir la compra con la misma clave devolvió el resultado previo sin emitir tickets adicionales. | [OpenAPI Sales](api/sales-openapi.yaml), [smoke integrado](../integration/etapa-1/smoke.py) |

**Incidencia de arranque limpio.** El inspector rechazó `prepare` con `unexpected networks for prepare`: esperaba un mapa de redes vacío, aunque Docker también representa `network_mode: none` mediante la única clave `none`. El inspector corregido acepta ambas representaciones solo para `prepare`. B6 sigue exigiendo `HostConfig.NetworkMode == "none"` y cualquier red adicional provoca rechazo. Los demás contenedores conservan sus restricciones de aislamiento. La corrección corresponde al árbol de trabajo usado en integración; la CI citada arriba identifica únicamente el commit `180c2e7`.

**Reproducción:** seguir el [runbook de Ubuntu](../integration/etapa-1/README.md) desde la raíz del repositorio: fijar `WEB_PORT=8081` y ejecutar `bash integration/etapa-1/run.sh` con `prepare`, `validate`, `up` y `smoke`, en ese orden. Cada ejecución genera sus propios identificadores y credenciales. Conservar la evidencia antes de `down`, que elimina los recursos y datos de esa corrida.

## Otros entregables y límites de la evidencia

| Entregable | Evidencia y alcance |
|---|---|
| Frontend académico y roles | La demo manual C2 recorrió `GENERAL` como `CUSTOMER` y `EVENT_OWNER`: compra confirmada, dos UUID distintos y stock de 100 a 98. El historial usa IDs locales al navegador. No se demostró una interfaz gráfica `NUMBERED` ni administración completa como `ADMIN`. |
| Concurrencia e inventario numerado | Las [pruebas de Sales](../services/sales-service/tests/) cubren dueño único de asiento, capacidad y compras concurrentes. No son una prueba de carga. |
| Observabilidad | Los middlewares HTTP registran correlación, resultado y duración; `services/event-service/tests/test_http_logging.py` cubre el comportamiento de Event. Los 45 segundos de CI no miden latencia de negocio. |
| Fallos y despliegue | El smoke no ejercitó DLQ real ni caída entre commit y ACK. Persisten el contador de reintentos volátil, la ausencia de replay automático de DLQ y de backfill de eventos anteriores al Outbox. El entorno local no certifica TLS externo ni operación productiva. |
| Especificación, decisiones y proceso | [Propuesta](../openspec/changes/archive/2026-12-14-etapa-1-core-ticketera/proposal.md), [diseño](../openspec/changes/archive/2026-12-14-etapa-1-core-ticketera/design.md), [cinco capacidades](../openspec/changes/archive/2026-12-14-etapa-1-core-ticketera/specs/), [tareas](../openspec/changes/archive/2026-12-14-etapa-1-core-ticketera/tasks.md), [decisiones](../DECISIONES-consolidado.md), [flujo de contribución](../CONTRIBUTE.md) y [bitácora](bitacora-documentacion.md). |

**Antes del archivado:** quedan la reproducción en equipos de compañeros, la revisión grupal de contratos, ADR y alcance de `ADMIN`, y la decisión sobre la validación real de DLQ. Después de este corte, Git registra los merges de los PR #4 (`1c8ba4a`, hacia `test`) y #5 (`b015970`, hacia `main`); por sí solos no acreditan esas aprobaciones. El historial local del navegador descrito arriba fue sustituido en II por el historial propio de Sales.
