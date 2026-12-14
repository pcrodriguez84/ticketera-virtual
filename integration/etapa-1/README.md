# Etapa I · integración, demostración y reproducibilidad

Esta guía reproduce el núcleo de tres servicios. Para la entrega final con Assistant, caché y reanudación persistente usar la [guía de Etapa II](../etapa-2/README.md); no aplicar la limpieza de la corrida efímera a una demostración que deba conservar sus compras.

**Última validación en Ubuntu:** `etapa1-daab106afa199e837edc82cd44a8c314`, frontend en `127.0.0.1:8081`, compra `fc888bb3-ed43-434c-acb8-088338e12de7`. La [matriz de cierre](../../docs/cumplimiento-etapa-1.md) documenta los resultados del smoke y la corrección del falso rechazo de `prepare`.

## Estado de cierre C2 — evidencia real del 09/12/2026

El recorrido manual desde un navegador Windows, mediante túnel SSH hacia Ubuntu y `WEB_PORT=8081`, completó correctamente: HTTP 200 de Nginx; registro e inicio de sesión; asignación de `EVENT_OWNER` con `run organizer`; creación de **Fiesta de la Cerveza**; inventario `GENERAL` de 100 entradas; publicación y catálogo; registro de comprador; reserva y pago simulado de dos entradas; compra `CONFIRMED`; dos tickets con UUID diferentes; disponibilidad final **98/100**; y visualización de la compra y sus tickets en **Mis entradas**. Se utilizaron Identity, Event, Sales, PostgreSQL y RabbitMQ reales. Esta evidencia valida C2.4, no reemplaza la regresión automatizada final ni la nueva ejecución de CI.

**Corrección Docker comprobada:** inicialmente `web` estaba conectada únicamente a `isolated`, declarada `internal: true`, y el puerto no era accesible desde el túnel. Se agregó la red bridge `frontend`, conectada exclusivamente a `web`, manteniendo la red interna y la publicación solo sobre loopback. Se recreó únicamente el contenedor web, sin reconstruir microservicios ni eliminar datos; después se comprobó HTTP 200 y todo el recorrido anterior.

## 1. Requisitos y compatibilidad

Ejecutar estos comandos desde un **host con acceso al daemon Docker**, no dentro del Dev Container:

- Git y acceso autorizado al repositorio privado.
- Docker Engine para contenedores Linux y Docker Compose v2, con soporte para `docker compose --wait` y las opciones utilizadas por `run.sh`.
- Bash, Python 3 y OpenSSL en el host.
- Acceso a red para obtener imágenes base y dependencias durante la primera construcción; puerto loopback elegido libre (se recomienda `8081`).
- No se requieren Python de los microservicios, PostgreSQL, RabbitMQ, Nginx, Node.js ni credenciales preexistentes en el host. Tampoco se requiere copiar `.env` ni abrir el Dev Container para esta integración.

**Verificado:** Ubuntu Server 24.04 con Docker/Compose y acceso desde Windows mediante túnel SSH. **No verificado todavía:** las computadoras de los demás integrantes, Windows/WSL 2 como host directo, macOS y otras distribuciones. `run.sh` usa `/dev/shm`, `id -u` y utilidades GNU, por lo que no se promete ejecución nativa en Windows o macOS. En WSL 2 u otro host deberá comprobarse previamente la existencia de `/dev/shm` y la compatibilidad de Docker; el túnel SSH es solo una alternativa de acceso, no un requisito universal.

## 2. Clonar o actualizar la base común

Una vez integrada la Etapa I mediante Pull Request, `test` será la base común de Etapa II. Para una clonación nueva:

```bash
git clone https://github.com/pcrodriguez84/ticketera-virtual.git
cd ticketera-virtual
git switch test
git pull --ff-only origin test
```

Para actualizar un clon existente, desde la raíz del repositorio:

```bash
git switch test
git pull --ff-only origin test
```

Cada incremento posterior parte de esa base actualizada:

```bash
git switch -c feature/<descripcion-corta>
```

Mientras el PR de Etapa I esté pendiente, no se debe afirmar que `test` ya contiene este cierre; la revisión se realiza sobre `integration/etapa-1`. No trabajar directamente sobre `test` ni incorporar Etapa II en esta rama de cierre.

## 3. Preparar y arrancar una corrida desde cero

Desde la raíz del clon, en el host Docker:

