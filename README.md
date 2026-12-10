# Ticketera Virtual

Trabajo práctico final de **Tópicos de Ingeniería de Software 2 — Universidad Nacional de La Plata (UNLP)**.

## 1. Presentación académica, integrantes y objetivos

**Integrantes:** Walter Figueroa, Mauro Mucci y Pablo Rodriguez.

¿Cómo vender las últimas entradas de un evento cuando dos clientes reservan al mismo tiempo, una petición se repite o una notificación llega tarde? Ticketera Virtual aborda ese problema separando tres decisiones: Identity determina **quién actúa**, Event **qué se puede publicar** y Sales **qué se puede vender**. El resultado se puede demostrar desde un navegador y contrastar con pruebas automatizadas.

Los objetivos académicos son delimitar dominios y contratos, justificar cuándo usar comunicación síncrona o asíncrona y demostrar que los reintentos no duplican ventas. La referencia para evaluar esta entrega es la rama `integration/etapa-1`.

## 2. Alcance y estado de las tres etapas

| Etapa | Alcance | Estado de esta entrega |
|---|---|---|
| I · Núcleo transaccional | Identidad, catálogo, inventario, reservas, compra simulada, tickets y frontend funcional. | Implementada. Regresión por servicio y recorrido integrado verificados. El change OpenSpec sigue activo hasta completar la revisión grupal. |
| II · Recomendaciones | Recomendaciones personalizadas y estrategias de caché; el frontend reserva un espacio para el futuro chatbot. | Fuera de la entrega. Ese espacio no proporciona un asistente funcional. |
| III · Operación a mayor escala | Sala de espera o colas masivas, devoluciones, búsqueda avanzada y pruebas de estrés. | Fuera de la entrega. Las pruebas de concurrencia de Etapa I verifican invariantes, no capacidad bajo carga. |

## 3. Funcionalidades implementadas en Etapa I

| Actor | Qué puede hacer | Regla que protege la operación |
|---|---|---|
| Visitante | Consultar eventos publicados y disponibilidad; registrarse e iniciar sesión. | La disponibilidad es informativa. El registro público solo concede `CUSTOMER`. |
| Organizador (`EVENT_OWNER`) | Crear y editar un borrador, configurar inventario y solicitar publicación. | La API comprueba rol y propiedad. Un evento sin inventario listo permanece en `DRAFT`. |
| Cliente (`CUSTOMER`) | Reservar cupos por zona (`GENERAL`) o asientos específicos (`NUMBERED`), confirmar el pago simulado y consultar su compra por ID. | La identidad procede del JWT. Solo una reserva propia, vigente y retenida puede generar tickets. |
| Administrador (`ADMIN`) | Intervenir en gestión de eventos y consultar compras conforme al contrato. | Los permisos dependen de la operación; el rol no permite comprar una reserva ajena. |

Una reserva nace en `HELD`. Si se aprueba el pago, pasa a `CONSUMED` y se emite un ticket con UUID por unidad o asiento. Si se rechaza, pasa a `CANCELLED` y se libera el inventario. Si vence, el worker de expiración efectúa `HELD → EXPIRED` y libera el stock una sola vez.

## 4. Arquitectura y responsabilidades de los microservicios

```mermaid
flowchart LR
    U[Navegador] --> W[Web / Nginx]
    W --> I[Identity]
    W --> E[Event]
    W --> S[Sales]
    E -->|JWT interno y JWKS| I
    S -->|JWT interno y JWKS| I
    E -->|Readiness del inventario| S
    S -->|Estado actual del evento| E
    E -.->|Outbox| Q[RabbitMQ]
    Q -.->|event.published.v1| S
```

Las flechas continuas representan HTTP; las discontinuas, la notificación asíncrona. El proxy da al navegador un único origen, pero las reglas de autorización y negocio siguen en cada API.

| Servicio | Datos de los que es autoridad | Interfaz y responsabilidad |
|---|---|---|
| Identity | Usuarios, credenciales y roles (`identity`). | Registro, login y perfil; firma JWT y publica las claves públicas en `/.well-known/jwks.json`. Emite credenciales de corta duración para llamadas internas. |
| Event | Metadatos, titular, estado y versión del evento (`events`). | Gestiona borradores y catálogo. Antes de publicar consulta a Sales si el inventario está listo; persiste la publicación y su mensaje juntos. |
| Sales | Inventario, reservas, compras y tickets (`sales`). | Consulta el estado vigente en Event antes de reservar. Decide la asignación de entradas en su propia transacción y consume publicaciones para mantener una proyección local. |

