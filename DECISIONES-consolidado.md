# Registro de decisiones de ingeniería — Ticketera Virtual

**Proyecto:** Trabajo práctico final — Tópicos de Ingeniería de Software 2 (UNLP)  
**Fecha inicial:** 16/11/2026  
**Última actualización:** 10/12/2026
**Estado de cierre documental (`integration/etapa-1`):** la [matriz de cumplimiento](docs/cumplimiento-etapa-1.md) registra la regresión verde de `180c2e7` y la validación integrada final en Ubuntu. La corrección del inspector de `prepare` reconoce la red nula de Docker y conserva las restricciones B6. Siguen pendientes la validación real específica de DLQ, la reproducción por los compañeros y la ratificación grupal de ADR y contratos. Los estados fechados de las decisiones se conservan como antecedentes.
**Primera entrega:** 25/11/2026

## Propósito

**P4B, bloque A (09/12, ejecutado y cerrado en el tercer intento):** proyecto Compose por corrida, sin puertos publicados, valida ADR-006 y ADR-022 juntos. B6 crea la base descartable y migra Identity; cada migrador administra exclusivamente su esquema de negocio y cada runtime recibe DML sobre sus tablas. Identity custodia la RSA y emite contra credenciales distintas de Event y Sales. Se reutilizan el runtime B6, los Dockerfiles de Etapa G/ES7 y sus contratos en vez de mocks. Se corrigieron tres incompatibilidades reales de PostgreSQL 17/B6: evaluación de `has_sequence_privilege()` sobre índices (guarda por `relkind` en `CASE`), `UPDATE` heredado sobre `pg_catalog.pg_settings` por `PUBLIC` (revocado solo en la base efímera) y clasificación como ajenos de los TOAST de tablas Identity (atribución por OID). Ninguna corrección debilitó una guarda. [Evidencia completa y comandos](integration/etapa-1/README.md).

**P4B, bloque B (09/12, implementado y validado en Ubuntu, cambios sin commit):** Sales consume `event.published.v1` desde `sales.event-published`, cola durable enlazada al exchange existente. La migración `0004_event_inbox` agrega solo `sales.inbox_messages` y `sales.published_events`. Inbox y proyección se confirman en una transacción; el ACK es posterior al commit; duplicados por `messageId` no repiten efectos y versiones iguales/anteriores no retroceden la proyección. Reintentos transitorios limitados evitan requeue infinito y los fallos terminales llegan a `sales.event-published.dlq`. El proceso `sales-consumer` tiene credencial RabbitMQ propia de solo consumo y sonda de disponibilidad. REST sigue siendo autoritativo para inventario/reserva/compra. **La corrida real `etapa1-097dc21845bab49433dea0dcc57a4aaf` comprobó construcción, migraciones, aprovisionamiento, operación conjunta, persistencia/deduplicación y smoke REST/asíncrono; la validación específica de DLQ queda pendiente.** Decisión detallada y evidencia: ADR-023.

**Relación con Tópicos II.** Microservicios con límites explícitos: Identity (autenticación), Event (metadatos y publicación) y Sales (inventario, reservas y compras), con arquitectura hexagonal dentro de cada uno. Aislamiento de datos (DDD): esquemas y credenciales separados por dominio, sin acceso cruzado a tablas. Contract First: los tres servicios se integran con los contratos OpenAPI ya acordados. JWT RS256 con JWKS real: clave privada exclusivamente en Identity; emisión de tokens internos con credenciales independientes y TTL 120 s. Comunicación síncrona REST: Event consulta readiness de Sales antes de publicar y Sales consulta Event internamente. Comunicación asíncrona: RabbitMQ con exchange `ticketera.events` y colas durable de observación y Sales. Outbox: Event registra `event.published.v1` en la misma transacción que el cambio de estado; el worker lo publica con `mandatory=true` (semántica al menos una vez). Inbox: Sales deduplica por `messageId` y proyecta por `eventId`/versión con ACK posterior al commit. Idempotencia: `Idempotency-Key` en reserva y compra, más Inbox en mensajería; ninguna reentrega duplica efectos. Consistencia eventual: la proyección local no reemplaza la validación REST ni el control transaccional de stock.

**Cierre técnico C1 (09/12/2026, cambios sin commit):** se alinearon los OpenAPI de los GET internos Event/Sales con S51 (`503` si no hay JWKS/configuración utilizable) y S49 quedó limitado a rutas que autentican usuarios; `GET /v1/events/{id}/availability` permanece público incluso si recibe un bearer interno. Readiness sin inventario ya respondía y documentaba `200 ready=false`, sin cambio funcional. El alcance de ADMIN sobre inventario ajeno se conserva como comportamiento existente **pendiente de ratificación**, sin modificar autorización. Identity y Sales ya tenían logging HTTP de resultado/correlación/duración; se añadió el middleware mínimo equivalente en Event, con tres pruebas focalizadas aprobadas y sin registrar tokens. Se incorporaron `CONTRIBUTE.md` y un workflow GitHub Actions matricial con Ruff/pytest para los tres servicios; **CI no fue ejecutado localmente ni se declara exitoso**. Se reutiliza la evidencia Docker A/B `etapa1-097dc21845bab49433dea0dcc57a4aaf`, sin repetirla. Frontend previo a C2: prototipo estático HTML/CSS/JavaScript servido por Nginx, con datos ficticios y proxy exclusivo a `demo-api`. Solo Sales versiona `sales_service.egg-info`, con metadata de dependencias coherente; no se inició limpieza de artefactos.

**Frontend mínimo C2 (implementado y validado funcionalmente el 09/12/2026):** se conserva el único `index.html` con CSS/JavaScript vanilla y Nginx, sin frameworks ni dependencias. El navegador consume Identity, Event y Sales por rutas same-origin `/api/{identity,event,sales}`, usa el JWT emitido por Identity y muestra gestión solo a `EVENT_OWNER`/`ADMIN`, sin sustituir la autorización del backend. Se verificó registro, sesión, catálogo, alta de DRAFT, inventario `GENERAL`, publicación, disponibilidad, reserva, pago simulado, compra `CONFIRMED` y dos tickets UUID. Como Sales no ofrece listado de compras, se conservan IDs en `localStorage` por usuario y se consulta `GET /v1/purchases/{id}`; el token permanece en `sessionStorage` y cerrar sesión lo elimina. Nginx bloquea rutas `/internal/`; solo `web` se conecta a la segunda red `frontend` y publica `127.0.0.1:${WEB_PORT}:80`, mientras PostgreSQL/RabbitMQ/APIs permanecen sin puertos de host. `run.sh organizer` reutiliza el fixture existente sin altas privilegiadas públicas. La decisión, corrección de red, límites y evidencia se detallan en ADR-024. Se reserva `#chatbot-etapa-2` vacío, sin iniciar Etapa II.

Registrar **qué decidimos, por qué, qué alternativas consideramos y qué consecuencias tiene** cada elección. El objetivo es mantener un proceso de ingeniería trazable y justificable ante el docente.

> **Criterio:** distinguir entre decisiones **implementadas y verificadas localmente**, propuestas **pendientes de consenso del equipo** y funcionalidades **todavía no implementadas**. Una prueba de infraestructura no equivale a una arquitectura de negocio terminada.
>
> **Alcance de aprobación:** las ADR describen la solución técnica seleccionada para preparar la Etapa I; el uso de «decisión» o «adoptar» no significa que los tres integrantes la hayan aprobado formalmente ni que ya esté implementada.

## Contexto y criterios de decisión

El TP consiste en una ticketera virtual para publicar eventos y vender entradas. Durante la cursada se abordaron microservicios, comunicación asíncrona, contratos OpenAPI, desarrollo guiado por especificaciones y agentes de IA, DDD, EDA y patrones como Saga. Priorizamos un entorno **demostrable, reproducible y evolutivo** antes de generar servicios de negocio sin acordar sus límites y contratos.

Criterios: (1) alineación con la consigna; (2) reproducibilidad para tres integrantes; (3) simplicidad operativa; (4) trazabilidad; (5) pruebas y métricas; (6) posibilidad de revisar decisiones sin rehacer todo.

## Actualización de estado al 22/11/2026

- **Infraestructura:** base Docker Compose/Dev Container implementada y verificada localmente en etapas previas (ver antecedentes del 17/11 y actualización del 20/11).
- **Contratos preliminares:** se elaboraron contratos contract-first en `docs/` para Etapa I; su estado es **propuesto, pendiente de revisión y aprobación grupal**.
- **OpenSpec:** existe el cambio `openspec/changes/etapa-1-core-ticketera/` con `proposal.md`, `design.md`, `tasks.md` y dos specs; `openspec validate etapa-1-core-ticketera` fue reportado como exitoso y sin advertencias.
- **Implementación Event Service:** en `feature/event-service` se registran commits `97515c6` (Etapas 1–3), `58c9e9e` (Etapa 4, JWT/JWKS), `100f1c2` (Etapa 5, publish + readiness Sales + token de servicio), `4fcf42b` (Etapa 6A, Transactional Outbox atómico) y `a650875` (Etapa 6B, worker Outbox + publisher RabbitMQ con resiliencia). No hay evidencia en este documento de auditoría independiente completa; los resultados se registran como ejecución reproducible en entorno de trabajo.
- **Pendiente:** Identity/Sales reales, integración JWKS real con Identity, contrato definitivo de tokens internos, integración RabbitMQ real/end-to-end y topología Sales, idempotencia del consumidor, recuperación manual/auditada de eventos PUBLISHED previos a Outbox, integración Compose/CI, PR a `test` y aprobación grupal de contratos.

## Antecedente del 08/12/2026: corte documental P0

- **Integración:** Identity, Event y Sales integrados en `integration/etapa-1`; línea base de pruebas verificada (Event 114, Identity 889, Sales 221, Ruff correcto en los tres) y corrección de dependencias B6 registrada en `d7f6e61`.
- **P0 — autenticación interna:** se registra ADR-022 (Alternativa B: credenciales individuales por microservicio y JWT interno de corta duración emitido por Identity), con actualizaciones coherentes en contratos, OpenAPI, specs, design y tasks. **Solo documentación**: sin código, migraciones, dependencias ni cambios de base de datos. Sujeta a ratificación grupal; no autoriza P1.
- **Pendiente:** ratificación grupal de ADR-022 y del contrato de tokens internos; implementación P1+ de emisión/consumo, rotación de credenciales y pruebas de integración real.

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
- El proyecto se monta desde la carpeta del repositorio en el host a `/workspace`: **es el mismo contenido mediante bind mount, no una copia independiente**. La ruta del host es local a cada integrante y no forma parte del procedimiento reproducible.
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

**Aplicación de ADR-010: reproducibilidad y aislamiento.** En B6 dos casos offline de Identity devolvían `invalid_contract`: el venv resolvía SQLAlchemy 2.1.10 y el runner exigía 2.1.9. Se corrigió el entorno, no el preflight ni las expectativas. Reproducir en un venv propio con Python 3.12: instalar `.[dev]` y luego `-r integration/docker/requirements.in` desde Identity. Así se reutilizan los pines de B6 sin duplicarlos; usar ese archivo como constraints (`-c`) falla con pip 26 por el extra `psycopg[binary]`. El cambio efectivo fue solo el pin de SQLAlchemy en el venv. `pip check`, el preflight de versiones y las 889 pruebas pasaron; no se ejecutó B6 real. `d7f6e61` documenta el diagnóstico y procedimiento en `services/identity-service/docs/{b6-integration,bitacora}.md`.

**Validación por servicio (resultados reportados, no reejecutados aquí):**

| Suite independiente | Base corregida | Última suite completa individual registrada | Fuente |
|---|---:|---:|---|
| Identity | 889 | 928 | `d29eacd`, `services/identity-service/docs/bitacora.md` |
| Event | 114 | 172 | `services/event-service/integration/README.md`, P4A |
| Sales | 221 | 288 | `17bdcf9`, `services/sales-service/docs/p3-autenticacion-interna.md` |
| **Suma histórica** | **1224** | **1388** | **164 casos adicionales respecto de las bases individuales** |

