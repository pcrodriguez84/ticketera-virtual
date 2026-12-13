# Historial propio de compras — C-01

`GET /v1/purchases?limit=20&cursor=...` requiere JWT de usuario y rol CUSTOMER.
El sujeto sale exclusivamente del JWT; `customerId` y parámetros desconocidos
dan 422. No modifica permisos del GET por ID (titular o ADMIN) ni POST existentes.

Filtra compras por titular antes de paginar; orden descendente `(created_at,id)`.
Consulta `limit+1` y tickets por lote para la página seleccionada. La respuesta
incluye `items` con tickets y `nextCursor` string/nulo; vacío es 200, no un error.

Cursor opaco versionado con sujeto/fecha/UUID. Además de validar estructura y zona
horaria, Sales comprueba que la compra ancla pertenece al sujeto y coincide en
fecha. No es una credencial, no concede acceso y no reemplaza el filtro SQL por
titular. No ofrece snapshot de compras futuras entre páginas.
Se exigen lista de cuatro elementos, versión entera y campos textuales antes de
convertir fecha/UUID. Números, booleanos, null, objetos y listas en campos inválidos
producen 422 en vez de excepciones no normalizadas.

La revisión `0005_purchase_history` encadena con el head existente verificado
`0004_event_inbox` y agrega solo índice `(customer_id,created_at,id)`. No transforma
datos ni toca reservas, tickets, pago, expiración, Inbox o idempotencia existente.
Aplicar únicamente por el migrador Sales bajo el procedimiento de coordinación.

Pruebas nuevas: cursor malformado/ajeno; dos titulares intercalados con fechas
empatadas; recorrido sin duplicados; tickets completos; cliente vacío/nuevo
navegador; falta de sesión; ADMIN sin CUSTOMER; parámetros extra. Se ejecutan junto
a la regresión Sales. El runner privado sin Docker y las evidencias se documentan
en `services/assistant-service/docs/block-c.md`.

Pendiente contractual compartido: el GET no enumera 503 de indisponibilidad JWKS,
que el verificador existente puede emitir. Se conserva el fallo cerrado y se
solicita armonización grupal; no se cambia OpenAPI ni se convierte en lista vacía.