Compartir la instancia PostgreSQL simplifica la demostración. Cada servicio migra y opera su propio esquema con permisos independientes: los UUID cruzan fronteras; las consultas SQL, no. El pago simulado se resuelve dentro de Sales, por lo que no hace falta coordinar una transacción distribuida con un cuarto servicio.

## 5. Stack tecnológico y justificación

| Tecnología | Uso en el proyecto | Por qué se emplea |
|---|---|---|
| Python 3.12, FastAPI y Pydantic | APIs y validación de solicitudes. | Un stack común permite revisar los mismos tipos, reglas HTTP y contratos en los tres dominios. |
| OpenAPI y JSON Schema | Contratos REST v1 y mensaje `event.published.v1`. | Permiten desarrollar productor y consumidor por separado y comprobar la forma de los datos intercambiados. |
| PostgreSQL 17, SQLAlchemy, psycopg y Alembic | Persistencia, acceso a datos y migraciones. | Las restricciones, los bloqueos y el commit local protegen el stock incluso con solicitudes concurrentes. |
| RabbitMQ 4 y Pika | Publicación, enrutamiento, confirmación y consumo de mensajes. | Sales puede procesar una publicación después de que Event haya confirmado el cambio al organizador. |
| HTTPX, JWT RS256 y JWKS | Llamadas internas con timeout; autenticación con firma asimétrica. | El receptor valida localmente con una clave pública. Solo Identity necesita la clave privada. |
| HTML, CSS, JavaScript y Nginx | Cliente sin framework y proxy de las API. | El recorrido se demuestra en navegador sin compilación del cliente ni configuración de tres orígenes. |
| Docker Compose, pytest, Ruff y GitHub Actions | Entorno efímero, regresión y análisis estático. | Separan la comprobación repetible por servicio de la comprobación del sistema con dependencias reales. |

## 6. Patrones arquitectónicos y de diseño implementados

| Patrón o técnica | Problema que resuelve | Aplicación concreta |
|---|---|---|
| Puertos y adaptadores | Acoplar las reglas de negocio al transporte o la base dificulta probar fallos. | En Event, los casos de uso dependen de interfaces; adaptadores resuelven persistencia, tokens y readiness por HTTP. |
| Transactional Outbox | Podría confirmarse el evento y perderse el aviso si falla RabbitMQ. | Event registra `PUBLISHED` y el mensaje en un commit. Un worker publica y espera confirmación del broker. |
| Inbox y consumidor idempotente | Un mensaje puede volver a entregarse o corresponder a una versión anterior. | Sales registra `messageId` y actualiza la proyección en una transacción. Un duplicado no repite efectos y una versión antigua no hace retroceder el estado. |
| Clave de idempotencia | Tras perder una respuesta HTTP, el cliente no sabe si la operación se confirmó. | Sales relaciona operación, cliente, `Idempotency-Key` y huella del cuerpo con el resultado persistido. |
| Actualización condicional y bloqueo por fila | Dos compradores podrían obtener el último cupo o el mismo asiento. | Sales descuenta `GENERAL` solo si alcanza el saldo; en `NUMBERED` bloquea los asientos. Compra y expiración compiten por una transición de `HELD`. |
| Caché en memoria y *single-flight* | Varias peticiones podrían renovar simultáneamente el mismo token interno. | El proveedor del proceso comparte una única emisión en curso con los solicitantes concurrentes. El verificador mantiene aparte la caché de claves públicas. |
| Middleware de correlación | Un error que cruza varias API es difícil de seguir. | Los servicios registran resultado y duración HTTP y propagan `X-Correlation-ID`, sin incluir tokens en los logs. |

### Publicación: de la comprobación de inventario al Inbox

```mermaid
sequenceDiagram
    actor O as Organizador
    participant E as Event API
    participant S as Sales API
    participant ED as PostgreSQL / events
    participant W as Outbox worker
    participant Q as RabbitMQ
    participant C as Sales consumer
    participant SD as PostgreSQL / sales
    O->>E: Publicar borrador propio
    E->>S: GET inventory-readiness con JWT interno
    alt Inventario no preparado
        S-->>E: ready=false
        E-->>O: 409, sigue en DRAFT
    else Inventario preparado
        S-->>E: ready=true
        E->>ED: Commit de PUBLISHED y Outbox
        E-->>O: 200, publicación persistida
        W->>ED: Leer mensaje pendiente
        W->>Q: Publicar event.published.v1
        Q-->>W: Confirmación
        W->>ED: Marcar enviado
        Q->>C: Entregar mensaje
        C->>SD: Commit de Inbox y proyección si corresponde
        C-->>Q: ACK después del commit
    end
```

