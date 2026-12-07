# Identity Service — persistencia, registro y autenticación

Microservicio Python 3.12/FastAPI con repositorio PostgreSQL 17/SQLAlchemy,
transacciones y registro público conforme a `docs/api/identity-openapi.yaml`:

- `POST /v1/auth/register`: email/password/displayName, 201 User, 409 por email
  normalizado existente, 422 por entrada inválida; únicamente CUSTOMER.
- `POST /v1/auth/login`: credenciales, JWT RS256 de 900 segundos por defecto;
  401 uniforme.
- `GET /v1/users/me`: Bearer válido, perfil actualizado desde PostgreSQL.
- `GET /.well-known/jwks.json`: claves exclusivamente públicas.
- `GET /health`: 200 `{"status":"ok"}`. Es liveness, no readiness: no conecta a
  PostgreSQL, JWKS ni otros servicios.

Compose + pytest es el mecanismo principal ratificado. No se requiere PowerShell,
broker Windows ni nuevos servicios auxiliares. B3-B1b.4 no versionado fue retirado.
El camino de integración descartable y sus límites se describen en
`docs/development.md`; el PostgreSQL persistente del Compose raíz NO es un fixture.

B6 dispone del Compose independiente, sus jobs y pruebas reales en
`integration/compose.yaml`. Procedimiento completo en `docs/b6-integration.md`.
**Estado: aprobado con pendientes.** El usuario confirmó en Docker Desktop
PostgreSQL 17.12 healthy, setup correcto, Identity healthy y **10 passed in 3.00s**
(5 persistencia, 1 autenticación y 4 funcionales), con limpieza de los cinco
contenedores, cuatro volúmenes y una red. La última suite offline previa a la
consolidación documental fue **949 passed** con Ruff/formato/pip check correctos.
Proyecto, ID de imagen, procedencia y cobertura exacta constan en el estado vigente
de `docs/b6-integration.md`; OpenCode no ejecutó Docker. Los negativos SQL reales
de la cuenta de aplicación están probados, pero la matriz de rechazo del
coordinador ante grants indebidos, secuencias, membresías/PUBLIC, propiedad ajena
y marcadores manipulados sigue pendiente. No se declara cierre exhaustivo.
El build instala `.[dev]` desde pyproject.toml
(requiere conectividad a PyPI); no se necesita wheelhouse. El procedimiento
PowerShell usa Docker nativo; Bash/WSL es opcional. No usar el Compose raíz.

## Pruebas offline y ejecución de la aplicación

Desde `services/identity-service/`:

```bash
.venv/bin/python -m pytest
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --no-access-log
```

Los comandos corresponden al intérprete existente del entorno Docker de desarrollo.
No instalan dependencias. No disponer de cliente/socket Docker impide las pruebas
PostgreSQL reales, pero no bloquea implementación, pruebas unitarias o de API.
El puerto es un ejemplo y debe estar libre. Se desactiva el access log de Uvicorn
para evitar un segundo registro con URL y parámetros sin sanitizar.
Las dependencias usan rangos compatibles salvo PyJWT/cryptography, fijadas a las
versiones verificadas B5. Véase `docs/b5-authentication.md` para configuración de
claves externas, rotación, decisiones aprobadas, evidencia y pendientes B5;
`docs/bitacora.md` conserva la evidencia histórica. No constituyen un lockfile.

## Configuración y observabilidad

`create_app(settings=None)` permite inyectar configuración en pruebas. Las variables
disponibles están en `env.example`, sin credenciales. El servicio lee únicamente
su prefijo `IDENTITY_SERVICE_`; no carga automáticamente archivos `.env`.

