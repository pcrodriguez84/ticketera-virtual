# assistant-natural-language-intents Specification

## Purpose
Permitir consultas y propuestas en lenguaje natural sin delegar la selección de inventario ni el consentimiento al proveedor externo.

## Requirements

### Requirement: Interpretación limitada y privada
Assistant MUST aceptar únicamente intenciones y parámetros de un esquema cerrado, con un máximo de una llamada externa por turno y sin enviar identidad, credenciales, reservas ni historial privado.

#### Scenario: Respuesta no conforme o proveedor ausente
- **WHEN** falla la interpretación o el modelo devuelve instrucciones, argumentos adicionales o valores inválidos
- **THEN** no se despachan herramientas a partir de esa salida y permanecen disponibles los comandos estructurados.

### Requirement: Selección verificable
Assistant MUST resolver nombres por coincidencia exacta normalizada o parcial inequívoca en el catálogo, cantidades en cifras o palabras y zonas mediante disponibilidad real.

#### Scenario: Opciones de inventario
- **WHEN** hay más de un evento o zona válida, o faltan los asientos de una zona numerada
- **THEN** se solicitan los datos necesarios antes de preparar; solo se infiere una zona si hay una única opción válida.

### Requirement: Compra de reserva elegible
Assistant MUST utilizar únicamente reservas propias confirmadas por Assistant, vigentes y elegibles.

#### Scenario: Referencia a entradas reservadas
- **WHEN** el cliente pide comprar lo reservado
- **THEN** con una reserva elegible se propone su compra, con varias se pide aclaración y sin ninguna se informa que no hay una propuesta posible.
