# Contribuir a Ticketera Virtual

## Principios

- Mantener tres servicios con datos propios: Identity (`identity`), Event (`events`) y Sales (`sales`).
- No leer ni escribir tablas de otro dominio. Los cambios de contratos OpenAPI/JSON Schema requieren revisión grupal previa.
- No versionar `.env`, credenciales, tokens, claves privadas ni resultados con datos sensibles.
- Mantener cambios pequeños y compatibles; no mezclar refactors generales con la funcionalidad entregada.

## Flujo Git

1. Actualizar la base común con `git switch test && git pull --ff-only origin test` y crear una rama `feature/<descripcion-corta>` por incremento. Hasta integrar el PR de Etapa I, la base de revisión de este cierre sigue siendo `integration/etapa-1`.
2. No trabajar directamente sobre `main` o `test` ni hacer merges unilaterales.
3. Revisar `git status` y `git diff` antes de cada commit; incluir solo archivos del alcance.
4. Usar Conventional Commits (`feat`, `fix`, `docs`, `test`, `chore`, `ci`).
5. Abrir un Pull Request hacia la rama de integración acordada. Describir alcance, contratos, pruebas ejecutadas, resultados y pendientes; distinguir evidencia local de integración real.
6. Solicitar revisión de otro integrante y resolver observaciones antes del merge. Push, merge, PR y operaciones de historial requieren autorización explícita del equipo.

## Desarrollo guiado por especificaciones (SDD)

1. Antes de implementar, actualizar los artefactos correspondientes de `openspec/changes/<change>/`: propuesta, especificaciones, diseño y tareas.
2. Definir requisitos y escenarios verificables; conservar la trazabilidad entre contrato, spec, diseño, tareas y pruebas.
3. Ejecutar `openspec validate etapa-1-core-ticketera --strict` cuando se modifique el cambio actual.
4. Implementar las tareas con cambios mínimos y actualizar sus casillas solo con evidencia real.
5. No archivar el change hasta que el equipo haya revisado la integración y aceptado el cierre.

## Pruebas y calidad

- Durante BUILD, ejecutar pruebas focalizadas del comportamiento modificado y Ruff sobre el Python tocado.
- Antes de integrar un incremento completo, ejecutar la regresión definida para los servicios afectados; no omitir ni ocultar fallos o skips relevantes.
- Finalizar con `git diff --check` y la validación OpenSpec estricta cuando corresponda.
- Las pruebas PostgreSQL usan bases temporales aisladas y eliminables; nunca una base persistente sin autorización.
- La integración Docker/RabbitMQ se ejecuta desde un host Linux compatible siguiendo `integration/etapa-1/README.md`, sin acceder al socket Docker desde el Dev Container ni tocar recursos ajenos. Ubuntu Server 24.04 es el entorno verificado; otros sistemas requieren comprobación explícita.
- No declarar que CI, Docker o una prueba pasaron si no se ejecutaron.

El workflow `.github/workflows/ci.yml` ejecuta Ruff y pytest para Identity, Event y Sales. No reemplaza las pruebas reales de integración ni la revisión grupal.

## Seguridad y observabilidad

- Propagar `X-Correlation-ID` y registrar resultado HTTP, método/ruta y duración sin bodies, `Authorization`, secretos ni query strings sensibles.
- Mantener JWT/JWKS, autorización por emisor y mínimo privilegio en credenciales de infraestructura.
- Documentar en `DECISIONES-consolidado.md` las decisiones, alternativas, evidencia y deuda técnica relevante.
