# Arranque de Etapa II en Ubuntu

Desde la raíz de una copia de trabajo que **contenga los cambios de I1–I3**, en el host Ubuntu autorizado. Requiere Docker Engine con BuildKit y Compose v2, Bash, Python 3, OpenSSL, curl y espacio para la imagen del encoder CPU. La preparación de imágenes necesita red. Usar un puerto loopback libre (ejemplo: `8082`). No se necesita una base existente ni copiar un `.env`.

```bash
export WEB_PORT=8082
bash integration/etapa-2/run.sh prepare
bash integration/etapa-2/run.sh validate
bash integration/etapa-2/run.sh build
```

Continuar solo si cada paso terminó con código 0. `prepare` crea un proyecto nuevo `etapa2-<id>` y un archivo privado en `/dev/shm/ticketera-etapa2-<uid>`; si ya existe una corrida, se detiene. No imprimir ni compartir `run.env`. `validate` comprueba el modelo Compose sin mostrar credenciales. `build` descarga las imágenes y el snapshot de revisión fija **antes de la demo**. La última prueba de construcción de Assistant carga el encoder con el usuario de ejecución sin red y exige un vector de 384 dimensiones.

```bash
bash integration/etapa-2/run.sh up
bash integration/etapa-2/run.sh logs
bash integration/etapa-2/run.sh check
```

`up` no construye ni descarga imágenes. Inspecciona contenedores, redes internas, publicación loopback y volúmenes tmpfs antes de iniciar los jobs. Aprovisiona la base nueva y aplica las migraciones con cada rol migrador. La API Assistant espera a `assistant-migrate` y recibe solo su DSN de runtime. Redis está en una red interna exclusiva con Event, que puede consultar PostgreSQL si Redis cae. Los datos de la corrida son efímeros, como en Etapa I.

`logs` muestra estado y diagnósticos filtrados. `check` prueba la configuración de Nginx, el término correcto de la migración y los healthchecks de PostgreSQL, Redis y Assistant. A través del puerto publicado espera 401 en recomendaciones y chat sin JWT, y 404 para internos. No consume stock ni crea usuarios.

Abrir `http://127.0.0.1:8082/`. Con una sesión `CUSTOMER`, **Buscador semántico** acepta preferencias y muestra motivos y señales del ranking; **Chatbot IA** usa RAG, interpreta pedidos naturales de disponibilidad, reserva y compra mediante tarjetas, y ofrece confirmación humana separada para cada propuesta. Los comandos estructurados permanecen como fallback y el foco «ese evento» dura solo la sesión de la pestaña. **Mis entradas** consulta el historial propio en Sales. Un evento recién publicado puede tardar hasta el siguiente barrido (intervalo predeterminado: 300 s).

