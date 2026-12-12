# Bitácora de integración de Etapa II

## I1 — Cableado de Assistant (12/12/2026)

Base: `integration/etapa-2`, `1940dba`. Tiempo aproximado: 4 minutos, incluida la corrida focalizada (62,25 s).

- `services/assistant-service/app/bootstrap.py`: con DSN configurado, el arranque registra los siete handlers de C. `recommendation_handler` adapta sus argumentos al recomendador de A. Los dos `prepare_*` reciben lecturas y un `ActionStore` con una conexión de runtime por transacción. Solo la confirmación recibe `SalesWriter`. Los clientes HTTP de herramientas se cierran al apagar la aplicación; la ruta de confirmación comparte el verificador JWT y el middleware de correlación de A.
- `services/assistant-service/app/adapters/history.py`: A y C tenían lecturas HTTP independientes de `/v1/purchases`. El adaptador de ranking delega en `SalesReads.get_my_history` de C; conserva el límite de 20 compras, la comprobación del titular, la deduplicación por evento dentro de cada compra y la degradación ante historial no verificable.
- `services/assistant-service/tests/test_i1_wiring.py`: arranca la aplicación con su lifespan y llama al registro interno. Comprueba que los siete nombres llegan a sus dependencias, que `confirmAction` no es una herramienta, que confirmar sin sesión da 401 con la misma correlación y que la ruta de chat sigue ausente (404).

### Verificación reproducible

Desde `services/assistant-service`, con los prerrequisitos locales de la bitácora A (PG17 con pgvector y snapshot del encoder ya instalado):

```sh
ASSISTANT_TEST_PG_BIN="$PWD/.venv/pgtest/usr/lib/postgresql/17/bin" \
ASSISTANT_MODEL_CACHE_DIR="$PWD/.venv/models" HF_HUB_OFFLINE=1 OMP_NUM_THREADS=2 \
.venv/bin/python -m pytest -q tests/test_i1_wiring.py tests/test_bootstrap.py \
  tests/test_recommendations.py tests/test_c2_tools.py
```

**42 aprobadas, 0 omitidas**, un aviso de deprecación de Starlette/TestClient. Ruff (`check`, `format --check`) conforme en los tres archivos Python tocados. `openspec validate etapa-2-ia-cache --strict` y `git diff --check` conformes.

**Evidencia y límites:** se usaron PostgreSQL 17/pgvector efímero por socket privado, `ActionStore`, índice y encoder CPU offline reales. Por ejemplo, `prepare_purchase` llegó al almacén y devolvió `RESERVATION_NOT_FOUND` para una reserva inexistente. En la nueva prueba Event y Sales están deliberadamente inaccesibles en loopback; en las pruebas de ranking y contratos las respuestas de los orígenes están controladas. Esto verifica conexiones, propagación de errores y contratos internos, no el éxito de una compra o recomendación entre servicios desplegados.

Pendientes: historial y recomendación a través de Identity/Event/Sales reales, confirmación con replay desde Nginx y regresión conjunta. Una vez disponible el entorno aislado de I3, con un cliente autenticado que tenga compras de eventos presentes en el índice, contrastar las dos respuestas sin guardar el JWT ni el historial:

```sh
curl -fsS "$BASE/api/sales/v1/purchases?limit=20" -H "Authorization: Bearer $TOKEN"
curl -fsS "$BASE/api/assistant/v1/assistant/recommendations" \
  -H "Authorization: Bearer $TOKEN" -H 'X-Correlation-ID: i1-real' \
  -H 'Content-Type: application/json' -d '{"query":"música","limit":3}'
```

OpenSpec continúa en **14/19**. A-05, A-06 e I-01/I-02/I-03 siguen abiertas. Sin cambios de contratos, infraestructura ni frontend en I1.

## I2 — Persistencia e infraestructura (12/12/2026)

**Tiempo:** aproximadamente 9 minutos. Se ejecutaron solo pruebas de persistencia y caché; no se repitió la suite de I1.

