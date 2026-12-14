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

## A6 — Adaptador LLM (13/12/2026)

Base: `integration/etapa-2`, `2f6a7a3`. Tiempo aproximado: 4 minutos. Archivos bajo `services/assistant-service/`, además de esta bitácora:

- `app/ports/llm.py`: puerto asíncrono con fuentes públicas (ID de evento y título); devuelve texto con métricas opcionales o indisponibilidad con causa. A7 deberá construir las fuentes desde resultados verificados y validar las referencias de salida. El puerto no recibe mensajes brutos, contexto de autenticación, historial ni un ejecutor de herramientas.
- `app/adapters/gemini.py`, `app/infrastructure/config.py` y `app/bootstrap.py`: adaptador HTTPX compuesto como `app.state.llm`. `ASSISTANT_LLM_PROVIDER=disabled` (predeterminado) da indisponibilidad determinista sin red; `gemini` habilita generación con `GEMINI_API_KEY` del entorno. `ASSISTANT_LLM_MODEL=gemini-3.5-flash-lite`, `ASSISTANT_LLM_TIMEOUT_SECONDS=8` (plazo total y timeout HTTP) y `ASSISTANT_LLM_MAX_OUTPUT_TOKENS=256` son los valores iniciales. Origen HTTPS fijo, sin redirecciones ni reintentos; la clave va solo en cabecera. Se distinguen falta de clave, timeout, cuota, error HTTP/transporte y respuesta inválida. Las trazas del adaptador contienen proveedor, modelo, resultado, latencia y correlación.
- **Transporte controlado:** `tests/test_gemini.py`, 18 pruebas aprobadas con `.venv/bin/python -m pytest -q tests/test_gemini.py`. Incluyen contrato HTTP, métricas presentes/ausentes, fallos del proveedor, plazo total, no envío en degradación y comprobación de logs con centinelas ficticios.
- **Proveedor real:** desde el Dev Container, `.venv/bin/python -m scripts.smoke_gemini` (`scripts/smoke_gemini.py`) realizó un POST con un evento ficticio. Gemini devolvió texto con `finishReason=STOP`: **79 tokens de entrada, 42 de salida, 121 totales**. No se conservó el texto ni la credencial. Esta evidencia no prueba conectividad desde el contenedor de ejecución de Assistant.
- **Validaciones:** Ruff check/formato del Python tocado, `git diff --check` y `openspec validate etapa-2-ia-cache --strict` conformes. Sin regresión general ni operaciones sobre Docker o datos.

**Estado de cierre:** A7 integró el puerto con chat, verificación de citas, plantilla `LLM_UNAVAILABLE` y registro local autorizado. A8/A8.2 comprobaron la configuración real y degradada dentro del contenedor con `gemini-3.5-flash-lite`, métricas correlacionadas sin exponer la clave y el fallback `LLM_UNAVAILABLE`. A-06 queda completa; `tasks.md` cierra en 17/19 y mantiene abiertas I-01 e I-03.

## A7 — Chat RAG (13/12/2026)

`POST /v1/assistant/chat` recibe `ChatInput`, verifica el JWT CUSTOMER y devuelve mensaje, tarjetas, warnings y correlación con `Cache-Control: private, no-store` y `Server-Timing`. Ejemplo autenticado: `{"message":"¿Dónde es el concierto de piano?","context":[]}`. El registro local invoca `get_recommendations` (MiniLM, pgvector, ranking y revalidación pública existentes). Para fechas ISO, sede o preguntas de cuándo/dónde, se consulta además el detalle vigente. Los títulos entre comillas se contrastan literalmente; una fecha ISO se compara con el día de inicio informado por Event. Un conjunto vacío o sin coincidencia comprobable se explica sin generar. Las demás sugerencias se identifican como afinidad, sin prometer restricciones exactas ni stock.

**Decisión de privacidad y fundamentación.** Bastan hasta tres IDs públicos y los primeros 160 caracteres de cada título para generar la presentación. Fecha, sede, tarjetas y títulos completos se completan en servidor. Al proveedor se indica el idioma de presentación (español por defecto; detección simple de inglés), sin enviar el mensaje, los turnos del navegador, las razones de personalización ni datos del cliente. Gemini produce una introducción de vocabulario cerrado y citas estructuradas. El servidor comprueba forma, vocabulario y pertenencia de cada cita: ni una referencia válida permite adjuntar texto libre sobre precios o ventas. Si falla esa comprobación, hay timeout, 429 o proveedor desactivado, se muestran las fuentes verificadas con `LLM_UNAVAILABLE`.

**Herramientas.** Historial (`mis compras`), detalle (`evento <UUID>`), disponibilidad (`disponibilidad <UUID>`) y preparación (`reservar <UUID> zona PISTA cantidad 1`, `comprar reserva <UUID>`) pasan por el registro tipado con sujeto y bearer de la petición. Un pedido incompleto requiere más datos. El chat no tiene acceso al ejecutor de confirmaciones. Es de un turno: `context` se valida por contrato, no se usa para resolver identidades, pronombres ni consentimientos. La búsqueda usa hasta 500 caracteres por el contrato de `get_recommendations`; no es una búsqueda exhaustiva de fechas o ciudades.

