# Bitácora del bloque B — Event Service

## B1 · 11/12/2026 · Infraestructura y adaptador Redis

**Objetivo y alcance.** Preparar el almacenamiento opcional de páginas públicas de `GET /v1/events`. El contrato usa `page` (1 por defecto), `pageSize` (20 por defecto, máximo 100) y `mine` (false por defecto). En B1 el endpoint sigue leyendo del origen.

**Implementación.** Dentro de `services/event-service/`, `pyproject.toml` incorpora redis-py 6.x (desde 6.4); `app/application/ports/catalog_cache.py` define lectura, escritura y error independiente del proveedor. `app/infrastructure/cache/redis_catalog.py` almacena JSON del `EventList` existente bajo `catalog:v1:<generation>:<page>:<pageSize>`. Valida el esquema al leer, la paginación contra la clave y el estado `PUBLISHED` de los eventos. `SET` aplica el TTL en la misma operación. Un valor ausente y un error se distinguen para permitir fallback y métricas posteriores.

**Operación.** `app/core/config.py` lee `CATALOG_CACHE_ENABLED` (false), `CATALOG_CACHE_HOST` (catalog-redis), `CATALOG_CACHE_PORT` (6379), `CATALOG_CACHE_TTL_SECONDS` (30) y `CATALOG_CACHE_TIMEOUT_MS` (100; rango 1–100). El timeout es por conexión/operación de socket, no un límite total de la solicitud. `app/main.py` administra un cliente síncrono por proceso para los handlers síncronos: conexión perezosa, sin ping de arranque ni reintentos, cierre al salir del lifespan. Apagada la caché, no se construye el cliente. No comparte estado con JWT/JWKS.

**Integración preparada.** `compose.catalog-cache.yaml` es un overlay opcional del `docker-compose.integration.yml` de Event. En el host de integración se agrega `-f compose.catalog-cache.yaml` después de `-f docker-compose.integration.yml` al comando del runbook ES7. Añade un Redis temporal en red interna exclusiva con la API, sin puertos publicados; la API no depende de su readiness. No se ejecutó Compose en el Dev Container.

**Verificación.** Desde `services/event-service`, con las dependencias `.[dev]` y `redis-server` en `PATH`:

```sh
python -m pytest tests/test_catalog_cache.py tests/test_config.py tests/test_app.py -ra
```

- **33 aprobadas, 0 omitidas, 1 advertencia** de deprecación Starlette/TestClient; duración de pytest: 1,91 s. Ruff y verificación de formato satisfactorios sobre los seis archivos Python tocados.
- Simuladas: timeout de lectura/escritura, rechazo de borrador, construcción y cierre del cliente. Configuración: defaults, variables y límites.
- Real: `test_real_redis` inició Redis **6.2.14** con redis-py **6.4.0**, por socket Unix temporal, sin TCP ni persistencia. Verificó ausencia inicial, ida y vuelta de una página, TTL asignado, separación por generación, rechazo de JSON inválido, borrador y página incorrecta, y error de lectura tras detener el proceso. No utilizó instancias existentes ni PostgreSQL.
- No había `redis-server` instalado en el sistema. Se usó el binario incluido en `redislite==6.2.912183` en un entorno temporal, retirado después; no se incorporó esa dependencia al servicio. El overlay propone Redis 7.4; esa imagen no se ejecutó aquí.

**Tiempo y pendientes.** Aproximadamente 4 minutos. Quedan para B2 la elegibilidad y Cache-Aside en HTTP; para B3, la gestión de generación, invalidación, recuperación y métricas. El TTL observado en B1 es el asignado, no una prueba de expiración temporal. No se marcó ninguna tarea OpenSpec completa por este incremento de infraestructura.

## B2 · 11/12/2026 · Cache-Aside del listado público

**Objetivo y alcance.** Servir `GET /v1/events` desde Redis solo para consultas anónimas validadas con `mine=false`. La presencia de `Authorization`, incluso vacío, excluye la petición. La autenticación, los errores HTTP y el detalle mantienen sus caminos existentes.

**Implementación y decisiones.** `app/api/deps.py` entrega el puerto del lifespan; `app/api/routes/events.py` excluye la cabecera; `app/application/use_cases/events.py` comprueba actor y `mine`. Un HIT devuelve el `EventList`; ante MISS se invoca `list_published` y se guarda el resultado después de construirlo. El repositorio conserva su filtro `PUBLISHED` y su orden por `starts_at`, luego `created_at`, ascendentes. La clave usa los enteros validados para `page` y `pageSize` y no la cadena de consulta. No se guardan cabeceras. Un error de lectura evita un segundo acceso a Redis en esa petición; uno de escritura conserva la respuesta del origen.

