# Bitácora local — Identity Service

## 2026-11-24 — Etapa A

### Autorización y asistencia

- Implementación asistida por OpenCode (modelo `openai/gpt-6.1-sol`).
- El integrante autorizó BUILD exclusivamente para Etapa A: liveness, factoría,
  configuración propia, errores, correlación, logging y pruebas.
- Revisión humana del resultado pendiente. No se avanzó a Etapa B.
- Archivos limitados a `services/identity-service/`; sin cambios en contratos,
  OpenSpec compartido, otros servicios ni infraestructura raíz.

### Decisiones de implementación

- `create_app()` con settings inyectables y sin dependencias externas al arrancar.
- Configuración prefijada, sin carga del `.env` raíz.
- Middleware ASGI para correlación, duración monotónica y logs JSON a stdout.
- Plantillas de rutas en logs; nunca query string ni cuerpo ni autorización.
- Correlación acotada a ASCII seguro; valores inválidos se reemplazan por UUID.
- Errores de validación genéricos: no se serializa `exc.errors()`, que puede
  contener contraseñas. Excepciones HTTP tampoco reflejan detalles arbitrarios.
- Un fallo inesperado anterior al inicio de respuesta devuelve 500 sanitizado.
- Las rutas auxiliares para probar fallos no se incorporan a la app desplegable.

### Entorno y problemas encontrados

- Rama verificada: `feature/identity-service`; árbol inicialmente limpio.
- Python 3.12.16.
- La creación de venv en `/tmp/opencode/identity-stage-a-venv` falló por permisos.
- Se creó `.venv/` dentro del servicio (ignorado por Git). La preparación inicial
  y una instalación superaron el timeout; la instalación se completó al reintentar
  usando `python -m pip --python services/identity-service/.venv/bin/python install`
  con las dependencias declaradas. Ese comando apunta al venv, no instala globalmente.
- Versiones verificadas en la instalación: FastAPI 0.165.0, Starlette 1.10.0,
  Pydantic 2.14.4, pydantic-settings 2.16.3, Uvicorn 0.54.0,
  pytest 9.2.0, HTTPX 0.28.1 y Ruff 0.17.6.
- El primer format check detectó dos archivos; se corrigió el formato y se
  ejecutaron nuevamente los controles finales.

### Evidencia real

Directorio de ejecución: `services/identity-service/`.

| Comando | Resultado |
| --- | --- |
| `.venv/bin/python -m pytest` | **10 passed, 1 warning**, 26.14 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **10 files already formatted** |

Casos verificados: salud y rutas OpenAPI, configuración/prefijo y `.env` no cargado,
409 de aplicación, 401 HTTP, 500 inesperado, 404, 422 sin reflejar contraseña/campos
extra, correlación recibida/generada, logging estructurado sin secretos,
ruta desconocida sanitizada, correlación inválida y 405.

Warning observado: `StarletteDeprecationWarning: Using httpx with
starlette.testclient is deprecated; install httpx2 instead.` Se conserva HTTPX,
coherente con la convención existente del repositorio. No hubo pruebas fallidas.

### Limitaciones y revisión requerida

- Pruebas en memoria con TestClient; no se ejecutó un servidor de red ni Docker.
- Sin migraciones ni acceso a bases compartidas/persistentes.
- Sin pruebas de negocio/JWT/JWKS: esas funciones aún no están implementadas.
- OpenSpec Identity y acuerdos de email, roles privilegiados, TTL, claves y
  tokens internos pendientes para etapas posteriores.
- No se realizaron commit, push, merge ni cambios de rama.
- Sugerencia de commit, sujeta a decisión humana:
  `feat(identity): agregar base tecnica y pruebas de etapa A`.

## 2026-11-24 — Corrección mínima de diagnóstico de excepciones

El integrante autorizó corregir exclusivamente el logging de excepciones
inesperadas antes de revisar el cierre definitivo de Etapa A.

- Se agregó un registro JSON a nivel ERROR con `timestamp` UTC,
  `correlation_id`, `exception_type`, `module`, `function` y `line`.
- La ubicación corresponde al último frame de la excepción capturada. Solo se
  consultan metadatos de código; no se serializan mensajes, variables locales,
  cuerpos, headers ni la traza completa. No se utiliza `exc_info`.
- El diagnóstico pasa el filtro WARNING aunque el registro HTTP INFO se omita.
  Un nivel CRITICAL filtra ERROR conforme a la semántica estándar de logging.
- Se conserva exactamente la respuesta 500 genérica y su correlación. Si la
  respuesta ya comenzó, se registra el diagnóstico y se propaga el fallo, como
  antes; no se puede reemplazar una respuesta que ya está transmitiéndose.
- Se agregaron dos casos parametrizados (INFO/WARNING) que comprueban nivel
  ERROR, campos exactos, ubicación de origen, timestamp UTC, correlación,
  respuesta 500 intacta y ausencia de un secreto ficticio enviado en cuerpo y
  autorización y usado también como variable local y mensaje de excepción.
- Archivos ajustados: `app/core/logging.py`, `tests/test_stage_a.py` y esta bitácora.

### Resultados reales

Desde `services/identity-service/`, con `.venv/` aislado:

| Comando | Resultado final |
| --- | --- |
| `.venv/bin/python -m pytest` | **12 passed, 1 warning**, 25.91 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **12 files already formatted** |

La primera ejecución obtuvo 12 pruebas satisfactorias y Ruff señaló una línea
larga en el test; se corrigió y se repitieron todos los controles anteriores.
Persiste el warning de deprecación Starlette/HTTPX ya documentado.
No se amplió el alcance a negocio, JWT, persistencia ni Etapa B. No se realizaron
operaciones Git de integración. Revisión y aprobación definitiva pendientes.

## 2026-11-24 — Etapa B1: dominio, roles y email

### Autorización, alcance y asistencia

- Etapa A cerrada formalmente por el responsable y registrada en `8ca46e9`;
  documentación OpenSpec registrada en `5ac4abb`, pendiente de ratificación grupal.
  Las referencias a revisión pendiente anteriores son antecedentes históricos.