`IDENTITY_SERVICE_DATABASE_URL` es la configuración explícita de aplicación, con
driver postgresql+psycopg y host/puerto/base/usuario/password. Es SecretStr, sin
valor por defecto ni fallback a DATABASE_URL/POSTGRES_* o a la URL de migraciones.
No se permiten query overrides ni configuración PG* heredada. La conexión es lazy:
importar/arrancar o consultar health no crea Engine ni ejecuta migraciones/DDL.
Sin URL, el registro válido falla con el 500 técnico sanitizado ya existente.

La cuenta de aplicación debe disponer solo de SELECT/INSERT propios en identity,
sin acceso de negocio a events/sales ni permisos administrativos. Provisionar tablas
mediante Alembic antes de usar el endpoint; la aplicación no ejecuta create_all ni
migraciones. Las fábricas/acreditadores de integración B3 siguen bloqueados.

Registro valida primero, genera UUID/fecha UTC, calcula PBKDF2-HMAC-SHA256 con
600.000 iteraciones y salt aleatorio de 16 bytes, y persiste únicamente el hash.
No se recorta ni normaliza la contraseña o displayName. No hay requisitos nuevos
de complejidad. El algoritmo fue incorporado en B4 y su reutilización fue ratificada
para B5; no se presenta como algoritmo previamente ratificado por OpenSpec.

Usuario y roles se guardan con un commit conjunto; UNIQUE uq_users_email es la
autoridad frente a concurrencia. Solo SQLSTATE 23505 de esa restricción exacta en
identity.users se traduce a 409 EMAIL_ALREADY_REGISTERED. Los demás fallos producen
el error técnico genérico. Se intenta rollback/cierre, sin reintentos automáticos;
un fallo de red durante commit puede tener resultado incierto, y un fallo de cierre
tras commit no permite prometer que el usuario no se haya guardado.

Cada solicitud produce un registro JSON a stdout con timestamp UTC, servicio,
método, plantilla de ruta, estado HTTP, duración en milisegundos y `correlation_id`.
No se registran cuerpos, headers de autenticación, query strings ni valores de
segmentos dinámicos. Las rutas desconocidas se registran como `<unmatched>`.
El nivel configurado filtra estos registros, emitidos a nivel INFO.

Se acepta `X-Correlation-ID` de 1–128 caracteres ASCII alfanuméricos, punto,
guion o guion bajo; en otro caso se genera un UUID. El ID aparece en el header
de respuesta y en los errores y logs. No enviar secretos en ese identificador.

Los errores usan `{code, message, correlationId}`. La validación no refleja los
valores recibidos; los fallos inesperados devuelven un mensaje genérico. `AppError`
se reserva para códigos y mensajes públicos controlados por la aplicación.
Si una respuesta ya empezó a transmitirse, un fallo posterior no puede convertirse
en una nueva respuesta JSON; el middleware registra el estado iniciado y propaga
el fallo. Esta etapa no incorpora streaming ni tareas de fondo.

## Alcance y siguiente revisión

Las rutas `/test/*` existen solo en las pruebas. FastAPI mantiene su documentación
técnica automática; el registro generado se contrasta con su operación contractual.
Login, perfil, JWT RS256, JWKS y dependencias de autorización por roles están
implementados en B5. El alta privilegiada sigue fuera de este BUILD.
Los modelos y migraciones B2/B3 se conservan sin modificar. El rollback efectivo,
round-trip y concurrencia PostgreSQL tienen cinco casos ejecutados en
`integration/persistence_cases.py`; B5 agrega un caso en
`integration/authentication_cases.py`. B6 enlaza la fixture al Compose descartable
inspeccionado; fuera de ese entorno falla cerrada. Hay cuatro casos adicionales de
catálogo/permisos/HTTP real en `integration/functional_cases.py`. Los diez casos
pasaron en el baseline comunicado por el usuario; la suite ordinaria no los incluye.
La colección explícita continúa siendo offline. No ejecutarlos contra bases
compartidas. OpenSpec y el contrato todavía requieren reconciliación/ratificación
documental; este resultado no acredita integración HTTP con Event/Sales ni
autenticación interna o alta privilegiada.
