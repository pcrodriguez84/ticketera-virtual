# Registro de decisiones de ingeniería — Ticketera Virtual

**Proyecto:** Trabajo práctico final — Tópicos de Ingeniería de Software 2 (UNLP)  
**Fecha inicial:** 16/11/2026  
**Última actualización:** 20/11/2026  
**Estado:** Documento vivo; 15 decisiones técnicas definidas durante la planificación de la Etapa I, **pendientes de revisión y ratificación formal por los tres integrantes**. Infraestructura inicial implementada; microservicios de negocio pendientes.  
**Primera entrega:** 25/11/2026

## Propósito

Registrar **qué decidimos, por qué, qué alternativas consideramos y qué consecuencias tiene** cada elección. El objetivo es mantener un proceso de ingeniería trazable y justificable ante el docente.

> **Criterio:** distinguir entre decisiones **implementadas y verificadas localmente**, propuestas **pendientes de consenso del equipo** y funcionalidades **todavía no implementadas**. Una prueba de infraestructura no equivale a una arquitectura de negocio terminada.
>
> **Alcance de aprobación:** las ADR describen la solución técnica seleccionada para preparar la Etapa I; el uso de «decisión» o «adoptar» no significa que los tres integrantes la hayan aprobado formalmente ni que ya esté implementada.

## Contexto y criterios de decisión

El TP consiste en una ticketera virtual para publicar eventos y vender entradas. Durante la cursada se abordaron microservicios, comunicación asíncrona, contratos OpenAPI, desarrollo guiado por especificaciones y agentes de IA, DDD, EDA y patrones como Saga. Priorizamos un entorno **demostrable, reproducible y evolutivo** antes de generar servicios de negocio sin acordar sus límites y contratos.

Criterios: (1) alineación con la consigna; (2) reproducibilidad para tres integrantes; (3) simplicidad operativa; (4) trazabilidad; (5) pruebas y métricas; (6) posibilidad de revisar decisiones sin rehacer todo.

## Antecedentes de infraestructura comprobados al 17/11/2026

### Implementado y verificado en el equipo del integrante 1

- Entorno anfitrión: **Windows 10 → VirtualBox → Ubuntu Server 24.04**; VS Code se conecta a Ubuntu mediante **Remote SSH** y luego al **Dev Container**.
- Repositorio GitHub privado: <https://github.com/pcrodriguez84/ticketera-virtual>. Existen `main` y `feature/infra-base`.
- Docker Compose define cuatro servicios: `dev`, `demo-api`, `postgres` y `rabbitmq`.
- Los cuatro contenedores estuvieron **activos simultáneamente**; PostgreSQL y RabbitMQ reportaron estado **healthy** y la API demostrativa permaneció activa.
- El Dev Container utiliza el Dockerfile en `.devcontainer/Dockerfile`, se conecta al servicio `dev` definido en `compose.yaml` y abre el proyecto en `/workspace`.
- Se verificó el usuario no privilegiado **`vscode` (UID 1000)**, Python **3.12.16**, OpenCode **1.19.5** y OpenSpec **2.0.0** dentro del Dev Container. La imagen instala Node.js 24.
- Desde `dev` se resolvieron los nombres `postgres` y `rabbitmq` mediante DNS de Docker y se establecieron conexiones TCP a **`postgres:5432`** y **`rabbitmq:5672`**.
- `docker compose config --quiet` validó la configuración sin errores.
- El proyecto se monta desde `/home/pablo/ticketera` a `/workspace`: **es el mismo contenido mediante bind mount, no una copia independiente**.
- La API demostrativa puede consultarse desde Windows mediante la redirección NAT del anfitrión a Ubuntu, por ejemplo `http://localhost:8000/health` (comprobación realizada en una etapa previa).
- El Dev Container original, creado de forma independiente, fue sustituido en el flujo de VS Code por el servicio `dev` de Compose; la existencia o limpieza del contenedor anterior no se ha verificado.

### Historial de infraestructura (situación registrada el 17/11)

- `1c1112b` — `chore(devcontainer): configure reproducible development environment` — publicado en `origin/feature/infra-base` al momento del registro original.
- `784a6f7` — `chore(infra): integrate devcontainer with docker compose` — el 17/11 constaba como **commit local** y se encontraba pendiente de confirmar su publicación. **Esta es una observación histórica, no el estado actual de Git.**
- Al 17/11 se preparaban `README.md` y `DECISIONES.md` para versionarlos; ambos ya forman parte de la documentación de infraestructura integrada posteriormente.