Estos resultados son las últimas suites completas individuales registradas, **no una regresión final de la versión actual**. Event y Sales usan dobles para controlar fallos y concurrencia, HTTP real en loopback contra pares simulados y PostgreSQL temporal real para los efectos transaccionales. Las fixtures requieren URL administrativa explícita y verifican la eliminación de las bases en `pg_database`, sin recurrir a la BD persistente. **Relación con Tópicos II:** separar prueba de componente, de adaptador y de sistema permite atribuir un fallo al entorno, al contrato o al negocio. La suma no es una corrida trilateral ni mide latencia, capacidad o rendimiento operativo. Evidencias posteriores complementarias: 71 pruebas focalizadas SALES-B (61 puras + 10 PostgreSQL), 3 de logging HTTP Event, integración E2E A/B con Inbox/deduplicación/replay de compra y recorrido manual C2 descrito en ADR-024.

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

**Decisión.** Sales Service usa bloqueo pesimista `SELECT ... FOR UPDATE` para asientos numerados, actualizaciones atómicas y condicionales para cupos de zonas, restricciones de integridad PostgreSQL, claves de idempotencia y reservas temporales con vencimiento. La validación del evento se realiza por HTTP antes de abrir la transacción y sin sostener locks durante esa llamada. La idempotencia de reservas registra solo creaciones exitosas; la de compras persiste los resultados terminales aprobados.

**Motivación.** Impedir doble venta y exceso de cupo aun con solicitudes concurrentes y reintentos.

**Alternativas.** Solo bloqueo pesimista o solo control optimista de versiones.

**Consecuencias.** Transacciones cortas con aislamiento `READ COMMITTED`, liberación transaccional de inventario, consumidores y endpoints seguros ante duplicados y tests de concurrencia; definir tiempo de reserva y mecanismo de expiración. Las guardas de expiración usan `clock_timestamp()` para no aceptar una reserva vencida tras esperar un lock. No se sostienen locks de base durante el pago ni durante la validación HTTP de Event. Un fallo de creación de reserva no persiste idempotencia y el reintento reevalúa.

## ADR-014 — Pago simulado dentro de Sales Service

**Estado:** Definida en la planificación; pendiente de aprobación grupal e implementación.

**Decisión.** Simular aprobación/rechazo de pagos dentro de Sales Service, de forma local y sin I/O externo; una aprobación válida confirma compra y emite ticket; un rechazo libera el inventario según la política de reservas. Los resultados terminales de compra se persisten para idempotencia.

**Motivación.** Probar el flujo de venta completo sin pasarela externa ni cuarto microservicio.

**Alternativas.** Confirmación de compra sin pago o integración sandbox con pasarela externa.

**Consecuencias.** No se mueve dinero real; los resultados simulados se controlan desde el entorno de prueba, no mediante un parámetro modificable libremente por clientes; se verifica vigencia de reserva e idempotencia antes de confirmar. Los resultados `201 CONFIRMED`, `409 PAYMENT_DECLINED`, `409 RESERVATION_EXPIRED` y `409 RESERVATION_NOT_HELD` se reproducen exactamente en un reintento, sin repetir transiciones, liberaciones ni emisión de tickets.

## ADR-015 — Bitácora HTTP con middleware y logs JSON

**Estado:** Definida en la planificación; pendiente de aprobación grupal e implementación del middleware.

**Decisión.** Instrumentar los tres servicios mediante middleware FastAPI, registrando en JSON por stdout fecha/hora, servicio, método, ruta, código HTTP, duración medida con reloj monotónico y `correlation_id` propagado.

**Motivación.** Satisfacer trazabilidad y medición de desempeño utilizando Docker existente.

**Alternativas.** Auditoría HTTP persistida en PostgreSQL u OpenTelemetry desde la primera etapa.

**Consecuencias.** Registrar respuestas normales y fallos, incluidos errores de autenticación, sin contraseñas ni JWT completos; los logs de stdout requieren una política de retención a definir para uso histórico.

## ADR-016 — Contratos contract-first y SDD/OpenSpec como artefactos de planificación

**Estado:** Aplicada parcialmente como práctica de trabajo en `feature/event-service`; **propuesta pendiente de revisión y aprobación grupal**.

**Decisión/propuesta.** Elaborar contratos HTTP/eventos antes o en paralelo controlado con la implementación, y usar OpenSpec/SDD para registrar intención, diseño, tareas y specs del cambio `etapa-1-core-ticketera`. Los artefactos contract-first y OpenSpec orientan la implementación, pero **no implican aprobación grupal por el solo hecho de estar en el repositorio**.

**Motivación.** Reducir ambigüedad entre servicios, dar trazabilidad a decisiones y habilitar desarrollo asistido por IA con alcance acotado.

**Artefactos verificados en repositorio (22/11/2026).**
- Contratos propuestos: `docs/contracts-etapa-1.md`, `docs/api/events-openapi.yaml`, `docs/api/identity-openapi.yaml`, `docs/api/sales-openapi.yaml`, `docs/events/event.published.v1.schema.json`.
- OpenSpec: `openspec/changes/etapa-1-core-ticketera/proposal.md`, `design.md`, `tasks.md`, `specs/event-management/spec.md`, `specs/event-publication-integration/spec.md`.
- Validación OpenSpec: se ejecutó `openspec validate etapa-1-core-ticketera` en `/workspace`; resultado observado: `Change 'etapa-1-core-ticketera' is valid`.

**Consecuencias.** Los contratos pueden requerir ajustes tras revisión humana/grupal. Cualquier discrepancia entre contrato propuesto e implementación debe registrarse explícitamente (ver inconsistencias detectadas).

**Aplicación de ADR-008/011/016 en P0–P3 (Tópicos II: SDD y contract-first).** Frente a inferir la interfaz desde cada servicio (Code First, ADR-011), `1e83d0c` vinculó la operación y los errores de los tres OpenAPI con `docs/contracts-etapa-1.md`, `proposal.md`, el diseño ID.8/ID.9 y los escenarios de `specs/authentication/spec.md` en `openspec/changes/etapa-1-core-ticketera/`. Esa base permitió implementar por separado y contrastar resultados: ID-AUTH-11/12 (S37–S45) → emisión/credenciales en P1; ID-AUTH-13 (S46–S51) → validación y autorización en P2/P3; ID-AUTH-14 (S52–S57) → caché y fallos en ambos consumidores. `tasks.md` registra ID-G.1–.5 documentales y .6 implementada; .7–.11 conservan evidencia parcial y siguen abiertas. Validar la spec comprueba su estructura; ni esa validación ni las casillas sustituyen la revisión de discrepancias, la ratificación o la prueba integral.

## ADR-017 — Desarrollo asistido por IA con alcance acotado y revisión humana

**Estado:** Aplicada en la implementación parcial de Event Service; política de equipo pendiente.

**Decisión/propuesta.** Permitir uso de agentes de IA para análisis, generación de código, pruebas y documentación, con restricciones explícitas de alcance y revisión humana obligatoria antes de integración.

**Alcance aplicado en Etapas 1–3 de Event Service.**
- Modificaciones limitadas a `services/event-service/`.
- No se modificaron `docs/contracts*`, `docs/api/*`, `docs/events/*`, `openspec/`, `compose.yaml`, ni servicios Identity/Sales.
- Sin commit/push automático como criterio de cierre; cambios sujetos a revisión humana.

**Motivación.** Acelerar implementación manteniendo trazabilidad y control de riesgo.

**Consecuencias.** La IA no sustituye aprobación grupal, revisión de seguridad, ni validación de contratos. Los resultados de pruebas ejecutadas por agente se registran como evidencia operativa, no como certificación externa.

## ADR-018 — Implementación incremental de Event Service (Etapas 1–5, 6A, 6B y 7)

**Estado:** Implementada parcialmente en `feature/event-service`; commits `97515c6` (Etapas 1–3), `58c9e9e` (Etapa 4), `100f1c2` (Etapa 5), `4fcf42b` (Etapa 6A), `a650875` (Etapa 6B), `f0cc154` (Etapa 7, integración aislada). Pendiente revisión/integración.

**Decisión.** Implementar Event Service por etapas acotadas dentro de `services/event-service/`, priorizando esqueleto, persistencia, API/use cases, seguridad, publicación con readiness, persistencia atómica de outbox, worker independiente para entrega confiable a RabbitMQ con semántica at-least-once y, en Etapa 7, cierre técnico de integración aislada con Docker/PostgreSQL descartable/FastAPI/worker Outbox/RabbitMQ existente.

**Etapa 1 — Esqueleto.** Estructura base, `pyproject.toml`, `app/main.py`, `app/core/config.py`, `app/core/errors.py`, `app/api/deps.py`, tests base. Dependencias instaladas en venv temporal `/tmp/event-service-venv` durante la ejecución reportada.

**Etapa 2 — Persistencia.** SQLAlchemy 2 + psycopg + Alembic; modelo/repositorio/puerto para `events`; migración `0001_create_events.py`; tests unitarios e integración con DB temporal aislada.

**Etapa 3 — API y casos de uso.** DTOs Pydantic, handlers uniformes `ErrorResponse`, dependencia de autenticación fail-closed reemplazable, endpoints `POST/GET /v1/events`, `GET/PATCH /v1/events/{id}`, casos de uso separados y extensión de repositorio para paginación/conteo.

**Etapa 4 — Seguridad JWT/JWKS.** Validación JWT RS256 con claves públicas obtenidas mediante JWKS; verificación de firma, expiración, issuer, audience, subject y roles; autenticación diferenciada para usuarios y microservicios; caché/reutilización de cliente JWKS con TTL/timeout; política fail-closed; diferenciación de errores 401 (token inválido/malformado/kid desconocido/claims inválidos) y 503 (proveedor JWKS no disponible/configuración JWKS indisponible); protección del endpoint interno `GET /internal/v1/events/{id}` con audiencia interna y rol `SERVICE`. Pruebas con claves RSA y JWKS simulado; sin claves privadas reales en el repositorio.

**Etapa 5 — Publicación y readiness Sales (implementada, integración real pendiente).** Endpoint `POST /v1/events/{id}/publish`. Orden de caso de uso: cargar evento → authz/rol/propiedad antes de revelar estado → comprobar estado publicable → idempotencia para PUBLISHED autorizado → consultar Sales readiness si corresponde → publicar atómicamente con `expected_version`. `SalesReadinessClient` y `ServiceTokenProvider` inyectables; sin tokens/credenciales fijas; falta credencial válida => 503 `SERVICE_AUTH_UNAVAILABLE` fail-safe. Sales `ready=false` => 409 `EVENT_NOT_READY`; Sales no disponible/timeout/respuesta inválida => 503 `SALES_UNAVAILABLE`; evento ya publicado por usuario autorizado => 200 sin mutación ni consulta Sales. Concurrencia: `SELECT ... FOR UPDATE`, condición DRAFT + `expected_version`; mismatch de versión tras Sales => 409 `EVENT_CONFLICT`. No se exponen detalles internos sensibles de Sales. Integración real con Sales/Identity **no comprobada**.

**Etapa 6A — Transactional Outbox atómico (implementada, sin RabbitMQ/worker).** Se agrega `events.outbox_messages` y migración Alembic `0002_create_outbox_messages.py` (no ejecutada sobre DB persistente). La transición `DRAFT -> PUBLISHED` y la inserción Outbox ocurren en una única transacción/sesión SQLAlchemy con un solo commit; error al insertar Outbox provoca rollback real y el evento permanece en DRAFT. Payload `event.published.v1` construido y validado contra esquema contractual empaquetado en el paquete (`importlib.resources`), verificando coincidencia con `docs/events/event.published.v1.schema.json`. Se preservan authz, idempotencia, `expected_version` y validaciones Sales de Etapa 5. No hay recuperación automática de eventos PUBLISHED anteriores a Outbox.

