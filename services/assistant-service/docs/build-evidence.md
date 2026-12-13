# Evidencias BUILD C sobre `42bf450`

Este archivo conserva la corrida del BUILD inicial. Las correcciones post-revisión,
su evidencia y el estado vigente están en [corrective-evidence.md](corrective-evidence.md).

Rama de trabajo: `feature/assistant-tools-ui`. Sin commits, push, PR, Docker ni
acceso a servicios/bases compartidos. Solo datos sintéticos y PostgreSQL privado.

## Estado por tarea

| Tarea | Evidencia y estado |
|---|---|
| C-01 | Implementada. Historial propio paginado, tickets por lote, cursor validado/ligado al titular. Pruebas PostgreSQL y DOM sin localStorage. |
| C-02 | Implementada. Siete handlers tipados, contratos de args/resultados, adaptadores HTTP, correlación y rechazo de identidad/argumentos extra. Registro y recommend de A sustituidos por dobles. |
| C-03 | Implementada a nivel componente. Borradores en PostgreSQL, GENERAL/NUMBERED, selección vigente, compra solo desde recibo propio Assistant, expiración sin escrituras en Sales. Integración de migración pendiente de A. |
| C-04 | Implementada a nivel componente. Intención duradera antes de POST, claims, replay exacto, recibos terminales, concurrencia y pérdida de respuesta tras commits reales Sales. Recuperación de compra desde otro proceso Python. |
| C-05 | Implementada contra Assistant simulado. Siete pruebas de DOM, sin framework ni bundler; recorrido real de navegador/Nginx pendiente de integración. |
| C-06 | Documentación, ejemplos API y prueba de imposibilidad de confirmar por herramientas/prompt disponibles. Se mantiene **abierta** hasta reproducir los ejemplos completos contra Assistant real de A y el proxy. No se simula ese cierre. |

Se marcaron únicamente C-01…C-05 en `tasks.md`. A/B/I permanecen sin cambios.
La implementación C no equivale al cierre integrado ni a habilitar despliegue.

## Ejecuciones funcionales del BUILD inicial (antecedente)

Comando desde la raíz con el venv temporal utilizado:

```sh
/tmp/ticketera-block-c/bin/python services/assistant-service/scripts/run_local_tests.py --regression
NODE_PATH=/tmp/ticketera-block-c-ui/node_modules node --test services/web/tests/assistant.test.cjs
```

| Suite | Resultado final | Tiempo de la corrida |
|---|---:|---:|
| Sales, completa | **341 passed**, 0 failed, 0 skipped | 52.81 s |
| Componentes C de Assistant | **19 passed**, 0 failed, 0 skipped | 17.85 s |
| Event, completa | **175 passed**, 0 failed, 0 skipped | 20.98 s |
| Identity, completa | **931 passed**, 0 failed, 0 skipped | 98.07 s |
| Web, DOM simulado | **7 passed**, 0 failed, 0 skipped | 1.89 s |

Las suites Python muestran la advertencia heredada Starlette/HTTPX. El runner
muestra fallback de XDG_RUNTIME_DIR hacia un directorio temporal. No se cambiaron
dependencias de producción para silenciar advertencias.

PostgreSQL utilizado: **16.2 real**, distribuido con pgserver 0.1.4, en cluster
temporal privado por Unix socket. Se crearon/eliminaron bases por fixture y se
verificó su eliminación. El runner detuvo/eliminó el cluster al finalizar.
No sustituye la validación requerida en PostgreSQL 17 del despliegue aprobado.

Versiones relevantes del entorno de prueba: Python 3.12, SQLAlchemy 2.1.9,
psycopg/psycopg-binary 3.3.9, Alembic 1.20.1, Pydantic 2.14.4, pytest 9.2.0,
cryptography 48.0.1, HTTPX 0.29.0, Node 24.22.3 y jsdom 31.2.0.
Las dependencias de Identity se alinearon a su archivo existente de B6.

### Fallos iniciales de entorno y resolución

- Primera regresión ampliada: Event tuvo 70 errores de setup por los `%` de una URL
  de Unix socket interpolados por su fixture Alembic. No se tocó Event: el runner
  entrega su socket mediante PGHOST únicamente a ese subprocess.
- Identity tuvo inicialmente dos fallos del preflight de versiones; se instaló
  `integration/docker/requirements.in` existente, incluyendo psycopg 3.3.9.
- Una segunda corrida mostró 183 fallos Identity porque se había propagado PGHOST
  también a sus pruebas. Sus guardas lo rechazan correctamente. Se aisló el entorno
  por subprocess en el runner C; no se debilitó ninguna guarda de Identity.
