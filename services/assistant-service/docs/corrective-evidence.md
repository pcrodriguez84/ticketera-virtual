# BUILD correctivo post-revisión — Bloque C

Base contractual `42bf450`, rama `feature/assistant-tools-ui`. Sin commit, push,
PR, Docker ni acceso a bases/servicios compartidos. Este registro complementa el
[BUILD inicial](build-evidence.md); sus 1473 pruebas son antecedentes, no se suman
a la nueva corrida como si fueran pruebas nuevas.

## Hallazgos y resolución

| Hallazgo | Corrección y evidencia |
|---|---|
| B-01 | Snapshot de token, generación y titular para solicitudes y continuaciones privadas. Consulta por ID, historial, chat, confirmación y flujos originales verifican pertenencia antes de renderizar o persistir. Se prueban cambios reales A -> logout -> login B en ambos puntos de espera de consulta/confirmación. La propiedad de controles por petición evita que un finally antiguo desbloquee el formulario nuevo. |
| B-02 | Contador durable de despachos; separación intento/operación; reserva incierta + replay 409 -> UNKNOWN/504, no REJECTED. Claims perdidos se comprueban explícitamente. Éxito Sales válido puede resolver un estado incierto desde un claim anterior; ningún resultado tardío sobrescribe un terminal. Prueba determinista con original bloqueado, lease vencida, replay rechazado y éxito posterior del original. |
| I-01 | Canonización de UUID antes de guardar nuevas propuestas; comparación de recibos por identidad UUID y búsqueda de reserva insensible a capitalización. Pruebas preservan literalmente cuerpos/keys ya persistidos con UUID mayúsculas, tanto reserva como compra. |
| I-02 | Cursor exige lista de cuatro elementos, versión int exacta y campos str antes de conversiones. Catorce casos adicionales de tipos JSON incorrectos responden AppError 422. |
| I-03 | El helper API comprueba el snapshot antes de procesar un 401; una respuesta antigua no elimina el token de B. Prueba DOM específica. |
| I-04 | Preparación NUMBERED también rechaza códigos repetidos entre selecciones, conforme al validador vigente de Sales; prueba verifica que no se guardó acción alguna. |
| I-05 | Generación propia del historial, descarte de páginas anteriores, solicitud compartida por generación y deduplicación por ID. Prueba bloquea una página vieja, refresca y comprueba que se usa el cursor nuevo. |
| I-06 | Fixtures completas y tickets UUID válidos. Cada intercambio HTTP del doble se valida con los esquemas aprobados (incluye Identity); se comprueban peticiones además de respuestas. Prueba negativa de ticket inválido. |
| M-01 | La consulta por ID reutiliza la tarjeta ya renderizada para esa compra; prueba DOM de ausencia de duplicados. |
| M-02 | Sigue documentada en `block-c.md`: congelar DDL en la futura revisión histórica de A. La plantilla continúa inactiva, sin head inventado. |

## Consistencia de la confirmación

El cuerpo Sales se serializa al preparar y nunca se vuelve a generar al confirmar.
`dispatch_count` se incrementa en la misma transacción que DISPATCHING, antes del
HTTP. Al recuperar, se reutilizan los mismos bytes y la misma Idempotency-Key.

Una reserva solo puede fijar un rechazo definitivo si fue el único despacho y su
claim sigue siendo propio. Después de incertidumbre/replay se conserva UNKNOWN
ante un 409 no persistido por Sales. Las compras reconocen como terminales los
tres rechazos idempotentes del contrato Sales. Un 201 válido tiene evidencia durable
por clave: se persiste éxito bajo lock aun si llegó de un claim anterior, siempre
que la operación no sea ya terminal. Un claim perdido que entrega un error recibe
el resultado ya asentado o RESULT_UNKNOWN, no su error local como verdad final.

No hay locks SQL durante llamadas HTTP ni retry automático del LLM. La confirmación
sigue fuera de las siete herramientas. No se cambió código transaccional de Sales.

## Pruebas focalizadas ejecutadas

```sh
/tmp/ticketera-block-c/bin/python services/assistant-service/scripts/run_local_tests.py -k 'cursor or numbered_codes or uuid_canonicalization or replay_rejection or late_rejection or lost_claim'
C_TEST_PYTHON=/tmp/ticketera-block-c/bin/python NODE_PATH=/tmp/ticketera-block-c-ui/node_modules node --test --test-name-pattern='B-01|I-03|I-05|I-06|M-01' services/web/tests/assistant.test.cjs
```

- Backend focalizado: **20 Sales + 5 Assistant passed**; el resto quedó
  `deselected` deliberadamente por el filtro (no son ejecuciones aprobadas).
- DOM focalizado: **10 passed**.
- Las cuatro pruebas backend adicionales de rechazo único, recuperación tras
  timeout/reinicio, inmutabilidad terminal y UUID de compra se ejecutaron luego
  dentro de la suite completa de C.
- La primera ejecución DOM detectó dos errores de selección en las pruebas nuevas:
  el selector encontraba el botón oculto del checkout original en vez del de chat.
  Se acotó a `#chat-cards`; los dos escenarios pasaron después y en la corrida final.