**Archivos de Assistant Service:** `app/application/chat.py`, `app/api/chat.py`, `app/api/recommendations.py` y `app/bootstrap.py` (caso de uso, endpoint y observabilidad); `app/ports/llm.py` y `app/adapters/gemini.py` (modo de presentación citada); `tests/test_chat.py`, `tests/test_chat_semantic.py` y `scripts/smoke_chat.py` (evidencia). `tests/test_i1_wiring.py` actualiza únicamente la expectativa obsoleta de chat inexistente. Fuera del servicio: esta bitácora y `tasks.md`.

**Pruebas focalizadas: 13 aprobadas**, una advertencia heredada de Starlette/TestClient. Comando desde el servicio: `ASSISTANT_TEST_PG_BIN="$PWD/.venv/pgtest/usr/lib/postgresql/17/bin" ASSISTANT_MODEL_CACHE_DIR="$PWD/.venv/models" HF_HUB_OFFLINE=1 OMP_NUM_THREADS=2 .venv/bin/python -m pytest -q tests/test_chat.py tests/test_chat_semantic.py`.

- 12 casos con JWT RS256, registro y caso de uso reales, catálogo/índice y transporte del proveedor controlados. Se probaron sesión, rol y cuerpos inválidos, dos clientes, proyección pública enviada, rechazo de citas inventadas y afirmaciones libres, restricciones sin evidencia, herramientas, intento de confirmación, timeout, 429, 503 y degradado sin proveedor.
- 1 caso con **MiniLM CPU offline y pgvector reales** en PostgreSQL 17 temporal, JWKS y servicios de lectura de prueba: una consulta en inglés sobre piano clásico recuperó `Concierto de piano clásico` primero y el mensaje degradado citó su ID. Sin acceso a datos de demostración.
- **Gemini real, desde el Dev Container:** `.venv/bin/python -m scripts.smoke_chat`. Dos llamadas a `gemini-3.5-flash-lite` a través del caso de uso con recuperación ficticia. Español: **983 ms, 84/62/146 tokens** (entrada/salida/total); inglés: **1722 ms, 84/49/133 tokens**. Ambas presentaciones pasaron la validación de citas sin fallback. No se almacenaron cuerpos ni claves.

Ruff check y formato, `git diff --check` y validación estricta conformes. **A-05 completa, 16/19 al cerrar A7**: se suma la evidencia del chat a la de recomendaciones ya integrada. A-06 se cerró posteriormente en A8/A8.2 al comprobar la configuración real/degradada en el contenedor; estado final **17/19**. I-01 e I-03 continúan pendientes. Sin regresión general, cambios de frontend ni operaciones sobre el despliegue. Tiempo aproximado: 9 minutos.

## A8 — Frontend dual y preparación del despliegue (13/12/2026)

**Decisión aprobada por Pablo:** dos pestañas independientes sobre el mismo Assistant, MiniLM, índice pgvector y catálogo. El buscador llama solo a recomendaciones y muestra los motivos y señales recibidos. El chat llama a `/chat`, muestra citas, tarjetas, carga, reintento y degradación por respuesta. Cambiar de pestaña conserva ambas vistas en memoria; cambiar de sesión las limpia. Se reutilizan las tarjetas, la confirmación humana y la protección contra respuestas tardías. No hay cambios de ranking, contenido enviado al proveedor ni contrato externo.

**Archivos A8:** `services/web/{index.html,assistant.js,tests/assistant.test.cjs}`; `integration/etapa-2/assistant.nginx.conf` (ruta exacta adicional); `compose.etapa2.yaml`, `compose.etapa2.gemini.yaml`, `services/assistant-service/Dockerfile.a8`, `integration/etapa-1/run.sh`, `integration/etapa-2/{a8.sh,mount_key.py,compare_a8.py}` (actualización incremental y sonda); `services/assistant-service/{app/infrastructure/config.py,app/adapters/gemini.py,tests/test_a8_modes.py}` (secreto montado con precedencia explícita y métricas de intentos/tokens); ambos README de ejecución y esta bitácora.

**Pruebas en Dev Container:** 9 casos de frontend en JSDOM con transporte controlado (`node --test services/web/tests/assistant.test.cjs`), incluidos cambio de pestañas con petición en curso, reintento, texto no confiable, baja de sesión, consentimiento y recorrido original. 3 casos focalizados de backend (`tests/test_a8_modes.py`, una advertencia heredada): el buscador respondió sin invocar el adaptador en los tres escenarios; en chat se observaron 0 intentos con proveedor desactivado, 0 sin montaje disponible y 1 ante 429 de transporte simulado con secreto ficticio montado. No son medidas de producción. Ruff y formato conformes; sintaxis Bash y análisis estático de los tres YAML (red interna, red adicional y secreto exclusivos de Assistant), `git diff --check` y validación estricta OpenSpec conformes.