### Actualización del repositorio al 20/11/2026

- La infraestructura y su documentación fueron integradas en `main` (merge `5bb63cf`, según la comprobación del repositorio realizada durante el trabajo).
- La rama `test` incorpora trabajo posterior de puesta en marcha y pruebas de los integrantes; **no se presupone que ese trabajo esté integrado en `main`**.
- Se creó `feature/docs-etapa1` a partir de `test` para incorporar esta actualización y los artefactos OpenSpec mediante un Pull Request dirigido inicialmente a `test`.
- Esta versión consolidada se entrega para revisión: **su creación no implica commit, push, Pull Request ni aprobación del equipo**.

### Límites de las pruebas de infraestructura del 17/11

- No se verificó autenticación ni ejecución de consultas SQL desde `dev` hacia PostgreSQL.
- No se verificó publicación/consumo de mensajes AMQP desde `dev` hacia RabbitMQ.
- No se probó aún la instalación completa desde cero en la computadora Windows de otro integrante.
- No se implementaron todavía los microservicios de publicación, compra, reservas ni una Saga.
- No se configuraron todavía CI, tests automáticos compartidos ni reglas de protección de `main`.

---

## ADR-001 — Versionar el proyecto en Git y centralizarlo en GitHub

**Estado:** Aplicada al prototipo; normas de colaboración pendientes de consenso.

**Decisión.** Usar un repositorio Git privado compartido en GitHub como fuente de verdad para código, especificaciones y configuración reproducible.

**Motivación.** Facilita trabajo paralelo, historial, comparación y revisión de cambios.

**Alternativas.** Intercambio de carpetas o repositorios independientes por integrante: mayor riesgo de divergencia.

**Consecuencias.** Cada integrante necesitará acceso al repositorio y conocimientos básicos de `clone`, `pull`, ramas, `commit` y `push`. Las credenciales permanecen en `.env` local; `.env.example` contiene valores de referencia, nunca secretos reales.

## ADR-002 — Desarrollar en ramas y definir una política de integración verificable

**Estado:** Política propuesta para la Etapa I; uso de ramas verificado, revisión formal del equipo y automatización pendientes.

**Decisión.** Mantener `main` como base estable, desarrollar en ramas `feature/*` y proponer Pull Requests revisados, con controles automáticos mediante GitHub Actions antes de integrar cuando la CI esté implementada. Utilizar commits descriptivos siguiendo *Conventional Commits*.

**Motivación.** Reducir regresiones entre los tres integrantes, facilitar la revisión de contratos y evitar que cambios incompletos, incluidos los generados por IA, afecten `main` sin verificaciones.

**Alternativas consideradas.** (a) Merge local y posterior `push`; (b) Pull Request con revisión y pruebas locales o CI; (c) rama intermedia `develop` o una rama temporal de integración. Se propone PR revisado y CI por equilibrio entre seguridad y esfuerzo. La utilización actual de `test` no constituye por sí sola una política permanente aprobada por el grupo.

**Consecuencias y pendientes.** Como objetivo, cada PR deberá ejecutar Ruff, pytest y validación de OpenAPI, además de pruebas de integración en un entorno reproducible cuando correspondan. Acordar responsables, avisos previos a la integración, resolución de conflictos, actualización de ramas y condiciones de merge. Un PR aprobado por una persona **no garantiza** que el sistema funcione; no se presume que la protección de ramas esté habilitada en GitHub.

**Antecedente (17/11).** Existían ramas `main` y `feature/infra-base`, sin procedimiento consensuado ni restricciones confirmadas en GitHub.

## ADR-003 — Separar herramientas de desarrollo y servicios de ejecución

**Estado:** **Implementada y verificada localmente** mediante Docker Compose.

**Decisión.** Distinguir las herramientas del desarrollador (`dev`: Python, Git, OpenCode, OpenSpec) de los servicios de ejecución (`demo-api`, `postgres`, `rabbitmq`). Todos se definen en `compose.yaml`, como contenedores separados conectados a una red común de Compose.

**Motivación.** Unificar el entorno y permitir comunicación interna mediante nombres de servicio sin depender de IP fijas.

**Conceptos.** Una imagen Docker es una plantilla; un contenedor es su instancia ejecutándose; Compose coordina servicios, redes y volúmenes. **Compose no es un contenedor que contiene a los otros.** Los contenedores conservan aislamiento de procesos y archivos, aunque compartan red.