**Etapa 6B — Worker Outbox y publicación RabbitMQ (implementada).** Se implementa worker independiente de FastAPI (`python -m app.workers.outbox_worker`) con puertos/repositorio/publisher. El worker reclama lotes `PENDING` disponibles con `SELECT ... FOR UPDATE SKIP LOCKED`, marca `PROCESSING` con `locked_by`/`locked_at` y `attempts+1`, publica a RabbitMQ con pika `BlockingConnection`, exchange durable/topic, `confirm_delivery`, mensajes persistentes y `mandatory=True`. `SENT` solo se persiste ante confirmación/enrutamiento válido; `RETURNED_UNROUTABLE`/`NACKED`/fallos se reintentan con backoff exponencial acotado hasta `outbox_max_attempts`, luego pasan a `FAILED` terminal (conservado, no auto-claim). Reclamaciones `PROCESSING` stale pueden recuperarse; si hubo ACK en broker pero falló `mark_sent` en DB, el mensaje queda recuperable por reclaim y puede duplicarse (at-least-once). No se declara topología de colas Sales unilateralmente.

**Etapa 7 — Integración aislada Docker/RabbitMQ (cierre técnico de entorno controlado).** Se incorpora entorno de integración aditivo en `services/event-service/` (compose aislado, Dockerfile, mocks JWKS/Sales, scripts de smoke/verificación y tests de assets) para validar el flujo Event Service API + PostgreSQL descartable + worker Outbox + RabbitMQ existente. La prueba real exitosa del 22/11/2026 (hora argentina) confirmó `ok: true`, Outbox `SENT`, `attempts: 1`, `last_error: null` y recepción de `event.published.v1` con `deliveryMode: 2`. La validación usó PostgreSQL descartable, simuladores de Identity y Sales, y el RabbitMQ existente, sin modificar infraestructura compartida.

**Fuera de alcance en estas etapas.** Integración JWKS real con Identity, integración real con Sales, topología/bindings definitivos de consumidores Sales, idempotencia/dedupe en consumidor real, pruebas de fallos/recuperación en broker real, integración Compose raíz/CI compartida, recuperación automática de PUBLISHED pre-Outbox.

**Consecuencias.** Event Service tiene publicación HTTP con controles de seguridad/concurrencia, persistencia atómica de intención de publicación (outbox), worker de entrega confiable con semántica at-least-once y evidencia de integración real en entorno aislado/controlado. Falta cerrar escenarios de falla/recuperación, integración con servicios reales y aprobación grupal de contratos antes de considerarlo listo para integración compartida.

## ADR-019 — Seguridad JWT/JWKS y autenticación interna de servicio (propuesta)

**Estado:** Implementada parcialmente en Event Service (Etapa 4, commit `58c9e9e`); **propuesta pendiente de revisión y ratificación grupal**.

**Decisión/propuesta.** En Event Service, validar JWT RS256 mediante JWKS, aplicando verificación de firma, `exp`, `iss`, `aud`, `sub`, `kid`/clave y roles. Diferenciar autenticación de usuarios (`aud=ticketera-api`, `sub` UUID, roles `ADMIN`/`EVENT_OWNER`/`CUSTOMER`) de autenticación de microservicios (`aud=ticketera-internal`, rol `SERVICE`, `sub` string no vacío). Mantener política fail-closed.

**Motivación.** Cumplir ADR-012 con controles concretos antes de integrar Identity/Sales, reduciendo riesgo de accesos indebidos y dejando explícitas las reglas de seguridad.

**Alternativas.** Validación local sin JWKS; introspección centralizada por request; compartir secretos simétricos entre servicios. Se descartan por acoplamiento, carga o menor alineación con la propuesta RS256/JWKS.

**Consecuencias.** Se requiere definir y aprobar contrato exacto de tokens internos (formato de `sub`, claim `role`/`roles`, audiencias, emisor y emisión de credenciales). La implementación actual usa JWKS simulado en pruebas; la integración real con Identity queda pendiente.

**Pendiente de aprobación grupal.** Formato definitivo de tokens internos de microservicio; uso de `sub` no UUID para servicios; claim `SERVICE` en `roles` o `role`; audiencias/issuer definitivos; mapeo final de errores ante fallos JWKS (503) vs. errores de validación/token (401).

## ADR-020 — Integración aislada Etapa 7 con Docker, PostgreSQL descartable, FastAPI, worker Outbox y RabbitMQ existente

**Estado:** Implementada en entorno controlado/aislado en `feature/event-service`; commit `f0cc154` (`test(event-service): add Docker and RabbitMQ integration tests`). Pendiente revisión grupal y validaciones complementarias.

**Decisión.** Crear un entorno de integración aditivo y aislado para Event Service que permita validar el flujo real API + PostgreSQL descartable + worker Outbox + RabbitMQ existente, sin modificar infraestructura compartida ni servicios de otros equipos. El entorno usa simuladores controlados para Identity/JWKS y Sales readiness, y nombres/recursos de integración específicos (`es7.integration.*`, proyecto/volumen/red efímeros).

**Motivación.** Obtener evidencia de integración real del outbox/worker/publicación RabbitMQ antes de coordinar integración con servicios reales, reduciendo riesgo sobre infraestructura compartida.

**Alcance implementado.** Archivos incorporados en commit `f0cc154`: `services/event-service/.dockerignore`, `Dockerfile`, `docker-compose.integration.yml`, `env.integration.example`, `integration/README.md`, `integration/host-windows-commands.md`, `integration/jwks-mock/Dockerfile`, `integration/jwks-mock/server.py`, `integration/sales-mock/Dockerfile`, `integration/sales-mock/server.py`, `integration/smoke_requests.http`, `scripts/__init__.py`, `scripts/check_rabbitmq_topology.py`, `scripts/smoke_integration.py`, `scripts/verify_outbox.sql`, `tests/test_integration_assets.py`, `tests/test_integration_smoke_script.py`.

**Evidencia de prueba real (22/11/2026, hora argentina).** Smoke E2E exitoso en entorno controlado: `ok: true`, Outbox en estado `SENT`, `attempts: 1`, `last_error: null`; mensaje `event.published.v1` recibido con `deliveryMode: 2`. La validación usó PostgreSQL descartable, simuladores de Identity y Sales, y el RabbitMQ existente. No se modificó `compose.yaml` raíz, contenedores existentes, volúmenes persistentes ni servicios de compañeros.

**Validado / no validado.** Validado: flujo básico publish -> outbox -> worker -> RabbitMQ -> consumo de mensaje en entorno aislado, con contrato mínimo del evento. Pendiente/no validado: pruebas de fallos y recuperación (nack/unroutable/desconexión/restart/blocked connection/stale reclaim en condiciones reales), integración con Identity/Sales reales, aprobación grupal de contratos, topología definitiva de consumidores y CI compartida.

**Consecuencias.** Existe evidencia de cierre técnico de integración aislada para Etapa 7, pero no certifica operación end-to-end con servicios reales ni cobertura de resiliencia completa. Los recursos efímeros deben limpiarse con `down -v --remove-orphans` sobre el proyecto de integración.

## ADR-021 — Implementación del Sales Service: inventario, reservas y expiración (propuesta)

**Estado:** Propuesta para revisión grupal; no ratificada por todo el equipo ni implementada en esta fase.

**Decisión propuesta.** Para el Sales Service:

- Inventario `GENERAL` por zona con contador `available`, decremento condicional atómico e invariante `0 <= available <= capacity`.
- Inventario `NUMBERED` con una fila por asiento, bloqueo `FOR UPDATE` y restricción de unicidad.
- Alta masiva de asientos por lotes dentro de una transacción.
- Reservas `HELD` con TTL configurable (600 segundos como valor inicial propuesto) y expiración mediante worker periódico transaccional con `FOR UPDATE SKIP LOCKED`.
- Validación de Event por HTTP antes de la transacción, sin locks durante la llamada; evento inexistente = `404 EVENT_NOT_FOUND`; timeout, respuesta inválida, `5xx` o fallo de autenticación interna = `503 EVENT_SERVICE_UNAVAILABLE`; sin mutación.
- Idempotencia de reservas con alcance `(operación, customerId, clave)`: replay antes de Event, registro solo para creaciones exitosas y reevaluación tras fallos; misma clave con cuerpo distinto = `409 IDEMPOTENCY_KEY_REUSED`.
- Idempotencia de compras con alcance equivalente y resultados terminales `201 CONFIRMED`, `409 PAYMENT_DECLINED`, `409 RESERVATION_EXPIRED` y `409 RESERVATION_NOT_HELD`; el replay reproduce el estado HTTP y cuerpo lógico original, sin repetir operaciones, y rehidrata el `correlationId` actual.
- Pago rechazado: reserva `CANCELLED`, liberación de inventario y `409 PAYMENT_DECLINED`.
- `ADMIN` reserva y compra solo con su propio `customerId`; no compra reservas ajenas. La consulta `GET /v1/purchases/{id}` de compras de otros clientes por `ADMIN` se mantiene conforme al contrato OpenAPI existente.
- Tickets identificados por UUID, uno por unidad `GENERAL` o asiento `NUMBERED`; la cantidad de tickets coincide con la selección.
- Transacciones con `READ COMMITTED` y guardas de expiración con `clock_timestamp()`; la transición, la compra, los tickets, la liberación de inventario y la idempotencia se confirman o revierten juntas.
- Historial reconstruible desde reservas, compras y tickets; el asiento conserva solo su estado actual (`AVAILABLE`, `HELD`, `SOLD`). En Etapa I no se ejecuta purga automática; la política de retención queda pendiente.
- Consumo de `event.published.v1` por Sales diferido en esta implementación; las reservas revalidan el evento por HTTP.

**Motivación.** Evitar sobreventa, preservar trazabilidad y avanzar por fases sin modificar contratos de Event/Identity ni introducir el consumidor asíncrono antes de acordar su topología.

**Alternativas.** Expiración perezosa sin worker; control solo optimista; tickets con numeración legible adicional; consumo RabbitMQ inmediato. Se desechan o difieren por complejidad, alcance o falta de ratificación.

**Consecuencias.** Requiere pruebas de concurrencia e idempotencia sobre PostgreSQL real, incluyendo el replay exacto de los cuatro resultados terminales de compra y la no persistencia de reservas fallidas; el worker y el consumidor diferido deberán validarse en fases posteriores. La decisión queda sujeta a revisión grupal y a la ratificación del TTL y de la política de retención.

## ADR-022 — Autenticación interna de microservicios con credenciales por servicio y JWT de corta duración emitidos por Identity

**Estado:** Alternativa B propuesta en P0 (`1e83d0c`), implementada por servicio en P1–P3; **pendiente de ratificación formal por los tres integrantes y de validación integral**.

**Contexto previo a P0.** Event y Sales se invocaban por rutas `/internal/v1/...`; la audiencia y el rol no distinguían qué servicio llamaba. El bearer estático por configuración y el script `issue_service_tokens.py`, que firmaba con la clave privada dentro de Identity, no resolvían la renovación ni la autorización por llamador.

**Alternativas consideradas.**

- **A) Token estático compartido por entorno (antecedente):** simple, pero sin identidad de llamador, con rotación manual y acoplamiento a un secreto de larga duración compartido.
- **B) Credenciales individuales por microservicio + JWT interno de corta duración emitido por Identity (elegida):** separa secretos, permite identificar al emisor y mantiene verificación local por JWKS.
- **C) mTLS o service mesh con identidades tipo SPIFFE:** más fuerte, pero excede la infraestructura y el alcance de la Etapa I.
- **D) Introspección centralizada por request en Identity:** agrega latencia y convierte a Identity en dependencia en línea de cada llamada interna.
- **E) Secreto simétrico compartido:** descartado por falta de separación de claves y de identidad de emisor.

**Decisión (Alternativa B).**