**Elegir el modo antes de preparar:** los comandos de arriba crean una corrida **efímera nueva**. Para usar volúmenes locales persistentes por primera vez o reanudar una corrida existente, usar la [sección A8.2](#persistencia-entre-reinicios-del-host-a82); no recrear el proyecto existente como si fuera nuevo. El control final reportado en Ubuntu fue `PASS nginx, migration, health and Assistant route boundaries`, con `gemini-3.1-flash-lite` y 8 s de timeout. La evidencia funcional se registra por separado en la [bitácora](../../docs/bitacora-integracion-etapa-2.md).

## Catálogo demo y validación I4

Con la corrida levantada:

```bash
bash integration/etapa-2/run.sh demo
bash integration/etapa-2/run.sh i4
bash integration/etapa-2/run.sh i4-cache
```

`demo` crea por API el dueño de eventos `i4-<id>@example.com` (contraseña efímera en `/dev/shm/ticketera-etapa2-<uid>/i4-owner.secret`), publica los 15 eventos de `catalogo.json` con zona `GA` de 180 lugares y espera la sincronización del índice semántico. Es idempotente por título: volver a ejecutarlo reutiliza eventos e inventario.

`i4` recorre todo el negocio por Nginx con cuentas `CUSTOMER` descartables: seis consultas semánticas, control de preferencias explícitas, dos historiales contrastantes (música clásica/acústica contra fútbol/básquet), reserva→compra→replay idempotente→ticket→detalle, y aislamiento de historiales. No reutiliza ni modifica la cuenta del usuario.

`i4-cache` verifica TTL y hits de Redis, detiene Redis para comprobar que el catálogo sigue idéntico desde PostgreSQL y lo vuelve a iniciar; si la recuperación falla, `run.sh i4-redis-start` la completa. `down` elimina también `i4-owner.secret` e `i4-events.json`.

## Pruebas manuales

1. Iniciar sesión con un `CUSTOMER` propio; buscar recomendaciones sin preferencias y con dos preferencias opuestas (por ejemplo, música de cámara y fútbol): el orden debe cambiar.
2. Comprar una entrada del catálogo de Etapa I y repetir la búsqueda neutral: el historial debe aparecer en `signals` y favorecer eventos parecidos; **Mis entradas** debe listar la compra.
3. Con una segunda cuenta `CUSTOMER` sin compras, confirmar que sus recomendaciones e historial son independientes.
4. `run.sh check` verifica las fronteras HTTP desde el puerto publicado.

## Actualización A8 sobre el despliegue activo

Desde una terminal **del host Ubuntu**, con los cambios locales A6–A8 visibles en `/home/pablo/ticketera`, el proyecto I4 activo en 8082 y su imagen Assistant local. Ejecutar cada línea solo si la anterior terminó correctamente. No usar los comandos de inicialización de una corrida nueva. No activar `set -x` ni compartir `run.env`, `docker inspect`, `compose config` expandido o capturas con tokens.

```bash
cd /home/pablo/ticketera
bash integration/etapa-2/run.sh a8-build
bash integration/etapa-2/run.sh a8-enable
bash integration/etapa-2/run.sh check
bash integration/etapa-2/run.sh a8-compare gemini
```

`a8-build` valida ambos modelos Compose en silencio, construye una capa de aplicación sobre la imagen I4 específica del proyecto (sin descargar el encoder ni reinstalar paquetes) y actualiza la imagen web. `a8-enable` pide la clave en una terminal sin eco. Se guarda fuera del repo en tmpfs privado de la corrida (directorio 0700, archivo legible por el UID 65534 dentro del montaje), solo en Assistant. El overlay añade una red bridge de salida exclusiva de Assistant; mantiene la red interna, los puertos y las redes de BD. La bridge permite salida, no constituye un filtro de destinos: el adaptador fija el origen HTTPS de Gemini. Se recrea **solo Assistant y luego web** para que Nginx resuelva la nueva IP. Este paso también sirve para rotar la clave. No se arranca ningún job ni se aplican migraciones.

`a8-compare` pide las credenciales de una cuenta CUSTOMER **ficticia ya existente**; usar la misma cuenta en ambas corridas. Con el catálogo de demostración vigente, realiza una pareja secuencial de consultas con el mismo texto público y sin preferencias explícitas (se mantiene el historial propio). Mide el tiempo completo por Nginx, IDs recuperados, señales y citas. Lee solo métricas correlacionadas del adaptador y muestra intentos, latencia y tokens entrada/salida/total; también verifica falta de evidencia e historial sin imprimir datos privados. Por corrida: como máximo un intento Gemini. Guardar las dos líneas JSON de resultados, anotar versión, estado del catálogo y si el índice estaba caliente. Es una comparación exploratoria, no un benchmark. Una cuota agotada, falta de red o timeout **no** validan generación real.

**Recorrido manual en `http://127.0.0.1:8082/`:**

1. Iniciar sesión con el cliente ficticio A, buscar música clásica, agregar una preferencia y revisar el orden y los motivos de la API. Pasar al chat y hacer la misma consulta. Verificar fuentes; alternar y comprobar que ambas vistas conservan sus resultados. Probar `Busco "Título ficticio ausente A8-2319"`.
2. Con el ID público obtenido consultar `evento <UUID>`, `disponibilidad <UUID>` y `mis compras`. Revisar el historial propio sin copiarlo en la evidencia.
3. Para un evento de prueba autorizado, `reservar <UUID> zona GA cantidad 1`. Comprobar que aparece un borrador y aún no una reserva. Descartar para no alterar stock. **Solo si se autoriza consumir esa entrada de prueba**, repetir, pulsar *Confirmar reserva* y comprobar el recibo. Solicitar la propuesta de compra y revisarla: comprar requiere un segundo clic independiente; cotejar el resultado con *Mis entradas*. La sonda de comparación nunca confirma.
4. Salir e iniciar sesión como otro cliente ficticio B. No deben quedar mensajes ni tarjetas de A; `mis compras` y *Mis entradas* deben pertenecer a B. No registrar identificadores de clientes, tickets, compras ni cuerpos privados.
5. Probar el modo desconectado, sin secreto ni salida externa de Assistant:

```bash
bash integration/etapa-2/run.sh a8-disable
bash integration/etapa-2/run.sh a8-compare disabled
```

El buscador debe devolver resultados; el chat debe etiquetar el fallback con fuentes verificadas. `a8-disable` desmonta y elimina el archivo secreto del host tras la recreación. Para dejar habilitado Gemini después de la prueba, volver a ejecutar `bash integration/etapa-2/run.sh a8-enable`. Si falla una actualización, conservar el proyecto: se puede repetir `a8-disable` para recuperar las dos vistas sin proveedor.

**Resultados verificados en el host Ubuntu (evidencia del usuario).** Con `gemini-3.5-flash-lite`, el buscador midió **1518 ms y cero llamadas LLM**; el chat **2536 ms y una llamada**, adaptador **2315,57 ms** y **178/129/307 tokens** entrada/salida/total; recuperó **3 eventos**, verificó **3 citas** y no emitió advertencias. Deshabilitado: buscador **697 ms**, chat **200 ms**, cero llamadas, **3 eventos/3 citas** y `LLM_UNAVAILABLE`. Las mediciones son exploratorias y el historial de compras varió entre corridas; no son un benchmark. La comparación manual de ambas pestañas con la misma consulta dio resultados idénticos. Se validaron la reserva de dos entradas para «Rock bajo las estrellas» (zona GA) mediante propuesta y confirmación humana, la recuperación de la reserva tras reingresar, una compra independiente `CONFIRMED` con emisión de dos entradas y la personalización por historial. Límites: las operaciones transaccionales requieren comandos estructurados con UUID y código de zona; el historial conversacional no se conserva al cerrar sesión; hubo un cierre y nuevo inicio de sesión durante la prueba con causa no confirmada.

## Cierre documental A9 — evidencia real y pendientes

Commits incorporados: `b171b92` (intenciones naturales y contexto), `851f51e` (nulabilidad del catálogo) y `923fd92` (modelo y timeout configurables mediante Compose).

La validación real del usuario comprobó disponibilidad en lenguaje natural, reserva de dos entradas mediante contexto conversacional, compra con propuesta y confirmación humana, consulta del historial de compras/entradas y persistencia de compras entre redespliegues. Las confirmaciones humanas independientes se mantuvieron.

`gemini-3.5-flash-lite` presentó fallas intermitentes `timeout` y `provider_error`. Se configuró `gemini-3.1-flash-lite` manteniendo 8 s de timeout: la disponibilidad fue exitosa y la siguiente solicitud de reserva activó el modo degradado. El fallback funcionó ante la indisponibilidad del proveedor. La estabilización externa queda diferida como mejora posterior al cierre de la entrega.

**A9.4 queda parcialmente validada y sin marcar.** La regresión final local pasó (1677 pruebas); falta la compra solicitada íntegramente en lenguaje natural en el entorno desplegado. No se inicia A10. Ver la [bitácora](../../docs/bitacora-integracion-etapa-2.md).

## Recuperación de configuración tras reiniciar el host (A8.1)

**Incidente.** Un reinicio de Ubuntu borró `/dev/shm/ticketera-etapa2-<uid>`, donde vivían `run.env` y la marca `owned`. El proyecto Docker siguió detenido con sus contenedores, redes e imágenes, pero `run.sh` ya no tenía configuración que cargar.

**Hallazgo crítico (no resuelto por la recuperación).** Según `compose.integration.yaml`, `PGDATA` y los volúmenes de Identity `admin`, `application`, `testing` y `keys` son `tmpfs`; RabbitMQ también usa `tmpfs`. Los objetos de volumen que sobreviven no conservan datos. Tras el apagado se perdió PostgreSQL (esquemas, datos y claves de Identity), RabbitMQ y los datos de demostración. **La corrida existente no se puede reanudar con datos intactos.** No ejecutar `a8-enable`, `check`, `demo`, `i4` ni `smoke` contra ese proyecto: produciría un entorno sin esquemas ni catálogo.

**Diagnóstico de solo lectura.** Mientras los contenedores detenidos sigan existiendo:

```bash
bash integration/etapa-2/check-recovery.sh etapa2-<id>
```

El script no imprime `Config.Env`. Si detecta que `PGDATA` y los cuatro volúmenes de Identity son `tmpfs`, termina con código 3 e indica que la reanudación está bloqueada. Cualquier estado distinto termina con código 2 para revisión manual.

**Respaldo persistente.** `run.sh prepare` guarda `run.env` en `~/.ticketera-config/<stage>/<run>/` (fuera del repo, directorios 0700 y archivos 0600); `up` agrega la marca `owned`, y `down` ejecuta `forget`. El vault contiene secretos: no copiarlo, imprimirlo ni versionarlo.

**Reconstrucción de configuración (solo configuración, no datos).** Con los contenedores detenidos todavía presentes:

```bash
cd /home/pablo/ticketera
python3 integration/etapa-1/config-vault.py recover etapa2 <id>
python3 integration/etapa-1/config-vault.py restore etapa2 <id>
bash integration/etapa-2/run.sh a8-build
```

`recover` reutiliza únicamente los valores existentes en `Config.Env` y en la publicación `127.0.0.1:<puerto>` de `web`; no crea credenciales ni imprime secretos. Exige que todos los contenedores estén detenidos, que el ID y el puerto coincidan y que cada secreto tenga un único valor consistente. `restore` repone `run.env` y `owned` en `/dev/shm` sin sobrescribir contenido distinto. `a8-build` solo valida modelos, construye imágenes y no inicia bases ni jobs.

**Límite y estado posterior.** `recover` solo reconstruye configuración; no recupera los datos de la corrida efímera anterior, que eran `tmpfs`. La corrida persistente A8.2 ya validó `prepare`, `up`, `persist-check` y `persist-test` dentro del mismo arranque de Ubuntu. La recuperación de `run.env` desde el vault tras un reinicio completo sigue pendiente. No ejecutar `down` sobre la corrida persistente ni eliminar imágenes/volúmenes sin autorización.

## Persistencia entre reinicios del host (A8.2)

Las corridas nuevas de Etapa II pueden conservar PostgreSQL, RabbitMQ y el material de Identity entre reinicios. `PGDATA` y RabbitMQ usan volúmenes locales persistentes (`pgdata`, `rabbitmq_data`); Identity mantiene sus tmpfs por diseño, pero `prepare` los repuebla desde el volumen `identity_seed` al reanudar. Redis sigue siendo caché descartable y el puerto sigue publicado solo en loopback.

Requisitos: Docker Engine/Compose v2 en el host, las imágenes de una corrida Etapa II anterior con sus tags `etapa1-{identity,event,sales}:<id>` y `etapa2-assistant:<id>`, y espacio libre para el crecimiento de PostgreSQL. No ejecutar `down` sobre una corrida persistente: usar `persist-stop`.

```bash
export WEB_PORT=8082
export ETAPA2_REUSE_RUN_ID=<id-de-la-corrida-anterior>
bash integration/etapa-2/run.sh prepare
bash integration/etapa-2/run.sh persist-images
bash integration/etapa-2/run.sh up
bash integration/etapa-2/run.sh persist-check
```

`persist-images` valida el modelo persistente, reetiqueta las imágenes existentes al nuevo ID, construye solo la capa A8 de Assistant y web, descarga las imágenes de infraestructura que falten y registra la intención persistente en el vault. No reconstruye Identity. `up` crea el entorno con el overlay persistente, respalda el material de Identity en `identity_seed` en cuanto `prepare` está sano y recién después inicia bases, migraciones y servicios. Los trabajos de una sola ejecución (`setup`, migraciones, `topology`, `grants`) corren una vez.

Parada y reanudación dentro del mismo arranque del host:

```bash
bash integration/etapa-2/run.sh persist-stop
bash integration/etapa-2/run.sh persist-resume
```

`persist-stop` refresca `identity_seed` y detiene los contenedores sin borrar volúmenes. `persist-resume` restaura Identity desde el seed con `restore_seed.py`, arranca `prepare`, PostgreSQL, RabbitMQ (esperando health), Redis, APIs, Assistant, web y workers, y omite `setup`/migraciones/`topology`. No recrea bases ni regenera credenciales.

Tras un reinicio de Ubuntu, `/dev/shm` se pierde. Con el mismo usuario del host y el ID de corrida:

```bash
ETAPA2_RUN_ID=<id> bash integration/etapa-2/run.sh persist-resume
```

Si falta `run.env`, el comando lo restaura desde `~/.ticketera-config` y luego detecta la persistencia por el volumen `pgdata` (o por la marca persistente del vault). `persist-resume` requiere que el vault y los volúmenes sigan existiendo. Si la clave de Gemini había sido habilitada, el archivo efímero `gemini.secret` desaparece con `/dev/shm`: la reanudación recrea Assistant sin red de salida y sin proveedor; volver a ejecutar `a8-enable` para ingresar la clave. Dentro del mismo arranque, `a8-enable` y su clave se conservan.

Comprobación de persistencia real:

```bash
bash integration/etapa-2/run.sh persist-check
bash integration/etapa-2/run.sh persist-test
```

`persist-check` inspecciona que `PGDATA`/RabbitMQ estén en volúmenes (no tmpfs), que Identity conserve tmpfs respaldados por `identity_seed`, y que redes, puertos y healthchecks sigan correctos. `persist-test` inserta una fila marcadora idempotente en `persist_probe.marker`, toma una instantánea de conteos de tablas de Identity/Event/Sales/Assistant, hash de JWKS y nombres de colas; ejecuta `persist-stop` + `persist-resume`; vuelve a medir y exige igualdad. Detiene el entorno durante la prueba y deja el esquema `persist_probe` (sin datos de negocio). No usa la API pública ni consume stock.

**Verificado en el host Ubuntu (evidencia del usuario).** `persist-check` y `persist-test` terminaron PASS: conteos de tablas, hash de JWKS y nombres de colas idénticos antes/después; PostgreSQL, Identity, RabbitMQ y embeddings conservados. El reinicio completo de Ubuntu sigue pendiente. Durante la validación se corrigieron tres fallos: RabbitMQ faltaba en la reanudación (ahora arranca con espera de health antes de los consumidores), `prepare` fallaba al copiar sobre archivos de solo lectura (ahora `restore_seed.py` valida propiedad/tipos/enlaces, copia con `umask 077` y verifica) y el inspector rechazaba el montaje exacto de solo lectura del script de restauración (ahora solo permite esa ruta y origen).

**Límites:** los volúmenes son locales al host Docker y no constituyen un respaldo externo; proteger `~/.ticketera-config` y ejecutar `persist-save` antes de mantenimientos. `identity_seed` no reemplaza un respaldo de claves fuera del host y no debe borrarse mientras `pgdata` exista. Redis no se persiste. La clave de Gemini no se persiste. La persistencia se verificó dentro del mismo arranque; falta el reinicio completo de Ubuntu. **No** se migra automáticamente una corrida efímera anterior: A8.2 aplica a corridas nuevas. Si el host se reinicia después de `persist-images` pero antes de completar `up`, ejecutar `up` (no `persist-resume`); si `up` falla antes de `persist-check`, descartar la corrida y repetir, porque `persist-resume` omite los jobs de inicialización. Para descartar deliberadamente una corrida persistente (borra volúmenes, imágenes y vault):

```bash
ETAPA2_PERSIST_DISCARD=1 bash integration/etapa-2/run.sh down
```