- Autorización explícita de BUILD solo para ID-B1.1/ID-B1.2: normalización y
  validación sintáctica de email, roles y User inmutable, unitarias y regresión A.
- Asistencia de OpenCode (`openai/gpt-6.1-sol`); revisión de B1 pendiente.
- Rama verificada `feature/identity-service`, árbol inicialmente limpio. No se
  modificaron OpenSpec ni sus casillas: la autorización prohíbe editarlos.

### Decisiones implementadas

- `app/domain/email.py`: `normalize_and_validate_email` exige string y devuelve
  exactamente `strip().lower()` después de validación sintáctica. No adopta el
  valor normalizado por la biblioteca (por ejemplo NFC/IDNA), no modifica puntos
  o sufijos + ni aplica reglas de proveedores. No convierte otros tipos a string.
- `email-validator>=2.2,<3.0` es la única dependencia directa agregada. Se usa con
  `check_deliverability=False` y sin admitir display names dentro del email.
  Los errores de biblioteca se traducen a `InvalidEmailError("Invalid email")`,
  sin incluir el valor original ni encadenar el mensaje de biblioteca al usuario.
- `app/domain/user.py`: `Role` es StrEnum con ADMIN/EVENT_OWNER/CUSTOMER.
  User es dataclass frozen, slots y argumentos por nombre. No importa FastAPI,
  SQLAlchemy ni componentes de infraestructura.
- id exige objeto UUID, sin convertir strings ni imponer versión o prohibición
  del UUID nulo. display_name exige string de 1–120 caracteres y se conserva
  exactamente, incluidos espacios; no agrega políticas de contenido.
- El constructor recibe roles mediante lista o tupla explícita para detectar
  duplicados antes de construir la tupla inmutable. Admite Role o sus strings
  exactos, convirtiéndolos a Role; rechaza duplicados, vacíos, desconocidos y
  contenedores ambiguos como un string o set. Copia defensiva de listas.
- No hay roles por defecto, jerarquía ni asignación automática de CUSTOMER.
  El registro público exclusivo CUSTOMER se implementará en C.
- created_at exige datetime con offset efectivo, se convierte a UTC preservando
  el instante y rechaza fechas que desborden al convertir. No genera UUID ni
  obtiene la hora actual automáticamente.
- `InvalidUserError` usa mensajes de invariantes sin reflejar entradas; el dominio
  no define estados HTTP ni depende de AppError. No incluye password/password_hash.

### Instalación aislada y problemas

Se usó el venv existente del servicio, sin instalaciones globales:

```text
python -m pip --python services/identity-service/.venv/bin/python install "email-validator>=2.2,<3.0"
```

Instalados email-validator 2.4.0 y dependencia transitiva dnspython 2.9.2; idna
3.20 ya estaba en el venv. dnspython es dependencia del paquete, pero la aplicación
no ejecuta comprobaciones DNS/MX. Las pruebas interceptan resolución DNS y
conexiones comunes para fallar si la validación intenta acceder a red.

Primera ejecución: 99 passed, 1 warning, 24.53 s. Ruff detectó líneas largas y
formato en los dos tests nuevos; se corrigieron y se repitió toda la suite y Ruff.

### Resultados reales finales

Directorio: `services/identity-service/`. 87 casos de dominio más 12 de Etapa A.

| Comando | Resultado |
| --- | --- |
| `.venv/bin/python -m pytest` | **99 passed, 1 warning**, 19.11 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **17 files already formatted** |
| `python -m pip --python .venv/bin/python check` | **No broken requirements found.** |

Warning existente: deprecación Starlette/HTTPX TestClient, sin cambios en esa
integración. No hubo pruebas fallidas. Se verificaron límites, tipos inválidos,
UUID, timezone efectivo, conversión UTC, inmutabilidad, copia defensiva de roles,
ausencia de roles implícitos, idempotencia y conservación de Unicode sin adoptar
normalización adicional de la biblioteca.

### Trazabilidad OpenSpec y cobertura pendiente

| Escenario | Cobertura de B1 | Pendiente fuera de B1 |
| --- | --- | --- |
| S01 | Normaliza antes del formato y conserva email normalizado en User | Persistir y devolver por API |
| S02 | Variantes equivalentes producen la misma clave de consulta | Repositorio y login reales |
| S03 | Error de dominio por tipo/formato inválido tras normalizar | Traducción HTTP 422 y ausencia de efectos externos |
| S08 | Conserva múltiples roles explícitos en memoria | Persistencia y round-trip |
| S09 | Ningún rol implica otros | Verificación persistente |
| S10 | Rechaza roles duplicados y desconocidos | Restricciones de integridad DB |
| S11 | Rechaza construcción sin roles | Operación transaccional sin commit parcial |

Las invariantes unitarias de B1 están verificadas. Los escenarios completos que
hablan de HTTP/persistencia quedan parcialmente cubiertos; no se marca ninguna
tarea OpenSpec ni se afirma completar B2/B4/C/D.

### Límites y decisiones pendientes

- No se implementaron bases, migraciones, repositorios, HTTP de negocio, hash,
  autenticación, JWT/JWKS ni alta privilegiada; no se inició B2.
- La sintaxis admitida corresponde a email-validator con los flags indicados;
  no demuestra existencia de buzón. La biblioteca aplica criterios sintácticos
  propios sobre Unicode y dominios especiales. Su resultado de normalización
  no es nuestra clave: solo strip/lower está autorizado. Esto puede conservar
  distintas representaciones Unicode de aspecto similar como identidades distintas.
- Unicidad global y atomicidad requieren PostgreSQL en etapas posteriores.
- Hash, claims, TTL, custodia/rotación de claves e identidad interna siguen pendientes.
- Solo se ajustaron archivos del servicio: pyproject, paquete domain, sus tests
  y esta bitácora. No se realizaron commit, push, merge ni cambios de rama.