**Verificado en el host Ubuntu (evidencia del usuario):** con `gemini-3.5-flash-lite`, la sonda habilitada midió buscador **1518 ms con cero llamadas LLM** y chat **2536 ms con una llamada**, adaptador **2315,57 ms**, **178/129/307 tokens** entrada/salida/total; recuperó **3 eventos**, verificó **3 citas** y no emitió advertencias. En modo deshabilitado: buscador **697 ms**, chat **200 ms**, cero llamadas, **3 eventos** y **3 citas**, con `LLM_UNAVAILABLE`. Las latencias son exploratorias y el historial de compras cambió entre ambas corridas; no son un benchmark. La validación manual comparó ambas pestañas con la misma consulta y obtuvo resultados idénticos.

**Recorrido funcional validado:** reserva de dos entradas para «Rock bajo las estrellas», zona GA, mediante propuesta y confirmación humana; la reserva se recuperó tras volver a iniciar sesión. Una compra independiente pasó por propuesta, confirmación humana, quedó `CONFIRMED` y emitió dos entradas. La personalización mediante historial de compras quedó verificada. Límites observados: las operaciones transaccionales requieren comandos estructurados con UUID y código de zona; el historial conversacional no se conserva al cerrar sesión; hubo un cierre y nuevo inicio de sesión durante la prueba cuya causa no se confirmó; el reinicio completo de Ubuntu sigue pendiente. **OpenSpec 17/19:** A-06 completa; I-01 e I-03 siguen abiertas. Sin regresión general ni commits.

## A8.1 — Recuperación tras reinicio y persistencia de configuración (13/12/2026)

**Incidente.** Un reinicio de Ubuntu borró `/dev/shm/ticketera-etapa2-<uid>`, que contenía `run.env` y la marca `owned`. El proyecto Docker quedó detenido con contenedores, redes y volúmenes, pero `run.sh` ya no podía cargar credenciales ni el ID de corrida.

**Hallazgo crítico.** En `compose.integration.yaml`, `PGDATA` y los volúmenes de Identity `admin`, `application`, `testing` y `keys` son `tmpfs`; RabbitMQ también. Los objetos de volumen sobrevivientes no conservan datos: PostgreSQL, claves de Identity, RabbitMQ y datos de demostración se perdieron con el apagado. La corrida existente **no es reanudable con datos intactos**, aunque los secretos de configuración sí se pueden reconstruir desde `Config.Env`. `check-recovery.sh` confirma el caso en modo solo lectura y termina con código 3 sin imprimir el entorno.

**Archivos A8.1:** `integration/etapa-1/config-vault.py` (reescrito como herramienta estándar `backup|restore|recover|forget`, vault en `~/.ticketera-config/<stage>/<run>/`, directorios 0700 y archivos 0600, sin reemplazos ni salida de secretos); `integration/etapa-2/check-recovery.sh` (diagnóstico de montajes `tmpfs`); `integration/etapa-2/test_a8_recovery.py` (18 pruebas puras); `integration/etapa-2/a8.sh` (el guardia de puerto inspecciona `PortBindings` del contenedor web detenido en lugar de `compose port`); `integration/etapa-1/run.sh` (`backup` tras `prepare` y tras crear `owned`, `forget` en `down`, aviso de recuperación); ambos README y esta bitácora.

**Pruebas en Dev Container:** 18 casos aprobados con `services/assistant-service/.venv/bin/python -m pytest -q integration/etapa-2/test_a8_recovery.py`. Cubren validación por etapa (claves, formato, ID, puerto, duplicados), permisos 0700/0600, rechazo de `run.env` público, backup idempotente sin sobrescritura, captura de `owned`, restore tras borrar `/dev/shm` y conflictos, `forget` idempotente, y recuperación desde `Config.Env`: coincidencia exacta, conflicto de valores, contenedor en ejecución o ajeno, falta de Assistant/web y round-trip recover→restore. `ruff check`/formato, `bash -n` de los tres scripts y `git diff --check` conformes; `openspec validate etapa-2-ia-cache --strict` válido. No se ejecutó Docker ni se tocó el despliegue.

**Comandos exactos para el host (solo si los contenedores detenidos siguen existiendo):**

```bash
cd /home/pablo/ticketera
bash integration/etapa-2/check-recovery.sh etapa2-db2f7151adeaf565f19e6ea46930b5ae
python3 integration/etapa-1/config-vault.py recover etapa2 db2f7151adeaf565f19e6ea46930b5ae
python3 integration/etapa-1/config-vault.py restore etapa2 db2f7151adeaf565f19e6ea46930b5ae
bash integration/etapa-2/run.sh a8-build
```

`a8-build` no inicia bases ni jobs. La corrida persistente A8.2 ya validó `prepare`, `up`, `persist-check` y `persist-test` dentro del mismo arranque de Ubuntu, conservando PostgreSQL, Identity, RabbitMQ y embeddings. La recuperación de `run.env` desde el vault tras un reinicio completo sigue pendiente de verificación; por eso A8.1 no cierra una casilla adicional. **No ejecutar `down`** sobre la corrida persistente salvo descarte explícito. **OpenSpec 17/19:** A-06 completa; I-01 e I-03 siguen abiertas. Sin commits.

## A8.2 — Persistencia real entre reinicios del host (13/12/2026)