- Identity expone `POST /internal/v1/auth/service-token`, recibe `{clientId, clientSecret}` y responde `{accessToken, tokenType, expiresIn}`. No acepta el bearer de un usuario en esta ruta.
- El token es un JWT RS256 firmado con la misma clave y publicado por el mismo JWKS que los tokens de usuario, con `iss=ticketera-identity`, `aud=ticketera-internal`, `sub=<clientId>`, `roles=["SERVICE"]`, `iat`, `exp` y `kid`. **No** se agrega `SERVICE` al enum ni a la base de roles de usuario y **no** se emite en login/registro.
- **TTL propuesto: 120 segundos**, configurable con cota máxima y sin superar el máximo de usuario. La renovación se hace por caché en memoria con margen previo al vencimiento (propuesto 30 s).
- **Credenciales independientes:** `event-service` y `sales-service` tienen `clientId`/`clientSecret` propios, provistos por entorno (`SecretStr`), nunca versionados ni registrados en logs. Un servicio solo puede obtener un token para su propio `clientId`; no hay impersonación.
- **Autorización por emisor:** la audiencia compartida `ticketera-internal` no otorga acceso por sí sola. Cada endpoint interno valida además que el `sub` corresponda al llamador permitido (p. ej. Event acepta solo `sales-service` en `GET /internal/v1/events/{id}`; Sales acepta solo `event-service` en `GET /internal/v1/events/{id}/inventory-readiness`).
- **Caché y renovación:** token por proceso en memoria, reutilización concurrente con lock (single-flight), timeout de emisión propuesto de 3 s y un único reintento ante 401 por token vencido. Sin persistencia en disco ni exposición en logs.
- **Errores:** emisión con 401 (credenciales inválidas), 403 (cliente no habilitado), 422 (entrada inválida) y 503 (Identity no puede emitir por configuración/clave/caché). Consumidores internos: 401 (token ausente/inválido o token de usuario en ruta interna), 403 (emisor no autorizado para ese endpoint) y 503 (Identity/JWKS/configuración no disponible). Política fail-closed y sin mutación ante fallo.
- **Transporte:** HTTPS/TLS fuera del entorno local aislado; dentro de la red de Compose local se permite HTTP solo como excepción de desarrollo.
- **Sin migración de base de datos:** las credenciales de servicio se resuelven por configuración en P0/P1. Persistencia, rotación automática, revocación y mTLS quedan fuera de alcance.

**Motivación.** Elimina el token eterno compartido y el uso de la clave privada fuera de Identity, permite identificar y autorizar al emisor por endpoint, conserva la verificación local por JWKS sin introspección por request y es compatible con los verificadores existentes (audiencia interna, rol `SERVICE`, `sub` string). El TTL corto reduce el impacto de una filtración.

**Aplicación y validación de la alternativa B** (los parámetros implementados no se consideran por ello ratificados):

1. **Identidad y mínimo privilegio (ADR-012/019).** P1 (`d29eacd`, `tests/test_service_tokens.py` de Identity) separó la emisión de servicio del login, sin acceso a persistencia. Solo Identity firma; `GET /.well-known/jwks.json` distribuye material público. `iss` identifica a Identity; `sub` identifica al llamador. Un JWT de usuario (`aud=ticketera-api`, sujeto UUID) no autoriza una llamada interna. La credencial se compara con `compare_digest`: un secreto incorrecto da 401 incluso para un cliente deshabilitado; solo tras autenticarlo corresponde 403. Secretos ausentes, de ejemplo o iguales entre clientes impiden emitir (503); errores y logs no revelan secreto ni bearer. Los consumidores propagan `X-Correlation-ID` para diagnóstico. **Tópicos II:** autenticación, autorización por recurso y trazabilidad sin exponer credenciales.
2. **Adquisición perezosa y concurrencia.** P2/P3 obtienen el token solo cuando el adaptador necesita hacer el GET interno. Antes de guardarlo comprueban firma y claims, sujeto propio, tipo Bearer y `expiresIn = exp - iat` (máximo 120 s). Si quedan 30 s o menos, se renueva; si el recién emitido tampoco supera ese margen, falla sin bucle. Dentro de cada proceso, un solicitante hace la emisión y los concurrentes comparten su éxito o fallo con espera acotada; un fallo no bloquea futuras adquisiciones. No hay caché entre réplicas. El timeout HTTP de emisión (3 s por defecto) no limita el tiempo total de publicación o reserva. Solo un 401 **y** el vencimiento comprobado del token enviado permiten renovar y repetir una vez el GET; un rechazo tardío no descarta un token más nuevo. Ni un 403, ni otro 401, ni un segundo rechazo justifican otro intento. **Validación:** `test_identity_token_provider.py` en ambos servicios y pruebas de sus clientes HTTP (S52–S57). **Tópicos II:** control de concurrencia y contención de fallos; se reduce la dependencia en línea sin prometer disponibilidad si no hay token utilizable.
3. **Errores según la frontera.** En una ruta interna, un token inválido da 401; uno válido con sujeto no permitido da 403. Sin clave JWKS utilizable, se deniega con 503; una clave pública válida en caché puede seguir sirviendo durante una caída. En la operación de publicación, Event distingue fallo de adquisición (`503 SERVICE_AUTH_UNAVAILABLE`), rechazo definitivo o indisponibilidad de Sales (`503 SALES_UNAVAILABLE`) e inventario no listo (`409 EVENT_NOT_READY`). Sales traduce el fallo de autenticación o de su dependencia Event a `503 EVENT_SERVICE_UNAVAILABLE`; solo un 404 efectivo del catálogo da `404 EVENT_NOT_FOUND`. No se transmite el detalle remoto ni se avanza el negocio. **Validación y Tópicos II:** pruebas de autorización, JWKS, publicación y reservas en `6675903`/`17bdcf9`; distinguir fallo de un actor, de infraestructura y de una precondición de dominio evita reintentos o mutaciones incorrectos.
4. **Transporte y JWKS.** Un destino interno no es confiable solo por estar en la red. P2 restringe HTTP a desarrollo/pruebas; P3 exige además la opción explícita `SALES_SERVICE_ALLOW_INSECURE_INTERNAL_HTTP` en `local`/`test`, desactivada por defecto e ineficaz en `demo`. Sales verifica certificado y hostname y excluye proxies de entorno y redirecciones. Configurar solo `httpx` no bastaba: PyJWT usa `urllib` para JWKS. P3 endureció también ese transporte y rechaza cabeceras malformadas, `alg` distinto de RS256 o `kid` ausente/vacío **antes** de consultar JWKS. `test_jwks_cache.py` y `test_auth_jwt.py` de Sales verifican transporte y rechazo sin consulta. **Tópicos II:** defensa en profundidad en cada adaptador. Las pruebas de política no acreditan TLS entrante/saliente con certificados del despliegue.

**Actualización P4A (Event, base `c3e98b2`).** Event permitía HTTP automáticamente en local/test y confiaba la descarga JWKS al transporte de PyJWT, independiente de la política HTTP de emisión/readiness. Tampoco rechazaba al configurar audiencias iguales o una lista de algoritmos ampliada. Mantener P2 dejaba políticas distintas para el mismo contrato; copiar el adaptador Sales completo o extraer una biblioteca común agregaba acoplamiento sin cambiar el requisito. Se decidió validar la configuración en Event y usar su dependencia HTTPX también para la descarga JWKS: sin proxy de entorno ni redirects y con verificación TLS. PyJWT conserva la selección y caché de claves. La excepción HTTP requiere opt-in en local/test. Se conserva la frontera hexagonal: el dominio y los puertos de publicación no conocen transporte ni credenciales.

**Evidencia y límites P4A.** Los escenarios ID-AUTH-13/14 guían pruebas de rechazo antes de red, denegación sin mutación, renovación single-flight y replay limitado. Event: 109 focalizadas y 172 totales con PostgreSQL temporal eliminado, Ruff y pip check conformes (detalle en `services/event-service/integration/README.md`). Los harnesses HTTP aislados requieren configurar la excepción. La prueba de política no certifica el despliegue TLS; el 503 de S51 no figura en el OpenAPI del GET interno. Quedan pendientes la armonización contractual, ratificación grupal e integración de los tres servicios.

**Antecedente de publicación (no ejecutado en P4A).** Antes de hacer público el repositorio, el responsable de integración ejecutó Gitleaks 8.24.3 sobre 40 commits (aprox. 2,05 MB). Revisó manualmente las cinco alertas `generic-api-key`: una referencia a una variable de código de Event y cuatro claves ficticias de idempotencia de Sales, todas falsos positivos. Verificó además la generación dinámica de claves RSA en pruebas de Identity. No se detectaron credenciales reales dentro del alcance del escaneo; esto no garantiza la ausencia absoluta de secretos.

**Límites arquitectónicos preservados por P2/P3:**

- **Puertos y adaptadores (ADR-005/006/009; Tópicos II: arquitectura hexagonal y DDD).** En lugar de pasar un bearer estático al negocio, Event y Sales definen cada uno su puerto `ServiceTokenProvider`; sus adaptadores de infraestructura resuelven HTTP, JWKS y caché. El ensamblado inyecta esas dependencias. Comparten contratos, no módulos de implementación, tablas ni claves privadas. Esto permite sustituir los pares por dobles en las pruebas, a costa de tener que contrastar dos políticas de seguridad que pueden divergir. Evidencia: diffs `6675903` y `17bdcf9`, `app/application/ports/`, adaptadores readiness/catálogo y `app/api/deps.py` de cada servicio.
- **Idempotencia y transacción local (ADR-013/018/021; Tópicos II: consistencia bajo reintentos).** El replay autorizado de un evento ya publicado evita consultar readiness; para DRAFT, Event consulta antes de confirmar transición y outbox con la versión esperada. Ante fallo de autenticación P2 verifica que DRAFT, versión, `publishedAt` y outbox no cambian. Sales resuelve primero un replay de reserva exitosa; para una operación nueva consulta Event sin transacción de negocio activa ni locks. Si falla, no altera inventario, reservas ni idempotencia; un intento posterior puede reevaluar. P3 lo prueba con PostgreSQL temporal (`test_inventory_api.py`, `test_reservations_api.py`), incluso con Event indisponible durante el replay. Compras, tickets y expiración no adquieren dependencia de Identity/Event. El reintento del GET no repite una escritura distribuida.
- **REST y hechos asíncronos (ADR-007/018/020; Tópicos II: EDA y Transactional Outbox).** Frente a usar solo REST o depender del mensaje para autorizar ventas, el GET responde por el estado actual; `event.published.v1` comunica un hecho ya confirmado. Publicación y outbox son atómicos en Event; el worker entrega al menos una vez, fuera de esa transacción. ADR-020 documenta el smoke con broker real y consumidor de prueba. P1–P3 modificaron la autenticación REST, no validaron RabbitMQ de extremo a extremo: siguen pendientes topología/bindings, consumidor Sales, deduplicación y pruebas reales de fallos/recuperación. No se garantiza entrega exactamente una vez.

**Trazabilidad.** `docs/contracts-etapa-1.md` §2.1/§3/§7; `docs/api/identity-openapi.yaml` (`POST /internal/v1/auth/service-token`); spec `authentication` ID-AUTH-11..14 / S37..S57; `design.md` ID.9; `tasks.md` ID-G. **Pendiente de ratificación grupal.**

## ADR-023 — Consumidor Sales con Inbox transaccional, proyección versionada y DLQ

**Estado.** Implementado en el Bloque B sobre `722e1fc`, con cambios de trabajo sin commit. Probado de forma focalizada en el Dev Container y con bases PostgreSQL temporales eliminadas. **Integración real RabbitMQ/Docker Compose completada exitosamente en Ubuntu el 09/12/2026, corrida `etapa1-097dc21845bab49433dea0dcc57a4aaf`.** No modifica el contrato `event.published.v1`, los OpenAPI ni la evidencia histórica del Bloque A. La validación real específica de DLQ, la regresión general del Bloque C y la ratificación grupal permanecen pendientes.

**Decisión.**