- Solicitar revisión antes del cierre de B1; no avanzar automáticamente.

## 2026-11-24 — Etapa B2: modelos ORM y metadatos offline

### Autorización y alcance

- B1 fue cerrado por el responsable y registrado en
  `5a00df5915e7b68d25bcc60f5d796e200e10f972`. Las notas de revisión pendiente
  de la sección anterior describen el estado durante su desarrollo.
- Autorización explícita de BUILD B2 solo para modelos SQLAlchemy, metadatos,
  pruebas offline y esta bitácora. Revisión de B2 pendiente.
- Asistencia de OpenCode (`openai/gpt-6.1-sol`), rama `feature/identity-service`,
  árbol inicialmente limpio. Referencias ID-B2.1/ID-B2.2 tomadas de OpenSpec,
  sin modificar documentos ni casillas compartidas.

### Modelo y decisiones implementadas

- Base DeclarativeBase con MetaData propio, schema fijo identity y convención
  de nombres compatible con la usada por Event. No importa configuración,
  modelos ni código de otro servicio.
- Se registran exclusivamente identity.users e identity.user_roles mediante
  el paquete models; no se crea ningún objeto en una base real.
- users: id UUID (objeto UUID en Python), email TEXT COLLATE "C", display_name
  VARCHAR(120), password_hash TEXT y created_at DateTime(timezone=True), que
  compila a TIMESTAMP WITH TIME ZONE. Todas las columnas son NOT NULL.
- PK pk_users, UNIQUE uq_users_email y CHECK ck_users_display_name_length
  (`char_length(display_name) BETWEEN 1 AND 120`). No se declara otro índice
  redundante para email.
- user_roles: user_id UUID, role TEXT COLLATE "C", ambos NOT NULL; PK compuesta
  pk_user_roles; FK fk_user_roles_user_id_users a identity.users.id; CHECK
  ck_user_roles_role_allowed con ADMIN/EVENT_OWNER/CUSTOMER, derivado de Role.
- Sin ON DELETE CASCADE ni ON UPDATE. Relación bidireccional uno-a-muchos con
  back_populates, lazy="raise" y cascadas solo save-update/merge, sin delete
  ni delete-orphan. Colección lista para no ocultar asignaciones duplicadas.
- Email normalizado/validado en asignaciones ORM ordinarias mediante la función
  de B1. No hay una segunda implementación de strip/lower ni equivalencias nuevas.
  Los casos Unicode conservan las mismas diferencias que el dominio.
- No hay defaults Python/servidor, generación de UUID/fecha/hash, hashing,
  validadores de contraseña ni credenciales reales en los fixtures.
- El dominio User y su código permanecen intactos e independientes de SQLAlchemy.
  password_hash solo aparece como campo opaco en infraestructura.

### Dependencia e instalación aislada

Única dependencia directa nueva: `sqlalchemy>=2.0,<3.0`, compatible con Python
3.12. Instalación dirigida al venv existente, sin paquetes globales:

```text
python -m pip --python services/identity-service/.venv/bin/python install "sqlalchemy>=2.0,<3.0"
```

Versión instalada: SQLAlchemy 2.1.9; typing-extensions ya estaba instalado.
No se instalaron Alembic ni drivers PostgreSQL.

### Verificaciones y resultados reales

Se agregaron 23 casos offline, además de los 99 existentes de A/B1. Verifican
columnas, tipos, nullability, nombres/columnas de PK/UNIQUE/FK/CHECK, collation C,
ausencia de defaults, relaciones, cascadas y normalización de email tanto en
constructor como reasignación. Una asignación inválida no cambia el valor anterior.

El DDL se compila con postgresql.dialect() y CreateTable, sin ejecutar SQL.
Las pruebas bloquean construcción de Engine/Session y accesos comunes DNS/red
durante su ejecución. Solo se construyen objetos ORM transitorios en memoria.

Primera ejecución: 122 passed, 1 warning, 29.07 s; Ruff señaló formato, longitud
de líneas e imports en dos archivos nuevos. Se corrigieron y se repitió toda
la suite y los controles.

Directorio de ejecución final: `services/identity-service/`.

| Comando | Resultado final |
| --- | --- |
| `.venv/bin/python -m pytest` | **122 passed, 1 warning**, 26.46 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **24 files already formatted** |
| `python -m pip --python .venv/bin/python check` | **No broken requirements found.** |

Persiste únicamente el warning ya conocido de Starlette/HTTPX TestClient en A.
No hubo pruebas fallidas. No se utilizó SQLite ni se afirmaron garantías de
ejecución PostgreSQL a partir de las pruebas offline.

### Garantías diferidas y límites

- Declarar PK/FK/UNIQUE/CHECK/NOT NULL no prueba su ejecución real: B3/B4 deberán
  verificarla en PostgreSQL 17 descartable autorizado, incluidos collation C,
  igualdad Unicode, round-trip UUID/fechas y aislamiento del esquema.
- El validador ORM de email no sustituye la validación de aplicación ni garantiza
  normalización ante SQL directo, operaciones masivas o hidratación desde DB
  que omitan eventos de asignación. La ruta de escritura controlada será de B4.
- La relación ORM permite objetos transitorios sin roles o con filas duplicadas;
  no equivale a una operación de creación válida. B1 protege el dominio, la PK
  compuesta protegerá duplicados en DB y B4 validará el mínimo de un rol antes
  de un único commit conjunto. Rollback/atomicidad no se probaron en B2.
- NOT NULL de password_hash no demuestra algoritmo, formato ni seguridad de un
  hash. C implementará la producción de hashes tras aprobar la política.
- TIMESTAMPTZ conserva el instante; por sí solo no fuerza la representación de
  lectura en UTC. B4 reconstruirá el dominio respetando B1.
- No se crearon engines, sesiones, conexiones, migraciones, repositorios,
  casos de uso, endpoints, hashes, JWT ni JWKS. No se avanzó a B3.