**Objetivo.** Evitar que un reinicio vuelva a perder PostgreSQL, RabbitMQ y el material de Identity en corridas nuevas, sin reconstruir la imagen grande de Identity ni cambiar lógica de negocio. La corrida efímera y la Etapa I conservan su comportamiento.

**Diseño.** PostgreSQL y RabbitMQ pasan a volúmenes locales `pgdata` y `rabbitmq_data`; sus tmpfs se desplazan a rutas temporales dedicadas mediante `IDENTITY_B6_PGDATA_TMPFS`/`RABBITMQ_TMPFS`, con los valores originales como predeterminados. Identity sigue exigiendo tmpfs (B6), pero `prepare` los repuebla desde `identity_seed`, un volumen normal que guarda credenciales y claves RSA inmutables. La primera subida guarda el seed apenas `prepare` está sano y antes de inicializar la base. Redis no se persiste. La clave de Gemini sigue siendo efímera.

**Archivos A8.2:** `compose.etapa2.persist.yaml` (overlay persistente y seed de Identity); `compose.integration.yaml` y `services/identity-service/integration/compose.yaml` (tmpfs parametrizados); `integration/etapa-2/{inspect_persist.py,persist.sh,persist_probe.py,restore_seed.py,test_a8_persist.py}` (inspector, acciones, sonda, restauración idempotente y pruebas); `integration/etapa-1/config-vault.py` (la marca `persist` se respalda/restaura/olvida junto con `run.env`/`owned`); `integration/etapa-1/run.sh` (detección persistente, acciones `persist-*`, orden de arranque, restauración del vault tras reinicio y bloqueo de `down`); ambos README y esta bitácora.

**Reutilización de imágenes.** `persist-images` exige `ETAPA2_REUSE_RUN_ID` con los tags de la corrida anterior, reetiqueta `etapa1-{identity,event,sales}` y `etapa2-assistant`, construye solo la capa A8 sobre la base local y web, y descarga la infraestructura faltante. No reconstruye Identity. `up` usa `--no-build --pull never`.

**Reanudación.** `persist-stop` refresca `identity_seed` y detiene sin borrar volúmenes. `persist-resume` restaura Identity desde el seed con `restore_seed.py`, arranca `prepare`, PostgreSQL, RabbitMQ esperando su health, Redis, Identity, APIs, Assistant y workers con `--no-deps`, y omite `setup`, migraciones, `grants` y `topology`. Tras un reinicio, si falta `/dev/shm`, `ETAPA2_RUN_ID=<id> ... persist-resume` restaura primero el vault; la persistencia se detecta por `pgdata` o por la marca del vault. Si Gemini estaba habilitado y se perdió `gemini.secret`, Assistant se recrea sin salida externa y se vuelve a habilitar con `a8-enable`; si la clave sigue en tmpfs, se conserva.

**Pruebas en Dev Container:** **55 aprobadas** (`test_a8_persist.py` 35 + `test_a8_recovery.py` 20). Cubren volúmenes temporales frente a persistentes, PGDATA/RabbitMQ fuera de tmpfs, seed de Identity obligatorio, montajes de solo lectura, puertos internos, loopback de web, red interna, red opcional de salida de Assistant, modo creado/detenido, comparación de conteos/JWKS/colas de la sonda, restauración idempotente del seed, orden de reanudación con RabbitMQ antes de los consumidores y rechazo de montajes no autorizados del inspector. `ruff check`, `bash -n` de los scripts, análisis YAML de los cuatro archivos Compose, `git diff --check` y `openspec validate etapa-2-ia-cache --strict` conformes.

**Verificado en el host Ubuntu (evidencia del usuario).** `persist-check` y `persist-test` terminaron PASS: los conteos de tablas, el hash de JWKS y los nombres de colas coincidieron antes y después de `persist-stop`/`persist-resume`; PostgreSQL, Identity, RabbitMQ y embeddings se conservaron. La secuencia ejecutada fue:

```bash
cd /home/pablo/ticketera
export WEB_PORT=8082
export ETAPA2_REUSE_RUN_ID=<id-anterior>
bash integration/etapa-2/run.sh prepare
bash integration/etapa-2/run.sh persist-images
bash integration/etapa-2/run.sh up
bash integration/etapa-2/run.sh persist-check
bash integration/etapa-2/run.sh persist-test
```

**Incidencias corregidas durante la validación:** RabbitMQ faltaba en la reanudación y ahora arranca con espera de health antes de los consumidores; `prepare` fallaba al copiar sobre archivos de solo lectura y ahora usa `restore_seed.py` con `umask 077`, validación de propiedad/tipos/enlaces y verificación; el inspector rechazaba el montaje de solo lectura del script de restauración y ahora permite únicamente esa ruta exacta con origen `integration/etapa-2/restore_seed.py`. El reinicio completo de Ubuntu sigue pendiente: la persistencia se verificó dentro del mismo arranque.

