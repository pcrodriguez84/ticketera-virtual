# Registro de decisiones de ingeniería — Ticketera Virtual

**Proyecto:** Trabajo práctico final — Tópicos de Ingeniería de Software 2 (UNLP)  
**Fecha inicial:** 16/11/2026  
**Última actualización:** 17/11/2026  
**Estado:** Documento vivo; infraestructura inicial implementada por el integrante 1, decisiones de equipo pendientes de ratificación  
**Primera entrega:** 25/11/2026

## Propósito

Registrar **qué decidimos, por qué, qué alternativas consideramos y qué consecuencias tiene** cada elección. El objetivo es mantener un proceso de ingeniería trazable y justificable ante el docente.

> **Criterio:** distinguir entre decisiones **implementadas y verificadas localmente**, propuestas **pendientes de consenso del equipo** y funcionalidades **todavía no implementadas**. Una prueba de infraestructura no equivale a una arquitectura de negocio terminada.

## Contexto y criterios de decisión

El TP consiste en una ticketera virtual para publicar eventos y vender entradas. Durante la cursada se abordaron microservicios, comunicación asíncrona, contratos OpenAPI, desarrollo guiado por especificaciones y agentes de IA, DDD, EDA y patrones como Saga. Priorizamos un entorno **demostrable, reproducible y evolutivo** antes de generar servicios de negocio sin acordar sus límites y contratos.

Criterios: (1) alineación con la consigna; (2) reproducibilidad para tres integrantes; (3) simplicidad operativa; (4) trazabilidad; (5) pruebas y métricas; (6) posibilidad de revisar decisiones sin rehacer todo.

## Estado comprobado al 17/11/2026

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

### Historial reciente de cambios

- `1c1112b` — `chore(devcontainer): configure reproducible development environment` — **publicado** en `origin/feature/infra-base`.
- `784a6f7` — `chore(infra): integrate devcontainer with docker compose` — **commit local confirmado**; en la última comprobación, la rama local estaba **un commit por delante** de `origin/feature/infra-base`. No se confirmó todavía su `push`.
- Se empezó a preparar `README.md` y se decidió incluir este registro como `DECISIONES.md`; su incorporación y publicación en Git todavía están pendientes.

### Lo que estas pruebas todavía NO demuestran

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

**Estado:** Ramas y commits aplicados; procedimiento grupal de revisión e integración **pendiente de aprobación**.

**Propuesta.** Mantener `main` como base estable; trabajar en ramas `feature/*` y utilizar commits descriptivos siguiendo *Conventional Commits*. Antes de integrar: probar localmente, avisar al grupo, revisar cambios y ejecutar pruebas acordadas. Un Pull Request puede registrar la revisión, pero **su aprobación humana no garantiza que el sistema funcione**.

**Motivación.** Evitar que cambios incompletos, incluidos los generados por IA, afecten la rama principal sin verificaciones.

**Alternativas en discusión.** (a) Merge local y posterior `push`; (b) Pull Request con pruebas locales y/o CI; (c) rama temporal `develop` para integrar antes de `main`. Ninguna opción fue ratificada por los tres integrantes.

**Estado actual.** Se trabaja en `feature/infra-base`, sin merge confirmado a `main`. Se registraron los commits `1c1112b` y `784a6f7`.

**Pendiente.** Acordar responsables, avisos antes de integraciones, pruebas mínimas, resolución de conflictos, actualización de ramas, uso o no de `develop`, PR y eventual protección de `main`. No asumir que las restricciones automáticas de GitHub están habilitadas.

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

## ADR-005 — Utilizar Python y FastAPI para el prototipo HTTP

**Estado:** Aplicada a `demo-api`; elección de servicios finales pendiente de aprobación.

**Decisión.** Usar Python + FastAPI para la API demostrativa y proponerlos para los servicios funcionales.

**Motivación.** Desarrollo rápido de APIs, soporte OpenAPI y facilidad para pruebas; Python fue recomendado durante la cursada para trabajo asistido por IA.

**Alternativas.** Otros lenguajes y frameworks, no descartados técnicamente.

**Límite.** El endpoint `/health` comprueba disponibilidad básica; no implementa publicar eventos ni comprar entradas.

## ADR-006 — Incorporar PostgreSQL como persistencia inicial

**Estado:** Contenedor **activo y healthy**, accesible por TCP desde `dev`; diseño y pruebas funcionales pendientes.

**Decisión.** Ejecutar PostgreSQL 17 como servicio separado con volumen persistente.

**Motivación.** Base relacional adecuada para explorar transacciones e integridad de datos.

**Pendiente.** Probar autenticación y consultas, definir entidades, límites DDD y propiedad de datos. Si se adoptan microservicios, acordar una estrategia de **base de datos por servicio**, evitando escritura directa compartida entre servicios.

## ADR-007 — Incorporar RabbitMQ para comunicación asíncrona

**Estado:** Contenedor **activo y healthy**, puerto AMQP accesible desde `dev`; mensajería de negocio pendiente.

**Decisión.** Ejecutar RabbitMQ 4 con interfaz de administración como broker de mensajería separado.

**Motivación.** Facilita desacoplamiento y permite implementar la interacción asíncrona prevista en el TP.

**Alternativas.** HTTP exclusivamente síncrono u otros brokers.