- Solo se modificaron pyproject, infraestructura DB nueva, sus pruebas y esta
  bitácora. Sin cambios OpenSpec, contratos, Event/Sales o Compose raíz.
- Sin commit, push, merge ni cambios de rama. Solicitar revisión antes de cerrar B2.

## 2026-11-24 — Etapa B3-A: migraciones y validación exclusivamente offline

### Autorización y alcance

- B2 cerrado por el responsable en `fed190f5720967ce6959b0d436aa78766e85a660`.
  La revisión pendiente registrada anteriormente es histórica.
- BUILD autorizado solo para B3-A: dependencias, Alembic, revisión inicial,
  configuración independiente, filtros, pruebas y SQL offline. B3-B no autorizado.
- Asistencia de OpenCode (`openai/gpt-6.1-sol`). Árbol inicialmente limpio.
- No se modificaron modelos B2, OpenSpec, contratos, servicios ajenos ni Compose
  raíz. No se ejecutó Docker ni se abrieron conexiones PostgreSQL. No se crearon
  herramientas automáticas de operaciones destructivas.

### Decisiones implementadas

- Alembic propio con `context.config`, rutas del servicio y metadatos exactamente
  de `identity.users`/`identity.user_roles`. Versión en `identity.alembic_version`.
- Filtros de nombres previos a reflexión, filtros de objetos y validación
  fail-closed de operaciones autogeneradas. Para B3 solo se admite creación de
  tablas propias y su reversión; otras operaciones requieren revisión explícita.
- Revisión `0001_create_identity_tables` con DDL histórico congelado, sin imports
  de aplicación/modelos/enum para definir sus operaciones. Conserva tipos,
  restricciones y collations de B2; sin defaults, cascadas ni extensiones.
- Bootstrap del esquema antes de la tabla de versión, dentro del único bloque
  transaccional SQL offline. Creación users → user_roles; borrado inverso.
- Downgrade conserva esquema y tabla de versión; Alembic elimina su fila.
- Modo online bloqueado incondicionalmente antes de leer DSN o crear Engine,
  incluso con URL o conexión externa configurada. Habilitarlo requiere B3-B.
- Configuración de migraciones separada, sin defaults, `.env` automático ni
  fallback `DATABASE_URL`/`POSTGRES_*`. DSN secreto y errores genéricos; solo
  driver psycopg con destino explícito, sin parámetros query en esta versión.
- `docs/migrations.md` documenta protocolo transaccional online propuesto,
  limitaciones, comandos offline y diseño concreto de B3-B descartable.

### Instalación aislada

Se usó exclusivamente el venv existente del servicio:

```text
python -m pip --python .venv/bin/python install "alembic>=1.13,<2.0" "psycopg[binary]>=3.2,<4.0"
```

Instalados Alembic 1.20.1, Psycopg/psycopg-binary 3.3.9, Mako 1.4.3 y
MarkupSafe 3.0.4. SQLAlchemy 2.1.9 ya estaba instalado. No instalación global.

### Resultados reales

Directorio: `services/identity-service/`.

| Comando | Resultado |
| --- | --- |
| `.venv/bin/python -m alembic -c alembic.ini heads` | `0001_create_identity_tables (head)` |
| `.venv/bin/python -m alembic -c alembic.ini history` | Única revisión desde base |
| `.venv/bin/python -m alembic -c alembic.ini upgrade head --sql` | SQL PostgreSQL; BEGIN, esquema, versión, users, user_roles, INSERT versión, COMMIT |
| `.venv/bin/python -m alembic -c alembic.ini downgrade 0001_create_identity_tables:base --sql` | BEGIN, DROP user_roles, DROP users, DELETE versión, COMMIT; sin DROP SCHEMA/version table |
| `.venv/bin/python -m pytest tests/infrastructure/test_migrations_offline.py` | **28 passed, 1 warning**, 28.33 s |
| `.venv/bin/python -m pytest` | **150 passed, 1 warning**, 33.74 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **30 files already formatted** |
| `python -m pip --python .venv/bin/python check` | **No broken requirements found.** |
| `git diff --check` | Sin errores |

La primera ejecución de las pruebas nuevas dio 27 passed/1 failed: el capturador
de metadatos del test invocaba `op.f` sin contexto Alembic. Se corrigió el doble
de prueba, sin modificar el DDL ni B2. Ruff inicial detectó formato/imports y
líneas largas; se corrigieron antes de los controles finales.
Persiste el warning histórico Starlette/HTTPX, sin fallos finales.

Las 28 pruebas nuevas bloquean construcción de Engine, conexiones SQLAlchemy,
Psycopg y accesos comunes DNS/red durante su ejecución. Verifican estructura e
historia, SQL/orden/versionado/transacción emitida, comparación del DDL histórico
con B2, restricciones/collations declaradas, filtros por esquema/tabla/columna,
rechazo de operaciones destructivas/ajenas y FKs externas, configuración sin
fallback, ausencia de secretos en salidas, bloqueo online, salud y plantilla.

### Limitaciones y revisión requerida

- SQL compilado no demuestra ejecución de PK/FK/UNIQUE/CHECK/NOT NULL, collation,
  permisos, rollback, idempotencia operacional ni aislamiento real S15.
- La autogeneración contra catálogo real está bloqueada; se probaron filtros y
  árbol de operaciones sintéticos, no una reflexión PostgreSQL.
- La coordinación online está diseñada en documentación, no habilitada ni
  comprobada. Debe usar una transacción externa única sin commits intermedios.
- Alembic 1.20.1 conserva version table en downgrade offline. Versiones antiguas
  del rango pueden emitir DROP; las pruebas exigen conservación antes de usar
  cualquier versión resuelta. No se afirma compatibilidad comprobada de todo
  el rango ni de PostgreSQL 17 a partir de compilación offline.
- B3-B requerirá aprobación separada del entorno Docker y destino concreto:
  contenedor/red propios, tmpfs, secretos efímeros, identidad corroborada antes
  del DDL y señuelos externos solo dentro de esa base descartable.
