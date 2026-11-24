# Migraciones Identity — B3-A offline

Estado: configuración y revisión inicial preparadas para revisión. B3-B no está
autorizado. `migrations/env.py` rechaza incondicionalmente el modo online antes de
crear un Engine o leer credenciales. No existe un flag que permita saltar ese
bloqueo. La aplicación y `/health` no importan ni invocan migraciones.

## Uso autorizado sin conexión

Desde `services/identity-service/`, con el venv existente:

```bash
.venv/bin/python -m alembic -c alembic.ini heads
.venv/bin/python -m alembic -c alembic.ini history
.venv/bin/python -m alembic -c alembic.ini upgrade head --sql
.venv/bin/python -m alembic -c alembic.ini downgrade 0001_create_identity_tables:base --sql
```

Estos comandos imprimen SQL; no lo ejecutan. El dialecto PostgreSQL no requiere
URL. No canalizar su salida a un cliente de base en B3-A.

## Configuración y alcance

- Alembic usa `context.config` y rutas relativas al `alembic.ini` del servicio.
- Metadatos: exactamente `identity.users` e `identity.user_roles` de B2.
- Versionado: `identity.alembic_version`, administrado por Alembic.
- `include_schemas=True`; `include_name` excluye esquemas y tablas ajenos antes
  de reflexión. `include_object` limita también columnas/restricciones/índices.
- Se validan las claves de metadatos y destinos FK antes de generar SQL.
- El hook de autogeneración permite únicamente creación de las dos tablas y su
  reversión propia. Cualquier otra operación (incluso un cambio legítimo futuro),
  SQL libre o destino externo requiere revisar/ampliar expresamente la política.
- Los filtros no constituyen un sandbox para revisiones manuales. La revisión
  inicial se comprueba mediante SQL compilado y comparación con metadatos B2.
- No hay defaults, extensiones, triggers, cascadas ni DDL dinámico derivado de
  modelos o roles actuales dentro de la revisión histórica.

`MigrationSettings` es configuración separada, reservada para el futuro online.
Solo lee `IDENTITY_SERVICE_MIGRATIONS_DATABASE_URL` cuando se solicita
explícitamente. No lee `.env`, `DATABASE_URL` ni `POSTGRES_*`. Exige driver
`postgresql+psycopg`, host, usuario y base explícitos; no admite query parameters
en esta primera versión para impedir sustitución indirecta del destino. No hay
credenciales predeterminadas. El DSN es secreto y los errores son genéricos.
Validar una URL no acredita que la base sea descartable.

## Bootstrap, versionado y transacciones

El esquema debe existir ANTES de que Alembic prepare su tabla de versión; por
eso el bootstrap pertenece al entorno y no a `upgrade()` de la revisión.

Offline, el upgrade desde base emite un único `BEGIN`, bootstrap del esquema,
versionado, DDL de ambas tablas y un único `COMMIT`. El downgrade explícito
`0001_create_identity_tables:base` no crea esquemas y elimina roles antes de
usuarios. Alembic elimina su fila de versión; conserva su tabla y el esquema.

Verificado con Alembic 1.20.1. Versiones anteriores de Alembic pueden emitir un
DROP de la tabla de versión al generar downgrade offline; las pruebas exigen
su conservación y deben pasar con cada versión resuelta antes de utilizar su
SQL. No se garantiza todo el rango declarado solo por probar una versión.

Para B3-B se propone, aún SIN implementar:

1. Verificar procedencia Docker y autorización antes de conectar.
2. Sobre la conexión exacta que recibirá Alembic, abrir una transacción explícita.
3. Realizar consultas de identidad/versión de solo lectura, fijar `search_path`
   local controlado y ejecutar bootstrap únicamente para upgrade.
4. Configurar Alembic dentro de esa transacción externa, con DDL transaccional y
   sin transacciones por revisión. Su `begin_transaction()` debe reconocer la
   transacción externa, sin confirmarla intermediadamente.
5. Confirmar únicamente al finalizar todo; ante excepción, rollback integral.

No ejecutar primero una consulta que dispare autobegin y después intentar abrir
otra transacción. No usar autocommit ni commits para preparar el esquema. Las
operaciones de inspección/autogeneración no deben crear el esquema. Primero
aplicar el upgrade aprobado para comparar con una base vacía.

Este protocolo necesita una prueba real de fallo inducido: el SQL compilado no
demuestra rollback ni atomicidad efectivos.

## Propuesta B3-B pendiente de autorización

No se crea todavía una herramienta de gestión Docker ni un Compose adicional.
Antes de implementarlos, confirmar disponibilidad y modo de acceso desde el
entorno de desarrollo. Recursos propuestos:

- Imagen PostgreSQL 17, registrar tag y digest resueltos.
- Contenedor y red exclusivos por ejecución, etiquetas con ID y token aleatorios.
- Base `identity_b3_test_<id>`, datos en tmpfs, sin volumen persistente ni montajes
  del workspace. Sin redes del Compose raíz ni recurso `ticketera-postgres`.
- Sin puertos publicados por defecto. Si la ejecución desde host lo requiere,
  aprobar un puerto dinámico ligado únicamente a loopback.
- Secretos efímeros inyectados sin incluirlos en Git, DSN de logs o argumentos.
- Cuenta administrativa solo para bootstrap del fixture; migrador no superusuario
  con privilegios propios. Señuelos `events`/`sales` propiedad de otra cuenta,
  creados exclusivamente en esa base de prueba.

Antes del SQL: autorización para esa ejecución, inspección del ID Docker,
imagen, etiquetas, tmpfs, redes, endpoint y ausencia de almacenamiento persistente.
El endpoint debe derivarse del recurso recién creado, no de una URL arbitraria.
Un nombre `test` o una variable booleana no bastan.

Antes del DDL: corroborar por SELECT PostgreSQL major 17, base/usuario esperados,
marcador aleatorio del fixture y permisos. Esto requiere consultas: no se afirma
que puedan verificarse propiedades internas sin enviar SQL. Usar la misma
conexión verificada para Alembic.

Secuencia prevista: upgrade, inspección de catálogo, current, check sin diff,
segundo upgrade sin cambios, downgrade a base, segundo downgrade sin cambios,
nuevo upgrade. Además: fallos transaccionales inducidos, integridad con fixtures
sintéticos, collation real y comparación de catálogos externos antes/después.
No consultar filas de los señuelos. Capturar SQL distinguiendo reflexión de
catálogos de acceso a tablas de negocio. Limpiar exclusivamente los IDs creados,
sin `prune` ni comandos contra recursos compartidos.

Solo PostgreSQL real puede acreditar ejecución de restricciones, collation e
igualdad Unicode, permisos, idempotencia operacional, aislamiento real y rollback.
Autogeneración contra catálogo real también queda pendiente. El mínimo de un rol,
repositorio y commit conjunto son B4; concurrencia y clasificación de errores de
integridad, B5. Hash y endpoints de negocio corresponden a etapas posteriores.
