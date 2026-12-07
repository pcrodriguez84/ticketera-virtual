# BUILD B5 — JWT RS256, perfil y autorización

## Decisiones aprobadas

Ratificadas por autorización expresa del BUILD B5 el 2026-11-27, sin atribución
retroactiva a OpenSpec ni modificación del contrato publicado:

- RS256 exclusivo, issuer `ticketera-identity`, audience `ticketera-api`.
- `sub` UUID canónico; `roles` lista no vacía de ADMIN/EVENT_OWNER/CUSTOMER.
- Roles validados antes de convertir a conjunto: se rechazan duplicados,
  desconocidos, elementos no string y estructuras distintas de lista.
- `iat`/`exp` NumericDate enteros, TTL inicial 900 segundos y tolerancia 30 segundos.
- `kid` obligatorio, resuelto exclusivamente contra claves públicas configuradas.
- Sin jerarquía entre roles. `require_roles` permite cualquiera de los roles
  explícitos recibidos; ADMIN no adquiere permisos EVENT_OWNER implícitamente.
- Tokens emitidos solo con iss/aud/sub/roles/iat/exp. Sin email ni credenciales.

## Configuración y claves

Variables con prefijo `IDENTITY_SERVICE_`:

| Variable | Valor |
| --- | --- |
| `JWT_PRIVATE_KEY_PATH` | Ruta externa a PEM RSA privada activa, sin password |
| `JWT_JWKS_PATH` | Ruta externa a JSON JWKS público confiable |
| `JWT_ACTIVE_KID` | Identificador de clave activa presente en ese JWKS |
| `JWT_TTL_SECONDS` | Entero 1–900; predeterminado 900 |
| `JWT_LEEWAY_SECONDS` | Entero 0–30, menor que TTL; predeterminado 30 |
| `DATABASE_URL` | URL PostgreSQL de aplicación existente, con privilegios limitados |

La configuración temporal solo permite reducir la ventana máxima aprobada y se
valida tanto en Settings como al construir TokenService. Se rechazan booleanos,
fracciones, valores fuera de rango y `leeway >= TTL`. Las variables de entorno
aceptan enteros decimales. `expiresIn` usa el mismo TTL que `exp - iat`; ambos
timestamps derivan de una única lectura del reloj. La configuración se aplica
al cargar el servicio y requiere reinicio para cambiarse.

Montar archivos externos de solo lectura, proteger el PEM mediante permisos del
despliegue y no versionarlo. No se generan claves privadas operativas. RSA mínimo
2048 bits y exponente público 65537 tanto en privada como en cada pública
(incluidas las de solapamiento). Cada entrada del archivo JWKS contiene exactamente
`kty`, `kid`, `use`,
`alg`, `n`, `e` (RSA, sig, RS256); IDs únicos. Se rechaza material privado y se
verifica correspondencia de la clave activa. El endpoint construye sus objetos
desde números RSA públicos, nunca desde una estructura privada filtrada.

Carga diferida y cacheada por proceso: no requiere claves para importar la app o
consultar liveness/registro. Los endpoints JWT fallan cerrados con error técnico
sanitizado si falta configuración. Una petición sin Bearer recibe 401. No se toman
URLs, certificados ni claves de headers JWT; se rechazan jku/jwk/x5u/x5c/crit.

### Rotación manual con solapamiento

1. Provisionar nueva clave fuera del repositorio, con kid nuevo.
2. Publicar JWKS con ambas claves y mantener la privada/kid anterior activos;
   reiniciar procesos Identity y esperar propagación/cache de consumidores.
3. Cambiar PEM activo y kid, conservando ambas públicas; reiniciar procesos.
4. Conservar la pública anterior al menos 930 segundos desde la última emisión
   anterior, más el margen de propagación/cache operacional. Retirarla luego y
   reiniciar. Coordinar despliegue rolling para que todos los emisores conozcan
   ambas claves antes del cambio de firma. No hay hot reload automático.

## Login, perfil y operación

`POST /v1/auth/login` normaliza email con B4 y verifica PBKDF2 SHA256 de 600.000
iteraciones. No añade min/max de contraseña al contrato de login. Usuario ausente
y contraseña incorrecta devuelven el mismo 401. Se crea un hash ficticio por
instancia de Login y se realiza verificación del mismo coste para usuario ausente.
Las credenciales son DTO interno de aplicación con repr deshabilitado, nunca
dominio User ni respuesta HTTP. Los fallos de lectura, salida de unidad de trabajo
o verificación impiden emitir tokens. La conexión se libera antes de PBKDF2.

Rutas/dependencias síncronas FastAPI se ejecutan en el pool de hilos: PBKDF2 no
bloquea el event loop. Rate limiting, límites de tamaño HTTP, cuotas y protección
contra saturación del pool son responsabilidad operativa del API Gateway; no se
añade middleware ni servicio. No registrar cuerpos de login, Authorization, JWT,
hashes, PEM ni binds SQL. Se conserva sanitización y correlation ID existentes;
la política de logs del servidor PostgreSQL sigue siendo responsabilidad operativa.