- Repositorio, mínimo un rol y atomicidad de creación son B4; concurrencia y
  clasificación de integridad/cierre integral son B5. No se avanzó a esas etapas.
- ID-B3.1 no se declara terminada: falta S15 en PostgreSQL 17 autorizado. No se
  marcaron casillas OpenSpec. No se realizó commit, push, merge ni cambio de rama.
- B3-A queda pendiente de revisión humana; detenerse antes de B3-B.

### Cierre aprobado de B3-A

- El responsable revisó y aprobó B3-A como incremento exclusivamente offline:
  150 pruebas, Ruff, compilación SQL y verificaciones de alcance satisfactorios.
- Se autoriza únicamente el commit local de los once archivos de B3-A, con el
  mensaje `feat(identity): configurar migraciones Alembic y validacion offline`.
- Esta aprobación resuelve la revisión humana pendiente del registro anterior.
  B3-B continúa sin autorización; el modo online permanece bloqueado.
- Riesgos pendientes para B3-B:
  - Atomicidad y rollback reales.
  - Comportamiento de Alembic al realizar downgrade.
  - Verificación de restricciones y collation en PostgreSQL 17.
  - Autogeneración contra catálogo real.
  - Seguridad e identificación del destino descartable.

## 2026-11-24 — Etapa B3-B1a: coordinación Alembic y verificación offline

### Autorización y alcance

- B3-A finalizado en el commit local
  `a2c88dfda96d74eed76567cd8bfabb685392130d`.
- BUILD autorizado exclusivamente para B3-B1a: coordinador, acreditación del
  destino, entrada Alembic restringida, pruebas con dobles y documentación.
- Rama confirmada `feature/identity-service`, árbol inicialmente limpio.
- Asistencia de OpenCode (`openai/gpt-6.1-sol`). Sin instalación de dependencias,
  conexiones reales, Docker, creación de recursos ni operaciones Git de escritura.
- Se crean únicamente `app/infrastructure/db/migration_online.py` y
  `tests/infrastructure/test_migration_online.py`. Se modifican únicamente
  `migration_config.py`, `migrations/env.py`, `test_migrations_offline.py`,
  `docs/migrations.md` y esta bitácora.

### Decisiones implementadas

- Flujo principal con `identity` precreado por una cuenta administrativa efímera,
  propietario migrador no superusuario. La ruta online no crea el esquema; aborta
  ante ausencia o propietario inesperado. Sin funciones `SECURITY DEFINER`.
- `MigrationTarget` explicita endpoint/base/usuario, propietario del control,
  `run_id` y nonce secreto sin default ni exposición en repr. Settings y URL del
  Engine deben coincidir con ese destino. El puerto omitido equivale a 5432, pero
  un puerto explícito inválido no se convierte en el predeterminado.
- El coordinador recibe una conexión ya abierta, no crea Engine ni abre conexiones,
  no lee el entorno automáticamente y no acredita procedencia Docker.
- Rechaza conexión ocupada, anidada, cerrada/invalidada y autocommit. Inspecciona
  el estado Psycopg sin emitir SQL de aislamiento antes del `begin()` explícito.
- Una transacción externa propia por operación contiene consultas de identidad,
  `SET LOCAL search_path`, Alembic y versionado. Sin commits internos: los errores
  se propagan al gestor de la transacción para rollback.
- Verificación sobre la misma conexión de major PostgreSQL 17, base, session_user,
  current_user, esquema/propietario, privilegios limitados y marcador del fixture.
  El marcador debe residir en `identity_fixture.marker` con una única fila, y
  pertenecer a otro propietario; no se crea ese fixture en esta etapa.
- Se exige LOGIN/CONNECT/USAGE/CREATE en Identity y se rechazan flags privilegiados,
  membresías, propiedad de bases, CREATE/TEMP en base, control de esquemas ajenos,
  propiedad/escritura de relaciones ajenas y control de funciones ajenas comprobado
  por las consultas preparadas. Su eficacia real queda pendiente de PostgreSQL.
- Capacidad de una sola entrada, en un ContextVar privado, ligada a Config nuevo
  del servicio, conexión, transacción y operación enum. Solo upgrade head,
  downgrade base, current y check; sin Config/revisiones/callbacks externos.
- `env.py` vuelve a acreditar el destino antes de configurar Alembic. URL,
  `config.attributes["connection"]`, flags o tokens aislados no autorizan el CLI.
  La capacidad se retira siempre, incluso ante error, antes de cerrar la transacción.
- `current` y `check` usan `dont_mutate=True` para evitar que Alembic cree una tabla
  de versión durante inspección. Se conservan filtros y versionado independiente.
- El comportamiento offline, la revisión histórica, modelos B2 y filtros existentes
  permanecen intactos. Downgrade conserva esquema; su ejecución real está pendiente.

### Verificaciones y resultados reales

Directorio: `services/identity-service/`. Se usó el venv existente.

| Comando | Resultado final |
| --- | --- |
| `.venv/bin/python -m pytest` | **283 passed, 1 warning**, 54.57 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **32 files already formatted** |
| `python -m pip --python .venv/bin/python check` | **No broken requirements found.** |
| `git diff --check` | Sin errores |

Verificación de alcance mediante Git: exactamente los siete archivos autorizados,
índice vacío, misma rama y HEAD de B3-A. Sin archivos adicionales no ignorados.

Se conservan las 150 pruebas previas y se añaden 133 casos: 120 en el módulo nuevo
y 13 regresiones en el módulo de migraciones offline. No se eliminaron pruebas.
Los módulos de migración bloquean Engine/conexiones y accesos comunes de red.
Se ejecuta el `env.py` real con I/O Alembic doble y un MigrationContext real sobre
conexión doble para comprobar reconocimiento de la transacción externa.

Cobertura: invocaciones no autorizadas, contexto incompleto/inconsistente/expirado,
reentrada, operaciones inválidas, endpoint y driver, major/base/usuarios/esquema,
permisos faltantes o excesivos, marcador, transacción/autocommit, misma conexión,
orden begin antes de SQL, ausencia de commit interno, propagación de errores y
regresión SQL offline de upgrade/downgrade.

