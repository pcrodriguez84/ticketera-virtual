# P3 — Autenticación interna de Sales Service

Esta guía documenta el incremento P3. En la entrega integrada, Sales también consume publicaciones mediante Inbox y expone el historial propio paginado por JWT; conserva la autoridad sobre inventario, reserva, pago simulado y emisión. Las propuestas de Assistant no reemplazan `POST /v1/reservations` ni `POST /v1/purchases`. Ver el [contrato vigente](../../../docs/api/sales-openapi.yaml) y el [runbook integrado](../../../integration/etapa-2/README.md).

## Alcance y decisiones

Implementación local sobre `integration/etapa-1`, HEAD inicial `6675903`.
Sales obtiene de Identity un JWT propio como `sales-service`; no comparte código
con Event ni accede a la clave privada de Identity. El antiguo
`SALES_SERVICE_SERVICE_TOKEN` deja de existir como mecanismo operativo.

- Emisión: `POST /internal/v1/auth/service-token`, con secreto
  `SALES_SERVICE_INTERNAL_CLIENT_SECRET` (`SecretStr`) y correlación.
- Validación: RS256, `kid`, issuer, audiencia interna exclusiva, sujeto y rol
  `SERVICE`, `iat`/`exp` y `expiresIn = exp - iat`, con TTL máximo de 120 s.
- Caché en memoria por proceso y renovación a los 30 s. Si no quedan más de
  30 s útiles, la dependencia falla cerrada sin reemitir en bucle.
- Single-flight de éxito y fallo, espera acotada y sin fallos cacheados
  indefinidamente. El timeout HTTP de emisión es independiente y vale 3 s;
  no es un presupuesto absoluto de la operación de negocio.
- El GET a Event admite un solo replay ante 401 únicamente cuando venció el
  JWT enviado. No repite 403, 401 no elegible ni un segundo rechazo. Una
  generación nueva no se invalida por un rechazo tardío de otra anterior.
- Fallos salientes: `503 EVENT_SERVICE_UNAVAILABLE`; solo un 404 real de Event
  se conserva como `404 EVENT_NOT_FOUND`.
- Readiness entrante exige `sub=event-service` exacto y `SERVICE` dentro de
  `roles`; un token inválido devuelve 401, un emisor no autorizado 403 y la
  infraestructura JWKS no utilizable 503.

`SALES_SERVICE_ALLOW_INSECURE_INTERNAL_HTTP=true` habilita HTTP solo en
`local`/`test`; está deshabilitada por defecto y nunca habilita HTTP en `demo`.
Fuera de ese entorno se exige HTTPS y se verifican certificados. No se siguen
redirecciones ni se usan proxies del entorno para las llamadas internas.

## Endurecimiento final

`JWTVerifier` valida la cabecera antes de solicitar material a JWKS: exige
`alg=RS256` y un `kid` string no vacío. Las pruebas con token malformado, HS256
y `kid` ausente/vacío demuestran rechazo 401 sin ninguna consulta JWKS.

La revisión de PyJWT 2.15.1 confirmó que usa `urllib`, no los clientes `httpx`.
Ya bloqueaba redirecciones, pero `build_opener` podía incorporar proxies del
entorno. `_TrustedKeySet.fetch_data` construye ahora el transporte con
`ProxyHandler({})`, mantiene el bloqueo de redirecciones y crea un contexto TLS
estándar con certificado y hostname verificados. Una regresión inspecciona esos
handlers y comprueba que el timeout y destino configurados se conservan.

## Pruebas y evidencia (08/12/2026)

La suite completa obtuvo **288 aprobadas, 0 fallos y 0 skips** en 17,21 s:
221 casos de la línea base y 67 nuevos. Solo persiste el aviso histórico de
Starlette/HTTPX. Las pruebas focalizadas de cabecera, proveedor y autorización
sumaron **58 aprobadas en 5,02 s**. Ruff, formato y `pip check` fueron conformes.

- **ID-AUTH-11/12 (S37–S45), como consumidor:**
  `tests/test_identity_token_provider.py` comprueba solicitud, respuesta
  firmada, credenciales inválidas, configuración ausente y sanitización.
- **ID-AUTH-13 (S46–S51):** `test_service_auth.py`, `test_auth_jwt.py` y
  `test_jwks_cache.py` cubren sujeto, roles, audiencias, expiración, firma y
  disponibilidad JWKS, incluida una clave cacheada durante una caída.
- **ID-AUTH-14 (S52–S57):** `test_identity_token_provider.py` y
  `test_event_catalog_http_client.py` cubren caché, borde de renovación,
  single-flight, fallos, replay único, generaciones nuevas, redirecciones y
  política HTTP/HTTPS. Un caso usa HTTP/JWKS real por loopback con dobles de
  Identity y Event; el resto usa transportes simulados.
- **Negocio:** pruebas con PostgreSQL temporal real comprueban que el GET se
  realiza sin una transacción de negocio activa y que un fallo conserva
  inventario, cupos, reservas e idempotencia. Un replay de reserva devuelve su
  resultado con Event configurado para fallar, sin otra llamada. Compras,
  tickets y worker de expiración no reciben nuevas dependencias.

Las pruebas usan una URL administrativa explícita. Los fixtures ya no tienen
fallback a la base persistente, registran limpieza antes de migrar y verifican
la eliminación en `pg_database`; la comprobación posterior no encontró bases
`sales_service_test_*` ni `sales_schema_test_*` restantes.

## Pendientes para P4/revisión

- Aprovisionar secretos independientes en los entornos y verificar TLS real.
- Migrar el harness trilateral de Etapa G: su bearer compartido, sujeto
  genérico, TTL JWKS cero y firma con clave privada no son compatibles con
  P1/P2/P3. No se modificó ni ejecutó ese harness en P3.
- Ejecutar la integración real de Identity, Event y Sales; la evidencia actual
  no la sustituye. El consumidor RabbitMQ de Sales sigue fuera de alcance.
- S51 exige 503 sin JWKS utilizable, pero el OpenAPI de readiness no enumera
  ese estado. Se registra el desajuste sin cambiar el contrato.
- S49 menciona rutas públicas o de usuario; `GET /v1/events/{id}/availability`
  se mantiene anónimo y no procesa el bearer. La interpretación queda para
  revisión.
- La spec de inventario combina «ADMIN propietario» con «dueño o ADMIN»; se
  preservan los permisos implementados de ADMIN sobre inventario.
- Revisión posterior de Event: alinear la política explícita de excepción HTTP
  y la separación estricta de audiencias/roles aplicada en Sales.

ADR-022 continúa pendiente de ratificación grupal. ID-G.7–ID-G.11 permanecen
abiertas porque aún dependen de aprovisionamiento, TLS, revisión e integración.