1. **EDA y límites de comunicación.** Event publica un hecho ya confirmado mediante Outbox; Sales lo recibe de forma asíncrona y mantiene una proyección local. Las operaciones que exigen respuesta inmediata y estado autoritativo conservan REST: readiness antes de publicar, consulta de Event antes de inventario/reserva y reglas transaccionales de compra. El evento no es una orden de crear stock ni una autorización de venta.
2. **Arquitectura hexagonal y proceso independiente.** `app.infrastructure.messaging` adapta RabbitMQ y JSON Schema; `app.application` contiene un DTO/puerto y el caso de uso que devuelve `APPLIED`, `DUPLICATE` o `STALE`; el repositorio SQLAlchemy implementa persistencia. `app.workers.event_published_consumer` ensambla un proceso separado de FastAPI y del Expiration Worker. No se introdujo Rabbit en el dominio ni en el lifespan HTTP.
3. **Topología y mínimo privilegio.** Se conservan `ticketera.events` y `event.published.v1`. Se agregan la cola durable `sales.event-published`, el DLX direct durable `ticketera.sales.dead` y la DLQ durable `sales.event-published.dlq`. El job de topología aprovisiona `sales-consumer` con `configure='^$'`, `write='^$'` y lectura únicamente sobre su cola. Management no publica puertos al host. El consumidor no recibe secretos JWT ni la credencial del Outbox.
4. **Aislamiento de datos.** La migración `0004_event_inbox` crea exclusivamente `sales.inbox_messages` (`messageId` único, `eventId`, `version`, payload y recepción) y `sales.published_events` (`eventId` único, versión y datos contractuales). No existen FKs ni consultas a `events`/`identity`; los grants de Inbox son `SELECT, INSERT` y los de proyección `SELECT, INSERT, UPDATE`. No se reutilizó `idempotency_keys`, cuya semántica pertenece a requests HTTP.
5. **Inbox, idempotencia y consistencia eventual.** En un único `session.begin()`, Sales inserta Inbox con `ON CONFLICT DO NOTHING RETURNING`; solo un alta nueva ejecuta el UPSERT de proyección. El `DO UPDATE ... WHERE version < EXCLUDED.version` impide regresiones, incluso con otro `messageId`. Un duplicado no actualiza Inbox ni proyección. Un mensaje desactualizado nuevo deja constancia Inbox pero no altera datos recientes. Ambas escrituras se confirman o revierten juntas.
6. **At-least-once y ACK.** `prefetch=1` y ACK manual ordenan el flujo del consumidor. `APPLIED`, `DUPLICATE` y `STALE` reciben ACK solo después del commit. Si el proceso cae entre commit y ACK, RabbitMQ reentrega y la Inbox evita repetir efectos: no se declara exactly-once ni transacción distribuida entre PostgreSQL y RabbitMQ.
7. **Errores acotados y DLQ.** Se eligieron tres intentos configurables con backoff exponencial sobre la misma entrega, sin `nack(requeue=True)`, colas TTL ni republicación por el consumidor. Agotados los intentos, o ante contrato/metadatos inválidos o fallo permanente, `basic_reject(requeue=False)` envía a la DLQ. Esto evita ciclos infinitos y reduce permisos. La DLQ conserva mensajes para diagnóstico/reproceso manual; no se implementa replay automático.
8. **Disponibilidad y smoke.** El consumidor verifica PostgreSQL y establece consumo AMQP antes de marcar readiness mediante heartbeat fresco en tmpfs; Compose depende de grants/topología y espera su sonda. El smoke captura el mensaje real antes de republicar exactamente los mismos bytes/propiedades. Un posterior `messageId` con versión anterior actúa como testigo FIFO: su Inbox prueba que el duplicado terminó, mientras una única Inbox original y versión/título/`updated_at` invariables prueban ausencia de efectos.

**Alternativas descartadas.** Usar la proyección como autoridad reduciría una llamada REST pero debilitaría las invariantes ante retraso/reordenamiento. Reencolar indefinidamente puede producir tormentas y poison loops. Agregar retry queues/TTL y republicación aumentaría topología, permisos y casos de duplicación sin necesidad para Etapa I. Compartir el proceso API mezclaría ciclos de vida y disponibilidad. Leer tablas de Event o crear inventario desde el evento violaría la propiedad de datos y los contratos existentes.

**Consecuencias y límites.** La proyección es eventualmente consistente y no reemplaza Event. Un crash reinicia el contador volátil de reintentos de la entrega; la deduplicación persistente sigue siendo la defensa contra efectos repetidos. La DLQ requiere diagnóstico y reprocesamiento manual; el smoke real ejecutado no inyectó mensajes inválidos ni agotó reintentos, por lo que su validación real específica sigue pendiente. El heartbeat acredita proceso/canal activo, no corrección de negocio; el smoke es la verificación funcional del flujo ejercitado. No se agregaron funcionalidades de Etapa II ni dependencias ajenas a Pika/JSON Schema.

**Evidencia ejecutada en el Dev Container.** 61 pruebas de contrato/formatos, configuración, topología, ACK/reintentos/DLQ/health y 10 pruebas con PostgreSQL temporal de migraciones, atomicidad, dedupe concurrente y versiones, todas aprobadas; una advertencia heredada Starlette/HTTPX. No quedaron bases `sales_service_test_*`. Ruff check/format focalizado, pip check, `bash -n`, compilación Python, parseo/asserts de assets Compose, `openspec validate etapa-1-core-ticketera --strict` y `git diff --check` conformes.

**Evidencia real en Ubuntu (09/12/2026).** Corrida `etapa1-097dc21845bab49433dea0dcc57a4aaf`. Se construyeron exitosamente las imágenes de Identity, Event y Sales; finalizaron migraciones y aprovisionamiento; quedaron operativos Identity, Event, Sales, RabbitMQ, PostgreSQL, Outbox Worker, Expiration Worker y Sales Consumer. Resultados: `PASS B6 isolation and tmpfs inspection`; `PASS availability, JWKS, customer registrations`; `PASS Sales persisted event.published.v1 and deduplicated repeated messageId`; `PASS DRAFT, real readiness before/after inventory, public PUBLISHED`; `PASS reservation, confirmed payment, replay and two persisted tickets`; `PASS outbox routed to etapa1.probe`. Compra de prueba: `1ef3fc4f-2834-4f3b-8298-159e642865f0`.

**Incompatibilidad inicial entre corridas A/B y resolución.** La primera ejecución del Bloque B intentó limpiar una corrida anterior con `run down && run prepare && run validate && run up && run smoke`, pero Compose falló al interpolar `SALES_BROKER_PASSWORD`, ausente en el `run.env` generado durante el Bloque A; `run logs` fallaba por la misma causa. Compose interpola el modelo completo incluso para diagnóstico y limpieza. Se corrigió exclusivamente `integration/etapa-1/run.sh`: solo `logs` y `down` generan, cuando falta la variable, un valor aleatorio efímero que no se persiste ni se usa para conectarse a RabbitMQ. `validate`, `up` y `smoke` conservan la validación obligatoria, y `prepare` genera la credencial real independiente. Después de esa corrección se ejecutaron `run down`, un nuevo `prepare` y el resto del flujo hasta obtener la evidencia exitosa anterior, sin contraseñas fijas ni recursos ajenos.

**Pendientes preservados al cierre histórico del Bloque B.** Regresión general del Bloque C; validación real específica de DLQ, no ejercitada por el smoke ejecutado; revisión de interfaz web, posteriormente completada en C2.4; ratificación grupal de contratos/ADR; deprecación de Pika `BlockingConnection`; contador volátil de reintentos que puede reiniciarse tras un crash; reprocesamiento manual de DLQ sin replay automático. Procedimiento y salida: [runbook](integration/etapa-1/README.md).

**Trazabilidad.** `openspec/changes/etapa-1-core-ticketera/` (`proposal.md`, `design.md` SALES-B, `specs/event-publication-integration/spec.md`, `tasks.md` SALES-B); `docs/events/event.published.v1.schema.json`; ADR-005/006/007/013/018/020/021.

## ADR-024 — Frontend académico same-origin, doble red y exposición loopback reproducible

**Estado.** Implementado y verificado manualmente con servicios reales el 09/12/2026. Pendiente de ratificación grupal; la regresión final, la nueva CI y la reproducción desde cero por los compañeros no se dan por completadas.

**Problema.** El mockup inicial usaba datos ficticios y `demo-api`. Para cerrar Etapa I se necesitaba un recorrido real de autenticación, publicación y compra sin sumar un framework frontend ni exponer las APIs, PostgreSQL o RabbitMQ al host. La primera integración conectó `web` únicamente a la red `isolated` (`internal: true`), por lo que el puerto publicado no resultó accesible desde Windows mediante el túnel SSH. Además, el puerto elegido debía permanecer estable entre comandos y terminales de una misma corrida.

**Alternativas.** (a) SPA con framework y cadena de build; (b) publicar Identity, Event y Sales en puertos separados y configurar CORS; (c) mantener `web` solo en la red interna; (d) conectar `web` únicamente a una red externa, perdiendo acceso a las APIs; (e) conectar todos los servicios a una red bridge común; (f) HTML/CSS/JavaScript estático detrás de Nginx, con proxy same-origin y una segunda red solo para la entrada web. Se eligió (f) por ser el cambio mínimo que resolvía tanto el acceso como el aislamiento.

**Decisión.**

1. **Mockup funcional mínimo.** Conservar un único `services/web/index.html` con HTML/CSS/JavaScript vanilla, sin frameworks, bundler ni dependencias nuevas. Implementar registro, login/logout, catálogo, gestión de borrador/inventario `GENERAL`/publicación, reserva, pago simulado y consulta de compras/tickets. No iniciar Etapa II.
2. **Nginx como proxy inverso same-origin.** Servir el estático y traducir `/api/identity/` → Identity, `/api/event/` → Event y `/api/sales/` → Sales. El navegador no elige hosts internos ni necesita CORS. Las rutas `/internal/` se rechazan con 404 en Nginx; esta barrera complementa, y no reemplaza, la autenticación de servicio.
3. **Separación de redes.** Mantener `isolated` como bridge `internal: true` para microservicios, workers, PostgreSQL y RabbitMQ. Agregar `frontend` como bridge no interno conectado exclusivamente a `web`, que conserva también su acceso a `isolated`. Ningún otro servicio se conecta a `frontend`.
4. **Única publicación loopback.** Publicar solamente `127.0.0.1:${WEB_PORT}:80` en Nginx. No publicar puertos de APIs, PostgreSQL, RabbitMQ ni Management. El túnel SSH es una alternativa para alcanzar ese loopback desde otro equipo, no un requisito de la arquitectura.
5. **Puerto y recursos por corrida.** `run.sh prepare` usa `WEB_PORT=8081` por defecto, valida el rango y lo guarda junto con las credenciales efímeras en `run.env`; todos los comandos posteriores reutilizan ese valor. `inspect_run.py` comprueba ambas redes, que solo `web` esté en `frontend`, la ausencia de puertos internos y el binding loopback exacto antes de iniciar jobs. La limpieza conserva el proyecto aleatorio y los tags/recursos propios de la corrida.
6. **JWT, roles y alta de organizador.** Identity emite JWT RS256; Event y Sales verifican y autorizan en backend. La interfaz solo adapta la visibilidad de controles a `EVENT_OWNER`/`ADMIN`. El alta pública sigue siendo `CUSTOMER`; `run organizer` asigna `EVENT_OWNER` a una cuenta registrada mediante el fixture de integración y exige un login nuevo. No se agregó un endpoint privilegiado público.
7. **Tickets e historial mínimo.** Sales genera un UUID por ticket; la web los muestra sin reinterpretar su identidad. Como no existe listado de compras, conserva IDs por usuario en `localStorage` y recupera `GET /v1/purchases/{id}`; el JWT se mantiene en `sessionStorage` y se elimina al cerrar sesión.

**Justificación.** La solución reutiliza los tres activos web existentes, evita dependencias y cambios contractuales, reduce la superficie publicada a un único origen y mantiene la autoridad de autenticación, autorización, stock e idempotencia en los servicios. Persistir el puerto con el identificador de corrida evita que `up`, `organizer`, `smoke`, `logs` o `down` dependan de una variable de shell recordada manualmente. Las guardas previas impiden iniciar una topología que debilite el aislamiento.

**Consecuencias.** La corrección de red exigió recrear únicamente `web`, sin reconstruir microservicios ni eliminar PostgreSQL/RabbitMQ o sus datos. Después de esa recreación se obtuvo HTTP 200 y se completó el flujo manual. Las corridas nuevas deben preparar, validar y arrancar con el runbook; cambiar de puerto requiere una corrida nueva. `down` elimina ambas redes, contenedores, volúmenes, datos y tags propios, por lo que no debe ejecutarse para conservar evidencia. La inspección final de scripts se corrigió de forma estática y todavía debe ejercitarse en un arranque desde cero.

**Limitaciones.** Frontend mínimo académico; solo inventario `GENERAL` tiene recorrido gráfico y no hay representación de asientos `NUMBERED`. El historial depende de IDs almacenados en ese navegador y recuperación por ID, no es una cuenta omnicanal ni un nuevo contrato. Los pagos son simulados; la infraestructura y los datos son efímeros; no se demostró gestión administrativa completa desde la interfaz. El almacenamiento de JWT en el navegador no constituye una solución endurecida para producción. No se validó en las computadoras de los compañeros ni se incorporó chatbot u otra función de Etapas II/III.