- `compose.etapa2.yaml`: capa de datos sobre `compose.integration.yaml`. Selecciona PG17 con pgvector, extiende el Redis privado y la configuración de Event del bloque B (TTL 30 s, timeout 100 ms por defecto) sin dependencia de disponibilidad de Redis. `assistant-migrate` usa únicamente el DSN migrador y ejecuta `alembic upgrade head` tras el aprovisionamiento; reutiliza el Alembic/psycopg de la imagen Sales con las migraciones de Assistant montadas en solo lectura. No se cambiaron las tres revisiones ni los servicios de ejecución de Etapa I.
- `integration/etapa-1/database.py` y `services/assistant-service/migrations/provision.sql`: solo al activar el overlay, el job de dominios ejecuta el SQL existente **después de verificar la marca de la corrida**, dentro de la misma transacción, y asigna secretos efímeros a los roles separados. La base B6 revoca `CONNECT` a `PUBLIC`: se añadió un grant solo sobre la base actual a `assistant_migrator` y `assistant_runtime`, sin conceder `TEMP` ni permisos sobre otros esquemas.
- `tests/test_storage_cpu.py` y `tests/test_i2_persistence.py` (Assistant): se endureció la fixture para reproducir esa revocación y se reutilizaron los casos de replay de C sobre **0001 → 0002 → 0003**, en vez de aplicar `0003` sola. **3 aprobadas en 9,54 s**, sin omisiones. Se verificaron `vector` en `public`, el head `0003_private_actions`, denegación de lectura de los tres esquemas vecinos y rechazo a DDL, borrado de propuestas y modificación de cuerpo/clave por runtime. Tras pérdida de respuesta y confirmaciones concurrentes, el oráculo en PostgreSQL de Sales contó **1 reserva, 1 compra y 3 tickets**. Otro caso recuperó una operación desde un nuevo proceso. PostgreSQL, escritura HTTP en Sales y replay fueron reales; la pérdida/corrupción de respuesta, el catálogo y la entrega de claves se controlaron en el arnés de C. No constituye una prueba con Identity/Event desplegados.
- `integration/etapa-2/test-cache.sh` y `services/event-service/tests/test_catalog_cache_invalidation.py`: **13 aprobadas**, sin omisiones. El caso nuevo pasó del catálogo frío al hit (1 lectura al origen en total), detuvo su Redis y obtuvo la misma página desde PostgreSQL (2 lecturas al origen en total). Se usaron PG17 y Redis **6.2.14** reales, privados por socket Unix. Los casos de B también cubrieron TTL, invalidación tras commit, rollback, bypass y recuperación; algunos usan repositorio o disponibilidad Sales controlados. En el primer intento Alembic rechazó una URL con el socket escapado (`%2F`); el script usa ahora `PGHOST` privado y se verificó la corrección. Una advertencia conocida Starlette/TestClient en cada grupo.

### Reproducción local

Desde la raíz, con los entornos de desarrollo de Sales y Event instalados, `redis-server` en `PATH` y PG17 con pgvector:

```sh
export ASSISTANT_TEST_PG_BIN="$PWD/services/assistant-service/.venv/pgtest/usr/lib/postgresql/17/bin"
(cd services/assistant-service && PYTHONPATH="$PWD" \
  ../sales-service/.venv/bin/python -m pytest -q tests/test_i2_persistence.py)
EVENT_PYTHON="$PWD/services/event-service/.venv/bin/python" bash integration/etapa-2/test-cache.sh
```

Los dos comandos crean clústeres temporales; no requieren un DSN externo. Para Event, `EVENT_PYTHON` puede apuntar a otro entorno con sus dependencias instaladas. En esta sesión se reutilizó `/tmp/event-service-venv` con redis-py 6.4.0 y el binario de Redis fuera del repositorio.

