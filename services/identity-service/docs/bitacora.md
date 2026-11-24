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
