# Etapa 7 - Integración Event Service (B1, Ubuntu/SSH)

Esta carpeta/compose **no modifica** `compose.yaml` raíz ni infraestructura compartida.

## Objetivo
Validar integración real de **Event Service API + worker + PostgreSQL descartable + RabbitMQ existente** (modo B1) en servidor Ubuntu.

## Seguridad / restricciones
- **NO** usar base `ticketera` persistente ni volúmenes `postgres_data/rabbitmq_data`.
- **NO** modificar Identity/Sales, contratos compartidos, ni `compose.yaml` raíz.
- **NO** detener/reiniciar RabbitMQ existente.
- **NO** crear colas definitivas de Sales. Solo exchange/colas temporales `es7.integration.*`.
- Credenciales solo de integración/prueba; no commitear `.env.integration`.

## Infra verificada (Ubuntu)
- RabbitMQ: contenedor `ticketera-rabbitmq`, red Docker `ticketera_default`, hostname interno `rabbitmq`, puerto AMQP `5672`.
- La integración se conecta a RabbitMQ por la red externa `ticketera_default` (no `host.docker.internal`).

## Archivos
- `../docker-compose.integration.yml`: compose aditivo aislado (`project: ticketera-es7`).
- `../Dockerfile`, `../.dockerignore`: imagen Event Service.
- `../env.integration.example`: variables de ejemplo.
- `jwks-mock/`: JWKS + emisión de tokens de prueba (RS256, claves efímeras en memoria).
- `sales-mock/`: mock de `GET /internal/v1/events/{eventId}/inventory-readiness` con auth Bearer.
- `../scripts/smoke_integration.py`: smoke E2E (API -> outbox -> worker -> RabbitMQ -> cola temporal).
- `../scripts/check_rabbitmq_topology.py`, `../scripts/verify_outbox.sql`: inspección/consultas.

## Preparación (no ejecutado por el agente)
1. Copiar env:
   ```bash
   cp services/event-service/env.integration.example services/event-service/.env.integration
   ```
2. Ajustar `EVENT_SERVICE_RABBITMQ_URL` y `ES7_RABBITMQ_URL` con credenciales reales del `.env` raíz del servidor (no commitear). Host: `rabbitmq`.
3. Revisar puertos libres en el host: 55432 (pg), 58080 (api), 58081 (jwks), 58082 (sales-mock), o cambiarlos en `.env.integration`.

## Ejecución por SSH en Ubuntu (fase 2, con autorización)

Conectarse por SSH y ubicar el repo en el servidor:

```bash
ssh <usuario>@<servidor-ubuntu>
cd /ruta/al/repo/services/event-service
```

Validar configuración:
```bash
docker compose -f docker-compose.integration.yml --env-file .env.integration config
```

Levantar DB descartable + mocks:
```bash
docker compose -f docker-compose.integration.yml --env-file .env.integration up -d --build postgres-integration jwks-mock sales-mock
```

Aplicar migraciones **solo** a DB descartable de integración:
```bash
docker compose -f docker-compose.integration.yml --env-file .env.integration run --rm event-service-migrate
```

Levantar API y worker:
```bash
docker compose -f docker-compose.integration.yml --env-file .env.integration up -d --build event-service-api event-service-worker
```

Estado/logs:
```bash
docker compose -f docker-compose.integration.yml --env-file .env.integration ps
docker compose -f docker-compose.integration.yml --env-file .env.integration logs --tail=100 event-service-api event-service-worker
```

## Smoke test (fase 2, con autorización)

Ejecutar desde contenedor en la misma red Docker (incluye acceso a `rabbitmq` en `ticketera_default` y a servicios internos `es7_internal`):

```bash
docker compose -f docker-compose.integration.yml --env-file .env.integration run --rm --build smoke-runner
```

Prueba unroutable (espera `FAILED`/retry, no SENT):
```bash
docker compose -f docker-compose.integration.yml --env-file .env.integration run --rm --build smoke-runner python scripts/smoke_integration.py unroutable
```

## Verificación Outbox (DB descartable)
```bash
docker compose -f docker-compose.integration.yml --env-file .env.integration exec postgres-integration \
  psql -U event_integration -d event_service_integration \
  -c "SELECT id,status,attempts,last_error,published_at,aggregate_version FROM events.outbox_messages ORDER BY created_at DESC LIMIT 20;"
```

## Cleanup (solo proyecto efímero)
```bash
docker compose -f docker-compose.integration.yml --env-file .env.integration down -v --remove-orphans
```

Esto elimina solo contenedores/red interna/volumen `ticketera_es7_postgres_data` del proyecto `ticketera-es7`. No toca `postgres_data`, `rabbitmq_data`, `ticketera-postgres`, `ticketera-rabbitmq` ni `ticketera_default`.

## Evidencia a capturar
- salida `docker compose ... ps`
- logs API/worker
- salida JSON de `smoke-runner`
- consulta SQL de outbox
- evidencia de que no se modificó infraestructura compartida (comandos read-only previos)
