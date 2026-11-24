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