Si Sales no responde al consultar readiness, Event devuelve `503` sin publicar. Un `200` acredita persistencia en Event, no recepción inmediata en Sales. La entrega es **al menos una vez**; la proyección local no autoriza por sí sola una venta.

### Venta: reserva y compra idempotente

```mermaid
sequenceDiagram
    actor U as Cliente
    participant S as Sales API
    participant D as PostgreSQL / sales
    participant E as Event API
    U->>S: POST /v1/reservations con clave R
    S->>D: Consultar resultado de R para el cliente
    alt Replay de reserva exitosa con igual cuerpo
        S-->>U: 201 original, sin consultar Event
    else Primera reserva
        S->>E: Consultar estado actual por REST interno
        E-->>S: PUBLISHED
        S->>D: Retener stock, guardar HELD y resultado R en un commit
        S-->>U: 201 con el ID de reserva
    end
    U->>S: POST /v1/purchases con clave P
    S->>D: Consultar resultado de P para el cliente
    alt Resultado terminal ya registrado con igual cuerpo
        S-->>U: Reproducir resultado sin repetir pago ni tickets
    else Reserva propia vigente y pago simulado aprobado
        S->>D: Commit de CONSUMED, compra, tickets y resultado P
        S-->>U: 201 CONFIRMED
    end
```

La consulta a Event ocurre **antes** de abrir la transacción de reserva; la comprobación de capacidad ocurre **dentro**. Una misma clave con distinto cuerpo da `409`. También se conservan resultados terminales de compra rechazada: repetir un rechazo no libera stock por segunda vez.

### Confianza entre servicios: JWT, JWKS y renovación concurrente

```mermaid
sequenceDiagram
    participant E as Event API
    participant P as Proveedor de token de Event
    participant I as Identity
    participant S as Sales API
    E->>P: Solicitar credencial para readiness
    alt Token en memoria con más de 30 s de vigencia
        P-->>E: Reutilizar token
    else Renovación necesaria
        Note over E,P: Un líder emite la solicitud. Los demás esperan el mismo resultado.
        P->>I: POST /internal/v1/auth/service-token con credenciales de Event
        I-->>P: JWT RS256 interno de corta duración
        opt Se necesita la clave pública en Event
            P->>I: GET /.well-known/jwks.json
            I-->>P: Claves públicas identificadas por kid
        end
        P->>P: Verificar token emitido y guardarlo en memoria
        P-->>E: Compartir el resultado de la renovación
    end
    E->>S: GET inventory-readiness con Bearer interno
    opt Se necesita la clave pública en Sales
        S->>I: GET /.well-known/jwks.json
        I-->>S: JWKS para verificación local
    end
    S->>S: Validar firma, emisor, audiencia, vigencia, rol y sub permitido
    S-->>E: Readiness si la autorización es válida
```

Los JWT de usuario llevan audiencia `ticketera-api`; los de servicio, `ticketera-internal` y rol `SERVICE`. Para readiness, Sales solo admite `sub=event-service`; en sentido inverso Event exige `sub=sales-service`. La caché del token evita emisiones redundantes; la de JWKS evita descargar claves en cada consulta. Si no hay una credencial o clave válida y no se puede obtener, la operación dependiente falla sin mutar el negocio.

## 7. Infraestructura Docker y seguridad

```mermaid
flowchart TB
    H[Host Docker / loopback 127.0.0.1:8081]
    P[prepare / sin red]
    subgraph F[Red frontend]
        N[Nginx / web]
    end
    subgraph A[Red isolated / interna]
        I[Identity API]
        E[Event API]
        S[Sales API]
        D[(PostgreSQL 17)]
        R[RabbitMQ 4]
        O[Outbox worker]
        C[Sales consumer]
        X[Expiration worker]
        I --> D
        E --> D
        S --> D
        D --> O --> R --> C --> D
        X --> D
    end
    H -->|Puerto publicado de web| N
    N -->|Segunda interfaz en isolated| I
    N --> E
    N --> S
```

Las cuatro imágenes construidas son Identity, Event, Sales y web. Los workers usan las imágenes de sus dominios con comandos distintos. Solo `web` pertenece a ambas redes y publica un puerto. PostgreSQL, RabbitMQ y las API carecen de puertos de host; Nginx bloquea las rutas internas. Los jobs inicializan dominios, migraciones, permisos y topología antes del flujo funcional.

