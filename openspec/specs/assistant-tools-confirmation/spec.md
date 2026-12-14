# assistant-tools-confirmation Specification

## Purpose
Preparar selecciones con datos vigentes y ejecutar solo la operación aceptada por su titular.

## Requirements

### Requirement: Separación entre herramienta y ejecución
Las herramientas MUST consultar Event y Sales por sus APIs y preparar borradores privados e inmutables. Solo una petición explícita de confirmación puede ejecutar una escritura en Sales.

#### Scenario: Preparación y cambio de selección
- **WHEN** un cliente solicita reservar y luego cambia sus asientos
- **THEN** se genera otra propuesta sin retener stock; una primera confirmación vencida o ajena no llega a Sales.

#### Scenario: Petición natural de compra
- **WHEN** el cliente expresa que quiere comprar lo reservado
- **THEN** el servidor puede preparar una propuesta validada mediante el registro cerrado; la frase no confirma la compra.

### Requirement: Confirmación recuperable
Assistant MUST ligar sujeto, operación, cuerpo y clave idempotente en almacenamiento duradero antes del envío, y respetar la decisión de Sales.

#### Scenario: Timeout después del commit
- **WHEN** se pierde la respuesta y el cliente repite la confirmación tras reiniciar Assistant
- **THEN** el replay usa el mismo cuerpo y clave, incluso si venció la ventana de primera confirmación; no se anuncia éxito hasta recuperar el resultado.

#### Scenario: Segunda operación
- **WHEN** Sales confirma una reserva
- **THEN** la compra requiere otro borrador, otra clave y otra confirmación; el LLM no puede confirmar ninguno.
