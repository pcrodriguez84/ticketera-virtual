# Etapa 7 - Integración Event Service (B1, Ubuntu/SSH)

Esta guía conserva el arnés **ES7 de Event**, anterior a la integración conjunta. Para la entrega de cuatro servicios usar el [runbook de II](../../../integration/etapa-2/README.md). Event sigue siendo autoridad del catálogo; Redis afecta solo al listado público anónimo. La [medición B4](../../../docs/benchmarks/catalog-cache-b4.md) y la [bitácora de integración](../../../docs/bitacora-integracion-etapa-2.md) distinguen las pruebas de caché de los recorridos E2E.

Esta carpeta/compose **no modifica** `compose.yaml` raíz ni infraestructura compartida.

## Objetivo
Validar integración real de **Event Service API + worker + PostgreSQL descartable + RabbitMQ existente** (modo B1) en servidor Ubuntu.

## Seguridad / restricciones
- **NO** usar base `ticketera` persistente ni volúmenes `postgres_data/rabbitmq_data`.
- **NO** modificar Identity/Sales, contratos compartidos, ni `compose.yaml` raíz.
- **NO** detener/reiniciar RabbitMQ existente.
- **NO** crear colas definitivas de Sales. Solo exchange/colas temporales `es7.integration.*`.
- Credenciales solo de integración/prueba; no commitear `.env.integration`.

### P2 — autenticación REST de Event (08/12/2026)

Configurar `EVENT_SERVICE_IDENTITY_BASE_URL`, `EVENT_SERVICE_JWT_JWKS_URL` y
`EVENT_SERVICE_SALES_BASE_URL` con destinos de confianza. Aprovisionar en la API
el `EVENT_SERVICE_INTERNAL_CLIENT_SECRET` propio de `event-service`, coincidente
con el de Identity. En ES7 se comparte únicamente con el emisor simulado.
HTTP solo en red de desarrollo/pruebas aislada; en demo usar HTTPS con
certificado verificable. Configurar también el TLS entrante en el despliegue.

El POST de emisión tiene timeout HTTP separado (3 s por defecto); no es un
presupuesto absoluto para publish. Se verifica el JWT antes de cachearlo en
memoria por proceso: con TTL usual de 120 s se renueva al quedar 30 s. Como
política operativa de Event pendiente de revisión, si al recibirlo no quedan
más de 30 s se devuelve 503, sin reemitir en bucle. Un 401 de Sales solo admite
un replay del GET cuando ya venció el JWT enviado según su `exp` verificado.
Un rechazo tardío no invalida otra generación. El fallo de emisión se informa
como `503 SERVICE_AUTH_UNAVAILABLE`; el rechazo definitivo de Sales como
`503 SALES_UNAVAILABLE`. El GET interno de Event solo autoriza a `sales-service`.
Etapa G y otros harnesses con sujeto genérico necesitan migración en P3/P4.
S51 exige 503 sin JWKS utilizable aunque el GET interno no enumera ese estado
en OpenAPI. ADR-022 sigue pendiente de ratificación grupal.

**Evidencia local:** 82 casos focalizados aprobados (6,84 s); 149 en la suite
completa (7,99 s; 114 de base + 35), cero skips y un aviso Starlette/HTTPX.
PostgreSQL real: base de prueba con nombre único, eliminación y comprobación
en `pg_database` al finalizar. Requiere `EVENT_SERVICE_TEST_ADMIN_DATABASE_URL`
explícita; no hay fallback a la BD de aplicación. Las pruebas de errores y
concurrencia usan dobles; una prueba usa HTTP real en loopback con los mocks
ES7 de emisor/JWKS y readiness. No acredita TLS de despliegue, RabbitMQ real
ni la integración de los tres servicios.

### P4A — configuración y evidencia de Event

Emisión, JWKS y readiness exigen HTTPS de forma predeterminada. Para usar los
dobles ES7 por HTTP se deben configurar **ambos** `EVENT_SERVICE_ENVIRONMENT=test`
y `EVENT_SERVICE_ALLOW_INSECURE_INTERNAL_HTTP=true` (ver `env.integration.example`).
La excepción también funciona en `local`, nunca en `demo`. Usar URLs sin
credenciales, query ni fragmento; un destino inválido falla antes de la llamada.
Los clientes no siguen redirecciones ni usan proxies del entorno y verifican
el certificado y el hostname en HTTPS. No registrar ni volcar la configuración.

Con el venv `/tmp/ticketera-baseline/venvs/event-service`, desde el directorio
del servicio, definir `EVENT_SERVICE_TEST_ADMIN_DATABASE_URL` para una conexión
administrativa de prueba a `postgres` con permiso de crear bases descartables.
La fixture crea una `event_service_test_<uuid>` por sesión y solo migra esa base.

```bash
python -m pytest tests/test_{config,auth_jwt,jwks_cache,identity_token_provider,sales_readiness_http_client,internal_events_api,publish_event_api,publish_outbox_atomicity}.py
python -m pytest
ruff check .
ruff format --check .
python -m pip check
```

Resultado: 109 focalizadas; luego 172 en la suite (149 anteriores + 23), sin
omisiones. Un aviso de deprecación de Starlette/TestClient por HTTPX. Cero bases
`event_service_test_*` al inicio y al final; los finalizadores comprobaron cada
eliminación. Ruff y pip check conformes. El alcance incluye publicación,
readiness y atomicidad de Outbox con PostgreSQL; usa dobles para los pares REST.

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
docker compose -f docker-compose.integration.yml --env-file .env.integration config --quiet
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
