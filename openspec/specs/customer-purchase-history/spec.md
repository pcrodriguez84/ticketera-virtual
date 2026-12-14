# customer-purchase-history Specification

## Purpose
Permitir recuperar las compras y entradas propias de Sales desde cualquier dispositivo autenticado.

## Requirements

### Requirement: Historial propio paginado
Sales MUST filtrar por sujeto JWT antes de paginar, con orden descendente estable por fecha e ID y cursor opaco ligado al sujeto.

#### Scenario: Navegador nuevo con compras intercaladas
- **WHEN** un CUSTOMER recorre el listado hasta el cursor nulo en un navegador sin almacenamiento local
- **THEN** recupera todas sus compras confirmadas con tickets, sin duplicados ni compras de otro sujeto; un cliente sin compras recibe 200 y lista vacía.

#### Scenario: Cursor inválido o ajeno
- **WHEN** un cliente presenta un cursor inválido o emitido para otro sujeto
- **THEN** Sales responde 422 sin revelar compras ajenas.