La primera ejecución focalizada dio 151 passed; Ruff señaló líneas largas y
formato, corregidos sin cambiar alcance. Una ejecución completa dio 282 passed;
la revisión posterior corrigió el tratamiento del puerto explícito 0 y añadió
su prueba, dando el resultado final de 283 passed. Persiste únicamente el warning
histórico Starlette/HTTPX. No se ejecutaron pruebas contra PostgreSQL.

### Limitaciones y siguiente revisión

- La capacidad Python protege contra activación accidental, no contra código
  Python malicioso. El manifiesto y procedencia Docker deben acreditarse antes de
  conectar mediante el futuro provisionador. La URL del Engine no prueba por sí
  sola el endpoint físico ni que la base sea descartable.
- Consultas de catálogo, permisos efectivos, atomicidad/rollback, restricciones,
  collation C/Unicode, tipos, downgrade/versionado, autogeneración y aislamiento
  real de señuelos siguen pendientes de PostgreSQL 17 autorizado.
- El esquema precreado está fuera de la transacción migradora: un upgrade fallido
  debe conservarlo vacío. El rollback de creación del esquema desde cero queda en
  un escenario complementario separado, no implementado ni ejecutado aquí.
- Sin provisionador PowerShell, Dockerfile, runner ni fixtures de integración.
  OpenCode no tiene acceso confirmado al daemon; el futuro flujo partirá de
  PowerShell Windows con Docker Desktop, sin socket en devcontainer, sin puertos
  publicados y sin cambios Compose raíz.
- Sin cambios OpenSpec, revisión histórica, modelos B2, Event/Sales, Compose raíz,
  devcontainer ni otras funcionalidades. Sin commit, push, merge o cambio de rama.
- B3-B1a queda pendiente de revisión humana. No se autorizaron B3-B1b, B3-B2 ni B4.

### Revisión posterior y correcciones focalizadas A–D

El responsable autorizó corregir los cuatro hallazgos de la auditoría antes del
cierre definitivo, dentro de los mismos siete archivos. Las decisiones siguientes
actualizan el tratamiento inicial del puerto y del marcador descrito arriba.
Sin autorización de commit ni de B3-B1b.

**A — Grants por columna.** `_PRIVILEGES_SQL` añade
`has_any_column_privilege(c.oid, 'INSERT,UPDATE,REFERENCES')` para relaciones
ajenas a Identity. Se conserva la comprobación de tabla y se agrega la señal
`foreign_column_write` al rechazo fail-closed. Ambas consultas cubren `r/p/v/m/f`;
secuencias conservan su comprobación separada. Las listas tienen semántica OR y
usan privilegios efectivos del usuario actual, incluidos PUBLIC/herencia.

**B — MAINTAIN.** La lista de `has_table_privilege` incorpora MAINTAIN, válido en
PostgreSQL 17. No se amplían permisos del migrador. Las pruebas inspeccionan las
funciones/listas/filtros declarados y verifican el rechazo de señales de privilegio
excesivo, sin atribuir semántica PostgreSQL real a los dobles.

**C — libpq.** La URL requiere puerto explícito válido, host TCP único, usuario,
contraseña y base explícitos. Sin query parameters, sockets ni hosts múltiples.
Se elimina la equivalencia entre puerto omitido y 5432 en la comparación del
destino. `validate_target` rechaza cualquier variable PG*, incluso vacía o con
otra capitalización, sin registrar nombres/valores ni alterar el entorno.
La resolución local de Psycopg y `create_connect_args` se prueban sin Engine ni
conexiones: puerto explícito evita fallback PGPORT, pero PGHOSTADDR puede suplir
hostaddr si no se aplica el guard previo. El coordinador recibe una conexión ya
abierta: la protección preconexión completa sigue siendo obligación de B3-B1b.

**D — Marcador y logging.** PostgreSQL comparará el nonce mediante parámetro
enlazado y collation explícita `pg_catalog."C"`; la consulta devuelve solamente
booleano `marker_matches`, run_id y propietarios, nunca el nonce. Solo True exacto
acredita la coincidencia; no se afirma tiempo constante de la igualdad SQL.
Se exigen echo desactivado, `hide_parameters=True`, ausencia de logging efectivo
SQLAlchemy INFO/DEBUG y ausencia de echo cacheado en la conexión, antes de SQL y
al reacreditar el destino. Errores de execute/fetch del marcador se sustituyen por
error genérico fuera del except, sin conservar cadena, `orig` ni parámetros del
driver; siguen provocando rollback. Se prueban con error sintético que incluye
el nonce y se verifica su ausencia en traceback convencional y logs capturados.

### Resultados finales tras correcciones

Directorio: `services/identity-service/`, venv existente, sin nuevas dependencias.

| Comando | Resultado final |
| --- | --- |
| `.venv/bin/python -m pytest` | **341 passed, 1 warning**, 58.23 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **32 files already formatted** |
| `python -m pip --python .venv/bin/python check` | **No broken requirements found.** |
| `git diff --check` | Sin errores |

Inspección final y comprobación de conjunto de rutas con Git: exactamente los
siete archivos autorizados, índice vacío, rama `feature/identity-service` y HEAD
`a2c88dfda96d74eed76567cd8bfabb685392130d` intactos.

Incremento neto de 58 casos respecto de las 283 pruebas revisadas. Se adaptaron
los dobles al resultado booleano y a la sanitización del error del marcador;
se mantuvieron las regresiones de SQL offline, CLI bloqueado y transacciones.
La ejecución focalizada inicial pasó con 218 pruebas. Una ejecución completa dio
340 passed/1 failed: el nuevo test de puerto omitido usaba URL.set(port=None),
que no elimina el puerto existente; se corrigió el doble con URL._replace.
No hubo conexiones reales. Se corrigieron import/formato señalados por Ruff.
El resultado final conserva solo el warning histórico Starlette/HTTPX.

