# Etapa I · bloques A y B — ejecución en Ubuntu

**Estado histórico al 09/12/2026: bloque A cerrado con éxito real en Ubuntu (tercer intento).** Compose validado, imágenes construidas, aislamiento B6 aprobado, PostgreSQL 17.12 y RabbitMQ operativos, las tres APIs y ambos workers saludables, y smoke funcional `PASS` completo (salida registrada abajo).

**Estado del bloque B al 09/12/2026: cerrado exitosamente en Ubuntu.** Corrida `etapa1-097dc21845bab49433dea0dcc57a4aaf`. Se construyeron las tres imágenes Docker, finalizaron migraciones y aprovisionamiento, y quedaron operativos Identity, Event, Sales, RabbitMQ, PostgreSQL, Outbox Worker, Expiration Worker y Sales Consumer. El smoke real comprobó persistencia y deduplicación asíncrona junto con el flujo REST previo. Compra de prueba: `1ef3fc4f-2834-4f3b-8298-159e642865f0`. La validación real específica de DLQ no formó parte del smoke y permanece pendiente. Para repetir, usar el mismo usuario SSH, con Docker local, Compose, Bash, OpenSSL y Python 3. No usar el Compose habitual ni ejecutar estos comandos dentro del Dev Container.

```bash
cd /home/pablo/ticketera
run() { bash integration/etapa-1/run.sh "$@"; }
run prepare && run validate && run up && run smoke
```

`prepare` reserva un identificador aleatorio y guarda las credenciales de Event, Sales, Outbox y la credencial RabbitMQ independiente de `sales-consumer` en `/dev/shm/ticketera-etapa1-<uid>` (directorio 0700). `validate` comprueba silenciosamente el modelo Compose; `up` construye imágenes con tags por corrida, crea los contenedores detenidos e inspecciona los recursos de B6 antes de iniciar sus jobs. El preparador offline de Identity genera en tmpfs la RSA, JWKS y credenciales de Identity. Solo la API de Identity monta su clave de firma en ejecución; los verificadores obtienen las claves públicas por HTTP. Issuer `ticketera-identity`, audiencias `ticketera-api` y `ticketera-internal`, TTL interno 120 s. HTTP interno se habilita explícitamente para `test` en la red aislada. RabbitMQ Management se usa para aprovisionar permisos y solo es accesible dentro de esa red. Ningún puerto se publica en el host.

**Base de datos.** PostgreSQL 17 guarda `PGDATA` en RAM. La única base de aplicación conserva el nombre que comprueban las guardas de B6 (`identity_b6_test_<run>`). El coordinador comprueba `identity_fixture.marker` y ejecuta la migración Identity. Solo después, `domains` verifica corrida y marcador, retira las dos tablas señuelo de cada esquema sin `CASCADE` y entrega `events` y `sales` a sus migradores. Los runtimes reciben `CONNECT`, `USAGE` y DML de negocio, sin `CREATE` de base ni permisos sobre tablas de otro dominio o sobre la versión Alembic. El fixture de prueba de Identity permite asignar `EVENT_OWNER` a la cuenta registrada antes del login, sin modificar el alta pública.

**Evidencia real obtenida (09/12/2026, tercer intento desde Ubuntu):**

```
PASS B6 isolation and tmpfs inspection
PASS availability, JWKS, customer registrations
PASS DRAFT, real readiness before/after inventory, public PUBLISHED
PASS reservation, confirmed payment, replay and two persisted tickets
PASS outbox routed to etapa1.probe
```

`up` terminó con código cero: jobs completados, APIs disponibles y workers iniciados. El smoke creó usuarios nuevos, verificó publicación rechazada sin inventario y aceptada con él, visibilidad pública, reserva, compra `CONFIRMED` y dos tickets con los mismos IDs en el replay y en la compra consultada. La cola de prueba recibió el mensaje del Outbox sin consumidor. Esto no prueba expiración bajo carga ni consumo por Sales.

**Incompatibilidades PostgreSQL 17/B6 resueltas durante la integración.** Las tres se localizaron en el coordinador B6 (`app/infrastructure/db/migration_online.py` y `integration/fixture.py` de Identity) y se corrigieron sin debilitar ninguna guarda:

