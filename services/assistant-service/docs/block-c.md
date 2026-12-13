# Bloque C — herramientas y acciones privadas

## Alcance y estado

Implementación de C para `etapa-2-ia-cache`. No constituye el servicio Assistant
completo: A conserva bootstrap, autenticación, registro, chat, ranking, generación,
configuración y ciclo de vida. Los módulos C son síncronos; A debe invocarlos fuera
del event loop cuando use endpoints/orquestación async. No hay dependencias de A
importadas ni un segundo middleware de autenticación.

Contratos normativos: `docs/api/assistant-openapi.yaml`, `sales-openapi.yaml`,
`assistant-tools/tools.yaml`, y las tres specs C dentro del change. No se alteraron.

## Propuesta concreta de composición para A

Importar estas piezas desde **su** bootstrap cuando exista; este documento no lo edita:

```python
from pathlib import Path
import httpx
from app.tools.contracts import Contracts
from app.tools.dependencies import ToolDependencies
from app.tools.http_clients import Catalog, History, ReadClient
from app.tools.registration import register_tools
from app.actions.repository import ActionRepository
from app.actions.preparations import Preparations
from app.actions.sales_client import SalesWriter
from app.actions.service import Confirmations
from app.actions.router import create_router

contracts = Contracts(Path(contract_directory))
# URLs provistas por configuración confiable; no provienen de args/modelo.
event_http = httpx.Client(base_url=event_url, trust_env=False, follow_redirects=False)
sales_read_http = httpx.Client(
    base_url=sales_url, trust_env=False, follow_redirects=False
)
sales_write_http = httpx.Client(
    base_url=sales_url, trust_env=False, follow_redirects=False
)
catalog = Catalog(ReadClient(event_http, contracts, "events"))
history = History(ReadClient(sales_read_http, contracts, "sales"))
repository = ActionRepository(assistant_engine)
preparations = Preparations(repository, catalog, history)
deps = ToolDependencies(contracts, catalog, history, recommend, preparations)
register_tools(registry, deps)  # una vez
confirmations = Confirmations(
    repository, preparations, SalesWriter(sales_write_http, contracts)
)
app.include_router(create_router(confirmations, authenticated_context))
```

`recommend(args, ctx)` es el puerto de A; no llama al chat ni al registro.
`deps.catalog.list(args, ctx)`, `.detail(event_id, ctx)` y
`deps.history.page(args, ctx)` pueden consumirse directamente por el ranker de A.
`app/tools/dependencies.py` fija los protocolos estructurales propuestos. Si A ya
eligió puertos async, acordar el adaptador de ensamblado; no cambiar consumidores
unilateralmente. El registro de A debe validar nombres, argumentos y resultados y
rechazar nombres duplicados; C además valida cada handler registrado.

`authenticated_context` debe comprobar JWT RS256/JWKS, emisor, audiencia de usuario,
expiración y roles; devolver `subject`, `roles`, `bearer` sin prefijo Bearer y
`correlationId`. Es dependencia obligatoria, sin fallback anónimo. C exige CUSTOMER
también dentro de cada handler y de confirmación. El bearer es el de la petición
actual: no se almacena en acciones, recibos ni borradores.

A debe normalizar `ToolError` del registro con `.status` y
`.body(ctx.correlationId)`; instalar su handler común de validación HTTP para que
los 422 del router también sean `ErrorResponse`, no el `detail` por defecto de
FastAPI. Los errores del router de confirmación ya se serializan correlacionados.

**Privacidad:** las respuestas privadas sirven para renderizado en servidor, no
para serialización completa al LLM. A debe mantener JWT, historial bruto y tickets
fuera del proveedor/logs. Los módulos C no registran cuerpos ni tokens. A administra
el cierre de clientes HTTP y del engine en su lifespan.

Dependencias runtime necesarias que A debe integrar en su metadata: FastAPI,
Pydantic 2, HTTPX, SQLAlchemy 2/psycopg, PyYAML y `jsonschema[format]` (con referencing
transitivo). No se creó pyproject, configuración ni Dockerfile de A.
Empaquetar/montar solo los tres OpenAPI y `assistant-tools/tools.yaml`, preservando
las rutas relativas. `contract_directory` apunta a ese directorio, no necesita un
checkout completo. La resolución no descarga esquemas remotos.

## Persistencia, confirmación y recuperación

Tabla privada `assistant.actions` con metadata independiente. Guarda sujeto,
operación, cuerpo Sales serializado una sola vez, clave única, selección visible,
snapshot de condiciones, expiración, estado, lease y recibo terminal. No hay joins
ni sesiones compartidas con Sales/Event. No se purgan acciones desconocidas.