Para el reinicio: `ETAPA2_RUN_ID=<id> bash integration/etapa-2/run.sh persist-resume` con el mismo usuario. `persist-test` detiene y reanuda el entorno y deja el esquema `persist_probe`. **No** usar `down` salvo descarte explícito con `ETAPA2_PERSIST_DISCARD=1`. Límites: los volúmenes son locales, no hay respaldo externo; no borrar `identity_seed` mientras exista `pgdata`; Redis y la clave Gemini no se persisten; no se migra una corrida efímera anterior. **OpenSpec 17/19:** A-06 completa; I-01 e I-03 siguen abiertas. Sin commits, sin operaciones destructivas y sin tocar el despliegue detenido. Tiempo local aproximado: 28 minutos; excluye la ejecución del host.

## Cierre documental A6–A8.2 (13/12/2026)

A6, A7 y A8 quedan documentados con evidencia real del host Ubuntu: Gemini habilitado y deshabilitado, métricas exploratorias, citas verificadas, recorrido manual de ambas pestañas, reserva, compra y personalización. A8.2 validó la persistencia de PostgreSQL, Identity, RabbitMQ y embeddings con `persist-check`/`persist-test` PASS y 55 pruebas focalizadas. A8.1 mantiene pendiente la recuperación de configuración tras un reinicio completo de Ubuntu, igual que la persistencia tras ese reinicio. OpenSpec queda en **17/19**: A-06 completa; I-01 e I-03 siguen abiertas por sus verificaciones específicas. Límites: las operaciones transaccionales requieren comandos estructurados con UUID y código de zona; el historial conversacional no se conserva al cerrar sesión; hubo un cierre y nuevo inicio de sesión durante la prueba con causa no confirmada. Sin cambios funcionales, sin reconstrucción de imágenes, sin repetir pruebas, sin archivar el change y sin commits.

## A9.1 — Interpretación estructurada aislada (13/12/2026)

Reanudación desde `f613eb8` y los archivos locales `app/{domain,ports}/intents.py`. Primero se actualizaron propuesta, diseño, tareas, deltas y contrato OpenAPI (foco público opcional previsto para A9.3); la validación estricta pasó antes de implementar. Las cuatro tareas de A9 aumentan el total a 23. Solo A9.1 se marca completa: **18/23**.

`Gemini.interpret` usa `generateContent` con salida JSON y un solo intento. El puerto recibe únicamente mensaje y correlación local. La proyección sustituye texto libre por marcas posicionales, conserva vocabulario limitado y cantidades cortas junto a unidades, y bloquea mensajes largos o con indicios de credenciales/identificadores. Los fragmentos de título, zona y asientos deben existir en esa proyección y se restituyen solo en Assistant. Los seis campos son obligatorios; se rechazan tipos coercibles, campos extra, referencias incompatibles y llamadas de función. `own_reservation` expresa una referencia, no un criterio de recencia. El intérprete no recibe registro ni cliente de escritura.

**Evidencia local:** desde `services/assistant-service`, `.venv/bin/python -m pytest -q tests/test_chat_intents.py tests/test_gemini.py`: **50 aprobadas en 2,19 s**, con MockTransport. Se inspeccionaron cuerpo, cabeceras, logs, errores, cero llamadas en modo desconectado y ausencia de reintentos. Ruff check/formato conforme en los seis archivos Python de A9.1. `python -m openapi_spec_validator docs/api/assistant-openapi.yaml` y `python docs/api/assistant-tools/verify_contracts.py` conformes (7 intercambios, 13 cuerpos, 5 negativos).

**Límite:** los dobles verifican el contrato, no la precisión lingüística de Gemini real. Palabras fuera del vocabulario llegan enmascaradas; mensajes sensibles pueden requerir reformulación. El chat todavía no llama al intérprete. Unicidad de catálogo/reserva, stock y verificación local de cantidades corresponden a A9.2; enrutamiento excluyente por turno, foco y UI a A9.3. Sin Docker, invocación real, commits ni regresión general. Tiempo de reanudación local aproximado: 4 minutos.

## A9.2 — Resolución local (13/12/2026)

`app/application/resolution.py` usa el registro autenticado para listar eventos futuros, preferir título exacto normalizado sobre parcial único, revalidar detalle (también para el ID de foco) y consultar stock antes de resolver una reserva. Devuelve una llamada tipada por el contrato o solicita aclaración; no despacha el borrador ni confirma. Usa cifras/palabras de 1 a 99 contrastadas con el turno, valida butacas explícitas y no escoge entre zonas válidas. Límite del MVP: cinco páginas de cien; un recorrido incompleto o inconsistente no acredita unicidad. Las páginas de Event no son un snapshot.

`app/actions/store.py` consulta recibos HELD del sujeto, con caducidad del recibo según el reloj PostgreSQL; excluye resultados consumidos y compras en envío incierto. Dos coincidencias bastan para aclarar; un título explícito permite restringir por evento. Si persiste el empate, se indica usar la tarjeta de reserva. Se comparte con `held()` el predicado de consumo terminal.

