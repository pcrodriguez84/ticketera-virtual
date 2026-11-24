# Identity Service — Etapa A

Base técnica de la Ticketera Virtual, Python 3.12 y FastAPI. La única ruta
funcional es `GET /health`: devuelve HTTP 200 y `{"status":"ok"}`. Es liveness,
no readiness: no conecta a PostgreSQL, JWKS ni otros servicios.

## Entorno aislado

Desde `services/identity-service/`:

```bash
python -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pytest
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8001 --no-access-log
```

Los comandos anteriores corresponden a Bash/Linux; no presuponen Docker.
El puerto es un ejemplo y debe estar libre. Se desactiva el access log de Uvicorn
para evitar un segundo registro con URL y parámetros sin sanitizar.
Las dependencias usan rangos compatibles; las versiones verificadas están en
`docs/bitacora.md` y no constituyen un lockfile.

## Configuración y observabilidad

`create_app(settings=None)` permite inyectar configuración en pruebas. Las variables
disponibles están en `env.example`, sin credenciales. El servicio lee únicamente
su prefijo `IDENTITY_SERVICE_`; no carga automáticamente archivos `.env`.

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
técnica automática; el OpenAPI generado no representa todavía el contrato de negocio.
No hay registro de usuarios, login, perfil, JWT, JWKS, persistencia ni migraciones.
La especificación OpenSpec de Identity y las decisiones de negocio/seguridad
deben prepararse y revisarse con el equipo antes de las etapas posteriores.