- Preparar reserva consulta detalle PUBLISHED futuro y disponibilidad; valida
  GENERAL/NUMBERED y rechaza zonas/asientos repetidos. No retiene stock.
- Snapshot comparable: id, título, fechas, recinto, versión y estado del evento.
  La disponibilidad debe permitir **la selección**, no mantener idéntico el
  contador global. El cambio de versión se trata conservadoramente como conflicto.
- Preparar compra usa solo el recibo propio HELD de reserva confirmado por Assistant.
  No existe GET de reserva y no se agrega. Expira al mínimo entre cinco minutos y
  `Reservation.expiresAt`; no vuelve a exigir asientos libres ya retenidos.
- Una reclamación con lock de fila dura una transacción corta. Antes del HTTP se
  persiste DISPATCHING; no se mantienen locks durante red. Lease de 30 s y timeout
  HTTP de 3 s por petición. La expiración de primera confirmación se controla otra
  vez al despachar, incluso si venció durante la revalidación.
- PREPARED vence a los cinco minutos. DISPATCHING/UNKNOWN se recupera con la misma
  clave y los mismos bytes, sin revalidar stock ni aplicar esa ventana de primer uso.
  Si la lease sigue activa, responde 504 y permite recuperar después; no crea otra acción.
- Una lease vencida permite otro intento con la **misma** intención. Incluso si el
  primer proceso reaparece, Sales deduplica por cuerpo/clave; no se promete un solo
  paquete de red ni exactly-once distribuido.
- Cada despacho incrementa `dispatch_count` atómicamente antes del POST. El cuerpo
  y la clave no cambian. Los UUID nuevos se normalizan antes de persistir; al validar
  recibos antiguos se compara identidad UUID sin reescribir los bytes guardados.
- 201 Sales válido -> recibo persistido -> 200 Assistant. El éxito idempotente puede
  resolver UNKNOWN/DISPATCHING aunque llegue de un claim anterior. Las actualizaciones
  condicionadas verifican su resultado y los estados terminales no se sobrescriben.
- Un 409 de reserva solo es definitivo si corresponde al único despacho conocido
  y el claim sigue siendo propio. Durante recuperación, otro intento puede seguir
  en vuelo: ese rechazo deja UNKNOWN y devuelve 504, conservando cuerpo/clave.
  Los rechazos terminales de compra son los tres códigos idempotentes de Sales;
  se reproducen rehidratando correlación. Un claim perdido consulta el resultado
  durable antes de responder, en vez de devolver a ciegas su resultado local.
- Error de transporte, recibo inválido o fallo al persistirlo no anuncia éxito.
  Si una reserva incierta solo recibe rechazos no persistidos, puede requerir
  reconciliación coordinada: sin nueva API de Sales no se inventa un resultado final.
  La confirmación no es herramienta.
- Descartar una tarjeta es local; no revoca ni compensa un envío ya iniciado.
  Cada compra exige otra propuesta y otra confirmación.

## Migración: integración sin inventar heads

`migrations/actions_revision.py.template` **no** está en `versions/`, no tiene un
identificador Alembic activo y no crea un segundo head. Se probaron sus operaciones
upgrade/downgrade sobre PostgreSQL temporal mediante Operations/MigrationContext.
La cadena del servicio y el aprovisionamiento real siguen pendientes de A/coordinación.

Procedimiento cuando A entregue su head:

1. Revisar `alembic heads`/`history` con A y verificar un único head actual.
2. A/coordinación genera una revisión nueva usando su entorno Alembic; no copiar
   literalmente los placeholders de la plantilla.
3. Copiar las operaciones upgrade/downgrade de la plantilla a la revisión generada;
   establecer `down_revision` al head **observado**. Incluir metadata de acciones en
   el target de autogeneración de A si se usa autogenerate; evitar recrear la tabla.
   **M-02 sigue pendiente:** congelar el DDL/columnas en la revisión definitiva, sin
   importar el modelo runtime vivo en una migración histórica. Incluir
   `dispatch_count` (entero no negativo, default 0 para acciones nuevas). Si alguien
   ya aplicó una tabla previa, coordinar una revisión aditiva; no eliminar registros.
   Para operaciones antiguas no PREPARED cuyo número de intentos sea desconocido,
   usar un backfill conservador de al menos 2, no asumir que fueron el único envío.
4. Verificar de nuevo que hay un único head y ejecutar upgrade/downgrade/upgrade en
   PostgreSQL 17 temporal. C ya tiene prueba de las operaciones aisladas en PG16.2.