**Evidencias.** El 09/12/2026, desde Windows mediante túnel SSH a Ubuntu y puerto 8081: HTTP 200 de Nginx; registro/login; asignación `EVENT_OWNER` mediante `run organizer`; evento **Fiesta de la Cerveza**; inventario `GENERAL` de 100; publicación/catálogo; comprador registrado; reserva y compra simulada de dos unidades; compra `CONFIRMED`; dos UUID de tickets diferentes; disponibilidad 98/100; compra y tickets visibles en **Mis entradas**. Se utilizaron los tres microservicios, PostgreSQL y RabbitMQ reales. La evidencia E2E A/B previa cubre Outbox, consumidor Sales, Inbox, proyección, deduplicación e idempotencia de compra; no se confunde con esta prueba manual ni con una regresión final.

**Corrección CI al cierre.** GitHub Actions detectó dos E501 de Ruff en `services/identity-service/app/infrastructure/db/migration_online.py`. Se aplicó Ruff format solo a ese archivo y luego Ruff check sobre Identity, con resultado `All checks passed`. No se modificó la lógica de migración; la nueva ejecución de GitHub Actions permanece pendiente.

**Trazabilidad.** `services/web/{index.html,nginx.conf,Dockerfile}`, `compose.integration.yaml`, `integration/etapa-1/{run.sh,inspect_run.py,README.md}`, ADR-010/012/013/015/021/022/023, C2/C3 de `tasks.md` y sección C2 de `design.md`.

## Etapa II — decisiones aprobadas el 10/12/2026 para la entrega del 14/12

Estado: **diseño aprobado, implementación pendiente**. Fuente de alcance, interfaces y aceptación: [change etapa-2-ia-cache](openspec/changes/etapa-2-ia-cache/design.md). Estas decisiones no sustituyen las garantías de Etapa I.

| ADR | Decisión y alternativa descartada | Justificación y límite |
|---|---|---|
| ADR-025 | Assistant FastAPI hexagonal con rol/esquema PostgreSQL propio y pgvector, en lugar de consultar esquemas ajenos o añadir una base vectorial independiente. | Reutiliza operación y contratos HTTP; búsqueda exacta suficiente para el catálogo de demo. Infraestructura debe habilitar pgvector en PG17. |
| ADR-026 | Sentence Transformers multilingüe liviano en CPU; ranking por consulta, preferencias e historial real en lugar de búsqueda genérica. Generación RAG con proveedor configurable; diferir LangChain. | Ranking comprobable sin LLM; explicar con IDs públicos y ofrecer plantilla ante fallos. Sin entrenamiento ni perfiles privados persistentes. |
| ADR-027 | Carga inicial y reconciliación periódica vía REST, no un nuevo consumidor RabbitMQ. | Cubre datos previos al despliegue, cambios y bajas sin introducir eventos nuevos. El índice es eventual; un barrido incompleto no autoriza borrados. RabbitMQ de Etapa I continúa igual. |
| ADR-028 | Redis cache-aside solo en páginas públicas anónimas; no cachear sesión, detalle ni inventario. | TTL, invalidación poscommit y bypass ante fallo preservan contrato. Se medirá la reducción de p95 frente a caché apagada: 20 % es objetivo experimental, no resultado obtenido o garantizado. |
| ADR-029 | Sales ofrece GET paginado de compras propias en vez de usar IDs del navegador o una réplica privada. | Filtrar por sujeto antes de paginar evita mezclar clientes y permite cambiar de dispositivo. Solo lectura nueva; no varían las transacciones de venta. |
| ADR-030 | Herramientas preparan; ruta exclusiva del cliente confirma cada reserva y cada compra, con replay idempotente duradero. | El LLM no despacha escrituras. Sin cotización en Sales se muestra «Compra simulada · precio no informado», jamás un importe inventado. Disponibilidad informativa; Sales decide al ejecutar. |

## Bitácora de implementación y pruebas

La bitácora específica de cambios documentales y verificación de entregables se encuentra en [`docs/bitacora-documentacion.md`](docs/bitacora-documentacion.md).

### Resultados reportados por ejecución del agente

| Etapa | Resultado reportado | Observaciones |
|---|---:|---|
| Etapa 1 (inicial) | 8 passed | Ejecución en `/tmp/event-service-venv` |
| Etapa 2 | 20 passed, 1 warning | `ruff check .`, `ruff format --check .`, `pip check` reportados OK |
| Etapa 3 | 37 passed, 1 warning | `ruff check .`, `ruff format --check .`, `pip check` reportados OK |
| Etapa 4 (seguridad JWT/JWKS) | 56 passed, 1 warning | `ruff check .` OK; `ruff format --check .` OK; `pip check` OK; pruebas con RSA/JWKS simulado |
| Etapa 5 (publish/readiness) | 77 passed, 1 warning | Tras fix de concurrencia/versionado: 79 passed, 1 warning; Ruff/pip check OK reportados |
| Etapa 6A (Transactional Outbox) | 87 passed, 1 warning | 0 failed, 0 skipped en corrida reportada; PostgreSQL real vía DB temporal descartable (`alembic upgrade head`), sin migraciones sobre DB persistente; Ruff/pip check OK |
| Etapa 6B (worker Outbox + RabbitMQ publisher) | 109 passed, 1 warning | 0 failed, 0 skipped; suite completa ejecutada 3 veces consecutivas sin fallos; PostgreSQL real en DBs temporales descartables; publisher RabbitMQ con mocks/fakes; `ruff check`, `ruff format --check`, `pip check` OK |

**Warning observado:** `StarletteDeprecationWarning: Using 'httpx' with 'starlette.testclient' is deprecated; install 'httpx2' instead.` Registrado como deuda técnica/observación de compatibilidad; no bloqueó las pruebas reportadas.

### Etapa 4 — Seguridad JWT/JWKS (registro)

- **Implementación:** autenticación JWT RS256 con validación mediante JWKS; verificación de firma, expiración, issuer, audience, subject y roles.
- **Diferenciación de actores:** usuarios autenticados vs. microservicios; endpoint interno `GET /internal/v1/events/{id}` protegido con token de servicio (`aud` interna, rol `SERVICE`).
- **Robustez/fail-closed:** caché y reutilización de cliente JWKS con TTL/timeout; errores 401 para tokens inválidos/malformados/kid desconocido/claims inválidos y 503 cuando el proveedor JWKS no está disponible o falta configuración JWKS.
- **Pruebas:** claves RSA y servidor/JWKS simulado en tests; sin claves privadas reales en el repositorio. Cobertura agregada para tokens válidos, vencidos, firma incorrecta, issuer/audience incorrectos, rol insuficiente, usuario ajeno, token de usuario en endpoint interno, `kid` desconocido, token malformado, JWKS caído y cacheo JWKS.
- **Proceso:** uso de OpenCode con Big Pickle para implementación; posterior revisión humana con correcciones de seguridad antes de cerrar la etapa.

### Etapa 5 — Publicación de eventos y readiness Sales (registro)

- **Commit:** `100f1c2` — `feat(event): implementar publicacion e integracion readiness con Sales`.
- **Endpoint:** `POST /v1/events/{id}/publish` (autenticado, roles `ADMIN`/`EVENT_OWNER`, propietario o admin).
- **Integración Sales (puerto/cliente):** consulta readiness a Sales mediante `SalesReadinessClient` HTTP con timeout; autenticación interna por `ServiceTokenProvider` inyectable. No hay integración real con Sales/Identity comprobada; mocks/fakes solo en tests.
- **Orden/seguridad:** cargar evento → verificar authz/rol/propiedad antes de revelar estado → comprobar estado publicable → idempotencia (PUBLISHED autorizado => 200 sin mutación ni consulta Sales) → consultar Sales solo si corresponde → publicar con control de versión.
- **Concurrencia:** `expected_version` capturada; transición atómica `publish_if_draft` con `SELECT ... FOR UPDATE`, condición DRAFT y versión esperada; mismatch de versión tras Sales => 409 `EVENT_CONFLICT`; request concurrente idempotente preservada.
- **Errores/fail-safe:** Sales `ready=false` => 409 `EVENT_NOT_READY`; Sales no disponible/timeout/respuesta inválida => 503 `SALES_UNAVAILABLE`; falta credencial de servicio válida => 503 `SERVICE_AUTH_UNAVAILABLE`; sin exposición de detalles internos sensibles de Sales.
- **Pruebas reportadas:** 77 passed, 1 warning inicial; tras fix de carrera 79 passed, 1 warning. `ruff check .`, `ruff format --check .`, `pip check` OK reportados.
- **Limitaciones:** no publica a RabbitMQ ni crea outbox en Etapa 5; integración real con Sales/Identity pendiente; contrato/formato token interno pendiente de ratificación grupal.

### Etapa 6A — Transactional Outbox atómico (registro)

- **Commit:** `4fcf42b` — `feat(event): implementar Transactional Outbox atomico - etapa 6A`.
- **Patrón:** Transactional Outbox. Se crea `events.outbox_messages` y migración Alembic `0002_create_outbox_messages.py`; **migración no ejecutada sobre base persistente**.
- **Atomicidad:** `publish_draft_with_outbox` ejecuta en misma sesión/transacción SQLAlchemy: lock `FOR UPDATE` sobre evento DRAFT con `expected_version`, update a PUBLISHED, insert outbox, un único `commit`. Cualquier error en outbox provoca `rollback` real; evento permanece DRAFT.
- **Contrato `event.published.v1`:** payload construido por builder y validado con `jsonschema` Draft 2020-12 contra esquema empaquetado en `app/infrastructure/messaging/contracts/` (carga por `importlib.resources`, apta para paquete instalado/contenedor). Se verificó coincidencia con `docs/events/event.published.v1.schema.json`.
- **Controles preservados:** authz previa, idempotencia PUBLISHED autorizado (200 sin mutación ni Sales ni outbox nuevo), `expected_version`/409 `EVENT_CONFLICT`, validaciones Sales y errores 409/503 de Etapa 5.
- **Pruebas:** 87 passed, 1 warning, 0 failed, 0 skipped en corrida reportada. Incluye atomicidad commit, rollback ante fallo de outbox, payload contractual, `OUTBOX_PAYLOAD_INVALID` fail-safe sin mutación, idempotencia sin segundo outbox y concurrencia con exactamente una fila outbox. PostgreSQL real en DB temporal descartable.
- **Evolución en Etapa 6B:** se agregó worker/publisher RabbitMQ sobre la outbox; la atomicidad 6A de publish+outbox se preservó sin cambios funcionales reportados.
- **Limitación conocida:** eventos PUBLISHED previos a Outbox no tienen fila outbox y **no se recuperan automáticamente**; requiere decisión grupal y runbook manual auditado.

### Etapa 6B — Worker Outbox y publicación RabbitMQ (registro)