1. **`marker_pkey` is not a sequence.** El filtro `relkind = 'S'` con `AND` dejaba que PostgreSQL reordenara predicados y evaluara `has_sequence_privilege()` sobre el índice de la PK del marcador. Solución: `CASE WHEN c.relkind = 'S' THEN … ELSE false END`, de modo que la función solo se evalúa sobre secuencias reales.
2. **Escritura heredada sobre `pg_catalog.pg_settings`.** PostgreSQL 17 concede `UPDATE` sobre esa vista a `PUBLIC` en `template0`; el migrador la heredaba y B6 la rechazaba como escritura ajena. Solución: `REVOKE UPDATE ON pg_catalog.pg_settings FROM PUBLIC` solo en la base efímera de la corrida, en la fase HARDEN.
3. **TOAST clasificados como ajenos.** Las tablas TOAST y sus índices de tablas Identity viven en `pg_toast` y aparecían como relaciones ajenas. Solución: atribuirlos a su tabla padre en `identity` por OID (`reltoastrelid` / `pg_index`), sin excluir `pg_toast` en bloque.

Diagnóstico sanitizado: `run logs` informa la guarda específica que falla (`setup-1 guard=<etiqueta>`) sin exponer secretos. Pruebas focalizadas: 5 casos para la guarda de secuencias y 41 para la ACL, diagnósticos y sanitización, todos en verde. El clúster temporal usado para reproducir los casos 2 y 3 se eliminó; no se tocaron bases persistentes.

**Deuda técnica del bloque A.** Advertencia de deprecación de Pika `BlockingConnection` observada en el worker Outbox: deuda técnica no bloqueante para esta etapa. La falta de consumidor Sales era un límite del bloque A y se aborda en el bloque B; no altera retroactivamente la evidencia anterior.

## Bloque B — flujo asíncrono Sales implementado y validado

**Componentes.** `sales-consumer` ejecuta `python -m app.workers.event_published_consumer`, separado de Sales API y Expiration Worker. La topología declara antes del arranque:

- exchange existente `ticketera.events` y routing key `event.published.v1`;
- cola durable `sales.event-published`, con `prefetch=1` y ACK manual;
- DLX durable `ticketera.sales.dead` y DLQ durable `sales.event-published.dlq`;
- usuario `sales-consumer` con `configure='^$'`, `write='^$'` y `read='^sales\.event-published$'`.

La migración Sales `0004_event_inbox` crea `sales.inbox_messages` y `sales.published_events`. Cada mensaje valida el JSON Schema compartido y metadatos AMQP. Inbox y proyección usan un único commit; el ACK es posterior. Duplicados por `messageId` no modifican filas; una versión igual/anterior con otro `messageId` deja Inbox pero no retrocede la proyección. Tres intentos con backoff acotan errores transitorios sobre la misma entrega; agotarlos o un error permanente produce `basic_reject(requeue=False)` hacia DLQ. La DLQ no tiene replay automático.

**Consistencia y autoridad.** La proyección es eventualmente consistente. El consumidor no crea inventario ni modifica disponibilidad, reservas, compras o tickets. Las validaciones REST y transacciones PostgreSQL existentes siguen decidiendo las operaciones críticas.

### Incompatibilidad inicial de credenciales entre Bloques A y B

La primera ejecución real del Bloque B comenzó con `run down && run prepare && run validate && run up && run smoke` sobre una corrida anterior del Bloque A. Falló porque `run.env` no contenía `SALES_BROKER_PASSWORD`, nueva variable obligatoria introducida por el Compose del Bloque B. Compose interpola el modelo completo incluso para `logs` y `down`, por lo que ambos comandos se detenían antes de contactar Docker; el error afectaba `services.sales-consumer.environment.SALES_SERVICE_RABBITMQ_URL`, `services.topology.environment.SALES_BROKER_PASSWORD` y `x-sales-amqp`.