**Verificación.** `getent hosts postgres` y `getent hosts rabbitmq` resolvieron direcciones internas; conexiones TCP a puertos 5432 y 5672 resultaron exitosas. Estas pruebas **no sustituyen** pruebas de autenticación o integración funcional.

**Consecuencias.** Los datos de PostgreSQL y RabbitMQ usan volúmenes nombrados (`postgres_data`, `rabbitmq_data`). Evitar `docker compose down -v` si se quieren preservar esos datos.

## ADR-004 — Usar un Dev Container compartido en Windows y Ubuntu

**Estado:** **Implementada y probada en Ubuntu/VirtualBox**; validación en computadoras de compañeros pendiente.

**Decisión.** Versionar `.devcontainer/Dockerfile` y `.devcontainer/devcontainer.json`. VS Code se conecta al servicio `dev` de Compose, con usuario `vscode` no privilegiado y carpeta `/workspace` montada desde el repositorio anfitrión.

**Configuración vigente.** `devcontainer.json` referencia `../compose.yaml`, `service: "dev"`, `workspaceFolder: "/workspace"`, `remoteUser: "vscode"`, `updateRemoteUserUID: true`, `runServices: ["dev", "postgres", "rabbitmq"]` y `shutdownAction: "none"`. El Dockerfile instala herramientas de desarrollo y crea el usuario UID 1000.

**Motivación.** Evitar instalaciones manuales divergentes entre integrantes. En el equipo actual se utiliza VirtualBox + Ubuntu + SSH; en equipos Windows compatibles se propone Docker Desktop con backend WSL 2.

**Alternativas.** Instalación manual en cada equipo o replicación de máquinas virtuales completas.

**Aclaraciones.** Clonar el repositorio no instala OpenCode/OpenSpec en Windows: quedan disponibles **dentro del contenedor** al construir la imagen. La configuración y los archivos del proyecto se comparten por Git, pero cada integrante ejecuta sus propios contenedores locales.

**Pendiente.** Probar clonación y apertura desde cero en al menos un Windows de un compañero; comprobar credenciales de modelos de IA y permisos de Git, y verificar el comportamiento del entorno ante reinicios.

## ADR-005 — Adoptar Python 3.12 y FastAPI para los tres microservicios

**Estado:** Definida en la planificación; pendiente de aprobación grupal e implementación de negocio.

**Decisión.** Implementar `identity-service`, `event-service` y `sales-service` con Python 3.12 y FastAPI.

**Motivación.** Reutilizar el entorno existente, unificar el stack, facilitar pruebas y exponer documentación OpenAPI. Python fue recomendado durante la cursada para el desarrollo asistido por agentes de IA.

**Alternativas.** Diferentes lenguajes por servicio u otro framework web.

**Consecuencias.** Cada servicio mantiene código, dependencias y despliegue independientes; se comparten convenciones, **no tablas ni estado mutable entre servicios**. Los tres servicios pueden utilizar la misma instancia y la misma base PostgreSQL, pero cada uno es propietario de su esquema, con permisos propios y sin acceso directo a las tablas de los otros servicios (véase ADR-006).

**Antecedente (17/11).** FastAPI estaba implementado únicamente en `demo-api` y era una propuesta para los servicios definitivos. El endpoint `/health` solo verificaba disponibilidad básica; no demostraba la publicación de eventos ni la venta de entradas.

## ADR-006 — PostgreSQL 17 con una base de datos y tres esquemas propios

**Estado:** Definida en la planificación; pendiente de aprobación grupal, permisos y migraciones.

**Decisión.** Reutilizar **una instancia y una base de datos PostgreSQL 17**, con tres esquemas `identity`, `events` y `sales`, administrados respectivamente por Identity, Event y Sales Service. Cada servicio deberá usar credenciales de mínimo privilegio y no leer ni escribir tablas ajenas.

**Motivación.** Mantener aislamiento lógico y propiedad de datos sin sumar servidores para el trabajo práctico.

**Alternativas.** Tres bases de datos en una instancia, o tres instancias PostgreSQL.

**Consecuencias.** Las relaciones entre dominios se expresan mediante identificadores y contratos HTTP/eventos; no se utilizan joins ni claves foráneas entre esquemas de distintos servicios. Definir migraciones separadas y permisos por servicio.

**Antecedente (17/11).** Solo se había validado la conectividad TCP; aún no se probaban consultas autenticadas desde `dev`.