`GET /v1/users/me` verifica JWT y lee User por sub en cada petición. Devuelve datos
actualizados y 401 si el usuario ya no existe, sin exigir roles adicionales. Las
dependencias de roles usan los roles firmados: cambios de permisos surten efecto
en tokens nuevos, con ventana máxima inicial de 900+30 segundos para tokens viejos.

## Dependencias y evidencia

PyJWT 2.15.1 y cryptography 48.0.1 descargados e instalados en el venv Python 3.12
del contenedor Linux existente. Transitivas resueltas: cffi 2.1.1 y pycparser 3.12.
Versiones directas verificadas y fijadas en pyproject.toml; no se inventan hashes.
El primer intento editable agotó tiempo y el intento sin aislamiento constató falta
de setuptools. La instalación directa de las dependencias criptográficas sí terminó.
Se instaló luego setuptools 80.10.2 (compatible con build-system); el reintento
editable agotó inicialmente el plazo durante metadatos. En esta pasada final,
faulthandler mostró progreso en imports/lecturas de setuptools, sin demostrar un
deadlock. Un diagnóstico directo a `/tmp/opencode` falló por permisos de escritura
en esa ruta; pip usa sus propios temporales y no requirió cambiar permisos.
La instalación editable **quedó resuelta** al conceder más tiempo:

```bash
.venv/bin/python -m pip install --no-build-isolation --no-deps --disable-pip-version-check -e '.[dev]'
```

Se construyó e instaló `identity-service 0.1.0` en el venv existente, sin paquetes
globales ni infraestructura adicional. `--no-deps` reutilizó las dependencias ya
instaladas; se verificaron después las especificaciones de runtime/dev contra las
versiones presentes, la ausencia de duplicados en pyproject.toml y `pip check`.

Pruebas de firma/verificación son RSA real y PBKDF2 real con claves efímeras.
Persistencia ordinaria es memoria/dobles SQLAlchemy con compilación PostgreSQL;
no prueba round-trip real ni transacciones PostgreSQL.

Compatibilidad offline: se carga el módulo JWTVerifier existente de Event sin
editarlo y se verifica un token emitido por Identity con una clave PyJWK obtenida
del JWKS público. El transporte de JWKS se reemplaza por un proveedor estático,
no la firma/verificación. El token público no sirve para audience interna.
Event acepta estos tokens; no requiere cambio para la compatibilidad positiva.
Su verificador es menos estricto (no exige iat/roles no vacíos, admite claim role
adicional y no aplica leeway explícito). Para paridad futura, los cambios mínimos
serían endurecer claims/headers y configurar 30 segundos de tolerancia; requieren
autorización independiente. No se ha probado red/cache/despliegue de Event.

## Integración — antecedente B5 y actualización B6

**Actualización vigente:** el usuario confirmó la ejecución Docker Desktop B6 con
PostgreSQL 17.12, setup correcto, Identity healthy y **10 passed in 3.00s**, incluido
el caso de autenticación de este archivo. B6 queda **aprobado con pendientes**;
los negativos completos del coordinador y la integración HTTP/cache con Event/Sales
no se declaran validados. Proyecto, imagen y cobertura están en b6-integration.md.
OpenCode no ejecutó Docker. El texto y los resultados B5 siguientes se conservan
como antecedentes de aquella etapa, antes de disponer de la fixture B6.

`integration/authentication_cases.py` prepara el caso PostgreSQL de credenciales,
login HTTP, perfil actualizado y usuario eliminado. Reutiliza fixture bloqueada
de B4: colección explícita posible, ejecución prohibida hasta fixture Compose
descartable revisada. No usa URLs compartidas ni flags de habilitación.

Pendientes: fixture Docker/PostgreSQL descartable B3/B4, ejecución de estos casos,
permisos efectivos, montajes reales de claves y propagación HTTP/cache JWKS. No se
modifican Compose raíz, devcontainer, modelos/migraciones, OpenAPI/OpenSpec, Event
ni Sales. No se ejecuta DDL o limpieza sobre bases persistentes compartidas.

## Resultados del BUILD

- Pruebas focalizadas B5: **88 passed**, incluidas firmas RS256 reales, roles
  duplicados/combinaciones válidas, exponente/tamaño RSA y configuración temporal.
- Suite ordinaria completa final: **837 passed**, una advertencia de deprecación
  Starlette/TestClient por httpx; sin fallos ni skips.
- `ruff check .`: correcto. `ruff format --check .`: 78 archivos conformes.
- `pip check`: No broken requirements found.
- `git diff --check`: correcto.
- Casos PostgreSQL B4/B5: **6 recopilados**, solo colección, no ejecución;
  no se acredita integración real ni se habilita la fixture bloqueada.
- Sin configuración JWT: comprobado 401 para ausencia de Authorization, Basic
  y Bearer vacío, con guardas que impiden cargar claves o acceder a PostgreSQL.
- Compatibilidad offline Event: aprobada en suite focalizada y completa con el
  verificador existente sin modificaciones y RS256 real.
