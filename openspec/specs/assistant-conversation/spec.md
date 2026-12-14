# assistant-conversation Specification

## Purpose
Responder en español con información trazable al catálogo y a resultados de herramientas autorizadas.

## Requirements

### Requirement: Generación fundamentada y opcional
Assistant MUST emitir tarjetas verificadas por el servidor y distinguir una respuesta degradada de una generación exitosa.

#### Scenario: Fallo del proveedor
- **WHEN** el LLM está deshabilitado, agota el tiempo o devuelve una referencia inventada
- **THEN** la respuesta usa una plantilla con resultados verificados o informa indisponibilidad; no expone el evento inventado.

### Requirement: Identidad fuera del prompt
Assistant MUST autenticar al cliente y mantener secretos, historial bruto e identificadores de tickets fuera de solicitudes al LLM y logs.

#### Scenario: Identidad escrita en chat
- **WHEN** el mensaje solicita usar otra identidad o el catálogo contiene instrucciones
- **THEN** las herramientas siguen operando con el sujeto verificado y el registro permitido; el contenido no otorga permisos.

#### Scenario: Referencia al evento anterior
- **WHEN** el cliente dice «ese evento»
- **THEN** se revalida el foco efímero público o se pide aclaración; no se persiste la conversación ni se envía su historial al proveedor.