`app/application/ports/catalog_cache.py` y `app/infrastructure/cache/redis_catalog.py` incorporan la lectura de la generación compartida: si falta `catalog:v1:generation`, se inicializa con un UUID y `SET NX`. El llenado usa la generación original de la lectura. La rotación tras escrituras queda para B3.

**Pruebas y evidencia.** Desde `services/event-service`, con `redis-server` en `PATH`: `python -m pytest tests/test_catalog_cache_aside.py -ra`. **6 aprobadas, 0 omitidas, 1 advertencia** de deprecación de Starlette/TestClient, en **2,35 s**. Ruff y formato aprobados en los seis archivos Python de B2.

- FastAPI/TestClient y Redis 6.2.14 real en socket Unix temporal: cuerpo idéntico byte a byte en modo apagado, MISS y HIT; una lectura del repositorio con caché apagada, una en frío y ninguna adicional en caliente. Las solicitudes fría y caliente conservaron sus respectivos `X-Correlation-ID`. Se probaron páginas y tamaños distintos, página vacía, orden, total y fallback por JSON corrupto.
- Con dobles: bypass de credenciales y listados privados, rechazo de consulta inválida, exclusión del detalle, fallback por fallas de generación/lectura/escritura y ausencia de llenado ante error del origen. Se contó un repositorio simulado; no se midieron consultas SQL ni rendimiento.

**Tiempo y pendientes.** Aproximadamente 3 minutos. Sin bloqueos. Hasta B3, una escritura puede dejar visible una página anterior hasta su expiración. La regresión final, el benchmark y la actualización de tareas quedan para sus incrementos previstos.

## B3 · 11/12/2026 · TTL, invalidación, tolerancia a fallas y métricas

**Objetivo y alcance.** Mantener PostgreSQL como fuente autoritativa y acotar la ventana de datos obsoletos. La publicación es la única operación existente que incorpora un evento al catálogo público; creación y edición solo afectan borradores, por lo que no invalidan.

**Invalidación y concurrencia.** `publish_event` llama a `cache.invalidate()` únicamente después de que `publish_draft_with_outbox` confirma la transacción que publica el evento y registra su outbox. Si el repositorio lanza una excepción o hace rollback, no se toca Redis. El repositorio construye la respuesta publicada antes del `commit` y ya no hace un `refresh` posterior que pudiera fallar entre la confirmación y la invalidación. `invalidate` reemplaza `catalog:v1:generation` por un UUID nuevo; las páginas antiguas quedan inaccesibles y expiran por su TTL de 30 s, sin `FLUSHALL` ni `FLUSHDB`.

La protección de carreras se apoya en la generación leída antes de consultar PostgreSQL: un lector lento escribe su página solo en la generación que capturó. Si una publicación invalida mientras ese lector trabaja, la página obsoleta puede quedar en la generación anterior, pero las solicitudes siguientes leen la nueva generación. Una solicitud iniciada antes de la publicación todavía puede devolver la página anterior; es consistencia eventual, no aislamiento transaccional del catálogo.

**Fallas y métricas.** `app/core/catalog_metrics.py` agrega `hits`, `misses`, `bypass`, `errors`, `invalidations` y `origin_reads` por solicitud. `app/core/logging.py` los publica en `catalog` junto al log HTTP correlacionado. Una falla de generación o lectura evita otro acceso a Redis en esa solicitud y deriva al repositorio. Una falla de escritura o invalidación no altera una respuesta ni una escritura ya confirmadas. El siguiente comando Redis se reintenta cuando el servidor vuelve; redis-py restablece la conexión, sin reintentos internos durante la falla. Si la invalidación falla, el TTL limita la obsolescencia; una caída de proceso entre commit e invalidación queda sujeta a la misma cota. Si Redis pierde datos, se crea una generación nueva y se rellena desde PostgreSQL.

**Archivos de B3.** `app/core/catalog_metrics.py`; cambios acotados en `app/api/deps.py`, `app/api/routes/events.py`, `app/application/use_cases/events.py`, `app/application/ports/catalog_cache.py`, `app/core/logging.py`, `app/infrastructure/cache/redis_catalog.py` y `app/infrastructure/db/repositories/event_repository.py`; `tests/test_catalog_cache_invalidation.py`.

**Pruebas y evidencia.** Comando:

```sh
EVENT_SERVICE_TEST_ADMIN_DATABASE_URL='postgresql+psycopg://postgres@127.0.0.1:55439/postgres' \
  python -m pytest tests/test_catalog_cache_invalidation.py -ra
```

