# Comandos Ubuntu/SSH - Etapa 7 B1

> Ejecutar en servidor Ubuntu por SSH (Docker CLI disponible en host). No ejecutar contra base `ticketera` persistente.
> RabbitMQ existente verificado: `ticketera-rabbitmq`, red `ticketera_default`, hostname `rabbitmq`, AMQP `5672`.

## 1) Conexión e inspección previa (read-only)
```bash
ssh <usuario>@<servidor-ubuntu>
cd /ruta/al/repo

docker ps -a --format "table {{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}"
docker network ls
docker volume ls
docker inspect ticketera-rabbitmq --format "{{json .NetworkSettings.Networks}}"
docker compose ls
```

## 2) Preparar env de integración
```bash
cd /ruta/al/repo/services/event-service
cp env.integration.example .env.integration
# Editar .env.integration: credenciales RabbitMQ existentes (EVENT_SERVICE_RABBITMQ_URL, ES7_RABBITMQ_URL).
```

## 3) Validar compose (sin levantar)
```bash
docker compose -f docker-compose.integration.yml --env-file .env.integration config
```

## 4) Levantar integración descartable
```bash
docker compose -f docker-compose.integration.yml --env-file .env.integration up -d --build postgres-integration jwks-mock sales-mock
docker compose -f docker-compose.integration.yml --env-file .env.integration run --rm event-service-migrate
docker compose -f docker-compose.integration.yml --env-file .env.integration up -d --build event-service-api event-service-worker
docker compose -f docker-compose.integration.yml --env-file .env.integration ps
docker compose -f docker-compose.integration.yml --env-file .env.integration logs --tail=100 event-service-api event-service-worker
```

## 5) Verificar DB descartable (read-only sobre DB efímera)
```bash
docker compose -f docker-compose.integration.yml --env-file .env.integration exec postgres-integration \
  psql -U event_integration -d event_service_integration -c "\dn"
docker compose -f docker-compose.integration.yml --env-file .env.integration exec postgres-integration \
  psql -U event_integration -d event_service_integration -c "\dt events.*"
docker compose -f docker-compose.integration.yml --env-file .env.integration exec postgres-integration \
  psql -U event_integration -d event_service_integration -c "SELECT version_num FROM events.alembic_version;"
```

## 6) Smoke E2E (fase 2, con autorización)
Ejecutar smoke desde contenedor en redes `es7_internal` + `ticketera_default`:
```bash
docker compose -f docker-compose.integration.yml --env-file .env.integration run --rm --build smoke-runner
docker compose -f docker-compose.integration.yml --env-file .env.integration run --rm --build smoke-runner python scripts/smoke_integration.py unroutable
```

## 7) Evidencia Outbox
```bash
docker compose -f docker-compose.integration.yml --env-file .env.integration exec postgres-integration \
  psql -U event_integration -d event_service_integration \
  -c "SELECT id,status,attempts,last_error,published_at,aggregate_version FROM events.outbox_messages ORDER BY created_at DESC LIMIT 20;"
```

## 8) Limpieza SOLO integración efímera
```bash
docker compose -f docker-compose.integration.yml --env-file .env.integration down -v --remove-orphans
```
No afecta `ticketera-postgres`, `ticketera-rabbitmq`, `postgres_data`, `rabbitmq_data`, `ticketera_default`.