## Suite C y regresión Sales finales

```sh
/tmp/ticketera-block-c/bin/python services/assistant-service/scripts/run_local_tests.py
C_TEST_PYTHON=/tmp/ticketera-block-c/bin/python NODE_PATH=/tmp/ticketera-block-c-ui/node_modules node --test services/web/tests/assistant.test.cjs
```

| Suite | Resultado final | Duración |
|---|---:|---:|
| Sales completa (incluye regresión Etapa I) | **355 passed**, 0 failed, 0 skipped | 88.87 s |
| Assistant C completa | **28 passed**, 0 failed, 0 skipped | 40.34 s |
| Web DOM completa | **18 passed**, 0 failed, 0 skipped | 76.98 s |
| **Total final del BUILD correctivo** | **401 aprobadas** | |

PostgreSQL **16.2 real**, cluster privado temporal por Unix socket. Fixtures
independientes y eliminables; se comprueba su eliminación y se detiene/elimina el
cluster al terminar. Concurrencia, claims y resultados se probaron en PostgreSQL,
no con un repositorio en memoria. El test HTTP de Sales real conserva el caso de
respuesta perdida después de commit y recuperación de compra desde otro proceso.
La intercalación B-02 usa un writer Sales doble con eventos/barreras deterministas;
su estado Assistant, sus claims y transacciones son PostgreSQL reales. No se
presenta ese doble como una corrida de concurrencia del proceso Sales desplegado.

Regresión transversal pertinente: flujo directo reserva/compra Etapa I en DOM,
login/cambio de sesión mediante Identity doble contractual, catálogo Event doble
contractual y recorrido HTTP real de reserva/compra/historial Sales. No se repitieron
las suites completas de Event/Identity: sus fuentes y contratos permanecieron
intactos; los 175/931 passed del BUILD anterior son antecedentes. No se acredita
integración con JWKS, Nginx, Redis, LLM ni navegador real de Etapa II.

Se mantienen los avisos heredados Starlette/HTTPX y el fallback de XDG_RUNTIME_DIR.
Tras la corrida inicial completa se añadió una prueba DOM de ownership del botón:
el finally del formulario A no debe habilitar el submit mientras B tiene un chat
pendiente. Se ajustó ese cierre y se repitió solo DOM (18 passed arriba); backend
permaneció intacto y conserva los resultados 355/28 de la corrida anterior.

## Controles adicionales

- Ruff E/F/I/UP/B y formato sobre Python C y Sales afectado: OK.
- `git diff --check`: sin salida, código 0.
- `pip check`: sin requisitos rotos.
- OpenAPI Assistant/Sales/Event: los tres válidos.
- Verificador de herramientas: 7 intercambios, 13 cuerpos, 5 negativos conformes.
- OpenSpec Etapas II e I con `--strict`: válidos.
- Diff de Event, Identity, contratos, Nginx, Compose, `.env.example` y CI: vacío.

## Archivos del BUILD correctivo

Relativos a `services/assistant-service/`:

```text
app/actions/models.py
app/actions/preparations.py
app/actions/repository.py
app/actions/sales_client.py
app/actions/service.py
tests/test_actions.py
docs/block-c.md
docs/build-evidence.md
docs/corrective-evidence.md (nuevo)
```

También:

```text
services/sales-service/app/core/purchase_cursor.py
services/sales-service/tests/test_purchase_cursor.py
services/sales-service/docs/purchase-history.md
services/web/index.html
services/web/tests/assistant.test.cjs
services/web/tests/validate_http.py (nuevo)
services/web/docs/assistant-flow.md
```

El árbol mantiene además los cambios del BUILD inicial, aún sin stage/commit.
OpenSpec sigue 5/19: C-01…C-05 marcadas, C-06 abierta; A/B/I sin casillas nuevas.

## Riesgos residuales e integración

1. Repetir persistencia/migraciones en PostgreSQL 17 con el ensamblado de A.
2. Integrar `dispatch_count` en la migración definitiva sin suponer un head. Si ya
   existiera una tabla de la versión previa, usar migración aditiva y backfill
   conservador de intentos desconocidos; nunca eliminar acciones pendientes.
3. Una reserva incierta sin éxito recuperable puede continuar UNKNOWN si Sales solo
   devuelve rechazos no persistidos. Se prioriza no anunciar un falso resultado
   terminal; la reconciliación requiere coordinación, no otra clave ni otra compra.
4. A conserva JWT/middleware, composición, normalización de errores y privacidad LLM.
   Siguen pendientes proxy, grants, CI y mapeos contractuales previamente documentados.
5. C-06 e integración I-01…I-03 continúan pendientes de APIs reales y dos navegadores.

**Dictamen del BUILD correctivo:** B-01/B-02, I-01…I-06 y M-01 resueltos y verificados.
APTO CON OBSERVACIONES para revisión final y posterior COMMIT del alcance C;
no equivale a declarar terminada la integración de Etapa II. No se hizo commit.