### Riesgos residuales y aceptación obligatoria de B3-B1b

- Las comprobaciones SQL de ACL, MAINTAIN y marcador son compatibles esperadas
  con PostgreSQL 17, no ejecutadas contra servidor. Deben verificarse mediante
  grants de tabla/columna/PUBLIC/heredados y MAINTAIN reales en B3-B2.
- B3-B1b deberá controlar el proceso cliente ANTES de conectar: entorno sin PG*,
  HOME/configuración aislados, sin servicios/passfiles/configuración heredada,
  parámetros de una lista cerrada derivados del recurso Docker acreditado,
  puerto explícito y sin connect_args/creator/pools ajenos. Comparar también
  endpoint físico y parámetros efectivos del driver; la URL no acredita eso.
- Engine con echo/echo_pool desactivados y hide_parameters activo; sin logging
  SQL/de filas, hooks/eventos/APM que capturen secretos, trazas con variables
  locales ni errores crudos. Los controles actuales no certifican callbacks
  externos, logs previos ni configuración de un servidor ya contactado.
- PostgreSQL descartable sin registro de binds: log_statement=none,
  log_parameter_max_length=0 y log_parameter_max_length_on_error=0, sin consultas
  por duración/muestreo ni auditoría que revele parámetros. Revisar/sanitizar todos
  los artefactos de conexión, rollback, provisión y servidor antes de publicarlos.
- Los requisitos detallados se incorporaron como criterios obligatorios en
  `docs/migrations.md`. B3-B2 deberá demostrar ausencia del nonce en resultados,
  logs/errores y ausencia de escrituras persistentes en CURRENT/CHECK.
- Se mantienen esquema precreado, sin SECURITY DEFINER, transacción externa y
  downgrade que conserva identity. Atomicidad/rollback, autogeneración, collation,
  restricciones e aislamiento efectivos siguen pendientes del entorno real.
- Sin Docker, PostgreSQL, recursos ni fixtures/provisionador/runner implementados.
  Sin cambios de revisión histórica, modelos, filtros, OpenSpec ni servicios ajenos.
  Sin commit, push, merge o cambio de rama. Detenerse para revisión del cierre.

## 2026-11-24 — B3-B1b.1: contratos, conexiones y evidencia exclusivamente offline

### Punto de partida y autorización

- B3-B1a cerrado formalmente y registrado en el commit local
  `65c397469c05467358fae250d96f380d33de5e74`. Los apartados de revisión pendiente
  anteriores son históricos y no reabren ese incremento.
- Rama confirmada `feature/identity-service`, HEAD anterior coincidente y árbol
  inicialmente limpio. Asistencia de OpenCode (`openai/gpt-6.1-sol`).
- BUILD autorizado solo para B3-B1b.1: cuatro módulos de soporte, pruebas offline
  y documentación. Sin Docker, PostgreSQL, instalación de dependencias ni Git de
  escritura. No se autorizaron los restantes incrementos o B3-B2.
- Se crean `integration/__init__.py`, `contracts.py`, `connections.py`,
  `evidence.py` y `tests/infrastructure/test_integration_connections.py`.
  Se actualizan únicamente `docs/migrations.md` y esta bitácora. No fue necesario
  crear los dos módulos de pruebas opcionales ni otro archivo de soporte.

### Contratos y frontera de acreditación

- Modelos tipados Pydantic estrictos, congelados y sin campos extra. RunManifest
  vincula run/correlación distintos, hashes/IDs completos, destino, recursos,
  operaciones enum y ventana UTC vigente de máximo 15 minutos.
- ExpectedDestination admite solo IPv4 privada canónica y puerto explícito 5432;
  base, migrador y propietario de control deben derivarse exactamente del run ID.
  No admite URLs, Docker args, connect_args ni modo/credenciales administrativas.
- ResourceObservation describe hechos del futuro inspector: red bridge interna,
  miembros exactos PostgreSQL/runner, única red para ambos, sin puertos publicados,
  mounts tmpfs cerrados, imagen/daemon/código/IP y correlación coincidentes.
- MigratorSecrets mantiene contraseña/nonce como SecretStr, fuera de repr/dumps,
  explícitos, distintos y acotados a 32–128 caracteres ASCII imprimibles. Los
  secretos deben pertenecer al mismo run y no aparecer como datos públicos.
- Un objeto de datos NO acredita Docker. `_inspect_created_resources` queda
  deliberadamente sin adaptador operativo y siempre rechaza con código
  `provenance_unavailable`. No ejecuta Docker ni lee aprobaciones PowerShell.
- Solo una futura inspección confiable permitirá registrar una capacidad privada
  por identidad del objeto, de un único uso, ligada al manifiesto. Antes del Engine
  se exigen revalidación, operación permitida y otra inspección de hasta 30 s.
  Los tests sustituyen el inspector privado por dobles. No hay flag/token fijo,
  constructor de datos ni callback público que habilite ese camino por accidente.
- El canal acreditado host PowerShell → runner queda por resolver/revisar: JSON
  por stdin no constituye prueba de origen ni transfiere una capacidad local.
  El runner seguirá sin daemon/socket. La privacidad Python no protege contra
  código malicioso dentro del mismo proceso.

### Preconexión y ciclo de vida preparados

- API cerrada `execute_migration(capability, secrets, operation)`: no acepta URL,
  Connection, creator, pool ni kwargs externos. No devuelve una conexión.
- Antes de Engine/conectar ejecuta reject_libpq_environment, exige proceso Linux
  y HOME `/run/identity-home` vacío, propio, privado, sin symlinks ni overrides
  HOME/configuración SSL/Kerberos contemplados. No altera el entorno global ni
  crea el HOME; esa preparación corresponde al futuro proceso runner aislado.
- Rechaza logging efectivo INFO/DEBUG de los loggers engine/pool/Psycopg usados.
  Deriva URL/target de contratos, valida settings y compara parámetros resueltos
  localmente por el dialecto (host, port entero, dbname, user, password) antes
  de construir Engine. Sin parámetros posicionales ni sustituciones libres.