**Evidencia:** desde `services/assistant-service`, `ASSISTANT_TEST_PG_BIN="$PWD/.venv/pgtest/usr/lib/postgresql/17/bin" .venv/bin/python -m pytest -q tests/test_a92_resolution.py`: **16 aprobadas en 12,42 s**, ninguna omitida. Registro real y lecturas de catálogo/stock controladas; consulta de elegibilidad sobre PG17 temporal con dos titulares, reserva vencida, consumida, envío incierto y múltiples reservas. Ruff check/formato de los tres archivos Python, `git diff --check` y OpenSpec estricto conformes. **19/23**. Tiempo aproximado: 4 minutos. El cableado al chat y al navegador queda para A9.3.

## A9.3 — Chat y foco de la pestaña (13/12/2026)

Los comandos y «Mostrame mis entradas» usan el registro sin proveedor. Un pedido con señales de entradas, stock, reserva o compra usa `interpret`; `resolve` recibe el sujeto autenticado y el foco público opcional y el servidor despacha únicamente la lectura o preparación permitida. Un turno general conserva la recuperación y presentación RAG. Si la propia interpretación propone recomendar, se recuperan y verifican las fuentes, pero se usa presentación local para no gastar una segunda llamada. El buscador sigue usando su endpoint independiente.

La web envía solo el foco del último resultado inequívoco, ignora respuestas de una sesión anterior y limpia el foco al salir. Las citas, IDs de recibo y acción siguen en los datos técnicos; las tarjetas conversacionales muestran títulos, zonas, cantidades y entradas sin imprimir UUID. El recibo solo se muestra tras el botón de confirmación. Ante varias zonas se pide repetir la selección completa, por ejemplo «Reservar dos entradas para ese evento zona VIP»: no se persiste un borrador de conversación.

**Evidencia focalizada:** `.venv/bin/python -m pytest -q tests/test_chat.py tests/test_a8_modes.py` en Assistant: **19 aprobadas en 5,34 s** (aviso heredado de Starlette). JWT de prueba, registro y resolutor reales; Gemini, catálogo, stock y elegibilidad controlados. Incluye tres turnos con una llamada cada uno, aclaración sin propuesta, dos titulares, rechazo de confirmación por texto, comandos sin Gemini y recomendación tras clasificar sin segunda generación. `node --test services/web/tests/assistant.test.cjs`: **10 aprobadas** en jsdom con fetch simulado. Ruff check/formato, `git diff --check`, validador OpenAPI, verificador contractual (7 intercambios, 13 cuerpos, 5 negativos) y OpenSpec estricto conformes. **20/23**. Tiempo aproximado: 5 minutos. La precisión con Gemini real y el recorrido desplegado no se midieron en esta sesión.

## A9.4 — Compatibilidad de campos nulos del catálogo (14/12/2026)

**Incidencia real posterior a `b171b92`:** la disponibilidad en lenguaje natural respondió HTTP 503 `TOOL_UNAVAILABLE`, «Resultado no verificable», mientras Gemini y la disponibilidad por UUID funcionaban. El diagnóstico manual comprobó que `GET /v1/events?page=1&pageSize=100` devolvía 200 con 15 eventos, pero `EventPage.model_validate_json` rechazaba la página porque Event enviaba `venue.address: null`. No se repitió el diagnóstico ni se modificó el despliegue.

**Causa y corrección:** Event admite `address` y `description` como `str | None`; Assistant exigía cadena cuando esos campos opcionales estaban presentes con valor nulo. `app/tools/models.py` ahora admite `None` en ambos campos y conserva los máximos de 300 y 5000 caracteres. `docs/api/events-openapi.yaml` declara la misma unión para el detalle/listado y para crear/editar eventos; `assistant-tools/tools.yaml` no requirió cambios porque referencia esos esquemas. Se mantuvo la validación estricta y la proyección cerrada.

**Evidencia local:** nueva regresión del registro real `list_events` con `address: null` y `description: null` explícitos. Desde `services/assistant-service`, `ASSISTANT_TEST_PG_BIN="$PWD/.venv/pgtest/usr/lib/postgresql/17/bin" .venv/bin/python -m pytest -q tests/test_c2_tools.py tests/test_a92_resolution.py`: **44 aprobadas en 11,41 s**, sin omisiones. Ruff check/formato conforme en los dos archivos Python. `python -m openapi_spec_validator docs/api/events-openapi.yaml docs/api/assistant-openapi.yaml` y `python docs/api/assistant-tools/verify_contracts.py` conformes (7 intercambios, 13 cuerpos, 5 negativos).

**Estado y límite:** no se modificaron otros microservicios, Gemini, seguridad, Redis ni persistencia; no se reconstruyó Docker ni se ejecutó regresión general. A9.4 sigue abierta y OpenSpec permanece en **20/23** hasta que el usuario verifique en Docker el recorrido conversacional real de disponibilidad, reserva y compra. Sin commit, push, merge ni archive.

## Cierre documental A9 — validación real parcial (14/12/2026)

**Commits de la entrega:** `b171b92` incorpora intenciones naturales y contexto conversacional; `851f51e` corrige la nulabilidad de `address` y `description` en el contrato del catálogo; `923fd92` permite configurar externamente el modelo Gemini y su timeout mediante Docker Compose.