```bash
export WEB_PORT=8081
bash integration/etapa-1/run.sh prepare
bash integration/etapa-1/run.sh validate
bash integration/etapa-1/run.sh up
```

`prepare` genera un identificador aleatorio de corrida, credenciales efímeras y el archivo privado `run.env` en `/dev/shm/ticketera-etapa1-<uid>`. **También conserva `WEB_PORT` para toda la corrida**; si no se define, usa `8081`. Así, `validate`, `up`, `organizer`, `smoke`, `logs` y `down` ejecutados después desde otra terminal emplean el mismo proyecto y puerto. Para cambiar el puerto hay que limpiar esa corrida y hacer un nuevo `prepare`: no se modifica una corrida activa.

Acciones disponibles:

| Comando, siempre con `bash integration/etapa-1/run.sh …` | Propósito |
|---|---|
| `prepare` | Reservar una corrida nueva y generar configuración/credenciales efímeras; falla si este usuario ya tiene una corrida preparada. |
| `validate` | Validar el modelo Compose antes de construir o iniciar recursos. |
| `up` | Comprobar colisiones, construir las imágenes por corrida, crear e inspeccionar los recursos detenidos e iniciar todo el sistema. |
| `organizer` | Asignar `EVENT_OWNER` al email ya registrado indicado en `ETAPA_G_OWNER_EMAIL`. |
| `smoke` | Ejecutar el flujo automatizado con usuarios efímeros y comprobar REST, Outbox, Inbox, deduplicación, compra y tickets. Es opcional para la demo manual y agrega datos a la corrida. |
| `logs` | Mostrar estados y categorías sanitizadas de error; no vuelca secretos ni logs crudos. |
| `down` | Eliminar exclusivamente los recursos y datos de la corrida preparada por este usuario. |

`up` no utiliza el Compose persistente habitual. Construye Identity, Event, Sales y la web con tags propios; prepara PostgreSQL 17 en tmpfs, esquemas y migraciones por dominio; genera las claves RSA/JWKS y credenciales de servicio sin valores fijos versionados; aprovisiona RabbitMQ, colas, DLQ, usuarios y permisos; e inicia las tres APIs, Outbox Worker, Expiration Worker, Sales Consumer y Nginx. La clave privada se monta únicamente en Identity.

La inspección previa al arranque admite las dos redes por corrida: `isolated`, interna, para la infraestructura y servicios, y `frontend`, bridge, conectada **solo a `web`**. Verifica que ningún servicio interno publique puertos y que Nginx exponga únicamente `127.0.0.1:${WEB_PORT}:80`. Las credenciales, datos, redes, contenedores y tags son efímeros y específicos de la corrida; no se adoptan recursos de otra ejecución.

## 4. Acceso y recorrido funcional

En el mismo host Docker, abrir `http://127.0.0.1:8081`. Si se eligió otro puerto en `prepare`, usar ese valor. Desde otra computadora, una opción es crear un túnel hacia el host donde ya corre Docker:

```bash
ssh -N -L 8081:127.0.0.1:8081 usuario@host-ubuntu
```

Luego abrir `http://127.0.0.1:8081` en el navegador local. El usuario, host y credenciales SSH los provee cada integrante; no forman parte del repositorio. Si el host Docker es accesible directamente, no hace falta túnel. Nginx sirve el HTML/CSS/JavaScript y actúa como proxy same-origin `/api/identity`, `/api/event` y `/api/sales`; bloquea las rutas `/internal/` desde el navegador. El JWT se obtiene por login y los backends mantienen la autorización efectiva.

Recorrido manual:

1. Registrar una cuenta e iniciar sesión. El alta pública recibe `CUSTOMER`.
2. Para convertir esa misma cuenta en organizador, ejecutar desde otra terminal del host, sin detener la corrida:

   ```bash
   export ETAPA_G_OWNER_EMAIL='email-registrado@example.com'
   bash integration/etapa-1/run.sh organizer
   unset ETAPA_G_OWNER_EMAIL
   ```

   Cerrar y volver a iniciar sesión para obtener un JWT nuevo con `EVENT_OWNER`. No hay alta privilegiada pública ni credenciales fijas.
3. Crear un borrador con fechas futuras, configurar una zona `GENERAL` y publicarlo. La interfaz mínima no representa gráficamente asientos `NUMBERED`.
4. Registrar/iniciar sesión como comprador, consultar el catálogo y la disponibilidad, reservar y confirmar el pago simulado.
5. Consultar **Mis entradas**. Sales no ofrece listado de compras: la web guarda identificadores por usuario en `localStorage` y consulta `GET /v1/purchases/{id}`; también permite recuperar una compra por ID. No es un historial compartido entre navegadores. El token se conserva en `sessionStorage` y se elimina al cerrar sesión.