- **Commit:** `a650875` — `feat(event): implementar worker outbox y publicacion RabbitMQ - etapa 6B`.
- **Alcance implementado (IMPLEMENTADO):** worker independiente de FastAPI, ejecutable como proceso separado con `python -m app.workers.outbox_worker`; puertos `OutboxRepository`/`EventPublisher`; repositorio SQLAlchemy de outbox; publisher RabbitMQ con pika; configuración por settings/env; tests de repositorio, concurrencia, worker y publisher.
- **Arquitectura del worker:** `OutboxWorker` usa `session_factory` y `EventPublisher` inyectables. `run_once()` reclama lote, procesa mensajes y registra estadísticas; `run_forever()` ejecuta ciclo con manejo de errores por iteración, espera `outbox_poll_interval_seconds` cuando no hay trabajo o ante fallo de ciclo, y cierra publisher al detenerse. Señales SIGINT/SIGTERM solicitan parada controlada.
- **Reclamación/claiming (IMPLEMENTADO):** `claim_batch` selecciona mensajes `PENDING` con `available_at <= now`, ordenados por `available_at, created_at`, con `SELECT ... FOR UPDATE SKIP LOCKED`, marca `PROCESSING`, asigna `locked_at`, `locked_by` (worker id) e incrementa `attempts` en la misma transacción corta; commit y refresh. Mensajes `FAILED` terminales no son reclamables. `reclaim_stale_processing` devuelve a `PENDING` mensajes `PROCESSING` con `locked_at < stale_before`, limpia lock y registra error `stale processing lock reclaimed`.
- **Publicación RabbitMQ (IMPLEMENTADO):** `RabbitMQPublisher` usa pika `BlockingConnection`/`BlockingChannel`, `confirm_delivery()`, exchange durable configurable (`topic` por defecto), routing key configurable, `delivery_mode=Persistent`, `mandatory=True`, `message_id`, `type`, timestamp y `correlationId` header. En pika 1.x confirm mode, `basic_publish()` retorna `None` en ACK y lanza `UnroutableError/NackError` para esos casos; el publisher mapea a `ACKED`/`RETURNED_UNROUTABLE`/`NACKED`. Callback de return defensivo y `process_data_events(time_limit=0)` para drenar eventos; no se marca `SENT` si hay return unroutable.
- **Estados y transiciones:** `PENDING` (disponible/retry por `available_at`), `PROCESSING` (reclamado por worker), `SENT` (confirmado/enrutado, con `published_at`), `FAILED` terminal (agotó intentos o política terminal; conservado, sin auto-claim). `mark_sent/retry/failed` actualizan solo si el mensaje sigue `PROCESSING` y `locked_by` coincide con el worker que lo reclamó.
- **Reintentos/backoff/recovery:** fallos publish no confirmados (`NACKED`, `RETURNED_UNROUTABLE`, `FAILED`) usan backoff exponencial acotado (`base * 2^(attempts-1)`, cap `outbox_backoff_max_seconds`, jitter acotado). Si `attempts >= outbox_max_attempts`, pasa a `FAILED` terminal con `last_error` sanitizado. Si falla `mark_sent` tras ACK de RabbitMQ, no se marca SENT falso; el mensaje queda `PROCESSING` y puede ser reclamado tras stale reclaim, generando posible duplicado (at-least-once).
- **Concurrencia/seguridad:** `SKIP LOCKED` evita doble claim concurrente; `locked_by` protege contra escrituras de workers antiguos; errores sanitizados antes de log/persistencia para no exponer credenciales AMQP. No se loguea `rabbitmq_url` con credenciales.
- **Configuración:** `rabbitmq_*` y `outbox_*` en `app/core/config.py` (batch, poll, lock timeout, max attempts, backoff, exchange/routing/mandatory/timeouts). `rabbitmq_confirm_timeout_seconds` se conserva por compatibilidad/visibilidad, pero pika BlockingConnection no expone timeout independiente de publisher confirms; se documenta limitación y se usa `blocked_connection_timeout`/heartbeat.
- **Pruebas (PROBADO):** suite completa `109 passed, 1 warning, 0 failed, 0 skipped`; corrida reportada 3 veces consecutivas sin fallos. `ruff check` y `ruff format --check` OK; `pip check` OK. **PostgreSQL real en DBs temporales descartables** para repositorio outbox, concurrencia SKIP LOCKED con threads/sesiones reales, reclaim/guards y regresión existente. **RabbitMQ simulado con mocks/fakes** para publisher y worker: ACK `None`, `UnroutableError`, `NackError`, return callback, fallo DB post-ACK, reintentos, backoff, terminal FAILED. Smoke de import/arranque del módulo worker sin proceso persistente.
- **Evidencia complementaria Etapa 7 (PROBADO en entorno aislado):** integración real con RabbitMQ existente validada el 22/11/2026 (hora argentina) mediante smoke E2E aislado: `ok: true`, Outbox `SENT`, `attempts: 1`, `last_error: null`, mensaje `event.published.v1` recibido con `deliveryMode: 2`. Ver ADR-020 para alcance y límites.
- **No validado / PENDIENTE:** confirmaciones/nacks/unroutable/desconexiones/restart/blocked connection en escenarios de falla controlada; topología real de exchange/colas/bindings de Sales; idempotencia/dedupe en consumidor Sales por `messageId`/`(eventId,version)`; entrega end-to-end con servicios reales; observabilidad operativa en entorno desplegado; recuperación de eventos PUBLISHED previos a Outbox.

### Casos de revisión humana

#### Caso A — Corrección de dependencia de testing
- **Hallazgo:** en Etapa 1 se agregó inicialmente `httpx2`.
- **Revisión humana:** se reemplazó por `httpx>=0.28,<1.0` en `services/event-service/pyproject.toml`.
- **Estado actual verificado en repo:** `pyproject.toml` contiene `httpx>=0.28,<1.0`.
- **Resultado post-cambio reportado:** 8 passed; `ruff check .` OK; `ruff format --check .` OK; `pip check` OK.

#### Caso B — Migración aplicada en DB local existente (lección aprendida)
- **Evento:** durante Etapa 2 se ejecutó `alembic upgrade head` sobre la base local existente `ticketera`.
- **Efecto reportado:** creó únicamente objetos del esquema `events` (`events.alembic_version`, `events.events`); no se reportó eliminación de volúmenes.
- **Autorización:** no hubo autorización humana explícita para aplicar migraciones sobre la DB local existente.
- **Clasificación:** lección aprendida / incidente de proceso sin pérdida de datos reportada.
- **Medida adoptada en pruebas:** integración usó bases temporales aisladas `event_service_test_*` creadas y eliminadas por fixtures.
- **Acción pendiente:** definir política explícita de aprobación antes de ejecutar migraciones fuera de DBs temporales/entornos descartables.

### Etapa 7 — Integración aislada Docker/RabbitMQ (registro)

- **Commit:** `f0cc154` — `test(event-service): add Docker and RabbitMQ integration tests`.
- **Alcance implementado (IMPLEMENTADO):** entorno de integración aditivo y aislado en `services/event-service/` para validar flujo real API + PostgreSQL descartable + worker Outbox + RabbitMQ existente. Incluye Dockerfile, `.dockerignore`, `docker-compose.integration.yml`, `env.integration.example`, mocks JWKS/Sales, scripts de smoke/topología/verificación SQL, README/comandos y tests de assets/smoke script.
- **Infraestructura/aislamiento:** PostgreSQL descartable (`postgres-integration`, DB/volumen efímero del proyecto `ticketera-es7`), simuladores de Identity/JWKS y Sales readiness, y RabbitMQ existente reutilizado por red Docker externa `ticketera_default` con hostname `rabbitmq`. No se modificó `compose.yaml` raíz, contenedores existentes, volúmenes persistentes, ni servicios de compañeros.
- **Prueba real (PROBADO, 22/11/2026 hora argentina):** smoke E2E ejecutado en entorno controlado con resultado `ok: true`; Outbox `SENT`, `attempts: 1`, `last_error: null`; mensaje `event.published.v1` recibido con `deliveryMode: 2`. Evidencia corresponde a flujo básico en entorno aislado.
- **Pendiente/no validado:** pruebas de fallos y recuperación (unroutable/nack/desconexión/restart broker/blocked connection/reclaim stale bajo fallas reales), integración con Identity/Sales reales, aprobación grupal de contratos, topología definitiva de consumidores Sales, idempotencia/dedupe en consumidor real y CI compartida.

## Estado histórico de Git / PR en la rama de Event

| Ítem | Estado observado / reportado |
|---|---|
| Rama actual | `feature/event-service` |
| Commit Etapas 1–3 | `97515c6` — `feat(event): incorporar API, persistencia y contratos propuestos` |
| Commit Etapa 4 | `58c9e9e` — JWT/JWKS y protección endpoint interno |
| Commit Etapa 5 | `100f1c2` — `feat(event): implementar publicacion e integracion readiness con Sales` |
| Commit Etapa 6A | `4fcf42b` — `feat(event): implementar Transactional Outbox atomico - etapa 6A` |
| Remoto | No se afirma push a remoto en este documento; verificar antes de PR |
| Integración a `test` | Requiere PR y revisión humana/equipo; no realizada |

## Inconsistencias detectadas y limitaciones

- **`ErrorResponse` en OpenAPI generado:** la implementación expone errores uniformes mediante handlers FastAPI (`app/core/errors.py`), pero el chequeo de contrato reportado indicó que `ErrorResponse` no aparece como componente en el OpenAPI generado por la app. Los contratos propuestos en `docs/api/*` sí contemplan esquemas de error; se requiere verificación/corrección de generación OpenAPI o alineación documental.
- **Integración real Etapa I:** la Etapa 7 histórica fue parcial y con mocks; posteriormente P4B-A y SALES-B validaron en Ubuntu la corrida trilateral `etapa1-097dc21845bab49433dea0dcc57a4aaf`, con Identity/JWKS, readiness, consumidor Sales, topología y deduplicación reales. Esto no equivale a cobertura de resiliencia completa.
- **Pruebas de fallos/recuperación pendientes:** falta validar en broker real escenarios de unroutable/nack, desconexión/restart, blocked connection, reintentos/backoff bajo fallas, reclaim stale y comportamiento operativo ante caída de worker. El smoke A/B tampoco ejercitó específicamente la DLQ.
- **Integración con servicios reales:** resuelta para el flujo Etapa I mediante las corridas A/B documentadas; siguen pendientes la regresión general C3, la ratificación grupal y las pruebas de fallos específicas.
- **Contratos pendientes de aprobación grupal:** OpenAPI/event schema/tokens internos siguen propuestos; no asumir aprobación por existir implementación o pruebas.
- **Eventos PUBLISHED pre-Outbox:** no tienen fila en `events.outbox_messages` y no se recuperan automáticamente. Riesgo de inconsistencia de notificación hasta decisión grupal/runbook auditado.
- **Semántica at-least-once:** posible duplicado si hay crash/timeout tras ACK de broker antes de `mark_sent` o por reclaim de PROCESSING stale. Consumidores deben dedupe por `messageId` y/o `(eventId,version)`.
- **Timeout de confirm publisher:** pika BlockingConnection no expone timeout independiente de publisher confirms; `rabbitmq_confirm_timeout_seconds` se conserva como configuración/visibilidad, pero la garantía de timeout duro de confirm no está asegurada por la librería.
- **Validación OpenSpec:** `openspec validate etapa-1-core-ticketera` fue ejecutada y resultó válida al 22/11/2026; mantener la validación como evidencia repetible, no como aprobación funcional.
- **Pruebas reportadas por agente:** los conteos de tests, Ruff y `pip check` se registran según ejecución reportada; este documento no reemplaza evidencia adjunta en PR/CI.
- **DB local:** la migración sobre `ticketera` local fue reportada como limitada al esquema `events`; no se realizó auditoría exhaustiva independiente en este documento.
- **`.env` local:** contiene credenciales de desarrollo local; no debe versionarse ni exponerse. Usar `.env.example`/plantillas sin secretos reales.
- **Contrato interno:** en la etapa inicial de Event se asumían audiencia interna, `SERVICE` y un sujeto no vacío. P0 especificó emisión y claims; P2/P3 exigen además el sujeto permitido por ruta (ADR-022). Falta ratificación, no definición inicial.
- **Mapeo de errores JWKS:** C1 alineó los OpenAPI internos con la implementación y S51: 401 para token inválido y 503 para JWKS/configuración no disponible. La ratificación grupal sigue pendiente.

### Pendientes identificados al contrastar P2 y P3

| Contrato o dependencia | Diferencia observada y revisión pendiente |
|---|---|
| `specs/authentication/spec.md`, S51 vs. `docs/api/{events,sales}-openapi.yaml` | **Resuelta en C1:** ambos GET internos documentan 503 con `ErrorResponse` cuando no hay JWKS/configuración utilizable; no se cambia el fallo cerrado ni se convierte en 401. Ratificación grupal pendiente. |
| S49 y disponibilidad pública | **Resuelta en C1:** S49 se limita a rutas que autentican usuarios. `GET /v1/events/{id}/availability` permanece anónimo en Sales e ignora un bearer interno; no se agregó autenticación obligatoria. |
| Spec `ticket-inventory` y permisos | **Pendiente:** «ADMIN propietario» y «dueño o ADMIN» no son equivalentes. C1 conserva el permiso actual de ADMIN sobre inventario ajeno y documenta la ambigüedad; no cambia contrato funcional ni autorización sin ratificación. |
| Políticas de Event y Sales | P4A homogeneizó la excepción HTTP explícita, separación de audiencias/roles y transporte JWKS; C1 no reabre esa política. Ratificación grupal pendiente. |
| Aprovisionamiento y TLS | Distribuir por entorno secretos distintos para cada par Identity–cliente; verificar certificados y TLS efectivo, incluida la entrada a los servicios. Las plantillas y pruebas locales no aprovisionan el despliegue. |
| Harness de Etapa G e integración real | Limitación histórica de P3, posteriormente superada por P4B-A/SALES-B: la corrida Ubuntu documentada usó emisión/JWKS reales, readiness, consulta Event, publicación y consumo Sales. El harness histórico no se limpia en C1. |

