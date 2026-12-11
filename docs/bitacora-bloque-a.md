# Bitácora del bloque A

## A1 — estructura y arquitectura (punto de control)

Rama `feature/assistant-service`, base y HEAD `42bf450`. Cambios locales sin commit: este archivo y `services/assistant-service/`. Sin cambios a contratos ni archivos compartidos.

- `app/bootstrap.py`: `create_app` es el punto único de composición. `app/api/health.py` publica `GET /health` como liveness del proceso fuera del OpenAPI de negocio. Su 200 no indica que haya índice listo.
- `app/domain` define la coincidencia semántica; `app/ports` declara encoder e índice. `app/application/recommendations` y `app/adapters` quedan preparados para los casos de uso y adaptadores siguientes. No hay implementaciones ficticias.
- `app/infrastructure/config.py` valida `ASSISTANT_SYNC_INTERVAL_SECONDS` (300), `ASSISTANT_SYNC_PAGE_SIZE` (50) y `ASSISTANT_HTTP_TIMEOUT_SECONDS` (3) al crear la aplicación. A1 no inicia el barrido.
- `pyproject.toml`: Python 3.12 y dependencias locales instalables. No requiere BD, pesos, LLM ni servicios B/C para iniciar.
- Evidencia: 2 pruebas focalizadas en `tests/test_bootstrap.py` aprobadas (TestClient en proceso; configuración inválida rechazada). Una advertencia de deprecación Starlette/HTTPX. En proceso Uvicorn real sobre loopback, `GET /health` respondió `200 {"status":"ok"}`; servidor detenido. Ruff check y formato conformes; `pip check` sin conflictos. Sin dobles de catálogo, integración externa ni acceso a BD.

### Reproducir desde la raíz del repo

```sh
cd services/assistant-service
python3.12 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pytest -q tests/test_bootstrap.py
.venv/bin/ruff check app tests
.venv/bin/ruff format --check app tests
.venv/bin/python -m uvicorn app.bootstrap:create_app --factory --port 8004
# Desde otra terminal: curl -fsS http://127.0.0.1:8004/health
```

**Reanudación:** esperar autorización de A2. La primera tarea será preparar rol, esquema `assistant` y migración pgvector y probar el aislamiento en PostgreSQL 17 temporal. Coordinar la cadena de migraciones con C. A-01 de OpenSpec sigue abierta: solo se verificaron estructura, puertos, composición y arranque. Ninguna casilla completa (0/19).

## A2 — persistencia y embeddings (punto de control actual)

