# Recorrido web de Assistant — Bloque C

Se conserva `index.html` vanilla, sin bundler ni framework. El navegador usa la
misma sesión actual y `/api/assistant/v1/assistant/...`; Nginx todavía debe ser
integrado por coordinación. Solo CUSTOMER ve el asistente; el backend autoriza.

1. Iniciar sesión como CUSTOMER. “Mis entradas” consulta páginas propias de Sales,
   sin necesitar localStorage. “Más compras” usa el cursor recibido.
2. Pedir recomendaciones/evento/disponibilidad. La web presenta las tarjetas tipadas
   y warnings como texto seguro, sin HTML ni importes inferidos.
3. Pedir preparación de reserva. Revisar evento, zona, cantidad/asientos y caducidad.
   Descartar no envía nada; **Confirmar reserva** envía solo `{confirmed:true}` al
   `actionId` de esa tarjeta.
4. Tras recibo HELD, **Preparar compra (sin confirmar)** solicita otro borrador por
   chat. No compra automáticamente. Revisar la nueva tarjeta y **Confirmar compra**.
5. Solo un recibo CONFIRMED de Sales muestra tickets. Siempre se presenta
   “Compra simulada · precio no informado”. La compra original de Etapa I mantiene
   su endpoint y flujo; no se rediseñó Sales ni su pago simulado.
6. Un 504 o fallo de transporte después del clic muestra resultado desconocido.
   **Recuperar resultado** repite el mismo actionId, nunca una compra nueva. La web
   aplica timeout de 15 s a Assistant; abortar fetch no revierte el servidor.
7. `sessionStorage` guarda únicamente actionId/operación pendiente por usuario,
   además del token de sesión ya existente. Permite recuperar tras recarga en esa
   sesión, no descubrir acciones en otro dispositivo. No guarda conversación ni
   recibos/tickets. El historial de compras sí es entre dispositivos.
8. Cerrar/cambiar sesión limpia chat y tarjetas e invalida respuestas privadas en
   vuelo. Una acción enviada no se “cancela” al cerrar la sesión.
   Cada solicitud y continuación privada verifica token, generación de sesión y
   titular antes de persistir o renderizar. Un 401 tardío no cierra la sesión nueva.
   El historial tiene además su propia generación de carga y unifica solicitudes
   simultáneas de página; una respuesta anterior no reemplaza el cursor actualizado.
   La consulta por ID reutiliza una tarjeta ya presente en vez de duplicarla.
   Cada control conserva la propiedad de su petición: un finally tardío no habilita
   el botón de otra sesión que todavía está esperando su propia respuesta.

## Ejemplos reproducibles al integrar A y el proxy

Variables `ORIGIN`, `JWT` y los UUID deben provenir del entorno de prueba autorizado;
no versionarlos ni usar `curl -v`/shell tracing. Estos comandos son un runbook, no
evidencia de que ya exista el servicio A integrado:

```sh
curl --fail-with-body "$ORIGIN/api/sales/v1/purchases?limit=20" \
  -H "Authorization: Bearer $JWT" -H 'X-Correlation-ID: c-history-demo'
curl --fail-with-body "$ORIGIN/api/assistant/v1/assistant/chat" \
  -H "Authorization: Bearer $JWT" -H 'Content-Type: application/json' \
  -H 'X-Correlation-ID: c-chat-demo' \
  --data '{"message":"Mostrame mi historial","context":[]}'
# ACTION_ID sale de una tarjeta preparada, no se inventa.
curl --fail-with-body "$ORIGIN/api/assistant/v1/assistant/actions/$ACTION_ID/confirm" \
  -H "Authorization: Bearer $JWT" -H 'Content-Type: application/json' \
  -H 'X-Correlation-ID: c-confirm-demo' --data '{"confirmed":true}'
# Ante resultado desconocido, repetir exactamente ACTION_ID y cuerpo.
```

Confirmar por API es una petición explícita del cliente autenticado; no es una
herramienta del modelo. El cuerpo no acepta claves Sales, reserva, selección,
customerId ni `confirmed:false`. Un prompt que dice “confirmá” solo envía chat.

## Pruebas de DOM sin cadena de build

En un prefijo npm temporal instalar `jsdom` 31.2.0 (herramienta de pruebas, no runtime),
y ejecutar desde la raíz:

```sh
C_TEST_PYTHON=/ruta/al/venv/bin/python NODE_PATH=/ruta/al/prefijo/node_modules node --test services/web/tests/assistant.test.cjs
```

Las pruebas ejecutan el JavaScript del HTML con DOM y fetch doble compatibles con
los cuerpos aprobados: cinco tarjetas, texto malicioso, descarte sin escritura,
dos confirmaciones, doble clic, incertidumbre/recarga, paginación sin localStorage
y respuesta tardía después de logout, además del flujo directo reserva/compra de
Etapa I. No sustituyen una prueba en navegador real
con Nginx, JWT/JWKS y Assistant de A. La guía de integración de C está en
`services/assistant-service/docs/block-c.md`.

`validate_http.py` reutiliza los contratos existentes para comprobar peticiones y
respuestas de los dobles, incluidos Identity, Event, Sales y Assistant. Requiere en
el venv las mismas dependencias de validación usadas por C (PyYAML y jsonschema con
formatos). Los datos base provienen de las fixtures aprobadas; todos los tickets
simulados son UUID válidos. Una prueba negativa comprueba que el validador rechaza
un ticket inválido. También se cubren A -> B durante consulta, refresco de historial,
chat y confirmación, incluidas continuaciones posteriores a una segunda espera.
