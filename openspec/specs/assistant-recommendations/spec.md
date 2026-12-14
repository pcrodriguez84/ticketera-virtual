# assistant-recommendations Specification

## Purpose
Descubrir eventos públicos pertinentes mediante el historial propio y las preferencias explícitas del cliente.

## Requirements

### Requirement: Ranking personalizado verificable
Assistant MUST combinar consulta, afinidad con eventos de compras propias confirmadas y preferencias explícitas, indicando las señales realmente utilizadas.

#### Scenario: Dos controles independientes
- **WHEN** se mantiene la consulta y se cambia solo el historial entre dos perfiles de afinidades opuestas, y luego se repite cambiando solo las preferencias con historial fijo
- **THEN** el orden cambia de forma explicable en ambos controles y un evento pertinente figura en los tres primeros; variar solo el texto generado no satisface el requisito.

#### Scenario: Arranque en frío o fallo de historial
- **WHEN** Sales devuelve historial vacío o no responde
- **THEN** se usan las señales restantes; solo en el segundo caso se advierte indisponibilidad y en ninguno se declara uso de historial.

### Requirement: Catálogo vectorial eventualmente consistente
Assistant MUST cargar inicialmente y reconciliar periódicamente el catálogo público, sin duplicados por reintento ni bajas por barridos incompletos.

#### Scenario: Cambios y páginas parciales
- **WHEN** cambia la versión de un evento, otro deja de ser público y falla una página del barrido
- **THEN** el fallo no borra ausentes; el siguiente barrido completo converge a una sola representación vigente por evento público y elimina el retirado.
