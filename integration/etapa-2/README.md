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

`logs` muestra estado y diagnósticos filtrados. `check` prueba la configuración de Nginx, el término correcto de la migración y los healthchecks de PostgreSQL, Redis y Assistant. A través del puerto publicado espera 401 en recomendaciones sin JWT y 404 para chat e internos. No consume stock ni crea usuarios. Si falla un paso, inspeccionar `logs` y conservar la corrida; no ejecutar limpieza global de Docker.

Abrir `http://127.0.0.1:8082/`. Con una sesión `CUSTOMER`, **Buscar recomendaciones** usa el catálogo sincronizado y acepta preferencias; **Mis entradas** consulta el historial propio en Sales. Un evento recién publicado puede tardar hasta el siguiente barrido (intervalo predeterminado: 300 s). Para reservar y comprar usar el catálogo de Etapa I. La confirmación de una propuesta existente tiene ruta propia; el frontend no puede originar propuestas conversacionales hasta que se integre el RAG.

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
4. Verificar que `POST /api/assistant/v1/assistant/chat` y las rutas internas responden 404 desde el puerto publicado, y que recomendaciones sin JWT responde 401.
