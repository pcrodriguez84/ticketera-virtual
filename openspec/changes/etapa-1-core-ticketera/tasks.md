# Plan de implementación — Etapa I: Event Service

> **Estado:** lista de tareas propuesta; ninguna tarea marcada como completada hasta verificarla en el repositorio.
> **Rama de trabajo:** `feature/event-service`.
> **Alcance:** implementar Event Service. Los otros dos microservicios tienen responsables por confirmar y no se generan aquí.
> **Fuentes:** `design.md`, `docs/api/events-openapi.yaml`, `docs/api/sales-openapi.yaml`, `docs/events/event.published.v1.schema.json` y specs `event-management` / `event-publication-integration`.

## 0. Preparación y contratos (bloqueante para implementación compartida)

- [ ] 0.1 Comprobar que el repositorio está en `feature/event-service` y que no se sobrescriben cambios de terceros.
- [ ] 0.2 Verificar la ubicación de los cinco contratos en `docs/` y las dos capacidades OpenSpec en `openspec/changes/etapa-1-core-ticketera/specs/`.
- [ ] 0.3 Validar sintaxis y referencias de los tres YAML OpenAPI y del JSON Schema; documentar cualquier incompatibilidad detectada.
- [ ] 0.4 Revisar que `proposal.md`, contratos, `specs`, `design.md` y `tasks.md` utilicen las mismas rutas, estados, campos y nombres de servicio.
- [ ] 0.5 Registrar en el PR que Identity/Sales y sus contratos son **propuestas pendientes de revisión grupal**. No presentarlos como interfaces ya aprobadas.

**Evidencia:** archivos ubicados correctamente, validaciones documentadas, sin modificaciones involuntarias a `main`, `test` ni otros servicios.

## 1. Estructura ejecutable de Event Service

- [ ] 1.1 Crear `services/event-service/` con paquetes `app/api`, `app/schemas`, `app/domain`, `app/application`, `app/infrastructure`, `app/core` y `tests`.
- [ ] 1.2 Definir dependencias y versiones compatibles con Python 3.12 (FastAPI, Pydantic, SQLAlchemy 2, psycopg, Alembic, httpx, cliente RabbitMQ, pytest y Ruff).
- [ ] 1.3 Crear `app/main.py`, configuración por variables de entorno y mecanismo de inyección de dependencias; evitar credenciales codificadas.
- [ ] 1.4 Crear prueba mínima que levante la app con TestClient sin requerir Identity/Sales reales.
- [ ] 1.5 Ejecutar Ruff y pytest; conservar resultados.

**Evidencia:** aplicación importable y pruebas básicas verdes. No modificar `compose.yaml` hasta revisar el Compose existente.

## 2. Persistencia propia

- [ ] 2.1 Crear modelo `Event` con UUID, propietario, título, descripción, fechas, sede, estado, versión y timestamps.
- [ ] 2.2 Configurar SQLAlchemy y Alembic para crear **solo** objetos del esquema `events`.
- [ ] 2.3 Agregar índices de catálogo y eventos del propietario; validación `startsAt < endsAt` y manejo de UTC.
- [ ] 2.4 Crear repositorio Event y tests de creación, búsqueda, actualización, paginación y versionado.
- [ ] 2.5 Probar migración contra PostgreSQL real en el entorno local, sin borrar volúmenes ni tablas ajenas.

**Evidencia:** migraciones aplicadas y consultas reales verificadas.

## 3. Casos de uso y API pública

- [ ] 3.1 Implementar DTOs Pydantic equivalentes a `EventCreate`, `EventPatch`, `Venue`, `Event`, `EventList` y `ErrorResponse` del OpenAPI.
- [ ] 3.2 Implementar `POST /v1/events`: crea `DRAFT`, `version=1`, propietario desde JWT; responde 201.
- [ ] 3.3 Implementar `PATCH /v1/events/{id}`: solo dueño/ADMIN, solo `DRAFT`, validación de fechas y aumento de versión.
- [ ] 3.4 Implementar `GET /v1/events`: catálogo público solo `PUBLISHED`, paginación y `mine=true` autenticado.
- [ ] 3.5 Implementar `GET /v1/events/{id}`: visibilidad de `DRAFT` restringida, 404 inexistente.
- [ ] 3.6 Incorporar errores uniformes con `code`, `message`, `correlationId`, `details?` y pruebas de códigos 401/403/404/409/422.

**Evidencia:** pruebas de endpoints y ejemplos de respuestas compatibles con OpenAPI.

## 4. Autenticación, autorización y observabilidad

- [ ] 4.1 Implementar verificador JWT RS256 con `iss`, `aud`, `exp`, `sub`, `kid`, roles y JWKS configurable.
- [ ] 4.2 Implementar permisos `EVENT_OWNER`/`ADMIN` y comprobación de propiedad; rechazar `ownerId` externo.
- [ ] 4.3 Implementar verificación independiente de JWT de servicio para rutas `/internal/v1/...` (audiencia interna).
- [ ] 4.4 Implementar `GET /internal/v1/events/{id}` con esquema `InternalEvent`.
- [ ] 4.5 Incorporar middleware de correlación y logs JSON con método, ruta, estado y duración; no registrar tokens.
- [ ] 4.6 Probar tokens válidos, inválidos, expirados, rol insuficiente y token de usuario en endpoint interno.

**Evidencia:** tests de seguridad y logs de prueba sin secretos. Usar claves y tokens de **prueba**, nunca privados de producción.

## 5. Publicación con Sales simulado