**Pendiente.** Definir evento, productor, consumidor, contrato, reintentos, idempotencia y manejo de fallos; probar publicación y consumo. **Un broker activo no significa que EDA esté implementada.**

## ADR-008 — Especificar antes de generar código con IA

**Estado:** OpenSpec/OpenCode disponibles y estructura inicial de OpenSpec creada; política de equipo pendiente.

**Propuesta.** Definir y revisar cambios mediante especificaciones antes de pedir a OpenCode que genere código, usando el flujo de OpenSpec presentado en clase.

**Motivación.** Mantener trazabilidad entre requisitos, contratos, implementación y pruebas, especialmente cuando el código no lo escriben manualmente los integrantes.

**Alternativas organizativas a discutir.** (a) cada integrante especifica y desarrolla su componente; (b) una persona centraliza especificaciones; (c) **contratos y límites consensuados**, luego especificaciones y desarrollo paralelo por responsabilidad. La opción (c) es una **recomendación para debatir**, no un acuerdo adoptado.

**Consecuencias.** La IA no reemplaza validación humana ni pruebas. Cambios en contratos o especificaciones compartidas deben comunicarse y revisarse antes de integrarse.

**Pendiente.** Definir responsables, estructura de especificaciones, criterios de aceptación, interfaces afectadas, evidencias de pruebas y procedimiento para cambios concurrentes.

## ADR-009 — Diseñar límites de microservicios y evaluar Saga después

**Estado:** **En evaluación; no implementada.**

**Decisión pendiente.** Delimitar responsabilidades de publicación, catálogo, compra/reserva y otros posibles servicios; definir contratos OpenAPI, eventos y consistencia. Evaluar Saga cuando exista una operación distribuida que necesite compensaciones.

**Motivación.** Microservicios, DDD, EDA y Saga deben responder a escenarios concretos y no agregarse solo como tecnologías.

**Preguntas abiertas.** ¿Qué significa comprar en el alcance del TP? ¿Cómo se evita la sobreventa? ¿Qué se compensa ante un fallo? ¿Qué comunicaciones serán HTTP y cuáles eventos? ¿Qué métricas se medirán?

## ADR-010 — Automatizar controles mínimos de calidad

**Estado:** Pendiente; se ejecutaron verificaciones manuales de infraestructura.

**Propuesta.** Incorporar formateo, linting, tests y eventualmente hooks `pre-commit` y CI con GitHub Actions.

**Motivación.** Detectar problemas antes de integrar cambios, incluidos los generados por IA.

**Verificaciones manuales realizadas.** `docker compose config --quiet`, `docker compose ps`, `git diff --check`, `git status`, versiones de herramientas, resolución DNS y conectividad TCP.

**Pendiente.** Elegir herramientas, fijar versiones y establecer pruebas automatizadas. Un PR o una prueba TCP exitosa **no garantizan por sí solos** el funcionamiento del sistema completo.

---

## Próximos pasos acordes al estado actual

1. **Documentación:** finalizar `README.md` y este `DECISIONES.md`; revisar que reflejen el Compose y el Dev Container vigentes.
2. **Git:** confirmar archivos pendientes, hacer commit en `feature/infra-base` y publicar los commits aún locales en GitHub.
3. **Validación reproducible:** probar clonación, `.env` local y apertura del Dev Container en otra computadora Windows; verificar que no se expongan secretos.
4. **Integración funcional mínima:** comprobar conexión autenticada a PostgreSQL y publicación/consumo de un mensaje de prueba en RabbitMQ, sin confundirlo con implementación de negocio.
5. **Reunión de equipo:** acordar alcance de la entrega del 25/11, servicios, límites DDD, contratos OpenAPI, evento asíncrono y responsabilidades.
6. **Flujo de trabajo:** acordar ramas, avisos, pruebas locales, revisión y condiciones de merge a `main` (con o sin PR/`develop`).
7. **OpenSpec/OpenCode:** redactar especificaciones pequeñas y verificables; generar código después de aprobar contratos y criterios de aceptación.
8. **Calidad:** implementar tests y, si el tiempo lo permite, CI y métricas.

## Registro de acuerdos del equipo (completar en reunión)

| Tema | Estado / acuerdo | Responsable | Fecha |
|---|---|---|---|
| Alcance de primera entrega | Pendiente | Equipo | — |
| Servicios y límites DDD | Pendiente | Equipo | — |
| Contratos OpenAPI | Pendiente | Equipo | — |
| Evento asíncrono | Pendiente | Equipo | — |
| Saga y compensaciones | Pendiente de evaluación | Equipo | — |
| Política de ramas, PR y merge | Pendiente | Equipo | — |
| Dev Container compartido | Probado por integrante 1; falta validar con compañeros | Integrante 1 + equipo | 17/11/2026 |
| Pruebas y métricas | Pendiente | Equipo | — |

## Cómo mantener este documento

- Guardar este archivo como **`DECISIONES.md`** en la raíz del repositorio, junto a `README.md` y `compose.yaml`.
- Ante una decisión nueva, agregar una **ADR numerada** con contexto, alternativas, decisión, motivos, consecuencias y estado.
- Si una decisión cambia, **no borrar la justificación original**: marcarla como reemplazada y enlazar la nueva ADR.
- Revisar el registro cuando un cambio modifique arquitectura, contratos, infraestructura o reglas de integración.
