# catalog-performance Specification

## Purpose
Evaluar el efecto de Redis con mediciones repetibles y datos comparables entre modos.

## Requirements

### Requirement: Experimento reproducible
El informe MUST comparar caché deshabilitada, fría y caliente en iguales condiciones, separando calentamiento de medición.

#### Scenario: Objetivo experimental
- **WHEN** se ejecutan tres repeticiones por modo
- **THEN** se publican datos crudos, máquina, versiones, carga, p50/p95, solicitudes/s, errores, hit ratio y lecturas al origen; se compara la mediana del p95 caliente con la de referencia y se explica el resultado aunque no alcance el 20 %.