- Engine propio por operación con NullPool, echo=False, echo_pool=False,
  hide_parameters=True y opciones de transporte constantes: timeout 5 s,
  sslmode/gssencmode/channel_binding desactivados. Esta política se limita al
  fixture privado descartable, no es configuración de producción.
- Tras conectar comprueba propiedades Psycopg host/hostaddr/port/dbname/user,
  sin SQL adicional para esa comprobación. Luego invoca obligatoriamente el
  coordinador B3-B1a intacto, que conserva todas sus verificaciones y transacción.
- Finally intenta close y dispose aunque falle una limpieza; no devuelve éxito
  si cleanup falla. Errores ordinarios se convierten en códigos cerrados fuera del
  except, sin cadena, orig, DSN ni parámetros. Se probó también cleanup al recibir
  KeyboardInterrupt; no se promete cleanup frente a kill/caída del proceso.

### Evidencia cerrada

- RunEvidence permite únicamente IDs/correlación/hashes, versiones y hasta cinco
  resultados únicos con nombres/estados/códigos/checks enum y duración acotada.
  No admite mensajes libres, SQL, entorno, trazas, dumps ni filas de negocio.
- Serialización/parseo de bytes JSON deterministas, sin I/O de archivos, máximo
  16 KiB; manifiesto máximo 8 KiB. Sin claves duplicadas, NaN/Infinity o extras.
- Revalidación previa de modelos alterados con model_copy/model_construct y
  serialización con warnings convertidos en error: ningún warning debe revelar
  inputs. Parse/serialización reemplazan errores originales por ContractError
  genérico sin cadena.
- Se exige el contrato de secretos del run para detectar contraseña/nonce conocidos
  en salida, incluidas variantes URL/JSON y representación canónica. Se probó un
  nonce hex oculto en un hash y mediante escapes Unicode. No se presenta como
  detector universal de secretos desconocidos/codificaciones maliciosas.
- El futuro runner/provisionador deberá recuperar solo archivos permitidos,
  sanitizar sus errores y no activar captura de locals/APM/trazas sensibles.

### Resultados reales

Directorio: `services/identity-service/`, venv existente, sin nuevas dependencias.

| Comando | Resultado |
| --- | --- |
| `.venv/bin/python -m pytest` | **488 passed, 1 warning**, 79.06 s |
| `.venv/bin/ruff check .` | **All checks passed!** |
| `.venv/bin/ruff format --check .` | **37 files already formatted** |
| `python -m pip --python .venv/bin/python check` | **No broken requirements found.** |
| `git diff --check` | Sin errores |

Inspección final y comprobación del conjunto exacto de rutas Git: cinco archivos
nuevos y solo los dos documentos modificados autorizados; índice vacío, misma
rama y HEAD `65c397469c05467358fae250d96f380d33de5e74`. Componentes protegidos intactos.

Se conservan las 341 pruebas previas y se añaden 147. Casos nuevos: contratos
incompletos/vencidos/inconsistentes, campos extra, falsos contextos, IP/red/mounts,
PG*, HOME, parámetros y logging, identidad efectiva del driver, llamada simulada
al coordinador, cierre/disposición y errores privados, límites/serialización y
ausencia de secretos. Los tests bloquean Engine/conexiones reales y red; los
caminos positivos usan dobles. Importación comprobada en intérprete hijo bloqueado.

La primera ejecución focalizada pasó 139 casos pero mostró un warning Pydantic
con input sintético al serializar un modelo manipulado. Se corrigió revalidando
antes de serializar y se añadió regresión sin warnings y contra escapes Unicode.
La siguiente ejecución focalizada pasó 145 casos; se añadieron dos pruebas de
separación de correlación/nonce y códigos cerrados antes de la suite final.
Ruff detectó import/formato/líneas largas, corregidos antes de los checks finales.
Solo persiste el warning histórico Starlette/HTTPX en la suite completa.

### Pendientes y detención

- Ninguna acreditación Docker real se implementó o simuló como garantía efectiva.
  El adaptador confiable y autenticación del canal entre procesos son condición
  obligatoria antes de permitir conexiones en B3-B2.
- HOME/tmpfs, aislamiento de red/IP/imagen/daemon, logging/hooks, HBA, parámetros
  efectivos, inicialización del dialecto y cleanup del driver requieren entorno
  real. Permisos, catálogo, rollback, collation, versionado y ausencia de escrituras
  en CURRENT/CHECK continúan pendientes de PostgreSQL 17.
- La fábrica y evidencia no certifican hechos solo porque un contrato los declare.
  No se crean provisión PowerShell, Dockerfile, runner, fixture o lockfile.
- Sin modificaciones al coordinador/config/env de B3-B1a, revisión histórica,
  modelos, filtros, pyproject, OpenSpec, Compose, devcontainer ni otros servicios.
- Sin commit, push, merge ni cambio de rama. B3-B1b.1 queda para revisión; no se
  avanzó a B3-B1b.2/.3/.4, B3-B2 ni B4.

### Cierre aprobado de B3-B1b.1

- El responsable aprueba formalmente B3-B1b.1 como incremento exclusivamente
  offline: 488 pruebas, Ruff, pip check y controles Git satisfactorios.
- Se autoriza únicamente el commit local de los siete archivos, con mensaje
  `feat(identity): preparar contratos y conexiones seguras de integracion`.
  Esta aprobación resuelve la revisión pendiente del registro anterior.
- La acreditación continúa bloqueada por defecto y las conexiones reales siguen
  sin autorización. Permanecen registrados como pendientes:
  - Acreditación real de recursos Docker.
  - Autenticidad del canal PowerShell hacia el runner.
  - Verificaciones efectivas de conexión, privilegios y aislamiento.
  - Ejecución y limpieza real en B3-B2.
- No se autoriza avanzar a B3-B1b.2/.3/.4, B3-B2 ni B4.
