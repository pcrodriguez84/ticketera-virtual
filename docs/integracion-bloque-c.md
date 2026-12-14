# Integración del bloque C con Assistant

**Alcance histórico:** C1–C5 en `feature/assistant-tools-ui-c` (base `42bf450`). Los ejemplos siguientes describen la interfaz de integración probada por el bloque. Posteriormente `1940dba` incorporó esta variante, I-02 se verificó en Ubuntu e I-01 quedó parcial por la revisión formal. Para la comparación con la contribución independiente ver [decisión de integración](../DECISIONES-consolidado.md#bloque-c).

## Piezas y responsabilidades

| Pieza | Ubicación | Responsabilidad |
|---|---|---|
| Historial propio | `services/sales-service` | `GET /v1/purchases` autenticado, paginado por cursor opaco y limitado al `sub`. |
| Herramientas | `services/assistant-service/app/tools/` | Siete handlers cerrados, contexto autenticado separado y validación de entradas/salidas. |
| Acciones | `services/assistant-service/app/actions/` | Propuestas inmutables, confirmación idempotente, replay durable y envío a Sales. |
| Migración | `migrations/versions/0003_private_actions.py` | Tabla `assistant.actions`, índice de reservas y grants del runtime. |
| Web | `services/web/` | Panel de chat, tarjetas, consentimientos e historial; habla con `/api/assistant/`. |

Flujo: `prepare_reservation`/`prepare_purchase` crean una propuesta privada; el frontend muestra su `actionId`; la confirmación llega por una ruta distinta, revalida condiciones, marca `sending` en PostgreSQL y solo después escribe en Sales con una `Idempotency-Key` fija. Un replay del mismo `actionId` devuelve el recibo terminal sin duplicar la operación.

## Cableado con el bootstrap de A

A publica `app.bootstrap.create_app` en `00fb531`; la rama de C no incluye ese código. Al integrar, añadir al bootstrap:

```python
from app.actions import router as actions_router
from app.actions.confirmation import Confirmation
from app.actions.preparation import Preparation
from app.actions.sales import SalesWriter
from app.actions.store import ActionStore
from app.adapters.event_catalog import HttpCatalog
from app.tools.reads import CatalogReads, SalesReads
from app.tools.registration import (
    Dependencies, Registry, recommendation_handler, register_tools,
)
```

Dentro del arranque con `database_url` configurado:

```python
sales_client = app.state.http_client(str(settings.sales_base_url))
event_client = app.state.http_client(str(settings.event_base_url))
catalog = CatalogReads(event_client, HttpCatalog)
history = SalesReads(sales_client)
store = ActionStore(
    lambda: psycopg.connect(
        settings.database_url.get_secret_value(), connect_timeout=5
    )
)
preparation = Preparation(store, catalog, history)
deps = preparation.bind(
    Dependencies(
        catalog=catalog,
        history=history,
        recommend=recommendation_handler(app.state.recommend),
    )
)
registry = Registry()
register_tools(registry, deps)
app.state.registry = registry  # lo consume el chat de A
app.state.confirmation = Confirmation(preparation, SalesWriter(sales_client))
app.include_router(actions_router)
```

Puntos que no deben improvisarse:

- `recommend` debe envolverse con `recommendation_handler`: el registro invoca `(args, ctx)`, mientras que A expone `(query, preferences, limit, subject, token, cid)`.
- `CatalogReads` recibe la clase `HttpCatalog` como fábrica; su detalle público lo usa con la correlación actual.
- Los clientes deben tener base fija, timeout finito, `trust_env=False` y sin credenciales por defecto. El bearer solo viaja en `GET /v1/purchases` y en las escrituras de Sales.
- `ActionStore` abre una conexión psycopg nueva por transacción; no reutilizar una conexión entre hilos.
- `actions.router` usa `app.state.verifier`, `app.state.confirmation` y `request.state.cid` de A, y comparte el manejador de errores que traduce `ServiceError`. Debe incluirse en la misma app después de `configure_http`.
- El registro de herramientas no contiene `confirmAction`; el escritor de Sales no se expone al registro ni al chat.

## Migraciones y grants

Orden obligatorio, ejecutado por el migrador:

1. `migrations/provision.sql` de A, una sola vez como administrador de la base destino.
2. `alembic upgrade head` con `ASSISTANT_MIGRATION_URL` (rol `assistant_migrator`): `0001_catalog_vectors` → `0002_catalog_sync` → `0003_private_actions`.
3. Runtime con `ASSISTANT_DATABASE_URL` del rol `assistant_runtime`.

`0003_private_actions` crea `assistant.actions` y concede `SELECT, INSERT, UPDATE (phase, status, result)`. El runtime no puede borrar acciones ni cambiar cuerpo, clave, condiciones o sujeto. Las pruebas C3 aplican `0003` directamente porque la rama no contiene `0001`/`0002`; eso no reemplaza la cadena real.

## Proxy, Compose y frontend

- Nginx no tiene aún `/api/assistant/`. Añadir la location antes de la entrega, por ejemplo `proxy_pass http://assistant-service:8004/;` y el bloqueo de `/api/assistant/internal/` si se agrega. El servicio de A escucha en `8004`.
- El frontend llama `/api/assistant/v1/assistant/chat`, `/recommendations` y `/actions/{id}/confirm`; sin la location, las tres rutas fallan.
- Compose no incluye `assistant-service`. Falta añadir el servicio, su build (A ya tiene Dockerfile), la red, la migración previa y las variables `ASSISTANT_DATABASE_URL`, `ASSISTANT_MIGRATION_URL`, `ASSISTANT_EVENT_BASE_URL`, `ASSISTANT_SALES_BASE_URL` y las de JWT.
- El Dockerfile web ya copia `assistant.js`; no hay cambios pendientes ahí.
- El chat real (`/v1/assistant/chat`) y el RAG pertenecen a A y no están implementados en esta rama. C solo aporta herramientas, confirmación e interfaz.

## Evidencia C5 (una sola regresión)

| Comprobación | Resultado |
|---|---|
| Sales completo contra PostgreSQL 16 real | **336 aprobadas**, sin fallos ni omisiones; 1 aviso de deprecación de TestClient. |
| Assistant C: `test_c2_tools.py` + `test_c3_actions.py` | **32 aprobadas en 7,07 s** (27 + 5); 1 aviso de TestClient. |
| Frontend jsdom | **8 aprobadas**, 0 fallos, 863,77 ms. |
| Ruff `E,F,I,UP,B` + `format --check` | Limpio: 5 archivos de Sales y 15 de Assistant/migración/pruebas. |
| `pip check` | Sin dependencias rotas en los venv de Sales y Assistant. |
| OpenSpec | `etapa-2-ia-cache` válido en modo estricto. |

Clasificación real frente a dobles:

- **Real:** PostgreSQL 16 efímero, migraciones de Sales, Sales por HTTP local en C3, persistencia y concurrencia de `assistant.actions`, JWT firmados de prueba.
- **Doble:** catálogo de Event y entrega de claves públicas en C3; transporte HTTP de C2; `fetch`, DOM y fixtures en C4.
- **No ejecutado:** Identity desplegado, Nginx, Compose, cadena pgvector de A, chat/RAG y navegador gráfico.

## Reproducción

Requiere un PostgreSQL 16 administrable (rol con permiso para crear bases) y, para C3, permisos para crear roles. No hacen falta servicios desplegados.

```sh
# Sales completo (crea y elimina su base temporal)
cd services/sales-service
SALES_SERVICE_TEST_ADMIN_DATABASE_URL="$SALES_ADMIN_URL" \
  .venv/bin/python -m pytest -q

# Assistant C (C3 crea dos bases efímeras y arranca Sales real en HTTP local)
cd ../assistant-service
C3_TEST_ADMIN_URL="$C3_ADMIN_URL" \
  ../sales-service/.venv/bin/python -m pytest -q \
  tests/test_c2_tools.py tests/test_c3_actions.py

# Web
cd /workspace
npm test --prefix services/web/tests

# Ruff por servicio (el orden de imports depende del directorio de ejecución)
cd services/sales-service
.venv/bin/ruff check --select E,F,I,UP,B \
  app/api/routes/purchases.py app/application/use_cases/purchases.py \
  app/infrastructure/db/repositories/purchase_repository.py app/schemas/purchase.py \
  tests/test_purchases_api.py
.venv/bin/ruff format --check app/api/routes/purchases.py \
  app/application/use_cases/purchases.py \
  app/infrastructure/db/repositories/purchase_repository.py app/schemas/purchase.py \
  tests/test_purchases_api.py
cd ../assistant-service
../sales-service/.venv/bin/ruff check --select E,F,I,UP,B \
  app/tools app/actions migrations/versions/0003_private_actions.py \
  tests/test_c2_tools.py tests/test_c3_actions.py tests/c3_sales_server.py
../sales-service/.venv/bin/ruff format --check \
  app/tools app/actions migrations/versions/0003_private_actions.py \
  tests/test_c2_tools.py tests/test_c3_actions.py tests/c3_sales_server.py

# Dependencias y contrato OpenSpec
cd ../sales-service && .venv/bin/pip check
cd ../assistant-service && ../sales-service/.venv/bin/pip check
cd /workspace && openspec validate etapa-2-ia-cache --strict
```

## Ejemplos del flujo

Una vez integrado el proxy, con un JWT `CUSTOMER` en `TOKEN`:

```sh
# 1. El chat de A propone; el resultado trae actionId, expiresAt y notice.
#    La herramienta prepare_reservation recibe, por ejemplo:
#    {"name":"prepare_reservation","args":{"eventId":"<uuid>","selections":[{"zoneCode":"A","quantity":2}]}}

# 2. Confirmación explícita por una ruta separada
curl -fsS -X POST "http://127.0.0.1:8080/api/assistant/v1/assistant/actions/<actionId>/confirm" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"confirmed":true}'

# 3. Replay del mismo actionId: mismo recibo, sin nueva reserva ni compra
curl -fsS -X POST "http://127.0.0.1:8080/api/assistant/v1/assistant/actions/<actionId>/confirm" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"confirmed":true}'

# 4. Historial propio en Sales a través del proxy
curl -fsS "http://127.0.0.1:8080/api/sales/v1/purchases?limit=2" \
  -H "Authorization: Bearer $TOKEN"
```

Antes de integrar, el equivalente reproducible es el arnés C3: aplica la migración real, arranca Sales real con PostgreSQL real y ejerce la ruta con `TestClient`. Los cuerpos y errores exactos están en `docs/api/assistant-tools/fixtures.yaml` y en `tests/test_c3_actions.py`.

Garantía de no-confirmación por prompt o herramienta:

- El registro solo acepta los siete nombres declarados; `confirmAction` no es uno de ellos.
- La confirmación exige `CUSTOMER`, verifica el JWT y recibe únicamente `{confirmed: true}`; la identidad y el cuerpo autoritativo salen de PostgreSQL, nunca del mensaje.
- El chat no posee el cliente de escritura ni la clave de Sales. Aunque un prompt pida confirmar, no existe herramienta que ejecute la escritura; solo la ruta HTTP separada puede hacerlo.
- Acciones de otro sujeto responden 404; condiciones cambiadas 409; propuesta vencida 410; envío incierto 504 `RESULT_UNKNOWN`. El replay conserva la misma `Idempotency-Key`.

## Límites y pendientes para I-01/I-02

1. Incorporar los archivos de A a la rama de integración y cablear el bootstrap como arriba; hoy `services/assistant-service` solo contiene las piezas C.
2. Ejecutar `provision.sql` y la cadena completa `0001`→`0003`; no aplicar `0003` aislada en un entorno real.
3. Añadir Compose, migración previa, red, secretos y la location Nginx `/api/assistant/`; verificar el recorrido desde el proxy.
4. Implementar el chat/RAG de A y comprobar que el registro inyectado es el único punto de herramientas.
5. Repetir la regresión con Identity/Event reales y un navegador; hoy Event/JWKS son dobles y la web es jsdom.
