# public-catalog-cache Specification

## Purpose
Acelerar el listado público preservando la visibilidad y la disponibilidad de Event.

## Requirements

### Requirement: Aislamiento de caché
Event MUST cachear únicamente respuestas 200 de listados anónimos con mine=false, separadas por paginación normalizada y con TTL.

#### Scenario: Caché caliente y credenciales inválidas
- **WHEN** llega el mismo listado con un bearer inválido
- **THEN** Event devuelve el error de autenticación sin servir la página cacheada.

#### Scenario: Cambio o caída de Redis
- **WHEN** una escritura confirmada afecta el listado
- **THEN** las páginas se invalidan tras el commit; si falla la invalidación el TTL limita su vigencia.
- **AND** si Redis no responde se sirve el resultado del origen sin cambiar el contrato HTTP.
