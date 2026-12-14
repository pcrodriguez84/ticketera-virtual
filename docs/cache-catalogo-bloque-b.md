# Caché del catálogo público — Bloque B

Implementación alternativa del bloque B de Etapa II en `feature/cache-catalogo-b`. Redis es opcional: PostgreSQL sigue siendo la fuente autoritativa y el contrato de `GET /v1/events` no cambia.

## Arquitectura

- **Puerto:** `services/event-service/app/application/ports/catalog_cache.py` define lectura, escritura, generación vigente, invalidación y `CatalogCacheError`.
- **Adaptador:** `app/infrastructure/cache/redis_catalog.py` usa redis-py síncrono, JSON del `EventList` existente y validación estricta al leer.
- **Caso de uso:** `app/application/use_cases/events.py` aplica Cache-Aside solo a listados públicos anónimos; el detalle no se cachea.
- **Ciclo de vida:** `app/main.py` abre el cliente al iniciar y lo cierra al terminar. Sin conexión durante el arranque y sin reintentos internos ante fallas.
- **Métricas:** `app/core/catalog_metrics.py` agrega HIT, MISS, bypass, errores, invalidaciones y lecturas al origen por solicitud; se publican en el log HTTP correlacionado.

## Alcance y claves

Solo se considera elegible una solicitud `GET /v1/events` sin cabecera `Authorization` y con `mine=false`. Se excluyen autenticadas, privadas, inválidas y respuestas de error. Las claves son:

- `catalog:v1:generation`: UUID de la generación vigente.
- `catalog:v1:<generation>:<page>:<pageSize>`: página pública serializada.

`page` y `pageSize` se toman ya validados por FastAPI. Por eso omitir parámetros y enviar sus valores por defecto produce la misma clave. El orden del origen se conserva: `starts_at ASC`, luego `created_at ASC`, filtrando `PUBLISHED`.

## TTL, invalidación y fallback

- **TTL:** 30 s por defecto, configurable con `CATALOG_CACHE_TTL_SECONDS`. Se aplica en el mismo `SET`.
- **Invalidación:** al publicar, después del commit de PostgreSQL y su outbox, se reemplaza la generación por un UUID nuevo. Crear o editar borradores no invalida porque no afecta el catálogo.
- **Rollback:** no invalida; una escritura fallida no modifica Redis.
- **Carreras:** cada lector conserva la generación capturada antes de ir al origen. Una página obsoleta puede quedar en la generación anterior, pero las solicitudes nuevas usan la nueva generación.
- **Fallback:** si Redis falla al leer, generar o escribir, se responde desde PostgreSQL. Una falla de Redis no revierte una escritura confirmada. El siguiente comando reintenta cuando Redis vuelve.
- **Limpieza:** nunca se usa `FLUSHALL`/`FLUSHDB`; las páginas antiguas quedan inaccesibles y expiran por TTL.

## Configuración

Variables exactas del servicio:

| Variable | Default | Uso |
|---|---|---|
| `CATALOG_CACHE_ENABLED` | `false` | Habilita la caché opcional |
| `CATALOG_CACHE_HOST` | `catalog-redis` | Host Redis |
| `CATALOG_CACHE_PORT` | `6379` | Puerto Redis |
| `CATALOG_CACHE_TTL_SECONDS` | `30` | TTL de página |
| `CATALOG_CACHE_TIMEOUT_MS` | `100` | Timeout de socket, rango 1–100 |

La caché está deshabilitada por defecto. No comparte cliente, claves ni política con la caché JWT/JWKS.

## Pruebas y resultados

Regresión completa de Event Service ejecutada con PostgreSQL 16.2 y Redis 6.2.14 reales, en bases y sockets temporales aislados:

```sh
cd services/event-service
EVENT_SERVICE_TEST_ADMIN_DATABASE_URL='postgresql+psycopg://USER@127.0.0.1:PORT/postgres' \
  PATH="$PWD/.venv/bin:$PATH" python -m pytest -ra
```

Resultado: **194 aprobadas, 0 fallidas, 0 omitidas**, 1 advertencia de deprecación Starlette/TestClient. Se ejecutaron las pruebas de caché, TTL, invalidación, rollback, concurrencia, caída y recuperación de Redis, y la suite previa de Event Service.

