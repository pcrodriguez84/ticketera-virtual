# Ticketera Virtual

Trabajo práctico final de **Tópicos de Ingeniería de Software 2 — UNLP**.

## Estado de Etapa I

Etapa I implementa el núcleo de publicación y venta con tres microservicios reales, PostgreSQL 17, RabbitMQ 4 y un frontend académico mínimo. El 09/12/2026 se verificó desde el navegador el flujo `GENERAL`: registro/login, promoción a `EVENT_OWNER`, alta y publicación de un evento, reserva, compra `CONFIRMED` con pago simulado, emisión de dos tickets con UUID distintos y disponibilidad final 98/100. También se comprobó el acceso HTTP 200 mediante Nginx y túnel SSH.

El change OpenSpec `etapa-1-core-ticketera` permanece **activo**. La regresión final, la nueva ejecución de CI, la ratificación grupal y el Pull Request de `integration/etapa-1` hacia `test` están pendientes. No se incorporaron funcionalidades de Etapas II o III.

## Arquitectura

| Componente | Responsabilidad |
|---|---|
| `identity-service` | Registro, login, roles `ADMIN`/`EVENT_OWNER`/`CUSTOMER`, JWT RS256, JWKS y tokens internos. |
| `event-service` | Eventos, catálogo, publicación y Transactional Outbox. |
| `sales-service` | Inventario `GENERAL`/`NUMBERED`, disponibilidad, reservas, compras, tickets, idempotencia, Inbox y proyección local. |
| `services/web` | HTML/CSS/JavaScript vanilla servido por Nginx; proxy same-origin hacia las tres APIs. |

Los servicios tienen imágenes, esquemas y credenciales propios. REST se usa para las consultas sincrónicas autoritativas; RabbitMQ comunica `event.published.v1` con semántica al menos una vez. La proyección de Sales es eventualmente consistente y no reemplaza las validaciones REST ni las transacciones de inventario.

## Puesta en marcha reproducible

La guía completa, incluidas limitaciones de sistemas operativos, comandos y diagnóstico, está en **[`integration/etapa-1/README.md`](integration/etapa-1/README.md)**.

Requisitos básicos en el host: Git, Docker Engine para contenedores Linux, Docker Compose v2, Bash, Python 3 y OpenSSL. Ubuntu Server 24.04 es el entorno verificado; Windows/WSL 2, macOS y las computadoras de los demás integrantes todavía no fueron comprobados. Los comandos se ejecutan en el host Docker, no dentro del Dev Container.

Cuando el PR de Etapa I esté integrado, preparar la base común y una rama de trabajo:

```bash
git clone https://github.com/pcrodriguez84/ticketera-virtual.git
cd ticketera-virtual
git switch test
git pull --ff-only origin test
git switch -c feature/<descripcion-corta>
```

En un clon existente, actualizar primero `test` con `git pull --ff-only origin test`. Mientras el PR esté pendiente, la revisión de este cierre corresponde a `integration/etapa-1`; no asumir que ya forma parte de `test`.

Para crear una corrida aislada desde la raíz del repositorio:

```bash
export WEB_PORT=8081
bash integration/etapa-1/run.sh prepare
bash integration/etapa-1/run.sh validate
bash integration/etapa-1/run.sh up
```

Abrir `http://127.0.0.1:8081` en el host Docker. El túnel SSH documentado en el runbook es opcional para acceder desde otra computadora. `prepare` genera credenciales y claves efímeras y conserva `WEB_PORT` durante toda la corrida; no requiere copiar `.env`, reutilizar una base existente ni configurar secretos personales.

Comandos disponibles: `prepare`, `validate`, `up`, `organizer`, `smoke`, `logs` y `down`. Para asignar el rol organizador a una cuenta ya registrada:

```bash
export ETAPA_G_OWNER_EMAIL='email-registrado@example.com'
bash integration/etapa-1/run.sh organizer
unset ETAPA_G_OWNER_EMAIL
```

Cerrar y volver a iniciar sesión para recibir un JWT con `EVENT_OWNER`.

**Limpieza destructiva:** `bash integration/etapa-1/run.sh down` elimina los datos, contenedores, redes, volúmenes y configuración efímera de esa corrida. No ejecutarlo si se desea conservar el entorno o sus evidencias.

## Desarrollo y calidad

- Seguir [`CONTRIBUTE.md`](CONTRIBUTE.md): ramas `feature/*` desde `test`, PR revisado, Conventional Commits, Ruff, pytest y evidencia diferenciada por nivel.
- Mantener los artefactos de `openspec/changes/etapa-1-core-ticketera/` y validar con `openspec validate etapa-1-core-ticketera --strict` cuando se modifiquen.
- El workflow `.github/workflows/ci.yml` ejecuta Ruff y pytest por servicio. Se corrigieron los dos E501 detectados en `migration_online.py`; Ruff quedó conforme en Identity, pero la nueva ejecución de GitHub Actions sigue pendiente.
- Las últimas suites completas individuales registradas son **Identity 928**, **Event 172** y **Sales 288**, total histórico **1388**. Son antecedentes, no una regresión final de la versión actual.
- La integración real A/B, las pruebas focalizadas de RabbitMQ/Inbox/deduplicación y la validación manual del navegador están documentadas en el runbook y las decisiones.

El Dev Container y `compose.yaml` se conservan para desarrollo general. No son necesarios para la corrida aislada de Etapa I, que utiliza exclusivamente `compose.integration.yaml` y `integration/etapa-1/run.sh`.

## Documentación y entregables

- [Decisiones arquitectónicas y evidencias](DECISIONES-consolidado.md)
- [Runbook de integración y reproducción](integration/etapa-1/README.md)
- [Matriz de cumplimiento académico](docs/cumplimiento-etapa-1.md)
- [Bitácora de documentación](docs/bitacora-documentacion.md)
- [Contratos y OpenAPI](docs/contracts-etapa-1.md)
- [Change OpenSpec activo](openspec/changes/etapa-1-core-ticketera/proposal.md)
