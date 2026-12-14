# Etapa II — descubrimiento y asistencia de compra

## Why
La web permite comprar, pero no descubrir eventos según los gustos y compras previas del cliente ni recuperar su historial entre dispositivos. Para el 14/12 se necesita demostrar ese recorrido y medir el costo de servir el catálogo público.

## What Changes
- A: Assistant conversacional en español con recomendaciones personalizadas, índice de eventos públicos y generación configurable.
- A9: consultar stock y preparar propuestas por nombre, cantidad y referencia conversacional. Los comandos técnicos siguen disponibles; pedir una propuesta no implica consentirla.
- B: caché opcional en Event y experimento reproducible de latencia.
- C: historial propio paginado en Sales, herramientas tipadas, tarjetas y confirmaciones independientes en la web actual.

## Capabilities
### New Capabilities
- `assistant-recommendations`: personalización y sincronización del índice.
- `assistant-conversation`: conversación fundamentada, privacidad y degradación.
- `assistant-natural-language-intents`: interpretar pedidos y aclarar selecciones con evidencia local antes de preparar una propuesta.
- `public-catalog-cache`: caché, invalidación y fallback.
- `catalog-performance`: protocolo de medición comparable.
- `customer-purchase-history`: compras propias entre dispositivos.
- `assistant-tools-confirmation`: consultas, borradores y ejecución idempotente consentida.
- `conversational-frontend`: presentación y controles explícitos en navegador.

### Modified Capabilities
Ninguna especificación principal existente requiere delta. Las nuevas lecturas son aditivas.

## Impact
Assistant, Event, Sales y web se integran por contratos v1. Infraestructura incorporará un rol/esquema propio para Assistant, pgvector y Redis. Identity, RabbitMQ, los pagos simulados y los invariantes transaccionales de Etapa I se conservan. Fuera de alcance: pagos reales, precios inferidos, LangChain, memoria permanente de chat y entrenamiento de modelos.
