# Ticketera Virtual · Grupo 3

**Universidad Nacional de La Plata — Tópicos de Ingeniería de Software II.** Trabajo práctico de Pablo César Rodríguez, Walter Figueroa y Mauro Mucci. **Docente responsable:** Dr. Luis Mariano Bibbo. **Año:** 2026.

¿Cómo impedir que dos personas compren la última entrada y, al mismo tiempo, ayudarlas a encontrar un espectáculo sin inventar disponibilidad? La **Etapa I** resuelve la venta con tres servicios y transacciones locales. La **Etapa II** incorpora un cuarto servicio que recomienda y prepara propuestas conversacionales; la decisión de vender sigue en Sales. El proyecto permite evaluar contratos entre dominios, recuperación de fallos y uso de IA tanto en el producto como en su desarrollo.

| Entrega | Resultado comprobado | Frontera de la evidencia |
|---|---|---|
| I · núcleo | Publicación, reserva, compra simulada, replay y tickets con servicios reales en Ubuntu; demo en navegador. | No acredita pagos reales, operación masiva ni todos los fallos del broker. |
| II · IA y rendimiento | Recomendaciones personalizadas sin LLM, chat con Gemini y confirmación humana, historial propio y caché del catálogo. **1677** pruebas locales aprobadas; **1462** en la matriz de CI. | Son alcances superpuestos. La reserva contextual se probó en Docker; falta solicitar **la compra** íntegramente en lenguaje natural en ese entorno. |
| III · escala | Sala de espera, devoluciones y otras funciones de escala quedan como trabajo futuro. | No implementada; no consta una exención formal. |

### Guía de lectura