- `migrations/provision.sql`: provisión administrativa única; `assistant_migrator` es dueño del esquema y `assistant_runtime` solo recibe uso y DML de catálogo. `alembic.ini`, `migrations/env.py` y `migrations/versions/0001_catalog_vectors.py`: historial Alembic propio de `assistant`. No se migran ni se otorgan permisos sobre otros servicios.
- En despliegue coordinado, con extensión pgvector disponible en PG17, ejecutar el SQL con `psql -X -v ON_ERROR_STOP=1 -1 -f migrations/provision.sql` sobre el destino expresamente autorizado. Proveer contraseñas distintas fuera del repositorio (por ejemplo, `\password assistant_migrator` y `\password assistant_runtime` en psql). Usar el DSN libpq `ASSISTANT_MIGRATION_URL` solo al correr `alembic upgrade head`; inyectar únicamente `ASSISTANT_DATABASE_URL` del runtime al servicio. No ejecutar provisión ni migración desde FastAPI. Verificar en integración que los esquemas ajenos no concedan acceso a PUBLIC.
- `app/adapters/{embeddings,vector_index}.py`, configuración y bootstrap: `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, revisión `e8f8c211226b894fcb81acc59f3b34ba3efd5f42`. MiniLM multilingüe permite comparar consultas y descripciones en idiomas distintos en CPU, con vectores normalizados de 384 componentes. `scripts/preload_model.py` precarga solo el snapshot requerido; el encoder lo abre por ruta local. `Dockerfile` prepara esos pesos durante el build. La tabla guarda únicamente UUID, modelo, revisión y vector. Búsqueda exacta por coseno dentro de la misma revisión; transacción controlada por el llamador.
- Evidencia: **2 pruebas reales aprobadas** en `tests/test_storage_cpu.py`, sin skips. PG 17.12, pgvector 0.8.7, Alembic con rol migrador y consultas con rol runtime, clúster `initdb` efímero con socket privado sin TCP, eliminado al terminar. Se denegó leer tres esquemas de ensayo y modificar estructura o tabla de versiones. CPU PyTorch 2.8.0+cpu y pesos reales offline: tres vectores de 384, upsert sin duplicación, lectura desde conexión nueva y ranking de concierto por encima de fútbol para una consulta en inglés. Los eventos y esquemas ajenos son fixtures; no hubo dobles de encoder ni BD. El fixture usa autenticación local `trust` solo dentro del directorio temporal privado: no prueba autenticación de producción. Sin Docker disponible, no se construyó la imagen.

### Reproducir A2 (desde `services/assistant-service`, entorno A1 activado)

```sh
python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -e '.[dev]'
export ASSISTANT_MODEL_CACHE_DIR="$PWD/.venv/models"
python scripts/preload_model.py --cache-dir "$ASSISTANT_MODEL_CACHE_DIR"
# Ruta de esta sesión; en otro host usar bin/ de PG17 con pgvector instalado.
export ASSISTANT_TEST_PG_BIN="$PWD/.venv/pgtest/usr/lib/postgresql/17/bin"
HF_HUB_OFFLINE=1 OMP_NUM_THREADS=2 python -m pytest -q tests/test_storage_cpu.py
```

A-01 y A-02 verificadas (2/19). Rama `feature/assistant-service`, base `42bf450`, A1+A2 locales sin commit. Pendientes de integración: construir imagen en host Docker, coordinar grants y secretos con infraestructura y encadenar futuras migraciones con C. **Detenido antes de A3:** tras autorización, incorporar metadatos públicos de versión/hash y sincronización REST al índice; hoy no hay barrido ni eventos cargados desde Event.

## A3 — sincronización del catálogo (punto de control actual)

- `app/bootstrap.py`, `app/infrastructure/config.py` y `app/adapters/event_catalog.py`: con DSN de runtime configurado, el lifespan inicia el worker inmediatamente. HTTPX consulta el listado público y el detalle por UUID sin bearer, con correlación por barrido. `ASSISTANT_EVENT_BASE_URL` configura el origen; intervalo desde el fin del barrido 300 s, página 50, timeout HTTP 3 s. Fallos: backoff exponencial configurable con `ASSISTANT_SYNC_BACKOFF_MIN_SECONDS`/`MAX_SECONDS` (5–60 s).
- `app/application/catalog_sync.py`, `app/adapters/vector_index.py`, migración `0002_catalog_sync` encadenada a A2: lock transaccional por índice; una transacción publica vectores, versión/hash/texto público y marca de último éxito (fecha, generación y filas). Cambios de versión sin cambio de texto no invocan al encoder. Cambio de revisión fuerza reconstrucción y sustitución atómica. Una ausencia del listado se verifica por detalle: conservar si sigue publicado, retirar por 404 válido o detalle no publicado. El listado paginado no es un snapshot: la convergencia es eventual.
- **11 pruebas A3 aprobadas**, sin skips, en `tests/test_catalog_sync.py`. Se reutilizó el clúster PG17/pgvector efímero de las fixtures (no se ejecutaron las pruebas de A1/A2). Prueba de lifespan con encoder real offline y servidor HTTP local que simula Event: primera carga y repetición con intervalo de 1 s. Pruebas con transporte y encoder controlados: idempotencia, actualización, baja, duplicados, página incompleta/incorrecta, total inestable, fallos HTTP/encoder, recuperación, exclusión entre sesiones y transición desde revisión anterior simulada sin mezcla. Esperas simuladas para verificar backoff y retorno a 300 s. Ruff conforme; una advertencia conocida Starlette/HTTPX. Event Service real queda para integración.
- Reproducir desde `services/assistant-service` con el entorno y las dos rutas de A2: `HF_HUB_OFFLINE=1 OMP_NUM_THREADS=2 .venv/bin/python -m pytest -q tests/test_catalog_sync.py`. Para integrar, aplicar `alembic upgrade head` con el migrador en el destino autorizado antes de iniciar el servicio; esquema y datos ajenos no se consultan.
- Rama `feature/assistant-service`, base `42bf450`, cambios locales A1–A3 sin commit. OpenSpec A-03 verificada (3/19). **Esperar autorización para A4**: consumir el índice, tratar ausencia de sincronización inicial, revalidar candidatos contra Event antes de mostrarlos e incorporar ranking, historial y preferencias.

## A4 — recomendaciones personalizadas (punto de control actual)

- `app/api/recommendations.py`, `app/bootstrap.py`, `app/adapters/jwt.py`: `POST /v1/assistant/recommendations`, JWT RS256 con JWKS de origen configurado, `iss`, `aud`, `exp`, `sub` UUID y rol CUSTOMER. Errores correlacionados; latencia por solicitud en `Server-Timing` y log de operación/estado/duración sin cuerpos ni bearer. Respuesta privada `no-store`.
- `app/ports`, `app/adapters/history.py`: primera página `GET /v1/purchases?limit=20` con bearer del solicitante y correlación, sin `customerId`. Validar titular y estado confirmado, deduplicar eventos dentro de cada compra. No persistir compras ni preferencias. Vacío: solo señales restantes. Fallo o titular incompatible: mismo ranking base y `HISTORY_UNAVAILABLE`.
- `app/application/recommendations/ranking.py`, adaptadores de Event e índice: candidatos por coseno en pgvector, snapshot de lectura de la revisión activa. Pesos base: consulta 0,50, preferencias explícitas 0,25 y centroide de eventos públicos del historial 0,25; normalizar por señales presentes y desempatar por UUID. El motivo muestra afinidad y peso por señal. Solo devolver títulos verificados por detalle público y fecha de inicio futura. Sin generación válida: 503; si ningún resultado se puede verificar por fallo del catálogo: 503/504. No interviene un LLM.
- Evidencia: **12 pruebas A4 aprobadas** (`tests/test_recommendations.py`), sin skips. PG17/pgvector temporal, MiniLM real offline y verificación criptográfica RS256 real con claves efímeras y servidor JWKS local. Event y Sales simulados mediante HTTPX. Consulta fija «¿Qué eventos hay para este fin de semana?» y cuatro eventos: cambiar únicamente el historial movió el primer puesto del concierto de piano al partido de fútbol; lo mismo al cambiar solo preferencias con historial vacío. Comprobados top 3, motivos, permisos, correlación, fallos, omisión de borradores y eventos pasados. Una advertencia conocida Starlette/HTTPX. Ruff y `pip check` conformes.
- Reproducir desde `services/assistant-service` con las rutas de A2: `.venv/bin/python -m pip install -e '.[dev]'` y `HF_HUB_OFFLINE=1 OMP_NUM_THREADS=2 .venv/bin/python -m pytest -q tests/test_recommendations.py`. Para despliegue, configurar además `ASSISTANT_SALES_BASE_URL`, `ASSISTANT_JWT_JWKS_URL`, `ASSISTANT_JWT_ISSUER` y `ASSISTANT_JWT_USER_AUDIENCE` según Identity. Petición de ejemplo (con sesión CUSTOMER y configuración A2/A3): `POST /v1/assistant/recommendations`, `Authorization: Bearer <token>`, JSON `{"query":"¿Qué eventos hay?","preferences":["piano"],"limit":3}`.
- A-04 verificada (4/19); A-05 sigue abierta porque incluye chat/RAG. Rama `feature/assistant-service`, HEAD `42bf450`; A1–A4 locales sin commit. **Pendiente integración con historial real de Sales (C)** y prueba con Event e Identity desplegados. Próximo paso tras autorización: A5, preparación de integración y única regresión final del Assistant Service.

## A5 — cierre del recomendador (punto de control actual)

- **Regresión completa única:** `HF_HUB_OFFLINE=1 OMP_NUM_THREADS=2 .venv/bin/python -m pytest -q tests` desde `services/assistant-service`, con `ASSISTANT_TEST_PG_BIN` y `ASSISTANT_MODEL_CACHE_DIR` de A2. **27 aprobadas en 28,54 s**, 0 fallos, 0 skips. A1: 2; A2: 2; A3: 11; A4: 12. Una advertencia de deprecación Starlette/HTTPX. PostgreSQL 17/pgvector temporal, encoder CPU offline y criptografía RS256 reales. Orígenes HTTP de Event, historial y claves de Identity de prueba; no es evidencia de integración con los servicios desplegados.
- Ruff check y formato conformes (28 archivos); `pip check` sin conflictos, versiones instaladas compatibles con las dependencias de ejecución y desarrollo de `pyproject.toml`.
- `services/assistant-service/Dockerfile`: puerto y healthcheck del proceso. [Guía del servicio](../services/assistant-service/README.md): arquitectura, ranking, variables, migración, ejecución local y en contenedor, pruebas y reanudación RAG. No hay ejecutable Docker en este entorno: build y arranque de imagen pendientes en el host de integración.
- OpenSpec permanece **4/19**. A5 de este incremento no equivale a la casilla A-05: ésta incluye chat y RAG; A-06 e integración también siguen abiertas. Sin archivos compartidos de despliegue modificados. Rama `feature/assistant-service`, base y HEAD `42bf450`, A1–A5 locales sin commit.
- **Detenido.** Para integrar: coordinar red, grants y proxy, probar origen Event y JWT reales y sustituir el historial simulado por Sales de C; el bloque B no bloquea el ranking. Si se autoriza el incremento 2, reutilizar índice, sincronización y ranking, añadir puerto LLM configurable con doble determinista y recuperación de contexto público verificable. Esperar decisión del responsable antes de retomar.