Fuentes del contraste: `services/event-service/integration/README.md` (P2), `services/sales-service/docs/p3-autenticacion-interna.md` (P3) y `tasks.md` ID-G. **Relación con Tópicos II:** la conformidad contractual se comprueba en ambos extremos; una prueba aislada puede demostrar el comportamiento de un receptor sin resolver una ambigüedad normativa del contrato compartido.

## Próximos pasos registrados en la etapa histórica de Event

1. **Revisión humana del código y docs:** revisar `DECISIONES-consolidado.md`, contratos propuestos, OpenSpec y `services/event-service/` antes de cualquier integración.
2. **Aprobación grupal de contratos:** revisar y ratificar `docs/contracts-etapa-1.md`, OpenAPI YAML, `event.published.v1.schema.json` y formato de tokens internos; registrar acuerdo u objeciones en PR/reunión.
3. **Alinear OpenAPI generado vs. contrato:** corregir/verificar componente `ErrorResponse` y discrepancias entre FastAPI/OpenAPI generado y contratos propuestos.
4. **Seguridad interna/Identity real:** ratificar ADR-022 (credenciales por servicio y emisión de JWT interno de corta duración), el formato de tokens internos (`sub`, claim `SERVICE`/`roles`/`role`, `iss`, `aud` interna), la autorización por emisor y el mapeo de errores; integrar JWKS real con Identity según ADR-012/ADR-019/ADR-022.
5. **Pruebas de fallos y recuperación (Etapa 7 complementaria):** validar en entorno controlado unroutable/nack, desconexiones, restart broker, blocked connection, reintentos/backoff, reclaim stale y recuperación de worker; documentar evidencia y ajustes.
6. **Topología e integración Sales/Event real:** resuelta posteriormente en SALES-B con cola/binding, consumo real e Inbox por `messageId` y control por `eventId`/`version`; evidencia en ADR-023. La DLQ específica sigue pendiente de prueba real.
7. **PUBLISHED pre-Outbox:** definir decisión grupal/runbook manual auditado; no ejecutar recuperación automática.
8. **Infra y CI:** C1 agregó GitHub Actions con Ruff/pytest para los tres servicios, aún sin ejecución CI observada. Integración Compose raíz, pruebas de integración CI y smoke controlado requieren decisión posterior; no se agregan ahora.
9. **Siguiente etapa funcional:** tras cerrar resiliencia, integración real y aprobación contractual, avanzar con el siguiente incremento funcional del MVP según OpenSpec/tareas del equipo.
10. **Proceso Git:** abrir PR desde `feature/event-service` a `test` con evidencia de pruebas, sin push/merge automático; no borrar historial.

## Registro de propuestas y acuerdos del equipo

> Esta tabla registra el estado **documentado**, no atribuye aprobación a integrantes que aún no la expresaron. Completar responsables y fechas al cerrar cada acuerdo en reunión o PR.

| Tema | Estado / acuerdo | Responsable | Fecha | Observación |
|---|---|---|---|---|
| Alcance de la primera entrega | Propuesta técnica para revisión | Equipo | — | Entrega prevista para el 25/11/2026 |
| Tres microservicios y límites DDD | Seleccionados en planificación; ratificación grupal pendiente | Equipo | 18/11/2026 (propuesta) | Identity, Event y Sales |
| Python/FastAPI, tres esquemas, JWT, ventas y pago simulado | Definidos en planificación; ratificación pendiente | Equipo | 18/11/2026 (propuesta) | ADR-005, ADR-006, ADR-012 a ADR-014 |
| Contratos OpenAPI y Contract First | Artefactos propuestos en repo; aprobación grupal pendiente | Equipo | 22/11/2026 (registro) | `docs/contracts-etapa-1.md`, `docs/api/*`, `docs/events/*` |
| Sales Service: inventario, reservas, expiración y consumidor | Implementado y validado en integración Ubuntu A/B; ratificación grupal pendiente | Equipo | 09/12/2026 (actualización) | ADR-021/023; specs `ticket-inventory`, `ticket-purchasing` y `event-publication-integration`; alcance ADMIN sobre inventario ajeno aún pendiente |
| OpenSpec `etapa-1-core-ticketera` | Artefactos presentes; validación CLI reportada OK | Equipo | 22/11/2026 (registro) | No implica aprobación grupal ni implementación completa |
| Desarrollo asistido por IA | Aplicado con alcance acotado a Event Service | Equipo | 22/11/2026 (registro) | Revisión humana obligatoria antes de integración |
| Event Service Etapas 1–3 | Implementación parcial en `feature/event-service` | Equipo | 22/11/2026 (registro) | Commit `97515c6`; pendiente PR/revisión |
| Event Service Etapa 4 (JWT/JWKS) | Implementada y revisada; pendiente ratificación grupal | Equipo | 22/11/2026 (registro) | Commit `58c9e9e`; 56 passed, 1 warning, Ruff/pip check OK reportados |
| Event Service Etapa 5 (publish/readiness) | Implementada; integración real Sales/Identity pendiente | Equipo | 22/11/2026 (registro) | Commit `100f1c2`; 79 passed, 1 warning tras fix concurrencia; sin RabbitMQ/outbox en Etapa 5 |
| Event Service Etapa 6A (Outbox atómico) | Implementada; worker/publisher RabbitMQ pendiente en su momento | Equipo | 22/11/2026 (registro) | Commit `4fcf42b`; 87 passed, 1 warning, 0 failed, 0 skipped; migración no ejecutada sobre DB persistente |
| Event Service Etapa 6B (worker Outbox + RabbitMQ) | Implementada; evidencia de integración real aislada en Etapa 7 | Equipo | 22/11/2026 (registro) | Commit `a650875`; 109 passed, 1 warning, 0 failed, 0 skipped; suite 3 corridas consecutivas sin fallos; PostgreSQL real en DBs temporales; RabbitMQ con mocks/fakes en unitarias |
| Event Service Etapa 7 (integración aislada Docker/RabbitMQ) | Cierre técnico en entorno controlado; pendientes fallos/recuperación e integración real | Equipo | 22/11/2026 (registro) | Commit `f0cc154`; smoke real exitoso: `ok: true`, Outbox `SENT`, `attempts: 1`, `last_error: null`, `event.published.v1` recibido con `deliveryMode: 2`; PostgreSQL descartable + mocks Identity/Sales + RabbitMQ existente; sin modificar infraestructura compartida |
| Tokens internos de microservicio | Propuesta pendiente de aprobación grupal | Equipo | 22/11/2026 (propuesta) | Definir `sub`, claim `SERVICE`/roles, `iss`, `aud` interna y emisión |
| Autenticación interna de microservicios (ADR-022) | Alternativa B aprobada para P0 documental; ratificación grupal pendiente | Equipo | 08/12/2026 (propuesta) | Credenciales por servicio; JWT `ticketera-internal` TTL 120 s; autorización por emisor |
| Emisión/consumo de tokens internos | Implementado por servicio e integrado en corrida real A/B; ratificación pendiente | Equipo | 09/12/2026 (actualización) | ADR-022; evidencia P4B-A; TLS de despliegue y acuerdos grupales no se dan por ratificados |
| Tratamiento de errores JWKS | Propuesta pendiente de aprobación grupal | Equipo | 22/11/2026 (propuesta) | 401 token inválido; 503 JWKS no disponible/configuración faltante |
| PUBLISHED pre-Outbox | Limitación conocida; recuperación automática descartada | Equipo | 22/11/2026 (registro) | Requiere decisión grupal/runbook manual auditado; no ejecutar backfill automático |
| Semántica entrega Outbox 6B/7 | At-least-once validada en flujo básico; exactly-once no garantizada | Equipo | 22/11/2026 (registro) | Posibles duplicados tras ACK+fallo DB/reclaim; consumidor debe dedupe por `messageId`/`(eventId,version)` |
| Caso A dependencia httpx/httpx2 | Corregido por revisión humana | Equipo | 22/11/2026 (registro) | `httpx>=0.28,<1.0`; pruebas post-cambio reportadas OK |
| Caso B migración en DB local | Lección aprendida registrada | Equipo | 22/11/2026 (registro) | Sin autorización explícita previa; no usar DB compartida sin aprobación |
| Evento asíncrono y RabbitMQ | Flujo Etapa I validado con consumidor Sales real en Ubuntu; ratificación y resiliencia específica pendientes | Equipo | 09/12/2026 (actualización) | ADR-023 y corrida A/B: topología, Inbox y dedupe; faltan validación real DLQ y escenarios de fallos/recuperación |
| Saga y compensaciones | Pendiente de evaluación | Equipo | — | Solo si aparece una transacción distribuida que lo justifique |
| Política de ramas, PR y merge | Flujo documentado en CONTRIBUTE.md; corrección Ruff local conforme y nueva CI pendiente; aplicación grupal por acordar | Equipo | 10/12/2026 (actualización) | `test` será la base común tras el PR de Etapa I; no asumir protección de `main` |
| Frontend same-origin, redes y loopback | Implementado y validado manualmente; ratificación grupal pendiente | Equipo | 09/12/2026 (evidencia) | ADR-024; HTML/CSS/JS, Nginx, redes `isolated`/`frontend`, `WEB_PORT=8081`, JWT/roles y tickets UUID |
| TTL de reservas, estados de compra y roles privilegiados | Propuesta de detalle en specs de Sales; ratificación pendiente | Equipo | 02/12/2026 (propuesta) | TTL inicial 600 s configurable, worker de expiración, pago rechazado `CANCELLED`; ver ADR-021 |
| Pruebas, métricas y logging | Parcial en Event Service; CI pendiente | Equipo | 22/11/2026 (registro) | pytest/Ruff/pip check reportados; falta CI compartida |
| Protección de ramas y responsables de aprobación | Pendiente de configuración | Equipo | — | No hay verificación de reglas obligatorias en GitHub |

## Trazabilidad respecto de la versión del 17/11/2026

- Las ADR-001, ADR-003, ADR-004 y ADR-008 mantienen su contenido técnico esencial.
- Las ADR-002, ADR-005, ADR-006, ADR-007, ADR-009 y ADR-010 precisan propuestas que el documento original dejaba abiertas. Se conservaron aquí las alternativas y advertencias históricas relevantes.
- Las ADR-011 a ADR-015 son incorporaciones posteriores para la Etapa I.
- Las ADR-016 a ADR-024 registran la práctica contract-first/SDD con OpenSpec, el uso acotado de IA, la implementación incremental de Event Service, Sales y autenticación interna, el consumidor RabbitMQ con Inbox y el frontend same-origin con doble red; no reemplazan ni eliminan ADR previas.
- El `DECISIONES.md` anterior permanece recuperable en el historial de Git; esta consolidación **no elimina su evidencia histórica** ni representa una aprobación automática del grupo.

## Cómo mantener este documento

- Guardar este archivo como **`DECISIONES-consolidado.md`** (o el nombre acordado por el equipo) en la raíz del repositorio, junto a `README.md` y `compose.yaml`.
- Ante una decisión nueva, agregar una **ADR numerada** con contexto, alternativas, decisión, motivos, consecuencias y estado.
- Si una decisión cambia, **no borrar la justificación original**: conservar el antecedente en la ADR o en el historial Git, registrar el motivo y, si corresponde, crear una nueva ADR que indique cuál reemplaza.
- Revisar el registro cuando un cambio modifique arquitectura, contratos, infraestructura o reglas de integración.