- [ ] 5.1 Crear interfaz `SalesReadinessClient` y adaptación HTTP `httpx` para `GET /internal/v1/events/{id}/inventory-readiness`.
- [ ] 5.2 Configurar timeout, autenticación de servicio y propagación de `X-Correlation-ID`.
- [ ] 5.3 Implementar caso de uso de publicación con chequeo de propietario/ADMIN y estado `DRAFT`.
- [ ] 5.4 Probar `ready=false` → 409 sin cambio de estado; timeout/error Sales → 503 sin cambio de estado.
- [ ] 5.5 Probar `ready=true` → `PUBLISHED`, `publishedAt` y versión incrementada.
- [ ] 5.6 Probar repetición sobre `PUBLISHED` → 200 sin nueva transición; solicitudes concurrentes no duplican publicación.

**Evidencia:** tests con mock de Sales que cumple el esquema `InventoryReadiness`.

## 6. RabbitMQ y entrega confiable

- [ ] 6.1 Crear modelo y migración `events.outbox_messages`, con unicidad por evento/tipo/versión.
- [ ] 6.2 Guardar transición `DRAFT`→`PUBLISHED` y mensaje outbox en **una sola transacción**.
- [ ] 6.3 Construir el JSON `event.published.v1` con `messageId`, `eventId`, `version`, `occurredAt` y `data` contractual.
- [ ] 6.4 Validar el mensaje generado contra `docs/events/event.published.v1.schema.json`.
- [ ] 6.5 Crear publicador/worker de outbox para RabbitMQ, confirmación de publicación y reintentos sin crear mensajes nuevos.
- [ ] 6.6 Probar RabbitMQ indisponible: evento persistido, outbox pendiente y entrega posterior; documentar semántica **al menos una vez**.
- [ ] 6.7 Probar publicación doble/concurrente: un único hecho de negocio y un único registro outbox para esa transición.

**Evidencia:** mensaje real observable en RabbitMQ y prueba de reintento. No afirmar que Sales lo consumió si aún no existe consumidor real.

## 7. Integración, contrato y calidad

- [ ] 7.1 Verificar rutas y respuestas implementadas frente a `docs/api/events-openapi.yaml` (tipos, errores, seguridad y ejemplos).
- [ ] 7.2 Ejecutar pruebas unitarias y API con mocks; registrar comandos y resultados.
- [ ] 7.3 Ejecutar pruebas reales con PostgreSQL y RabbitMQ; documentar configuración reproducible.
- [ ] 7.4 Cuando Sales esté disponible, probar readiness real y consulta interna de Event; si no está, registrar explícitamente la dependencia pendiente.
- [ ] 7.5 Cuando Identity esté disponible, probar JWT/JWKS reales; mientras tanto, mantener pruebas con claves de desarrollo.
- [ ] 7.6 Añadir Event a Docker Compose **sin sustituir ni romper** `dev`, `demo-api`, `postgres`, `rabbitmq` o Nginx existente; validar con el equipo los puertos y servicios.
- [ ] 7.7 Preparar evidencias: endpoints, errores, tiempos HTTP, tests, logs y flujo de publicación.

**Evidencia:** reporte de pruebas, capturas/comandos reproducibles y limitaciones identificadas.

## 8. Revisión grupal y Git

- [ ] 8.1 Revisar `git diff` y `git status` antes de agregar archivos; confirmar que no se incluyeron secretos ni archivos ajenos.
- [ ] 8.2 Hacer commits descriptivos siguiendo Conventional Commits (`docs`, `feat`, `test`, `chore`, según corresponda).
- [ ] 8.3 Publicar `feature/event-service` y crear PR hacia `test`, **sin merge unilateral**.
- [ ] 8.4 Solicitar revisión de un compañero diferente del autor, especialmente de contratos y fronteras Event/Sales/Identity.
- [ ] 8.5 Resolver observaciones, repetir pruebas y recién después integrar a `test`; `main` queda fuera de esta integración inicial.

**Evidencia:** PR, revisión, cambios aceptados y pruebas de integración.

## Orden recomendado para trabajar con OpenCode

1. **Primera iteración:** tareas 1.1–1.5 y 2.1–2.4; no generar todavía llamadas reales a otros servicios.
2. **Segunda iteración:** tareas 3.1–3.6 y 4.1–4.6, con JWT de desarrollo y tests.
3. **Tercera iteración:** tareas 5.1–5.6, usando mock contractual de Sales.
4. **Cuarta iteración:** tareas 6.1–6.7 y 7.1–7.7; integrar gradualmente infraestructura real.
5. **Cierre:** tareas 8.1–8.5 con revisión cruzada.

**Regla de ejecución:** OpenCode debe implementar una iteración pequeña, mostrar archivos modificados y pruebas, y esperar revisión antes de continuar. No usar un único prompt para generar toda la Ticketera; no modificar los servicios de los compañeros ni los contratos compartidos sin propuesta de cambio.

## Dependencias externas y criterios de avance

- **Identity pendiente:** JWT firmados de prueba + JWKS simulado permiten probar Event; no equivalen a Identity integrado.
- **Sales pendiente:** mock `InventoryReadiness` permite probar publicación; no equivale a ventas reales.
- **RabbitMQ disponible:** puede comprobarse publicación con consumidor de prueba, aunque Sales todavía no consuma.
- **Contratos pendientes de aprobación:** mantener la propuesta versionada y registrar los supuestos que cambien.

**Definición de terminado para Event:** cumple el contrato público e interno, persiste en `events`, controla permisos, publica con outbox y tiene pruebas automatizadas. **Definición de terminado para la Etapa I completa:** requiere además integración real con Identity y Sales, compra sin sobreventa y evidencia conjunta del equipo.