**Límite:** sin CLI Docker/Compose en este entorno. No se probó la imagen declarada de Redis 7.4, el aprovisionamiento bajo Docker ni el arranque conjunto. Para comprobar la composición en un host autorizado con el archivo efímero de variables de la corrida nueva (incluidos `ASSISTANT_MIGRATOR` y `ASSISTANT_RUNTIME`):

```sh
docker compose --env-file "$RUN_ENV" -f compose.integration.yaml -f compose.etapa2.yaml config -q
```

El arranque con inspección de recursos antes de migrar corresponde a I3. Se conservaron los guards de Etapa I, no se accedió al socket Docker y no se marcaron nuevas tareas de OpenSpec (**14/19**).

## I3 — Compose, Nginx y frontend (12/12/2026)

**Tiempo aproximado: 4 minutos de trabajo local**; no incluye la construcción en Ubuntu. Comprobación inicial: ni `docker` ni `docker-compose` en PATH. No se instaló Docker ni se accedió al daemon.

- `compose.etapa2.yaml`, `integration/etapa-{1,2}/run.sh`, `integration/etapa-1/inspect_run.py`: el lanzador reutiliza preparación, migradores, inspección y diagnóstico de Etapa I, con proyecto y secretos de Etapa II separados. Assistant solo recibe el rol de ejecución, URLs internas de Event/Sales/JWKS y el intervalo de sincronización; arranca después de las APIs y la migración. Solo web publica un puerto loopback. Redis tiene healthcheck propio, sin dependencia de disponibilidad en Event.
- `services/assistant-service/Dockerfile`: sobre la precarga de A se añadió una prueba offline durante el build, como UID de runtime. La imagen debe poder cargar la revisión fija y calcular un vector; el arranque posterior usa las imágenes locales con `--pull never --no-build`.
- `services/web/nginx.conf` y `integration/etapa-2/assistant.nginx.conf`: una inclusión opcional evita que el Nginx de Etapa I necesite resolver el nombre de Assistant. El overlay publica solo recomendaciones y confirmación; no expone herramientas, salud, chat ni internos.
- `services/web/{index.html,assistant.js}`: el envío del formulario de cliente llama a recomendaciones con las preferencias y la sesión actuales. Se explica la dependencia pendiente del RAG; el catálogo conserva reserva/compra y el historial sigue leyendo Sales.

**Pruebas:** `npm test --prefix services/web/tests`: **8/8** aprobadas en 1,47 s, incluido el recorrido original de compra y el envío a `/api/assistant/v1/assistant/recommendations`. Son pruebas jsdom con transporte controlado. **Evidencia real local:** con `HF_HUB_OFFLINE=1`, el encoder de la revisión precargada produjo un vector de **384** dimensiones en CPU. Sintaxis Bash y Python, análisis YAML de ambos archivos Compose, `git diff --check` y OpenSpec estricto conformes. No se repitieron las suites de I1/I2.

**Verificado en el host Ubuntu (evidencia del usuario):** `prepare` y `validate` sin errores; `build` completó **59/59** pasos y **5/5** imágenes en **573,1 s** (Redis 7.4, pgvector 0.8.1 sobre PostgreSQL 17, encoder offline); `up` levantó **18/18** servicios con proyecto aislado y publicación solo en `127.0.0.1:8082`; `check` pasó Nginx, término de migración, healthchecks y límites de rutas. Desde un navegador Windows por túnel SSH se registró e inició sesión `CUSTOMER`, se vio el catálogo, el historial vacío y recomendaciones. No se compartió `run.env`. OpenSpec sigue en **14/19**; I4 continúa.

## I4 — Catálogo demo y validación funcional (12/12/2026)