La demostración no incluye gestión administrativa completa desde el frontend, pagos reales ni funciones de Etapas II/III. `#chatbot-etapa-2` permanece vacío y reservado.

## 5. Diagnóstico y limpieza

Ante un fallo, antes de limpiar:

```bash
bash integration/etapa-1/run.sh logs
```

Para repetir el flujo automatizado sobre un arranque sano, usar `smoke`. Para repetir un arranque fallido, limpiar y comenzar nuevamente por `prepare`.

**Advertencia de datos:** el siguiente comando elimina contenedores, ambas redes, volúmenes tmpfs, base PostgreSQL, mensajes RabbitMQ, usuarios/compras de la demo, tags de aplicación y configuración en RAM **de esa corrida**:

```bash
bash integration/etapa-1/run.sh down
```

No elimina imágenes base ni la caché compartida del builder, ni recursos de otros proyectos. No ejecutarlo si se necesita conservar la evidencia o el entorno operativo. Limpiar antes de reiniciar el host si se quiere liberar también la configuración volátil de `/dev/shm`.

---

## Antecedentes históricos de los bloques A y B

**Estado histórico al 09/12/2026: bloque A cerrado con éxito real en Ubuntu (tercer intento).** Compose validado, imágenes construidas, aislamiento B6 aprobado, PostgreSQL 17.12 y RabbitMQ operativos, las tres APIs y ambos workers saludables, y smoke funcional `PASS` completo (salida registrada abajo).

**Estado del bloque B al 09/12/2026: cerrado exitosamente en Ubuntu.** Corrida `etapa1-097dc21845bab49433dea0dcc57a4aaf`. Se construyeron las tres imágenes Docker, finalizaron migraciones y aprovisionamiento, y quedaron operativos Identity, Event, Sales, RabbitMQ, PostgreSQL, Outbox Worker, Expiration Worker y Sales Consumer. El smoke real comprobó persistencia y deduplicación asíncrona junto con el flujo REST previo. Compra de prueba: `1ef3fc4f-2834-4f3b-8298-159e642865f0`. La validación real específica de DLQ no formó parte del smoke y permanece pendiente. Para repetir, usar un host Linux compatible con Docker local, Compose, Bash, OpenSSL y Python 3. No usar el Compose habitual ni ejecutar estos comandos dentro del Dev Container.

```bash
cd ticketera-virtual
run() { bash integration/etapa-1/run.sh "$@"; }
run prepare && run validate && run up && run smoke
```

`prepare` reserva un identificador aleatorio y guarda las credenciales de Event, Sales, Outbox y la credencial RabbitMQ independiente de `sales-consumer` en `/dev/shm/ticketera-etapa1-<uid>` (directorio 0700). `validate` comprueba silenciosamente el modelo Compose; `up` construye imágenes con tags por corrida, crea los contenedores detenidos e inspecciona los recursos de B6 antes de iniciar sus jobs. El preparador offline de Identity genera en tmpfs la RSA, JWKS y credenciales de Identity. Solo la API de Identity monta su clave de firma en ejecución; los verificadores obtienen las claves públicas por HTTP. Issuer `ticketera-identity`, audiencias `ticketera-api` y `ticketera-internal`, TTL interno 120 s. HTTP interno se habilita explícitamente para `test` en la red aislada. RabbitMQ Management se usa para aprovisionar permisos y solo es accesible dentro de esa red. En la configuración actual solo `web` publica un puerto, siempre sobre loopback; PostgreSQL, RabbitMQ y las APIs no publican puertos en el host.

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
cd ticketera-virtual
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

**Pendientes abiertos al cierre documental C2:**

- regresión final de la versión actual y nueva ejecución de GitHub Actions;
- arranque desde cero con los scripts finales y reproducción en las computadoras de los compañeros;
- validación real específica de DLQ, no incluida en el smoke ejecutado, aunque existen pruebas focalizadas;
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

Elimina contenedores, redes, volúmenes y tags de aplicación de esta corrida y su configuración en RAM. No elimina imágenes base ni la caché compartida del builder. Limpiar antes de reiniciar Ubuntu: `/dev/shm` es volátil.
