# Etapa I · bloque A — ejecución en Ubuntu

**Estado al 09/12/2026: bloque A cerrado con éxito real en Ubuntu (tercer intento).** Compose validado, imágenes construidas, aislamiento B6 aprobado, PostgreSQL 17.12 y RabbitMQ operativos, las tres APIs y ambos workers saludables, y smoke funcional `PASS` completo (salida registrada abajo). Para repetir, usar el mismo usuario SSH, con Docker local, Compose, Bash, OpenSSL y Python 3. No usar el Compose habitual.

```bash
cd /home/pablo/ticketera
run() { bash integration/etapa-1/run.sh "$@"; }
run prepare && run validate && run up && run smoke
```

`prepare` reserva un identificador aleatorio y guarda las credenciales de Event, Sales y RabbitMQ en `/dev/shm/ticketera-etapa1-<uid>` (directorio 0700). `validate` comprueba silenciosamente el modelo Compose; `up` construye imágenes con tags por corrida, crea los contenedores detenidos e inspecciona los recursos de B6 antes de iniciar sus jobs. El preparador offline de Identity genera en tmpfs la RSA, JWKS y credenciales de Identity. Solo la API de Identity monta su clave de firma en ejecución; los verificadores obtienen las claves públicas por HTTP. Issuer `ticketera-identity`, audiencias `ticketera-api` y `ticketera-internal`, TTL interno 120 s. HTTP interno se habilita explícitamente para `test` en la red aislada. Ningún puerto se publica en el host.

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

**Pendientes y deuda técnica.** El consumidor RabbitMQ de Sales no está implementado: corresponde al bloque B. Advertencia de deprecación de Pika `BlockingConnection` observada en el worker Outbox: deuda técnica no bloqueante para esta etapa.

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