- `integration/etapa-2/catalogo.json`: 15 eventos variados (rock, clásica de cámara, acústica, electrónica, fútbol, básquet, teatro, comedia e infantil) con sede, ciudad y hora.
- `integration/etapa-2/i4.py`: `demo` crea por API el dueño de eventos, publica el catálogo con zona `GA` de 180 lugares y espera el índice semántico; es idempotente por título. `i4` valida por Nginx con cuentas descartables: consultas semánticas, preferencias explícitas, historiales contrastantes (clásica/acústica frente a fútbol/básquet), reserva→compra→replay idempotente→ticket→detalle y aislamiento de historiales. No toca la cuenta del usuario.
- `integration/etapa-2/check-cache.sh` y acciones `demo`, `i4`, `i4-cache`, `i4-redis-start` en `integration/etapa-1/run.sh`: cache caliente con TTL/hits, fallback idéntico a PostgreSQL con Redis detenido y recuperación; `down` borra secretos y artefactos de I4.
- `integration/etapa-2/README.md`: comandos y recorridos manuales (dos cuentas, preferencias opuestas, compra y efecto en historial, 401/404 en el proxy).

**Evidencia real (host Ubuntu, 12/12/2026):**

- **Catálogo demo:** `demo` publicó los **15** eventos mediante las APIs, con **180** entradas iniciales por evento e informó `PASS índice sincronizado: 15 eventos`. La revisión del modelo fue `e8f8c211226b894fcb81acc59f3b34ba3efd5f42`, fijada en `services/assistant-service/app/adapters/embeddings.py`.
- **i4, primera corrida:** las seis consultas devolvieron el top 3 esperado con señales `["query"]` y avisos `[]`, pero el script falló por comparar títulos con UUID. El recomendador, los embeddings y el ranking funcionaron correctamente; la corrida se detuvo antes de comprar y no alteró stock ni catálogo. Se corrigió solo el script de host (títulos contra títulos), sin tocar el ranking ni relajar criterios.
- **i4, segunda corrida:** `PASS consultas semánticas` (seis consultas, incluida una en inglés), `PASS preferencias explícitas`, `PASS historiales contrastantes modifican el orden` y `PASS reserva, compra, replay, ticket, detalle e historiales aislados`.
- **i4-cache:** TTL observado de **29–30 s**, incremento de hits de **+2**; `PASS catálogo caliente con caché`, `PASS fallback idéntico con Redis detenido` y `PASS Redis recuperado y sirviendo caché`. El hash del catálogo fue idéntico antes, durante y después de la caída.
- **Navegador:** registro e inicio de sesión; catálogo; reserva y compra confirmada de una entrada para *Rock bajo las estrellas*; compra y entrada visibles en **Mis entradas**; recomendaciones en lenguaje natural; influencia efectiva de preferencias e historial; señales, puntuaciones y pesos visibles. La evidencia se conserva sin JWT ni datos privados.

**Limitación observada (mejora futura):** el historial puede prevalecer sobre la intención actual de una consulta. Al pedir actividades para realizar con hijos, el sistema recomendó primero un evento de rock comprado previamente. Queda registrado como oportunidad de **ponderación dinámica de señales**; el ranking no se modifica en este incremento.

**Revisión OpenSpec (19 tareas):** **15/19**. Se marcó solo I-02, respaldada por el recorrido real desde Nginx con cliente autenticado hasta ticket e historial en el navegador, más el aislamiento entre clientes de `i4`. Permanecen abiertas:

- **A-05:** requiere chat/RAG con citas verificadas, timeout de LLM, plantilla sin proveedor y filtrado de datos privados.
- **A-06:** requiere configuración y ejemplos de proveedor real/degradado y trazas sin secretos.
- **I-01:** el arranque y los contratos contra servicios reales están demostrados, pero falta la revisión formal de productores/consumidores sobre los archivos compartidos.
- **I-03:** Redis tiene prueba de caída real; faltan fallos independientes de Sales y LLM, la regresión final de Etapa I y la revisión de PR por bloque.

**Cierre:** este incremento solo actualiza bitácora y casillas de OpenSpec. No se modificó código funcional, no se reconstruyeron imágenes, se conservaron el entorno y los datos de demostración, y no se hicieron commits ni push. El siguiente paso (RAG/LLM) queda fuera de I4.