**Evidencia real en Docker aportada por el usuario:** disponibilidad consultada en lenguaje natural; reserva de dos entradas usando el contexto conversacional; compra completada mediante propuesta y confirmación humana independiente; historial de compras y entradas consultado correctamente; compras conservadas entre redespliegues. Estas pruebas confirman el recorrido principal y la continuidad de los datos sin exponer credenciales ni identificadores privados en esta bitácora.

**Proveedor externo:** `gemini-3.5-flash-lite` presentó fallas intermitentes registradas como `timeout` y `provider_error`. Se cambió la configuración a `gemini-3.1-flash-lite`, manteniendo `ASSISTANT_LLM_TIMEOUT_SECONDS=8`. Con el nuevo modelo, una consulta de disponibilidad fue exitosa y la solicitud de reserva siguiente activó el modo degradado. El fallback ante indisponibilidad del proveedor funcionó: el sistema informó la degradación y conservó las alternativas locales, sin confirmar operaciones automáticamente. La estabilización del proveedor queda diferida como mejora posterior al cierre de la entrega.

**Estado A9.4: parcialmente validada.** Queda pendiente de validación real una compra cuya solicitud se realice íntegramente en lenguaje natural; no se cuenta como exitosa la reserva que activó el modo degradado ni se confunde con la compra ya confirmada mediante su propuesta. También queda pendiente la regresión final de la etapa. La tarea 5.4 permanece sin marcar y OpenSpec conserva **20/23**. No se inicia A10 ni se archiva el change. Esta actualización es exclusivamente documental, sin pruebas de regresión completas ni cambios funcionales.

## Regresión final de Etapa II — `3d31f06` (14/12/2026)

Se ejecutó una sola regresión por componente sobre el commit de entrega. Event y Sales compartieron un clúster PostgreSQL 17 privado por socket Unix, con bases aleatorias creadas, migradas y eliminadas por sus fixtures; Assistant usó clústeres PG17/pgvector temporales y un DSN administrador exclusivo de C3. Redis 7.0.15 se instaló solo en un directorio aislado de pruebas. No se cargó `run.env`, no se accedió al entorno persistente de demostración ni a sus datos, y todos los recursos temporales se detuvieron y eliminaron.

| Componente | Ejecutadas | Aprobadas | Fallidas | Omitidas | Tiempo | Recursos reales y dobles |
|---|---:|---:|---:|---:|---:|---|
| Identity Service | 931 | 931 | 0 | 0 | 99,15 s | PBKDF2, RSA/JWT y API `TestClient`; repositorios/UoW simulados, sin PostgreSQL ni harness B6. |
| Event Service | 195 | 195 | 0 | 0 | 49,53 s | PostgreSQL/Alembic y Redis reales, constraints, Outbox, TTL/caída; Identity, Sales y RabbitMQ controlados. |
| Sales Service | 336 | 336 | 0 | 0 | 65,99 s | PostgreSQL/Alembic y JWT reales, idempotencia y concurrencia; Event/Identity/RabbitMQ controlados y pago simulado. |
| Assistant Service | 150 | 150 | 0 | 0 | 196,42 s | PG17/pgvector, MiniLM CPU offline, migraciones/grants y Sales HTTP real en C3; Gemini y otros orígenes controlados. |
| Frontend | 10 | 10 | 0 | 0 | 6,40 s | jsdom con `fetch` simulado; no hubo navegador gráfico ni servicios desplegados. |
| Configuración/persistencia A8 | 55 | 55 | 0 | 0 | 0,51 s | Pruebas puras de Compose, montajes, redes, loopback y recuperación; no ejecutan Docker. |
| **Total** | **1677** | **1677** | **0** | **0** | — | Las cinco suites funcionales suman **1622**; configuración A8 añade **55**. |

Comandos principales: suites ordinarias `pytest -ra` por servicio, `npm test --prefix services/web/tests` y `pytest -q -ra integration/etapa-2/test_a8_persist.py integration/etapa-2/test_a8_recovery.py`. Los JUnit de las cuatro suites Python confirmaron cero fallos/errores/skips. No se usó xdist ni se repitieron suites para ajustar resultados.

### Calidad, contratos y configuración

- Ruff `check .`: conforme en los cuatro servicios Python. `format --check`: Event (87), Sales (108) y Assistant (62) archivos conformes; Identity tiene **dos archivos de tests con diferencias de formato**, `tests/infrastructure/test_compose_integration.py` y `tests/infrastructure/test_migration_online.py`. Ruff no señaló errores de lint. Corrección mínima propuesta, no aplicada durante el congelamiento: `ruff format` solo sobre esos dos archivos.
- `node --check services/web/assistant.js`: conforme.
- `openapi_spec_validator` sobre Identity, Event, Sales y Assistant: los cuatro documentos OK. `docs/api/assistant-tools/verify_contracts.py`: **7 intercambios, 13 cuerpos y 5 negativos** conformes.
- Los cinco archivos Compose raíz pasaron `yaml.safe_load`; los scripts de integración pasaron `bash -n` y todo el Python de `integration` pasó análisis AST. Las 55 pruebas A8 verificaron volúmenes, redes, publicación loopback, montajes y reanudación. Las 150 de Assistant incluyeron denegación real de lectura sobre esquemas ajenos y de `TEMP`, DDL, borrado y mutación de cuerpo/clave por runtime.
- **Límite:** no hay CLI Docker/Compose ni Nginx en este entorno. No se pudo ejecutar `docker compose config`, renderizar el modelo actual ni repetir arranque/`nginx -t`; YAML/AST no sustituyen esas pruebas. El arranque 18/18, proxy, recorridos reales y persistencia se conservan como evidencia previa del host, no como una nueva ejecución local.