## ADR-007 — Comunicación híbrida REST y RabbitMQ

**Estado:** Definida en la planificación; pendiente de aprobación grupal e integración de negocio.

**Decisión.** Usar REST para solicitudes sincrónicas y RabbitMQ 4 para eventos de negocio desde la Etapa I. Primer contrato asíncrono propuesto: `event.published.v1`, producido por Event Service y consumido por Sales Service.

**Motivación.** Desacoplar la comunicación de hechos publicados sin utilizar mensajería para proteger inventario transaccional.

**Alternativas.** Solo REST o arquitectura predominantemente dirigida por eventos.

**Consecuencias.** Mensajes versionados con identificador único, consumidores idempotentes, reintentos controlados y tratamiento de fallos. Evaluar Transactional Outbox en `design.md` para publicar sin pérdida tras confirmar el evento en BD.

**Antecedente (17/11).** RabbitMQ estaba sano y accesible, pero no se había verificado publicación/consumo AMQP.

## ADR-008 — Especificar antes de generar código con IA

**Estado:** OpenSpec/OpenCode disponibles y estructura inicial de OpenSpec creada; política de equipo pendiente.

**Propuesta.** Definir y revisar cambios mediante especificaciones antes de pedir a OpenCode que genere código, usando el flujo de OpenSpec presentado en clase.

**Motivación.** Mantener trazabilidad entre requisitos, contratos, implementación y pruebas, especialmente cuando el código no lo escriben manualmente los integrantes.

**Alternativas organizativas a discutir.** (a) cada integrante especifica y desarrolla su componente; (b) una persona centraliza especificaciones; (c) **contratos y límites consensuados**, luego especificaciones y desarrollo paralelo por responsabilidad. La opción (c) es una **recomendación para debatir**, no un acuerdo adoptado.

**Consecuencias.** La IA no reemplaza validación humana ni pruebas. Cambios en contratos o especificaciones compartidas deben comunicarse y revisarse antes de integrarse.

**Pendiente.** Definir responsables, estructura de especificaciones, criterios de aceptación, interfaces afectadas, evidencias de pruebas y procedimiento para cambios concurrentes.

## ADR-009 — Tres microservicios con límites de negocio definidos

**Estado:** Arquitectura de tres servicios seleccionada en la planificación; pendiente de ratificación grupal e implementación.

**Decisión.** Adoptar únicamente tres microservicios: (1) **Identity Service**, usuarios, credenciales, roles y emisión de JWT; (2) **Event Service**, gestión y publicación de eventos, catálogo y metadatos de sectores; (3) **Sales Service**, inventario de asientos y cupos, reservas, compras, simulación de pagos e idempotencia.

**Motivación.** Separación por capacidades de negocio sin introducir coordinación distribuida innecesaria entre inventario y ventas.

**Alternativas.** Separar inventario y compras; arquitectura extendida de cinco/seis servicios con pagos, recomendaciones y notificaciones independientes. Se seleccionó la arquitectura de tres servicios para la propuesta de Etapa I, pendiente de aprobación por los tres integrantes.

**Consecuencias.** Los servicios se integrarán mediante REST y RabbitMQ. Recomendaciones (Etapa II) y notificaciones futuras, si se necesitan, no implican automáticamente microservicios nuevos. Saga solo se evaluará si surge una transacción distribuida real.

**Pendiente.** Contratos definitivos, ownership detallado de campos de zonas, roles especiales y políticas de acceso entre servicios.

## ADR-010 — Pruebas locales, CI y verificación de contratos

**Estado:** Definida en la planificación; pendiente de aprobación grupal y de implementar workflows y pruebas.

**Decisión.** Adoptar pytest y Ruff para los tres microservicios; ejecutar pruebas unitarias, de integración y validación de contratos OpenAPI mediante GitHub Actions sobre Pull Requests. Requerir revisión de PR antes de integrar en `main`.

**Motivación.** Detectar errores de integración y regresiones de manera uniforme para los tres desarrolladores.

**Alternativas.** Solo pruebas manuales/locales; CI con exigencias adicionales de seguridad y cobertura desde el inicio.

**Consecuencias.** Se definirán workflows reproducibles para levantar PostgreSQL/RabbitMQ cuando se requieran, junto con pruebas de concurrencia, idempotencia y validación de contratos. No se fija todavía un umbral de cobertura ni se presupone protección de ramas habilitada.