**Controles B6.** Antes de iniciar los jobs, el runner inspecciona los recursos del proyecto, redes, volúmenes y puertos. El auxiliar `prepare` está sin red; la clave de firma solo se monta en la API Identity durante la operación. Las credenciales son efímeras y el HTTP interno se habilita explícitamente para el entorno aislado de prueba. Esta integración no certifica TLS productivo.

## 8. Metodología: SDD, OpenSpec, OpenCode y Git

1. **Especificar antes de implementar (SDD).** La propuesta fija el alcance; las especificaciones describen escenarios observables. Por ejemplo, «publicar sin inventario» se traduce en una respuesta `409` y un borrador sin modificar.
2. **Acordar las interfaces.** Los OpenAPI y el esquema del mensaje permiten trabajar por dominio. Las ADR registran alternativas y consecuencias; el diseño y las tareas OpenSpec vinculan el contrato con la implementación y la evidencia.
3. **Implementar por incrementos.** OpenCode asiste en tareas pequeñas y revisables. El equipo contrasta el diff con los requisitos y las pruebas; generar código o marcar una tarea no equivale a aprobación grupal.
4. **Integrar y revisar.** El flujo previsto es `test` → `feature/*` → PR revisado, con Conventional Commits, Ruff y pytest. El cierre se revisa en `integration/etapa-1` para su PR hacia `test`. Se valida el change con `openspec validate etapa-1-core-ticketera --strict`; el archivo definitivo requiere los acuerdos pendientes.

## 9. Instalación y ejecución

**Entorno verificado:** Ubuntu Server 24.04 con Git, Docker Engine local para contenedores Linux, Compose v2, Bash, Python 3, OpenSSL, `/dev/shm` y acceso a las imágenes y dependencias. Ejecutar en el **host Docker**. `compose.yaml` y el Dev Container sirven al desarrollo general; la demostración usa `compose.integration.yaml` mediante el runner.

```bash
git clone --branch integration/etapa-1 https://github.com/pcrodriguez84/ticketera-virtual.git
cd ticketera-virtual
export WEB_PORT=8081
bash integration/etapa-1/run.sh prepare
bash integration/etapa-1/run.sh validate
bash integration/etapa-1/run.sh up
bash integration/etapa-1/run.sh smoke
```

Para reproducir el arranque final, la copia de trabajo debe incluir la corrección de `prepare` descrita en la sección 10. Usar un puerto libre. `prepare` registra el puerto y los secretos efímeros de la corrida; no es necesario copiar `.env`. `validate` comprueba el modelo Compose, `up` construye e inicializa los servicios y `smoke` recorre el sistema con datos de prueba.

Abrir `http://127.0.0.1:8081` en el host. Para acceso remoto se puede usar `ssh -N -L 8081:127.0.0.1:8081 usuario@host-ubuntu` y abrir la misma dirección en el navegador local. Para la demo del organizador, registrar primero su cuenta y ejecutar:

```bash
export ETAPA_G_OWNER_EMAIL='email-registrado@example.com'
bash integration/etapa-1/run.sh organizer
unset ETAPA_G_OWNER_EMAIL
```

Cerrar sesión y volver a entrar para obtener el nuevo rol en el JWT. Consultar diagnósticos con `bash integration/etapa-1/run.sh logs`. **Limpieza destructiva:** `bash integration/etapa-1/run.sh down` elimina los contenedores, redes, volúmenes, datos y configuración efímera de esa corrida; conservar antes las evidencias necesarias.

## 10. Pruebas automatizadas, CI y evidencias E2E