- La ejecución final de las cuatro suites pasó íntegramente como figura arriba.

### Qué demuestra la prueba de commit perdido

`test_sales_roundtrip.py` inicia Sales real por HTTP loopback con una base temporal
migrada. Identity y Event son dobles explícitos. Descarta una respuesta de reserva
y otra de compra después de recibir 201 del servicio (commit ya hecho), recompone
el consumidor y recupera la compra en un proceso Python nuevo. Verifica una única
reserva, compra y ticket; stock de 4 a 3; exactamente dos claves idempotentes; y el
mismo ticket recuperado por historial. No se atribuye a esta prueba JWKS real de A.

## Controles estáticos y de contratos

Ejecutados satisfactoriamente:

- `python docs/api/assistant-tools/verify_contracts.py`: 7 intercambios, 13 cuerpos
  y 5 negativos conformes.
- `python -m openapi_spec_validator` sobre Assistant, Sales y Event: los tres OK.
- `openspec validate etapa-2-ia-cache --strict`: válido.
- `openspec validate etapa-1-core-ticketera --strict`: válido.
- Ruff check con reglas E/F/I/UP/B y format check sobre Python C y Sales afectado.
- `python -m pip check`: sin requisitos rotos.
- `git diff --check`: conforme.

Los contratos compartidos no se editaron. El router C necesita los handlers comunes
de validación de A para normalizar los 422 HTTP; el bootstrap y middleware siguen
siendo su responsabilidad. La matriz de incompatibilidades y propuestas está en
`block-c.md`, incluyendo 503 JWKS y traducción de 404/422 posteriores a envío Sales.

## Archivos

Modificados:

```text
openspec/changes/etapa-2-ia-cache/tasks.md
services/sales-service/app/api/routes/purchases.py
services/sales-service/app/application/use_cases/purchases.py
services/sales-service/app/infrastructure/db/models/purchase.py
services/sales-service/app/infrastructure/db/repositories/purchase_repository.py
services/sales-service/app/schemas/purchase.py
services/sales-service/tests/test_purchases_api.py
services/web/index.html
```

Nuevos, relativos a `services/assistant-service/`:

```text
app/tools/__init__.py
app/tools/contracts.py
app/tools/dependencies.py
app/tools/errors.py
app/tools/http_clients.py
app/tools/registration.py
app/actions/__init__.py
app/actions/models.py
app/actions/preparations.py
app/actions/repository.py
app/actions/router.py
app/actions/sales_client.py
app/actions/service.py
migrations/actions_revision.py.template
scripts/run_local_tests.py
tests/conftest.py
tests/sales_peer.py
tests/test_actions.py
tests/test_actions_migration.py
tests/test_sales_roundtrip.py
tests/test_tools.py
docs/block-c.md
docs/build-evidence.md
```

Otros nuevos:

```text
services/sales-service/app/core/purchase_cursor.py
services/sales-service/migrations/versions/0005_purchase_history_index.py
services/sales-service/tests/test_purchase_cursor.py
services/sales-service/docs/purchase-history.md
services/web/tests/assistant.test.cjs
services/web/docs/assistant-flow.md
```

Los archivos nuevos están sin stage; `git diff --stat` no los incluye. No se
modificaron bootstrap, middleware, configuración, Nginx, Compose, CI ni contratos.

## Pendientes para coordinación/revisión

1. A integra sus puertos y autenticación, normalización de errores y empaquetado de
   contratos según `block-c.md`; verifica privacidad hacia el proveedor real.
2. Encadenar la plantilla de acciones después del head **real** de A. No existe
   revisión Assistant activa ni un head supuesto. Sales sí tiene revisión aditiva
   activa y validada por su suite de migraciones sobre bases temporales.
3. Resolver traducciones de errores contractuales y acordar el criterio conservador
   de cambio de condiciones/protocolo sync en composición. No se ajustaron contratos.
4. Incorporar proxy/redes/grants/variables y CI bajo coordinación.
5. Repetir migraciones/concurrencia en PG17 y recorrido completo con JWKS, Assistant
   y Nginx reales desde dos navegadores; probar fallos Redis/LLM/Sales independientes.
6. Reproducir ejemplos de C-06, adjuntar evidencia integrada y cerrar su casilla.

No se ejecutaron Docker, CI remota, navegador real ni integración trilateral de
Etapa II. No se usaron bases persistentes del proyecto. Se conserva esta distinción
como condición de revisión técnica, sin atribuir éxito a verificaciones pendientes.