**Verificaciones manuales registradas (17/11).** `docker compose config --quiet`, `docker compose ps`, `git diff --check`, `git status`, versiones de herramientas, resolución DNS de servicios y conectividad TCP. Estas verificaciones **no sustituyen** pruebas automatizadas de negocio ni validan por sí solas el sistema completo. Un PR o una conexión TCP exitosa tampoco garantizan su funcionamiento.

## ADR-011 — Contratos API mediante Contract First

**Estado:** Definida en la planificación; pendiente de aprobación grupal y de los contratos YAML definitivos.

**Decisión.** Diseñar, revisar y versionar especificaciones OpenAPI YAML por microservicio antes de implementar endpoints FastAPI. Los contratos aprobados constituyen la referencia frente a la cual se verifica la implementación.

**Motivación.** Permitir desarrollo paralelo y reducir incompatibilidades de integración.

**Alternativas.** Code First y enfoque híbrido.

**Consecuencias.** Versionar `docs/api/identity-openapi.yaml`, `events-openapi.yaml`, `sales-openapi.yaml`; documentar endpoints, esquemas, errores y seguridad; incorporar validación y pruebas de contratos en CI.

## ADR-012 — Autenticación JWT RS256 y autorización RBAC

**Estado:** Definida en la planificación; pendiente de aprobación grupal y de detallar la seguridad.

**Decisión.** Identity Service emite JWT firmados con RS256; Event Service y Sales Service validan localmente firma, emisor, audiencia, vencimiento y roles `ADMIN`, `EVENT_OWNER` y `CUSTOMER`.

**Motivación.** Evitar depender del servicio de identidad en cada solicitud sin renunciar a autorización por servicio.

**Alternativas.** Introspección centralizada o proveedor externo de identidad.

**Consecuencias.** Clave privada solo en Identity, distribución segura de claves públicas (p. ej., JWKS), hash seguro de contraseñas, rotación de claves y política de expiración/revocación a definir; verificaciones de propiedad del recurso además de RBAC.

## ADR-013 — Concurrencia, idempotencia y reservas temporales

**Estado:** Definida en la planificación; pendiente de aprobación grupal, esquema de datos y TTL.

**Decisión.** Sales Service usa bloqueo pesimista `SELECT ... FOR UPDATE` para asientos numerados, actualizaciones atómicas y condicionales para cupos de zonas, restricciones de integridad PostgreSQL, claves de idempotencia y reservas temporales con vencimiento.

**Motivación.** Impedir doble venta y exceso de cupo aun con solicitudes concurrentes y reintentos.

**Alternativas.** Solo bloqueo pesimista o solo control optimista de versiones.

**Consecuencias.** Transacciones cortas, liberación transaccional de inventario, consumidores y endpoints seguros ante duplicados y tests de concurrencia; definir tiempo de reserva y mecanismo de expiración. No se sostienen locks de base durante el pago.

## ADR-014 — Pago simulado dentro de Sales Service

**Estado:** Definida en la planificación; pendiente de aprobación grupal e implementación.

**Decisión.** Simular aprobación/rechazo de pagos dentro de Sales Service; una aprobación válida confirma compra y emite ticket; un rechazo libera el inventario según la política de reservas.

**Motivación.** Probar el flujo de venta completo sin pasarela externa ni cuarto microservicio.

**Alternativas.** Confirmación de compra sin pago o integración sandbox con pasarela externa.

**Consecuencias.** No se mueve dinero real; los resultados simulados se controlan desde el entorno de prueba, no mediante un parámetro modificable libremente por clientes; se verifica vigencia de reserva e idempotencia antes de confirmar.

## ADR-015 — Bitácora HTTP con middleware y logs JSON

**Estado:** Definida en la planificación; pendiente de aprobación grupal e implementación del middleware.

**Decisión.** Instrumentar los tres servicios mediante middleware FastAPI, registrando en JSON por stdout fecha/hora, servicio, método, ruta, código HTTP, duración medida con reloj monotónico y `correlation_id` propagado.

**Motivación.** Satisfacer trazabilidad y medición de desempeño utilizando Docker existente.

**Alternativas.** Auditoría HTTP persistida en PostgreSQL u OpenTelemetry desde la primera etapa.

**Consecuencias.** Registrar respuestas normales y fallos, incluidos errores de autenticación, sin contraseñas ni JWT completos; los logs de stdout requieren una política de retención a definir para uso histórico.

## Próximos pasos para la revisión y la implementación