Resultado real: **6 aprobadas, 0 omitidas, 1 advertencia** de deprecación Starlette/TestClient, en **3,04 s**. Entorno aislado: PostgreSQL **16.2** iniciado en `/tmp` sobre puerto temporal y Redis **6.2.14** por socket Unix temporal, con redis-py **6.4.0**. Ruff y formato aprobados en los ocho archivos Python tocados por B3.

- PostgreSQL real: un listado frío se rellena; publicar rota la generación y el siguiente listado incluye el evento desde el origen. Un fallo forzado de inserción de outbox revierte estado y versión, no crea outbox y deja la generación intacta.
- Redis real: TTL de 1 s verificado con espera de 1,2 s, seguido de MISS y relleno; caída simulada con el catálogo disponible desde PostgreSQL y publicación exitosa sin invalidación; reinicio en el mismo socket, MISS, relleno y HIT posterior.
- Concurrencia: un lector pausado tras obtener la generación guarda su página obsoleta después de la invalidación; la siguiente solicitud usa la generación nueva y devuelve el dato actualizado. Se comprobó además que la página obsoleta permanece aislada en la generación anterior.
- Contadores: HIT, MISS, bypass privado, error de caché y lecturas al origen; log HTTP con `catalog.misses=1`, luego `catalog.hits=1` y `origin_reads=0`. El repositorio y la publicación usados en las pruebas de fallas/concurrencia fueron dobles; PostgreSQL y Redis fueron reales en las pruebas indicadas.

**Tiempo y pendientes.** Aproximadamente 13 minutos, incluida la recuperación tras el corte previo. No hubo cambios en otros servicios. Quedan para B4 el dataset, el benchmark reproducible y los datos crudos; para B5, regresión completa y cierre documental. Las limitaciones de consistencia descritas no se ocultan: invalidación fallida o crash poscommit pueden servir una página previa como máximo durante el TTL.

## B4 · 11/12/2026 · Benchmark reproducible del catálogo

**Implementación.** `services/event-service/scripts/benchmark_catalog.py` aplica migraciones sobre una base descartable, reinicia el dataset de Event, inicia Redis y la API en puertos loopback efímeros y ejecuta tres repeticiones por modo con el mismo conjunto y orden de páginas. Cada modo usa un proceso API nuevo: deshabilitado (`CATALOG_CACHE_ENABLED=false`), frío (namespace `catalog:v1:*` vaciado antes de medir, cada página solicitada una vez) y caliente (las mismas páginas precargadas antes de medir). El calentamiento HTTP y la precarga quedan fuera de la medición. Redis se limpia solo con `SCAN` + `DEL` del namespace; nunca con `FLUSHALL`/`FLUSHDB`. Las métricas de HIT, MISS, bypass, errores y lecturas al origen se extraen de los logs HTTP correlacionados de B3, filtrando por los `X-Correlation-ID` medidos.

**Ejecución real.** Fecha: 11/12/2026. Base PostgreSQL **16.2** aislada en `/tmp` (puerto temporal), Redis **6.2.14** aislado en loopback, Python **3.12.16**, HTTPX **0.29.0**, 2 vCPU y 5,79 GiB. Dataset de **3.000 eventos publicados**, **150 páginas** de 20, **150 solicitudes medidas por corrida**, concurrencia **8**, TTL **30 s**, 3 repeticiones por modo. Comando:

```sh
cd services/event-service
python -m venv .venv && .venv/bin/pip install -e '.[dev]'
export BENCHMARK_DATABASE_URL='postgresql+psycopg://USER:PASSWORD@127.0.0.1:PORT/DB'
PATH="$PWD/.venv/bin:$PATH" python scripts/benchmark_catalog.py \
  --database-url "$BENCHMARK_DATABASE_URL" --reset \
  --events 3000 --page-size 20 --concurrency 8 --repetitions 3
```

**Resultados por modo** (450 solicitudes y 0 errores HTTP por modo):

| Modo | Promedio ms | p50 ms | p95 ms | p95 mediana de corridas ms | req/s mediana | HIT | MISS | Hit ratio | Lecturas origen |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Deshabilitada | 134,61 | 120,14 | 260,19 | 175,45 | 66,39 | 0 | 0 | N/A | 450 |
| Fría | 148,69 | 133,23 | 250,51 | 266,90 | 50,58 | 0 | 450 | 0,00 % | 450 |
| Caliente | 39,12 | 35,88 | 65,17 | 49,17 | 227,02 | 450 | 0 | 100,00 % | 0 |

Cada modo conserva 450 muestras crudas y tres corridas en `docs/benchmarks/catalog-cache-b4.json`; la tabla comparativa completa está en `docs/benchmarks/catalog-cache-b4.md`.