[1. Arquitectura](#arquitectura) · [2. Tecnología](#tecnologia) · [3. Venta en Etapa I](#venta) · [4. IA, caché y persistencia en Etapa II](#asistente) · [5. Seguridad](#seguridad) · [6. SDD y equipo](#metodo) · [7. Experiencia con agentes](#experiencia) · [8. Entorno y CI](#entorno) · [9. Evidencia](#evidencia) · [10. Benchmark](#rendimiento) · [11. Ejecutar y demostrar](#demostracion) · [12. Conclusiones](#conclusiones) · [Fuentes](#fuentes)

<a id="arquitectura"></a>
## 1. Arquitectura: qué se conserva y qué se incorpora

![Etapa I: web, tres dominios, datos y evento de publicación](docs/diagrams/etapa-i.svg)

La división responde a **quién puede decidir**: Identity autentica, Event publica y Sales asigna las entradas. Para evitar una transacción distribuida, el inventario y la compra pertenecen al mismo dominio. REST permite preguntar por el estado vigente; RabbitMQ comunica un hecho ya persistido. Una notificación atrasada no debe autorizar una venta.

![Arquitectura final de Etapa II: cuatro APIs, datos propios y proveedor opcional](docs/diagrams/etapa-ii.svg)

| Componente | Autoridad, datos y comunicaciones |
|---|---|
| Identity | Usuarios, roles y credenciales en `identity`. Emite JWT y publica claves públicas JWKS. Event y Sales también le solicitan credenciales internas de corta duración. |
| Event | Metadatos, propietario, publicación y Outbox en `events`. Consulta a Sales antes de publicar. Sirve el catálogo; Redis acelera únicamente su listado público anónimo. |
| Sales | Inventario general o numerado, reservas, compras, tickets, Inbox e idempotencia en `sales`. Consulta Event por REST; consume `event.published.v1` en segundo plano. |
| Assistant | Índice vectorial y propuestas privadas en `assistant`. Usa APIs de Event y Sales, no sus tablas. Puede presentar fuentes o interpretar un pedido con Gemini. |
| Web y Nginx | Navegador HTML/JS y proxy de un solo origen. Solo web publica un puerto del host en loopback. Los workers, las bases y los endpoints internos quedan fuera de la interfaz pública. |

**Modelo de datos:** una instancia y una base PostgreSQL compartidas, con esquemas, propietarios y credenciales por dominio y roles de migración separados del runtime. Los dominios intercambian identificadores y mensajes, no joins sobre tablas ajenas. `pgvector` es una extensión de esa instancia; Redis es una caché descartable; RabbitMQ es un broker, no la autoridad del catálogo ni del stock.

<a id="tecnologia"></a>
## 2. Tecnologías y finalidad técnica

| Tecnología | Uso y motivo técnico |
|---|---|
| Python 3.12, FastAPI, Pydantic | Implementar APIs con validación tipada de solicitudes y respuestas, con un entorno común por servicio. |
| PostgreSQL 17, psycopg, SQLAlchemy y Alembic | Transacciones, constraints, locks y migraciones independientes. El índice vectorial y los recibos de Assistant se acceden con psycopg. |
| RabbitMQ 4 y Pika | Separar el commit de publicación de la disponibilidad inmediata del consumidor; entrega al menos una vez. |
| Redis | Evitar releer páginas públicas calientes sin introducir una dependencia de caché para reservar. |
| Sentence Transformers 5.1.2, MiniLM multilingüe y pgvector | Codificar texto en CPU y comparar vectores localmente. No hace falta entrenar un modelo ni mantener otra base de datos. |
| Google Gemini por HTTP | Interpretar lenguaje natural o presentar fuentes recuperadas, con tiempo e información de entrada acotados. |
| Nginx, HTML, CSS y JavaScript | Servir la aplicación y sus APIs desde un origen común, sin compilación de un framework de interfaz. |
| Docker Engine, Compose v2 y Dev Containers | Aislar herramientas y dependencias; definir por separado el escritorio de desarrollo y los procesos de ejecución. |
| Git, GitHub y GitHub Actions | Versionar contratos y cambios, revisar diferencias y repetir verificaciones en runners independientes. |
| OpenAPI 3.1 y JSON Schema | Dar a productores y consumidores una referencia común para REST, mensajes y herramientas. |
| OpenSpec y OpenCode | Versionar los escenarios, diseños y tareas de SDD; trabajar con agentes en incrementos verificables. |
| pytest, Ruff, Node y jsdom | Probar negocio, API y adaptadores; revisar Python y ejercitar el DOM con transporte controlado antes de la demo. |

<a id="venta"></a>
## 3. Etapa I · publicar, reservar y emitir sin duplicados

El visitante puede consultar catálogo y disponibilidad. El registro público da solo `CUSTOMER`. Un organizador autenticado (`EVENT_OWNER`) crea un borrador, configura inventario y pide publicar; también hay operaciones de administración según contrato. Un cliente reserva cupos `GENERAL` o identifica asientos `NUMBERED`. **Consultar stock no lo retiene.**

```mermaid
sequenceDiagram
    actor O as Organizador
    participant E as Event
    participant S as Sales
    participant Q as RabbitMQ
    actor U as Cliente
    O->>E: Publicar borrador propio
    E->>S: Consultar readiness (JWT interno)
    alt Inventario no preparado
        E-->>O: 409, sin publicación
    else Listo
        E->>E: Commit de PUBLISHED y Outbox
        E-->>O: Publicación persistida
        E-->>Q: Worker publica event.published.v1
        Q-->>S: Entrega, posible duplicado
        S->>S: Commit Inbox y proyección; después ACK
    end
    U->>S: Consultar disponibilidad; reservar con clave R
    S->>E: Verificar evento vigente si no es replay
    S->>S: Retener stock y persistir HELD + resultado R
    U->>S: Comprar reserva propia con clave P
    S->>S: Pago simulado y resultado terminal
    S-->>U: Si aprueba, compra y tickets; replay devuelve el mismo resultado
```

| Riesgo | Patrón aplicado y consecuencia observable |
|---|---|
| Perder la notificación después de publicar | **Transactional Outbox:** Event guarda estado y mensaje en una transacción. El worker espera confirmación del broker; puede haber reentrega. **Inbox:** Sales deduplica por `messageId` y no hace retroceder la proyección por una versión antigua. No se garantiza *exactly once*. |
| Sobreventa | Sales actualiza cupo condicionalmente o bloquea las filas de los asientos. La comprobación remota ocurre antes de abrir la transacción de stock. |
| Respuesta perdida o doble clic | Una `Idempotency-Key` se liga a operación, cliente y huella del cuerpo. Repetir un resultado registrado no repite sus efectos; cambiar el cuerpo con la misma clave produce conflicto. |
| Pago rechazado o reserva vencida | Si aprueba, `HELD → CONSUMED` y se emite un ticket por unidad. Si se rechaza, `CANCELLED` libera la selección; el worker de expiración hace `HELD → EXPIRED` una sola vez. No hay pasarela bancaria ni una Saga de pagos distribuida. |
| Dependencias difíciles de probar | Casos de uso, puertos y adaptadores separan reglas, persistencia, mensajería y HTTP. Los dobles permiten cortar una respuesta justo después del commit; una prueba independiente comprueba el recorrido con infraestructura real. |

La integración reveló fallos que los mocks no podían detectar, entre ellos permisos en PG17 y la representación de la red nula de `prepare` en Docker. Se ajustó el inspector para aceptar solo las representaciones válidas sin debilitar la guarda. En la demo real se publicó *Fiesta de la Cerveza* con 100 cupos, se compraron dos y quedaron 98; el smoke comprobó deduplicación y replay. El recorrido gráfico fue `GENERAL`: las pruebas de asientos en el backend no certifican un mapa de butacas ni capacidad bajo carga.

<a id="asistente"></a>
## 4. Etapa II · descubrimiento, conversación y rendimiento

| Bloque | Desarrollo e integración |
|---|---|
| A · Assistant | API, sincronización de catálogo público, encoder e índice, ranking y presentación opcional. Luego se integraron RAG, modos del proveedor y comprensión de intenciones. |
| B · Event | Caché Redis del listado anónimo, invalidación y benchmark reproducible (sección 10). |
| C · Sales, herramientas y web | Historial paginado del titular, siete herramientas tipadas, borradores y confirmaciones independientes, tarjetas y pestañas. Sustituye el índice local de compras conocido solo por el navegador de Etapa I. |

### Buscar por significado no requiere generar texto

![Recuperación, ranking personalizado y dos salidas con y sin Gemini](docs/diagrams/recuperacion.svg)

Un **embedding** representa el significado aproximado de un texto por una lista de números. Un worker obtiene las páginas públicas de Event al arrancar y periódicamente (300 s por defecto). Construye texto con título, descripción, recinto, ciudad y fecha; `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, con revisión fijada y pesos precargados, produce **384 dimensiones** en CPU. Un hash permite reutilizar vectores sin recálculo. El barrido completo se publica de forma atómica: el fallo de una página no borra ausentes. El índice es eventualmente consistente.

El **buscador semántico** compara el vector de la consulta con candidatos por similitud coseno en pgvector. El **recomendador personalizado** combina esa señal (peso base 0,50) con preferencias declaradas (0,25) y afinidad con los eventos de hasta 20 compras propias (0,25). Renormaliza sobre las señales presentes, desempata por identificador, verifica los candidatos en el detalle público y descarta los pasados o no verificables. Devuelve títulos, motivos y señales aun sin Gemini. En la demo, distintos historiales alteraron el orden; también se observó que una compra anterior podía pesar demasiado frente al interés explícito del turno.

El **chat RAG** (*retrieval-augmented generation*) usa esas fuentes antes de generar: para una recomendación envía como máximo tres títulos públicos acotados y sus referencias, comprueba vocabulario y citas de la respuesta y forma las tarjetas en el servidor. Una cita inventada, timeout o cuota agotada da una plantilla con fuentes verificadas o un aviso de indisponibilidad. No se infieren precios ni stock de un embedding.

### Pedir no equivale a confirmar

```mermaid
flowchart TD
    M[Mensaje de cliente autenticado] --> R{Ruta del turno}
    R -->|Comando local| V[Registro cerrado]
    R -->|Pedido natural| G[Gemini propone intención estructurada]
    R -->|Consulta general| Q[Recuperar fuentes y presentar RAG]
    G --> L[Validar forma y resolver en el servidor]
    L -->|Ambigüedad| A[Pedir aclaración]
    L -->|Selección verificada| V
    G -->|Fallo| D[Modo degradado y comandos locales]
    V --> C[Consulta o propuesta sin escritura en Sales]
    C --> H[Persona revisa y confirma reserva]
    H --> S[Sales decide y emite recibo de reserva]
    S --> P[Propuesta distinta de compra]
    P --> K[Segunda confirmación humana]
    K --> T[Sales decide compra y emisión]
```

El registro permite `list_events`, `get_event`, `get_availability`, `get_my_history`, `get_recommendations`, `prepare_reservation` y `prepare_purchase`. La web conserva en memoria el foco público de un evento para «ese evento» y lo limpia al cambiar de sesión. Un foco recibido se revalida, no autentica. El servidor contrasta cantidades con el mensaje, distingue coincidencia exacta normalizada de parcial única, consulta stock y pide aclaración si hay varias zonas o reservas propias elegibles. En zona numerada exige asientos. No adivina una butaca ni compra automáticamente la última reserva.

Para interpretar intenciones, Gemini recibe una proyección acotada del turno, con referencias en lugar de texto libre privado. No recibe JWT, recibos ni historial. Hay **a lo sumo una llamada por turno**; los comandos existentes no necesitan proveedor. Solo una petición autenticada a la ruta de confirmación puede enviar el cuerpo y clave persistidos a Sales. Ante resultado desconocido se recupera **la misma** operación. La propuesta distingue «Compra simulada · precio no informado» de importe cero.

### Caché descartable y persistencia del entorno

```mermaid
flowchart LR
    P[Listado público anónimo] --> C{Página y generación en Redis}
    C -->|Hit| R[Responder página]
    C -->|Miss| DB[(PostgreSQL events)]
    C -->|Redis caído| DB
    DB --> R
    DB -->|Si Redis disponible| F[Guardar página con TTL 30 s]
    W[Commit que cambia catálogo] --> I[Invalidar mediante nueva generación]
```

Una lectura concurrente no puede repoblar la generación nueva con resultados antiguos. `mine=true`, peticiones con sesión, detalle, fallos e inventario quedan fuera de esta caché. Durante una caída real de Redis se obtuvo desde PostgreSQL el mismo catálogo y se recuperaron los hits al restablecerlo.

```mermaid
flowchart LR
    IMG[Imágenes de aplicación] --> APP[APIs y workers recreables]
    APP --> PG[PostgreSQL] --> V[(Volumen pgdata)]
    APP --> MQ[RabbitMQ] --> B[(Volumen del broker)]
    IS[(identity_seed)] --> TMP[Material Identity en tmpfs al reanudar]
    VA[Configuración privada del host] --> RUN[Configuración efímera de corrida]
```

El primer entorno integrado usaba `tmpfs`: tras un reinicio no bastaba conservar los objetos Docker para recuperar los datos. En el **modo persistente** los volúmenes locales sobreviven a recrear los contenedores de aplicación; Identity recupera su material desde el seed y Redis se puede descartar. Las compras sobrevivieron a redespliegues. Esto no equivale a un respaldo externo ni a haber verificado una recuperación completa tras reiniciar Ubuntu.

<a id="seguridad"></a>
## 5. Seguridad: cada frontera tiene una comprobación distinta

| Frontera | Control |
|---|---|
| Usuario → API | Registro solo `CUSTOMER`; contraseñas con hash; JWT RS256 de usuario, audiencia `ticketera-api`. Cada servicio comprueba firma con JWKS, emisor, expiración, rol y propiedad. Ocultar botones no autoriza. |
| Event ↔ Sales | Credenciales distintas para obtener de Identity JWT `ticketera-internal`, TTL corto y rol `SERVICE`. El receptor exige el `sub` permitido; caché de token y renovación compartida (*single-flight*) evitan emisiones concurrentes. HTTP local es una excepción del entorno aislado, no evidencia de TLS productivo. |
| Datos y secretos | Mínimo privilegio para migradores y runtime; solo Identity firma. Claves, DSN y entorno de corrida fuera de Git. El proxy bloquea rutas internas; logs con correlación, estado y duración sin cuerpos privados. |
| Compra y asistente | Sales filtra por sujeto **antes** de paginar el historial; el cliente no elige otra identidad. Borradores ligados al titular, revalidación al primer envío y clave idempotente durable. Generación y confirmación son capacidades separadas. |

<a id="metodo"></a>
## 6. SDD, contratos y organización del equipo

```mermaid
flowchart LR
    E[Explorar] --> P[Propuesta] --> S[Escenarios y contratos] --> D[Diseño] --> T[Tareas]
    T --> A[Implementación asistida en OpenCode] --> V[Validar contra escenarios] --> I[Integrar]
    V -->|Discrepancia| S
    I -.->|Tras revisión y aprobación| F[Archivar el change]
```

El valor de **Spec-Driven Development** fue dar a los integrantes un resultado observable antes de construir cada pieza. Por ejemplo, publicar sin inventario debía conservar `DRAFT`; se pudo probar con Sales simulado y luego reemplazar el doble por HTTP real. Una respuesta real de catálogo con `address: null` que los fixtures no representaban motivó corregir contrato, proyección y regresión (`851f51e`). La validación estructural de una spec por sí sola no habría detectado el problema.

En I, las ramas de Identity (Walter), Event (Pablo) y Sales (Mauro) permitieron trabajar por dominio. Para II, con la base común `test` en `42bf450`, se delimitaron A/B/C por interfaces: A aporta ranking, B conserva el contrato público, C conecta historial, herramientas y UI. El plan contemplaba PR revisados por bloque. El historial efectivo muestra merges en `integration/etapa-2` (`45b4248`, `4db00b3`, `1940dba`); eso prueba integración, no la revisión formal individual hacia `test`. Los dos changes raíz siguen activos. El archivado formal es el último paso, no una operación ya ejecutada.

<a id="experiencia"></a>
## 7. Lo aprendido al desarrollar con agentes de IA

En la primera entrega, los componentes avanzaron a ritmos diferentes. Aun con APIs implementadas, unir autenticación interna, publicación y venta requería que varios servicios y credenciales estuvieran disponibles al mismo tiempo. La continuidad del trabajo y el tiempo de integración afectaron el plazo previsto. El equipo identificó la necesidad de seguir **el recorrido entre servicios**, además del progreso individual. No hay una causa única atribuible a una herramienta o a una persona.

En II, las cuotas de los planes gratuitos y la espera hasta su renovación interrumpieron sesiones de desarrollo. Con A y B esperando interfaces de C, el equipo acordó avanzar también desde otra rama para conservar una versión integrable antes de la entrega. `feature/assistant-tools-ui-c` llegó a `246978f` y se integró en `1940dba`; sobre esa base pudieron probarse A+B+C y después el chat RAG con Gemini. En paralelo, el responsable original continuó su aporte en `feature/assistant-tools-ui` (`3e77c87`), que permanece disponible.

Las dos ramas descienden de `42bf450`. La comparación preliminar muestra diferencias en la separación de preparación y persistencia de acciones, la revisión de migración frente a una plantilla, el registro de herramientas, el historial en Sales y la organización del JavaScript. **Misma especificación no significa cambios intercambiables**: cambiar una migración o el almacenamiento de un recibo puede invalidar supuestos del frontend o del replay. Por acuerdo entre los integrantes involucrados se conservó la variante ya integrada: existían evidencias del recorrido y sustituirla requería otra integración. No es una calificación de la otra contribución ni una demostración de equivalencia. Variaron modelos, sesiones, contextos y decisiones humanas; no se aisló el efecto del modelo.

Para otro proyecto proponemos hitos cortos de integración, un responsable de continuidad por interfaz y avisos ante bloqueo de cuota antes de duplicar trabajo. A los escenarios funcionales conviene agregar decisiones sobre migraciones, persistencia y dobles compartidos. Una línea futura sería comparar implementaciones desde la misma spec bajo condiciones controladas, midiendo cumplimiento, mantenibilidad, rendimiento, cobertura y costo de integración. **Ese experimento no se realizó.** [Análisis completo, ramas y evidencia técnica](DECISIONES-consolidado.md#bloque-c).

<a id="entorno"></a>
## 8. Desarrollo, publicación, CI y despliegue manual

```mermaid
flowchart TD
    H[Ubuntu: /home/pablo/ticketera] ===|Bind mount: mismos archivos| DEV[Dev Container: /workspace · OpenCode y Git]
    DEV -->|Commit y push autorizados| GH[GitHub]
    GH -->|Push o PR| CI[Runner independiente por servicio]
    CI --> DEPS[Python y dependencias; PG para Event y Sales; Redis para Event] --> CHECK[Ruff y pytest → resultado CI]
    H -->|Operador ejecuta scripts| BUILD[Build de imágenes locales] --> RUN[Recrear contenedores] --> HEALTH[Check y demo en Ubuntu]
```

En el servidor utilizado, `/workspace` y `/home/pablo/ticketera` eran dos vistas del **mismo repositorio físico**. Una edición ya era visible en Ubuntu: no hacía falta `git pull` para traerla desde el Dev Container. El commit registra una versión; el push la publica. Ninguno actualiza los procesos en ejecución. Actions prepara otros entornos en GitHub para verificar el código. Construir imágenes, recrear contenedores y comprobarlos fue una acción manual en Ubuntu; no existe despliegue continuo desde CI.

<a id="evidencia"></a>
## 9. Resultados: qué se midió y con qué alcance

![Evolución local y alcance remoto en pruebas aprobadas](docs/diagrams/resultados.svg)

Los cortes locales **1224 → 1365 → 1440 → 1677** corresponden a alcances diferentes. Los primeros son sumas de suites individuales (889+114+221 y 928+149+288, documentadas en `c3e98b2`); 1440 corresponde al cierre de I (`180c2e7`); 1677 incorpora Assistant, web y configuración. Hubo también un corte intermedio de 1388 tras ampliar Event. La diferencia entre extremos es **453 casos, aproximadamente 37 % más**: no es una medición de cobertura de código.

| Componente | Local final (`3d31f06`) | CI #26 (`532a945`) | Qué respalda la corrida local |
|---|---:|---:|---|
| Identity | 931 | 931 | Criptografía y TestClient; persistencia con dobles en la suite ordinaria, no B6 real. |
| Event | 195 | 195 | PostgreSQL, migraciones y Redis reales; pares y broker controlados. |
| Sales | 336 | 336 | PG, locks y concurrencia reales; pares controlados, pago simulado. |
| Assistant | 150 | — | PG17/pgvector, MiniLM CPU y Sales por HTTP en C3; Gemini y otros orígenes controlados. |
| Frontend | 10 | — | jsdom y `fetch` simulado. |
| Configuración y persistencia | 55 | — | Inspecciones con fixtures; no arrancan contenedores. |
| **Aprobadas** | **1677** | **1462** | **Cero fallos y cero omisiones** en ambos alcances. No sumar columnas. |

La [CI #26, run 49202064219](https://github.com/pcrodriguez84/ticketera-virtual/actions/runs/49202064219) finalizó con éxito en **65 s** en `integration/etapa-2`. Los metadatos públicos identifican rama, commit y tres jobs verdes; los conteos remotos son los comunicados por el equipo. En el run anterior Event tuvo 186 aprobadas y 9 omitidas: faltaba `redis-server`. El workflow rechazó correctamente los skips. Se instaló Redis solo en ese job (las pruebas conservan sockets aislados) y se corrigió el formato de dos tests de Identity. El tiempo del workflow no es latencia de la aplicación.

**Evidencia desplegada, distinta de CI.** En Ubuntu `bash integration/etapa-2/run.sh check` devolvió `PASS nginx, migration, health and Assistant route boundaries` con Gemini `gemini-3.1-flash-lite` y timeout de **8 s**, según la comprobación del equipo. Acredita arranque, migración, salud y fronteras de rutas, no una venta ni disponibilidad permanente del modelo. En otras verificaciones reales hubo disponibilidad por nombre, reserva contextual de dos entradas, compra por propuesta y confirmación humana, historial y persistencia entre redespliegues. Con `gemini-3.5-flash-lite` se observaron `timeout` y `provider_error`; con 3.1 una consulta funcionó y la siguiente reserva entró en modo degradado. **Ese último intento no cuenta como reserva exitosa.**

Como medición exploratoria previa de RAG, el buscador tardó 1518 ms sin llamar al LLM y el chat 2536 ms con una llamada y tres citas verificadas; sin proveedor hubo tres fuentes y aviso de degradación. El historial cambió entre corridas: no es una comparación controlada ni el benchmark de Redis.

<a id="rendimiento"></a>
## 10. Rendimiento · ¿cuándo ayuda Redis?

![p95 y throughput por modo en el benchmark B4](docs/diagrams/cache-b4.svg)

Se aislaron las lecturas repetidas de catálogo: **3000 eventos, 150 páginas de 20, concurrencia 8, tres corridas de 150 solicitudes por modo**, TTL 30 s. En frío cada página se pide una vez tras vaciar el namespace de prueba; en caliente se precargan las mismas páginas. Conexiones y precarga no se cronometran. Entorno del experimento: Linux, 2 CPU, 5,79 GiB, PG 16.2 y Redis 6.2.14; no es el despliegue completo de demostración.

| Modo (450 solicitudes cada uno) | p95 agrupado (ms) | Mediana de los tres p95 (ms) | Mediana de throughput (req/s) | HIT / MISS | Consultas al origen |
|---|---:|---:|---:|---:|---:|
| Deshabilitada | 260,19 | 175,45 | 66,39 | no aplica | 450 |
| Fría | 250,51 | 266,90 | 50,58 | 0 / 450 | 450 |
| Caliente | 65,17 | 49,17 | 227,02 | 450 / 0 | 0 |

La hipótesis era reducir un 20 % la **mediana del p95** caliente frente al modo deshabilitado. El resultado fue `100 × (1 − 49,17 / 175,45) = 71,98 %`, sin errores en los tres modos. En frío el p95 mediano **empeoró** un 52,12 %: consultar y llenar la caché no evita el acceso al origen. El p95 de juntar 450 muestras es otro estadístico; no se usó para esa conclusión. Este ensayo local no predice la mezcla de tráfico ni la capacidad de producción. [Informe por corrida](docs/benchmarks/catalog-cache-b4.md) · [Muestras originales](docs/benchmarks/catalog-cache-b4.json).

<a id="demostracion"></a>
## 11. Reproducir y demostrar

**Instalación nueva, host Ubuntu autorizado:** Git, Docker Engine con BuildKit, Compose v2, Bash, Python 3, OpenSSL, curl, red en la construcción y espacio para el encoder. Usar un puerto loopback libre. El runner crea configuración y secretos por corrida; no copiar `.env` ni imprimir el entorno. Desde una copia nueva:

```bash
git clone --branch integration/etapa-2 https://github.com/pcrodriguez84/ticketera-virtual.git
cd ticketera-virtual
export WEB_PORT=8082
bash integration/etapa-2/run.sh prepare
bash integration/etapa-2/run.sh validate
bash integration/etapa-2/run.sh build
bash integration/etapa-2/run.sh up
bash integration/etapa-2/run.sh check
bash integration/etapa-2/run.sh demo
```

Avanzar solo tras el éxito de cada paso. `build` precarga el modelo; `up` inspecciona, aprovisiona y migra; `demo` publica o reutiliza el catálogo de 15 eventos. Abrir `http://127.0.0.1:8082/` (desde otra máquina: túnel `ssh -N -L 8082:127.0.0.1:8082 usuario@host-ubuntu`). Para reproducir **solo I** en una corrida separada: `WEB_PORT=8081`, `bash integration/etapa-1/run.sh` con `prepare`, `validate`, `up` y `smoke`, en ese orden. [Guía I](integration/etapa-1/README.md) · [Guía II](integration/etapa-2/README.md).

1. Registrar un cliente. Para mostrar publicación, usar una cuenta de prueba separada con rol de organizador (acción `organizer` del runbook); configurar inventario y publicar. No otorgar roles desde el registro público.
2. En **Buscador semántico**, pedir música o deporte y variar las preferencias; observar motivos y señales. El catálogo recién publicado puede esperar al siguiente barrido. El historial vacío no es un fallo.
3. Para Gemini en la corrida activa autorizada de 8082, seguir `a8-build` y `a8-enable` del runner II: la clave se introduce sin eco y se monta solo en Assistant. `ASSISTANT_LLM_MODEL` y `ASSISTANT_LLM_TIMEOUT_SECONDS` son configurables desde Compose. Con `a8-disable` se puede mostrar el fallback sin proveedor.
4. En **Chatbot IA**, preguntar «¿Hay entradas para Rock bajo las estrellas?» y «Quiero reservar dos entradas para ese evento». Si hay varias zonas, precisar la selección. Revisar la tarjeta; descartar no retiene stock. Solo con stock de prueba autorizado, confirmar la reserva, pedir propuesta de compra y confirmar por separado. **Mis entradas** muestra las compras del titular; iniciar otra sesión no debe mostrar las ajenas. El comando estructurado sigue siendo una alternativa si falla Gemini.

**Datos que deben sobrevivir.** El arranque nuevo anterior es el flujo efímero. Para una corrida persistente nueva se requiere una base de imágenes locales reutilizables y `ETAPA2_REUSE_RUN_ID`: seguir `prepare`, `persist-images`, `up` y `persist-check` de la [guía de persistencia](integration/etapa-2/README.md#persistencia-entre-reinicios-del-host-a82). Para una **corrida persistente existente**, no repetir `prepare`, migraciones ni `demo`: detener con `persist-stop` y reanudar con `persist-resume` del runner II; tras reinicio indicar `ETAPA2_RUN_ID` y reingresar la clave Gemini si se perdió el tmpfs. **No usar `down` para conservar datos.**

<a id="conclusiones"></a>
## 12. Conclusiones, límites y continuidad

Las fronteras más importantes fueron verificables: una publicación duplicada no duplica stock, una compra repetida no duplica tickets y una sugerencia del modelo no da permiso para vender. Los contratos permitieron paralelismo; los ensayos con infraestructura real detectaron incompatibilidades de entorno y de campos nulos que la simulación no había revelado. La recuperación de la configuración y la persistencia de datos resultaron problemas distintos: arreglar uno no reconstruye el otro.

Quedan abiertos la ratificación formal entre productores y consumidores y los PR por bloque de II, la caída independiente de Sales en el entorno integrado, la prueba específica de DLQ real, la reproducción por compañeros y TLS fuera de la demo. La validación de salud final no sustituye esos escenarios. La compra **solicitada** enteramente por lenguaje natural es parcial aunque la compra estructurada con confirmación esté demostrada. Ningún porcentaje de casillas representa por sí solo la calidad del sistema.

Como trabajo futuro: estabilizar el proveedor externo; explorar **A10** como trazabilidad visual del procesamiento del chat; ampliar CI a Assistant, frontend y configuración; evaluar despliegue automatizado con controles de datos; abordar los requisitos de III y comparar modelos bajo condiciones equivalentes. Ninguno de estos puntos se contabiliza como entregado.

<a id="fuentes"></a>
## Documentación para profundizar y verificar

| Pregunta | Fuentes versionadas |
|---|---|
| ¿Por qué estas decisiones y cómo se trabajó? | [ADR y coordinación](DECISIONES-consolidado.md) · [Contribuir](CONTRIBUTE.md) · [Inventario documental](docs/bitacora-documentacion.md#inventario) |
| ¿Qué se especificó y qué queda abierto? | [Change I](openspec/changes/archive/2026-12-14-etapa-1-core-ticketera/) · [Tareas I](openspec/changes/archive/2026-12-14-etapa-1-core-ticketera/tasks.md) · [Change II](openspec/changes/archive/2026-12-14-etapa-2-ia-cache/) · [Tareas II](openspec/changes/archive/2026-12-14-etapa-2-ia-cache/tasks.md) |
| ¿Qué interfaces unen los dominios? | [Reglas internas](docs/contracts-etapa-1.md) · [Identity](docs/api/identity-openapi.yaml), [Event](docs/api/events-openapi.yaml), [Sales](docs/api/sales-openapi.yaml), [Assistant](docs/api/assistant-openapi.yaml) · [Herramientas y fixtures](docs/api/assistant-tools/README.md) · [Evento AMQP](docs/events/event.published.v1.schema.json) |
| ¿Cómo operar y reproducir? | [Identity](services/identity-service/README.md) · [Integración de Event](services/event-service/integration/README.md) · [Sales e identidad interna](services/sales-service/docs/p3-autenticacion-interna.md) · [Assistant](services/assistant-service/README.md) · [Runbook I](integration/etapa-1/README.md) · [Runbook II](integration/etapa-2/README.md) |
| ¿Qué evidencia respalda los resultados? | [Matriz de I](docs/cumplimiento-etapa-1.md) · [Integración y regresión II](docs/bitacora-integracion-etapa-2.md) · Bitácoras [A](docs/bitacora-bloque-a.md), [B](docs/bitacora-bloque-b.md), [C](docs/bitacora-bloque-c.md) · [Benchmark B4](docs/benchmarks/catalog-cache-b4.md) · [Workflow](.github/workflows/ci.yml) · [Figuras SVG editables](docs/diagrams/) |