1. Compartir y revisar con los tres integrantes el presente registro y dejar constancia de la aprobación o de las observaciones; la confirmación en una conversación no es una aprobación grupal ni un merge del repositorio.
2. Incorporar `openspec/changes/etapa-1-core-ticketera/{proposal.md,specs/,design.md,tasks.md}` y alinear los artefactos con las ADR una vez revisadas por el equipo.
3. Concretar contratos OpenAPI y del mensaje `event.published.v1`; definir autenticación de llamadas internas y seguridad de RabbitMQ.
4. Definir reglas pendientes: creación de administradores y event owners, expiración de reservas, estados de compra, asignación de capacidad, rotación de JWT y manejo de fallos parciales.
5. Crear migraciones y permisos independientes para `identity`, `events` y `sales`; verificar conexión autenticada a PostgreSQL y publicación/consumo RabbitMQ.
6. Implementar los tres servicios en ramas `feature/*`, pruebas de concurrencia e idempotencia, maquetas de interfaz y documentación del proceso.
7. Preparar GitHub Actions con Ruff, pytest, tests de integración y validación OpenAPI, más el `CONTRIBUTE.md` requerido por la consigna.

## Registro de propuestas y acuerdos del equipo

> Esta tabla registra el estado **documentado**, no atribuye aprobación a integrantes que aún no la expresaron. Completar responsables y fechas al cerrar cada acuerdo en reunión o PR.

| Tema | Estado / acuerdo | Responsable | Fecha | Observación |
|---|---|---|---|---|
| Alcance de la primera entrega | Propuesta técnica para revisión | Equipo | — | Entrega prevista para el 25/11/2026 |
| Tres microservicios y límites DDD | Seleccionados en planificación; ratificación grupal pendiente | Equipo | 18/11/2026 (propuesta) | Identity, Event y Sales |
| Python/FastAPI, tres esquemas, JWT, ventas y pago simulado | Definidos en planificación; ratificación pendiente | Equipo | 18/11/2026 (propuesta) | ADR-005, ADR-006, ADR-012 a ADR-014 |
| Contratos OpenAPI y Contract First | Definidos como enfoque; contratos en borrador | Equipo | — | Revisar endpoints, errores y seguridad |
| Evento asíncrono y RabbitMQ | Evento `event.published.v1` propuesto | Equipo | — | Confirmar contrato, productor, consumidor y fallos |
| Saga y compensaciones | Pendiente de evaluación | Equipo | — | Solo si aparece una transacción distribuida que lo justifique |
| Política de ramas, PR y merge | PR y CI propuestos; aplicación grupal por acordar | Equipo | — | `test` se usa como rama temporal de integración; no asumir protección de `main` |
| Dev Container compartido | Probado por integrante 1; falta validación grupal | Integrante 1 + equipo | 17/11/2026 | Verificar instalación desde cero y permisos |
| TTL de reservas, estados de compra y roles privilegiados | Pendiente de detalle | Equipo | — | Resolver en `specs/` y `design.md` |
| Pruebas, métricas y logging | Herramientas propuestas; automatización pendiente | Equipo | — | pytest, Ruff, GitHub Actions y logs JSON |
| Protección de ramas y responsables de aprobación | Pendiente de configuración | Equipo | — | No hay verificación de reglas obligatorias en GitHub |

## Trazabilidad respecto de la versión del 17/11/2026

- Las ADR-001, ADR-003, ADR-004 y ADR-008 mantienen su contenido técnico esencial.
- Las ADR-002, ADR-005, ADR-006, ADR-007, ADR-009 y ADR-010 precisan propuestas que el documento original dejaba abiertas. Se conservaron aquí las alternativas y advertencias históricas relevantes.
- Las ADR-011 a ADR-015 son incorporaciones posteriores para la Etapa I.
- El `DECISIONES.md` anterior permanece recuperable en el historial de Git; esta consolidación **no elimina su evidencia histórica** ni representa una aprobación automática del grupo.

## Cómo mantener este documento

- Guardar este archivo como **`DECISIONES.md`** en la raíz del repositorio, junto a `README.md` y `compose.yaml`.
- Ante una decisión nueva, agregar una **ADR numerada** con contexto, alternativas, decisión, motivos, consecuencias y estado.
- Si una decisión cambia, **no borrar la justificación original**: conservar el antecedente en la ADR o en el historial Git, registrar el motivo y, si corresponde, crear una nueva ADR que indique cuál reemplaza.
- Revisar el registro cuando un cambio modifique arquitectura, contratos, infraestructura o reglas de integración.