Se corrigió exclusivamente `integration/etapa-1/run.sh`. Si la variable falta, **solo `logs` y `down`** generan un valor aleatorio efímero para satisfacer la interpolación: no se guarda en `run.env`, no es fijo y nunca se usa para abrir AMQP. `validate`, `up` y `smoke` no reciben fallback y siguen exigiendo credenciales reales. `prepare` genera `SALES_BROKER_PASSWORD` aleatorio e independiente de `BROKER_PASSWORD`. Así se pudo limpiar únicamente la corrida anterior, crear una nueva y completar exitosamente la integración documentada abajo, sin debilitar el arranque ni tocar recursos ajenos.

**Comandos exactos para repetir la validación real en Ubuntu desde una corrida nueva:**

```bash
cd /home/pablo/ticketera
run() { bash integration/etapa-1/run.sh "$@"; }
run prepare && run validate && run up && run smoke
```

`up` espera la salud de `sales-consumer`; `smoke` vuelve a comprobarla antes del flujo. El smoke crea una cola temporal antes de publicar, captura el mensaje real y consulta únicamente Inbox/proyección del esquema Sales. Después republica el mismo cuerpo y propiedades AMQP, publica un testigo con nuevo `messageId` y versión anterior, y comprueba una sola Inbox original y proyección/version/título/`updated_at` sin cambios. Finalmente repite la reserva, compra e idempotencia HTTP del bloque A.

**Evidencia real obtenida el 09/12/2026 en Ubuntu**, corrida `etapa1-097dc21845bab49433dea0dcc57a4aaf`:

```text
PASS B6 isolation and tmpfs inspection
PASS availability, JWKS, customer registrations
PASS Sales persisted event.published.v1 and deduplicated repeated messageId
PASS DRAFT, real readiness before/after inventory, public PUBLISHED
PASS reservation, confirmed payment, replay and two persisted tickets
PASS outbox routed to etapa1.probe
```

La construcción de las imágenes Identity/Event/Sales, las migraciones y el aprovisionamiento finalizaron exitosamente. Identity, Event, Sales, RabbitMQ, PostgreSQL, Outbox Worker, Expiration Worker y Sales Consumer quedaron operativos. Compra de prueba: `1ef3fc4f-2834-4f3b-8298-159e642865f0`.

El `PASS` de Sales acredita persistencia, procesamiento FIFO del duplicado y no regresión de versión en el flujo ejecutado. No acredita una caída real entre commit y ACK ni los escenarios DLQ: el smoke no inyectó mensajes inválidos ni agotó reintentos. Esos casos conservan sus pruebas focalizadas con dobles y la validación real específica de DLQ queda pendiente.

**Validación local ejecutada previamente, sin Docker:** 61 pruebas puras y 10 con bases PostgreSQL temporales, Ruff check/format focalizado, pip check, `bash -n`, compilación Python, parseo/asserts de Compose, `openspec validate etapa-1-core-ticketera --strict` y `git diff --check`. Las bases temporales se eliminaron. Esta evidencia complementa, y no sustituye, la ejecución real Ubuntu registrada arriba.

**Pendientes después del cierre del Bloque B:**

- regresión general del Bloque C;
- validación real específica de DLQ, no incluida en el smoke ejecutado;
- revisión de interfaz web;
- ratificación grupal de contratos y ADR;
- deprecación de Pika `BlockingConnection`;
- contador volátil de reintentos, que puede reiniciarse tras un crash;
- reprocesamiento manual de DLQ, sin replay automático.

**Si falla**, antes de limpiar:

```bash
bash integration/etapa-1/run.sh logs
```

Muestra estado, salud, código de salida y categorías de error por servicio, no cuerpos, DSN ni logs crudos. No compartir `docker inspect`, `compose config` expandido, archivos de entorno ni trazas de shell. Para repetir solo el flujo funcional sobre un arranque sano, ejecutar `run smoke`. Para repetir un arranque fallido, limpiar y comenzar por `prepare`.

**Limpieza**, también tras un fallo parcial:

```bash
bash integration/etapa-1/run.sh down
```

Elimina contenedores, red, volúmenes y tags de aplicación de esta corrida y su configuración en RAM. No elimina imágenes base ni la caché compartida del builder. Limpiar antes de reiniciar Ubuntu: `/dev/shm` es volátil.