5. Aprovisionar grants solo sobre `assistant.actions` para el rol Assistant (SELECT,
   INSERT, UPDATE); DDL solo para migrador. No dar permisos sobre `sales`/`events`.
6. Mantener recibos y acciones UNKNOWN durante rollback de acceso web; no ejecutar
   downgrade con operaciones pendientes ni purgar para ocultar incertidumbre.

## Incompatibilidades a resolver con coordinación

No se modificaron contratos para resolver estos puntos:

| Punto | Comportamiento C / propuesta pendiente |
|---|---|
| Historial no enumera 503 de JWKS | Conserva verificador Sales existente. Documentar/admitir 503 en revisión grupal; nunca convertir caída JWKS en 401 o lista vacía. |
| Confirmación no enumera 404/422 de Sales | Writer conserva incertidumbre (504) para estados sin traducción acordada, sin éxito ni nuevo cuerpo/clave. Propuesta: aprobar una traducción explícita por código antes de integración. Puede requerir preparar otra selección tras diagnóstico. |
| Chat no enumera todos los errores de herramientas | A debe normalizarlos en su orquestación y advertencias previstas; C no cambia el OpenAPI del chat. |
| Condiciones observables / sync vs async | Criterios y protocolos de este documento requieren acuerdo del ensamblador A; no alteran APIs públicas. |
| Solo petición explícita confirma | La frontera de permisos es JWT + titular + endpoint/cuerpo explícito. No es una prueba criptográfica de un clic físico; el modelo no tiene esa capacidad de escritura. |

## Pruebas locales sin Docker

Crear un venv temporal con Python 3.12 e instalar las dependencias de desarrollo
Sales, PyYAML, `jsonschema[format]`, openapi-spec-validator y **pgserver 0.1.4** solo
como herramienta de pruebas. Para regresión Identity usar sus pins en
`services/identity-service/integration/docker/requirements.in` y cryptography 48.0.1.
No son dependencias nuevas del runtime C. Desde la raíz:

```sh
python services/assistant-service/scripts/run_local_tests.py
python services/assistant-service/scripts/run_local_tests.py --regression
python docs/api/assistant-tools/verify_contracts.py
python -m openapi_spec_validator docs/api/assistant-openapi.yaml docs/api/sales-openapi.yaml docs/api/events-openapi.yaml
openspec validate etapa-2-ia-cache --strict
```

El runner crea un cluster privado con Unix socket en un directorio aleatorio;
las fixtures crean/eliminan bases independientes y comprueban su eliminación.
Elimina el cluster al terminar. No lee `.env`, no usa servicios del proyecto y
no publica PostgreSQL por TCP. El peer real Sales de las pruebas escucha únicamente
loopback en puerto aleatorio; sustituye autenticación y Event por dobles, conserva
los casos de uso, HTTP, transacciones e idempotencia reales de Sales. Una prueba
descarta la primera respuesta de reserva y compra **después del commit**, recupera
compra desde un proceso Python nuevo y verifica una reserva/compra/ticket y dos claves.
No acredita JWT/JWKS de A, Nginx, Redis, LLM ni sistema integrado.

Sin runner, las pruebas requieren explícitamente
`ASSISTANT_TEST_ADMIN_DATABASE_URL` y `SALES_SERVICE_TEST_ADMIN_DATABASE_URL` de una
instancia **temporal autorizada**. Sin ellas se omiten; no hay fallback a la BD del
proyecto. El paquete pgserver disponible incluye PG16.2: falta repetir en PG17.

## Propuestas de coordinación

- Nginx: agregar `/api/assistant/` hacia el host/puerto confirmado de A, preservando
  el path `/v1/assistant/...`; bloquear `/api/assistant/internal/`. Timeout del proxy
  mayor que la operación acotada de Assistant para no ocultar su JSON de error.
- Compose/redes: Assistant solo en la red interna; únicamente web publica loopback.
  Conservar las redes y exposición existentes. Proveer directorio de contratos,
  URLs, JWKS, credencial propia Assistant y grants sin reutilizar secretos de Sales.
- A: integrar componentes anteriores, normalización de errores y retención de datos
  privados fuera del LLM. Aporta ranking/LLM; C no los simula en producción.
- CI: jobs separados para C Assistant, regresión Sales y DOM web. No mezclar los
  paquetes `app` de distintos servicios en un mismo proceso pytest.
- Integración I-01/I-03: PG17, JWKS real, proxy, recorrido de dos navegadores y fallos
  independientes Sales/LLM/Redis. Pendiente, sin acceso Docker durante este BUILD.