**Objetivo experimental.** La mejora de p95 caliente frente a deshabilitada, calculada como `100 * (1 - mediana(p95 caliente) / mediana(p95 deshabilitada))`, fue **71,98 %**. También usando los p95 agrupados de las 450 muestras la mejora fue **74,95 %**. El objetivo del 20 % se alcanzó sin modificar el criterio. La mejora se explica por evitar la consulta al origen y la creación/descarte de conexión por solicitud; el p95 caliente fue 49,17 ms frente a 175,45 ms de mediana deshabilitada.

La caché fría no mostró mejora estable: su p95 agrupado fue 250,51 ms frente a 260,19 ms deshabilitada, pero la mediana de p95 por corrida empeoró (**-52,12 %**). En un flujo donde cada página se pide una sola vez, el MISS paga la lectura a PostgreSQL más `GET` y `SET` en Redis; la varianza de tres corridas en 2 vCPU amplificó ese costo. No se oculta ni se descarta: el escenario caliente es el que representa el objetivo de reutilización de páginas.

**Limitaciones.** Entorno local loopback, pocos núcleos, dataset sintético y 150 muestras por corrida; no es una prueba de estrés ni representa latencia de red de producción. La primera corrida de cada modo puede estar afectada por cachés de sistema operativo/PostgreSQL; el orden de modos se alternó y se publicaron las tres corridas crudas. La comparación principal usa la mediana de los p95 por corrida, conforme al diseño aprobado.

**Archivos y tiempo.** Nuevos: `services/event-service/scripts/benchmark_catalog.py`, `docs/benchmarks/catalog-cache-b4.json` y `docs/benchmarks/catalog-cache-b4.md`. Sin cambios en servicios ajenos. Tiempo aproximado del incremento: 10 minutos. No se versionaron credenciales, logs temporales ni el entorno virtual. Ruff y formato aprobados para el script.

**Pendientes.** B5: regresión completa de Event Service, validación OpenSpec, actualización de tareas efectivamente cumplidas y cierre documental. La integración A/B/C no se realizó en esta rama.

## B5 · 11/12/2026 · Cierre del bloque B

**Regresión completa.** Se ejecutó toda la suite de Event Service con PostgreSQL **16.2** y Redis **6.2.14** reales, en base y socket temporales aislados. `EVENT_SERVICE_TEST_ADMIN_DATABASE_URL` y `redis-server` en `PATH` permitieron que las pruebas de PostgreSQL y Redis se ejecutaran, sin omisiones por configuración. Resultado: **194 aprobadas, 0 fallidas, 0 omitidas**, 1 advertencia de deprecación Starlette/TestClient, en **12,80 s**. Incluye las pruebas nuevas de puerto/adaptador, Cache-Aside, TTL, invalidación, rollback, concurrencia, fallas y recuperación de Redis.

**Validaciones.** `pip check`: sin dependencias rotas. `ruff check .`: aprobado. `ruff format --check .`: **87 archivos** ya formateados. `openspec validate etapa-2-ia-cache --strict`: **change válido**. `git diff --check`: sin errores. Se marcaron únicamente las tareas B-01 a B-04 en `openspec/changes/etapa-2-ia-cache/tasks.md`; las tareas A, C e integración permanecen abiertas.

**Documentación consolidada.** Se agregó `docs/cache-catalogo-bloque-b.md` con arquitectura, alcance, claves, TTL, invalidación, fallback, configuración, pruebas, benchmark, limitaciones, reproducción y pendientes de integración. Los resultados originales del benchmark se conservan sin cambios en `docs/benchmarks/catalog-cache-b4.json` y `docs/benchmarks/catalog-cache-b4.md`: mejora de p95 caliente frente a deshabilitada de **71,98 % por mediana de corridas** y **74,95 % por muestras agrupadas**.

**Archivos compartidos y pendientes.** Se modificaron de forma acotada `pyproject.toml`, `app/core/config.py`, `app/main.py`, `app/api/deps.py`, `app/api/routes/events.py`, `app/application/use_cases/events.py`, `app/core/logging.py`, `app/infrastructure/db/repositories/event_repository.py` y `tasks.md`. No se modificaron otros servicios ni el Compose raíz. Pendientes: integrar Redis y variables en `compose.integration.yaml` junto con A y C, acordar red/namespace, ejecutar smoke A/B/C y revisar el PR. El overlay `services/event-service/compose.catalog-cache.yaml` no se ejecutó en el Dev Container.

**Tiempo.** Aproximadamente 8 minutos para B5; alrededor de 40 minutos para el bloque B completo. Sin commits, push, merge ni PR. No se archivó el change de Etapa II.