### I-01 e I-03

**I-01 permanece abierta.** Hay integración implementada, contratos estáticos, pruebas de grants/aislamiento y evidencia real previa de arranque y recorridos. Falta la revisión formal de productores/consumidores sobre Compose, Nginx, variables, grants y contratos compartidos; en esta sesión tampoco se revalidó el modelo Compose o arranque actual. No se marca.

**I-03 permanece abierta.** La regresión local actual queda verde; la caída de Redis tiene evidencia real y los fallos LLM/fallback están documentados y cubiertos localmente. Sigue faltando una prueba desplegada que aísle Sales independientemente, además de la revisión de PR de cada bloque hacia `test`. No se marca.

**A9.4 continúa parcialmente validada y sin marcar.** La regresión final local ya queda acreditada por esta corrida, pero la compra solicitada íntegramente en lenguaje natural sigue pendiente de validación real. OpenSpec permanece en **20/23**.

### CI de Event Service

El run público `49194639488` corresponde a `3d31f06` y su job Event `151337611693` figura fallido; el run anterior `49006031356` presenta el mismo patrón. No hay artefactos publicados, `gh` no está instalado y los logs públicos responden 403/requieren autenticación. **No están disponibles los logs necesarios para atribuir una causa exacta.** El workflow no instala Redis y rechaza cualquier skip JUnit, mientras varias pruebas de caché lo requieren: es una hipótesis compatible, no un diagnóstico probado. La suite Event local pasó **195/195 sin skips** al proporcionar Redis aislado. Si los logs confirman skips por ausencia de Redis, la corrección mínima propuesta es instalar/iniciar `redis-server` en el job Event antes de pytest; no se modificó CI.

Cierre: sin cambios funcionales, A10, estabilización de Gemini, Docker, commits, push, merge ni archive. Solo se documentaron esta regresión y sus límites.

## Correcciones menores de cierre — CI y formato (14/12/2026)

**CI Event, causa confirmada por el usuario mediante logs:** el run `49194639488`, job `151337611693`, terminó con **186 aprobadas y 9 omitidas**. Las nueve omisiones se debieron a la ausencia de `redis-server`; el workflow rechazó esas omisiones y finalizó con código 1. Esto sustituye la hipótesis registrada antes de obtener los logs. La regresión local con Redis aislado había aprobado **195/195 sin omisiones**.

`.github/workflows/ci.yml` incorpora un paso condicionado exclusivamente a `event-service` que instala `redis-server` con `apt-get` antes de `Tests`. No se deshabilitó el control de omisiones ni se modificaron las pruebas: estas conservan sus instancias Redis aisladas mediante sockets Unix. **La validación remota queda pendiente de la siguiente ejecución de GitHub Actions**; no se declara corregido el job hasta obtener ese resultado.

**Formato Identity:** se aplicó `ruff format` únicamente a `tests/infrastructure/test_compose_integration.py` y `tests/infrastructure/test_migration_online.py`, sin cambios de lógica funcional.

**Validación local acotada:** `.github/workflows/ci.yml` pasó `yaml.safe_load`; Ruff `check` y `format --check` sobre los dos archivos Identity conformes (**2 files already formatted**); `git diff --check` conforme. No se repitió la regresión de 1677 pruebas, no se ejecutó Docker y no hubo cambios en Gemini, A10, commits, push, merge ni archive.

### Evidencia posterior al arreglo: CI y despliegue de entrega

El [run 49202064219 · CI #26](https://github.com/pcrodriguez84/ticketera-virtual/actions/runs/49202064219) de `integration/etapa-2`, commit `532a945`, finalizó con `success`. Se contrastaron los metadatos públicos: inicio 02:58:33 UTC, actualización final 02:59:38 UTC (65 s) y los tres jobs exitosos. El equipo reporta 931 aprobadas en Identity, 195 en Event y 336 en Sales: **1462, cero fallos y cero omisiones**. La consulta de metadatos no es un nuevo cómputo desde JUnit. Este resultado cierra el incidente de las nueve omisiones del runner Event; las 1677 locales y las 1462 remotas no se suman.

En Ubuntu el equipo ejecutó `bash integration/etapa-2/run.sh check` y obtuvo `PASS nginx, migration, health and Assistant route boundaries`. Configuración activa observada: proveedor Gemini, `gemini-3.1-flash-lite`, timeout de 8 s. Acredita salud, migración, Nginx y fronteras de ruta en esa corrida; no es una prueba de compra ni un indicador de disponibilidad continua del proveedor. Se mantienen los límites de I-01, I-03 y A9.4.
