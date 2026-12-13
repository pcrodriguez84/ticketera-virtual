# Assistant Service · buscador semántico y chatbot RAG

`POST /v1/assistant/recommendations` recibe una consulta, preferencias opcionales y un límite (por defecto 3, máximo 10). Requiere JWT de un `CUSTOMER`. Cada resultado incluye el UUID y título verificados en Event, y el motivo del orden. El recomendador no depende de un LLM.

## Cómo obtiene el ranking

`app/bootstrap.py` conecta la API FastAPI con los puertos de aplicación y los adaptadores de Event, Sales, encoder y pgvector. Assistant usa únicamente el esquema `assistant`. El worker lee el catálogo público por REST al iniciar y después de cada intervalo. Compara el hash del texto para reutilizar embeddings. Verifica ausencias por detalle y publica la generación en una transacción: una página incompleta no puede borrar el índice anterior.

1. Con la consulta, recupera por coseno hasta `max(30, 4 × limit)` candidatos de la revisión activa. El índice usa MiniLM multilingüe en CPU, revisión fija y 384 dimensiones, para comparar texto entre idiomas sin descargar pesos durante la ejecución.
2. Reordena por similitud con la consulta (peso 0,50), las preferencias explícitas (0,25) y el centroide de los eventos públicos de hasta 20 compras propias confirmadas (0,25). Normaliza los pesos sobre las señales presentes y desempata por UUID. El motivo muestra afinidades y pesos efectivos.
3. Verifica candidatos por detalle público y descarta eventos no publicados, pasados o no verificables. Sin generación utilizable responde `503`. Una generación anterior puede servir resultados revalidados con `INDEX_STALE`. Si no hay resultados verificables por fallo de Event, responde `503` o `504`.

Solo Sales recibe el bearer del cliente. Historial vacío no genera aviso; historial inaccesible o de titular incorrecto genera `HISTORY_UNAVAILABLE`. No se persisten tickets, consultas ni perfiles privados. La respuesta incluye `X-Correlation-ID`, `Server-Timing` y `Cache-Control: private, no-store`.

## Configuración y arranque

Desde este directorio, con Python 3.12:

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -e '.[dev]'
export ASSISTANT_MODEL_CACHE_DIR="$PWD/.venv/models"
python scripts/preload_model.py --cache-dir "$ASSISTANT_MODEL_CACHE_DIR"
export HF_HUB_OFFLINE=1
```

En el destino **autorizado** con PostgreSQL 17 y pgvector, el administrador ejecuta una sola vez `psql -X -v ON_ERROR_STOP=1 -1 -f migrations/provision.sql` con su conexión de despliegue y asigna credenciales distintas a los dos roles. El proceso de migración recibe `ASSISTANT_MIGRATION_URL` de `assistant_migrator` y ejecuta `alembic upgrade head`. El proceso web recibe solo `ASSISTANT_DATABASE_URL` de `assistant_runtime`. Ambos DSN son de formato libpq. Inyectar los secretos desde el entorno, sin versionarlos.

| Variables del servicio | Uso / valor por defecto |
|---|---|
| `ASSISTANT_EVENT_BASE_URL`, `ASSISTANT_SALES_BASE_URL` | Orígenes REST de confianza. Ajustar nombres y puertos a la red de despliegue. |
| `ASSISTANT_JWT_JWKS_URL`, `ASSISTANT_JWT_ISSUER`, `ASSISTANT_JWT_USER_AUDIENCE` | Claves de Identity, emisor `ticketera-identity` y audiencia `ticketera-api`. |
| `ASSISTANT_SYNC_INTERVAL_SECONDS`, `ASSISTANT_SYNC_PAGE_SIZE` | 300 s desde el fin del barrido; 50 eventos por página. |
| `ASSISTANT_HTTP_TIMEOUT_SECONDS`, `ASSISTANT_SYNC_BACKOFF_MIN_SECONDS`, `ASSISTANT_SYNC_BACKOFF_MAX_SECONDS` | Timeout de 3 s; reintentos del barrido con espera de 5 a 60 s. |

```sh
uvicorn app.bootstrap:create_app --factory --host 127.0.0.1 --port 8004
# Desde otra terminal con un JWT CUSTOMER en CUSTOMER_TOKEN:
curl -fsS http://127.0.0.1:8004/v1/assistant/recommendations \
  -H "Authorization: Bearer $CUSTOMER_TOKEN" -H 'Content-Type: application/json' \
  -d '{"query":"¿Qué eventos hay?","preferences":["piano"],"limit":3}'
