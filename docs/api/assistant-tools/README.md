# Contratos para desarrollo paralelo · v1

Desde la raíz, sin Compose ni credenciales, con Python, PyYAML, `openapi-spec-validator` y `jsonschema[format]`:

```sh
openspec validate etapa-2-ia-cache --strict
python -m openapi_spec_validator docs/api/assistant-openapi.yaml docs/api/sales-openapi.yaml docs/api/events-openapi.yaml
python docs/api/assistant-tools/verify_contracts.py
```

`tools.yaml` describe el argumento `call` y el esquema del resultado (`x-result-schema`) por nombre. Los `$ref` son relativos al documento que los contiene. `fixtures.yaml` contiene intercambios internos, cuerpos HTTP, ejemplos a rechazar y oráculos de ranking y caché. Se pueden cargar con `yaml.safe_load` y serializar como JSON. El verificador comprueba conformidad estructural; los oráculos son criterios para futuras pruebas funcionales, no evidencia de ejecución.

| Equipo | Uso del doble |
|---|---|
| A | Despachar `tools[].call` al correspondiente `result`, simular historial vacío o 503. Variar las señales de `ranking.cases` con consulta y catálogo constantes. |
| B | Servir el `result` de `list_events` en los cuatro modos de `cache`; comprobar igualdad de datos y error de bearer incluso tras precalentamiento. Estos dos eventos no sustituyen el dataset del benchmark. |
| C | Simular chat con `ChatOutput` y confirmación con `Receipt`. Un timeout tras el envío devuelve `504 RESULT_UNKNOWN`; la UI repite `POST .../{mismo actionId}/confirm` con `{ "confirmed": true }`. La clave de Sales nunca viene del navegador. |

Para integrar, sustituir el doble, manteniendo las mismas llamadas y aserciones. Propiedad de puertos, caducidad y límites: [diseño](../../../openspec/changes/archive/2026-12-14-etapa-2-ia-cache/design.md). No hay endpoint HTTP para ejecutar herramientas por nombre.
