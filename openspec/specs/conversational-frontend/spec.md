# conversational-frontend Specification

## Purpose
Usar el asistente desde la sesión actual de la web entendiendo qué se confirma y qué resultado se obtuvo.

## Requirements

### Requirement: Tarjetas y consentimiento informado
La web MUST presentar como texto seguro las recomendaciones, eventos, disponibilidad, historial y propuestas. Debe diferenciar reserva de compra y mostrar «Compra simulada · precio no informado» sin inferir importe cero.

#### Scenario: Recorrido desde el chat
- **WHEN** el cliente revisa evento, zona, cantidad o asientos y caducidad del borrador
- **THEN** puede descartar sin escritura o confirmar solo esa operación; para comprar revisa una segunda tarjeta y obtiene tickets únicamente tras éxito de Sales.

#### Scenario: Resultado incierto
- **WHEN** se agota el tiempo tras confirmar
- **THEN** la web informa resultado desconocido y ofrece recuperar la misma operación, sin generar una compra nueva ni mostrar un ticket inventado.

#### Scenario: Foco de un evento
- **WHEN** se selecciona inequívocamente un evento en la conversación
- **THEN** la web lo identifica por título y conserva el foco solo durante esa sesión, sin exigir ni mostrar UUID innecesarios.