```

**Contenedor:** construir con `docker build -t ticketera-assistant:local .`. En la red de integración acordada, ejecutar primero un contenedor de migración con el DSN de migrador; luego iniciar el runtime con su entorno propio:

```sh
docker run --rm --network "$TICKETERA_NETWORK" -e ASSISTANT_MIGRATION_URL ticketera-assistant:local alembic upgrade head
docker run --rm --network "$TICKETERA_NETWORK" -p 127.0.0.1:8004:8004 \
  -e ASSISTANT_DATABASE_URL -e ASSISTANT_EVENT_BASE_URL -e ASSISTANT_SALES_BASE_URL \
  -e ASSISTANT_JWT_JWKS_URL -e ASSISTANT_JWT_ISSUER -e ASSISTANT_JWT_USER_AUDIENCE ticketera-assistant:local
```

La imagen precarga pesos durante el build y corre sin privilegios. El healthcheck `/health` indica que el proceso responde; la primera sincronización exitosa habilita recomendaciones.

## Pruebas, integración y continuación

Con el entorno anterior, indicar en `ASSISTANT_TEST_PG_BIN` la carpeta `bin/` de PostgreSQL 17 con pgvector instalado. Las fixtures crean y eliminan clústeres privados; no reciben un DSN persistente. Ejecutar `HF_HUB_OFFLINE=1 OMP_NUM_THREADS=2 python -m pytest -q tests`. Sin binarios o pesos se pueden omitir pruebas: el resultado de referencia es **27 aprobadas, sin omisiones**. Tiempos y evidencia en la [bitácora](../../docs/bitacora-bloque-a.md).

## Chat y proveedor

`POST /v1/assistant/chat` acepta, por ejemplo, `{"message":"¿Qué concierto de piano me recomendás?"}`. Comparte catálogo, encoder, índice y recomendador con el buscador. Solo el chat usa el puerto generativo: Gemini recibe hasta tres IDs de eventos y sus títulos públicos acotados. El servidor valida cada cita y construye las tarjetas; historial, disponibilidad, borradores y confirmaciones se resuelven localmente o por los servicios autorizados. Una respuesta con `LLM_UNAVAILABLE` usa la plantilla determinista. Una consulta sin evidencia puede responder sin llamar al modelo. El contrato no anuncia la salud global del proveedor.

`ASSISTANT_LLM_PROVIDER` vale `disabled` por defecto; `gemini` usa `ASSISTANT_LLM_MODEL` (`gemini-3.5-flash-lite`), `ASSISTANT_LLM_TIMEOUT_SECONDS` (8) y `ASSISTANT_LLM_MAX_OUTPUT_TOKENS` (256). En el host se monta un secreto de solo lectura en `ASSISTANT_GEMINI_KEY_FILE`; si se configura esa ruta no se usa ninguna clave alternativa. Sin archivo legible/clave utilizable, el buscador sigue operativo y el chat degrada. `GEMINI_API_KEY` de entorno se admite en desarrollo sin montaje. No poner la clave en `.env`, en argumentos de build ni en el navegador.

**Resultados verificados en Docker (A8/A8.2).** Con `gemini-3.5-flash-lite`, el buscador midió **1518 ms y cero llamadas LLM**; el chat **2536 ms y una llamada**, adaptador **2315,57 ms** y **178/129/307 tokens** entrada/salida/total; recuperó **3 eventos**, verificó **3 citas** y no emitió advertencias. Sin proveedor: buscador **697 ms**, chat **200 ms**, cero llamadas, **3 eventos/3 citas** y `LLM_UNAVAILABLE`. Son mediciones exploratorias y el historial de compras varió entre corridas. Límites: el chat es de un turno y no conserva historial conversacional al cerrar sesión; las operaciones transaccionales requieren comandos estructurados con UUID y código de zona. La persistencia de PostgreSQL, Identity, RabbitMQ y embeddings se validó con `persist-check`/`persist-test` PASS dentro del mismo arranque; falta el reinicio completo de Ubuntu.

Ver [actualización selectiva A8 y comparación real](../../integration/etapa-2/README.md#actualización-a8-sobre-el-despliegue-activo). Las métricas del adaptador registran por correlación resultado, latencia, número de intentos HTTP y tokens si el proveedor los informa. Un intento no acredita generación: la sonda exige `result=ok`, respuesta sin degradación y citas verificadas.