Validaciones de cierre:

- `ruff check .`: aprobado.
- `ruff format --check .`: 87 archivos ya formateados.
- `pip check`: sin dependencias rotas.
- `openspec validate etapa-2-ia-cache --strict`: change válido.
- `git diff --check`: sin errores de espacio.

## Benchmark

Resultados originales sin modificar en `docs/benchmarks/catalog-cache-b4.json` y `docs/benchmarks/catalog-cache-b4.md`. Configuración: 3.000 eventos, 150 páginas de 20, concurrencia 8, 150 solicitudes por corrida y 3 repeticiones por modo, PostgreSQL 16.2 y Redis 6.2.14.

Resumen por modo (450 solicitudes y 0 errores por modo):

| Modo | p95 agrupado ms | Mediana de p95 por corrida ms | req/s mediana | HIT | MISS | Origen |
|---|---:|---:|---:|---:|---:|---:|
| Deshabilitada | 260,19 | 175,45 | 66,39 | 0 | 0 | 450 |
| Fría | 250,51 | 266,90 | 50,58 | 0 | 450 | 450 |
| Caliente | 65,17 | 49,17 | 227,02 | 450 | 0 | 0 |

- Mejora de p95 caliente frente a deshabilitada por **mediana de p95 de corridas: 71,98 %**.
- Mejora por **muestras agrupadas: 74,95 %**.
- Objetivo experimental del 20 %: alcanzado, sin alterar el criterio ni las mediciones.
- Fría: el p95 agrupado mejora 3,72 %, pero la mediana por corrida empeora 52,12 %; cada página paga PostgreSQL + `GET` + `SET` de Redis. No representa el objetivo de reutilización.

## Limitaciones

- La consistencia es eventual: una solicitud iniciada antes de una publicación puede devolver la página previa.
- Si falla la invalidación o el proceso cae después del commit, el TTL acota la obsolescencia a 30 s.
- Si Redis pierde datos, se crea una nueva generación y se rellena desde PostgreSQL.
- El benchmark es local, sintético, con 2 vCPU y 150 muestras por corrida; no es una prueba de estrés ni mide red de producción.
- El overlay Docker no se ejecutó en el Dev Container. La imagen Redis 7.4 propuesta difiere de la 6.2.14 usada en pruebas locales.

## Reproducción

Pruebas y validaciones:

```sh
cd services/event-service
python -m venv .venv
.venv/bin/pip install -e '.[dev]'
EVENT_SERVICE_TEST_ADMIN_DATABASE_URL='postgresql+psycopg://USER@127.0.0.1:PORT/postgres' \
  PATH="$PWD/.venv/bin:$PATH" python -m pytest -ra
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pip check
```

El comando del benchmark y sus instrucciones completas están en `docs/benchmarks/catalog-cache-b4.md`. Requiere una base descartable porque `--reset` reinicia únicamente el dataset de Event.

## Archivos y pendientes de integración

**Propios del bloque:** puerto y adaptador de caché, métricas, pruebas de caché, script y resultados del benchmark, bitácora y este resumen.

**Compartidos modificados de forma acotada:** `services/event-service/pyproject.toml` (dependencia `redis`), `app/core/config.py`, `app/main.py`, `app/api/deps.py`, `app/api/routes/events.py`, `app/application/use_cases/events.py`, `app/core/logging.py`, `app/infrastructure/db/repositories/event_repository.py` y `openspec/changes/etapa-2-ia-cache/tasks.md` (solo tareas B efectivamente cumplidas).

**Pendientes de integración coordinada:**

1. Incorporar Redis y las variables de caché al Compose raíz de integración (`compose.integration.yaml`) junto con los bloques A y C; hoy solo existe el overlay aislado `services/event-service/compose.catalog-cache.yaml`.
2. Acordar en el Compose conjunto la red, el servicio Redis, el namespace y las variables finales; no publicar Redis al host.
3. Ejecutar el smoke integrado A/B/C y la revisión de PR; no se realizó en esta rama.
4. Mantener deshabilitada la caché hasta completar esa revisión y disponer de Redis operativo.