**Regresión por servicio.** En `integration/etapa-1`, [GitHub Actions · corrida 48453368109](https://github.com/pcrodriguez84/ticketera-virtual/actions/runs/48453368109) validó el commit **`180c2e7` en 45 segundos**. El workflow ejecuta una matriz con Ruff y pytest; Event y Sales disponen de PostgreSQL 17 para las pruebas que necesitan persistencia real.

| Servicio | Aprobadas | Ruff |
|---|---:|---|
| Identity Service | 931 | Aprobado |
| Event Service | 175 | Aprobado |
| Sales Service | 334 | Aprobado |
| **Total** | **1440** | **3 de 3** |

**0 fallidas, 0 omitidas.** La duración corresponde al workflow, no a una medición de rendimiento de la ticketera.

**Integración con Docker Compose en Ubuntu.** Última corrida: `etapa1-daab106afa199e837edc82cd44a8c314`. Compra validada: `fc888bb3-ed43-434c-acb8-088338e12de7`.

| Verificación | Evidencia del recorrido integrado |
|---|---|
| Arranque y aislamiento | Cuatro imágenes construidas, guardas B6, web solo en `127.0.0.1:8081`, PostgreSQL y RabbitMQ operativos, migraciones y permisos por dominio. |
| Identidad y publicación | Registro de clientes, autorización del organizador, JWT/JWKS reales; readiness antes y después de crear inventario y publicación exitosa. |
| Mensajería | Outbox enrutado a RabbitMQ; procesamiento, persistencia y deduplicación de `event.published.v1` en Sales. |
| Venta | Reserva, pago simulado, replay de compra sin nuevos efectos y persistencia de dos tickets. |

**Por qué no se atribuye el arranque limpio a CI.** Después de `180c2e7`, el inspector rechazó `prepare` porque esperaba un mapa de redes vacío. Docker también puede representar `network_mode: none` con la única clave `none`. El inspector corregido acepta las dos representaciones solo para ese auxiliar: B6 sigue exigiendo modo `none` y cualquier red adicional provoca rechazo. La evidencia de esta corrección es la corrida integrada posterior, no el workflow del commit anterior.

## 11. Frontend funcional

La página servida por Nginx usa `/api/identity`, `/api/event` y `/api/sales`. Conserva el JWT de la sesión en `sessionStorage` y lo elimina al salir. La interfaz muestra la gestión según el rol; ocultar un control no concede ni revoca permisos en la API.

**Demostración manual del 09/12/2026:** desde un navegador Windows conectado por túnel SSH al host Ubuntu, el organizador creó *Fiesta de la Cerveza*, configuró 100 entradas `GENERAL` y publicó el evento. Un comprador lo encontró en el catálogo, reservó dos unidades y obtuvo una compra `CONFIRMED` con dos UUID de ticket distintos. La disponibilidad final fue **98/100** y los tickets quedaron visibles en **Mis entradas**.

Sales ofrece consulta por ID, no listado de compras. Por ello el frontend guarda en `localStorage` los IDs conocidos por usuario y recupera el detalle desde la API. Ese historial no se comparte entre navegadores. La demostración manual complementa el smoke y la regresión: verifica lo que ve el usuario.

## 12. Limitaciones y próximas etapas

- **Alcance funcional:** el pago es simulado. `NUMBERED` tiene soporte y pruebas de backend, pero el recorrido gráfico validado es `GENERAL`. No se demostró administración completa desde el navegador.
- **Recuperación:** el smoke no inyectó una caída entre commit y ACK ni ejercitó la cola de mensajes fallidos (DLQ) con un fallo real. Hay pruebas focalizadas; el contador de reintentos es volátil y el reprocesamiento desde DLQ es manual.
- **Reproducción:** Windows fue cliente del túnel, no host Docker validado. Faltan comprobaciones en equipos de compañeros, Windows/WSL 2 y macOS.
- **Próximo hito:** revisar contratos y ADR en grupo, acordar el alcance administrativo y el tratamiento de la DLQ, archivar el change cuando corresponda e integrar por PR. Recomendaciones y operación masiva se especificarán en sus propias etapas.

## 13. Índice de documentación técnica

| Para profundizar en… | Fuente |
|---|---|
| Alternativas, decisiones y límites | [Registro de decisiones arquitectónicas](DECISIONES-consolidado.md) |
| Requisitos y trazabilidad SDD | [Propuesta](openspec/changes/etapa-1-core-ticketera/proposal.md) · [Especificaciones](openspec/changes/etapa-1-core-ticketera/specs/) · [Diseño](openspec/changes/etapa-1-core-ticketera/design.md) · [Tareas](openspec/changes/etapa-1-core-ticketera/tasks.md) |
| Operaciones, permisos y errores | [Reglas contractuales](docs/contracts-etapa-1.md) · OpenAPI: [Identity](docs/api/identity-openapi.yaml), [Event](docs/api/events-openapi.yaml), [Sales](docs/api/sales-openapi.yaml) |
| Mensaje de publicación | [JSON Schema de `event.published.v1`](docs/events/event.published.v1.schema.json) |
| Despliegue, demostración y diagnóstico | [Runbook](integration/etapa-1/README.md) · [Compose integrado](compose.integration.yaml) · [Inspector de aislamiento](integration/etapa-1/inspect_run.py) |
| Evidencias académicas y evolución | [Matriz de cumplimiento](docs/cumplimiento-etapa-1.md) · [Bitácora documental](docs/bitacora-documentacion.md) |
| Revisión e integración continua | [Guía de contribución](CONTRIBUTE.md) · [Workflow de CI](.github/workflows/ci.yml) |
