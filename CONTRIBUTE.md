# Cómo trabajar en Ticketera Virtual

## Organización: plan y práctica

El equipo trabaja por dominio e integra por etapa. En I las ramas de Identity, Event y Sales confluyeron en `integration/etapa-1`; los PR #4 y #5 llevaron el resultado a `test` y `main`. En II el punto común fue `test` en `42bf450`: A construyó recomendación/Assistant, B caché/benchmark, C historial/herramientas/UI. Las interfaces se definieron antes de desarrollar en paralelo. Los merges de los tres bloques se hicieron en `integration/etapa-2`; no equivalen a PR revisados de cada bloque hacia `test`. Véanse los [antecedentes de coordinación de C](DECISIONES-consolidado.md#bloque-c).

| Práctica aplicada | Mejora recomendada para otra iteración |
|---|---|
| Cambios pequeños por rama, commits con alcance identificable y bitácoras por bloque. | Nombrar por interfaz un productor y un consumidor que revisen el mismo ejemplo; registrar ambos vistos buenos. |
| Propuestas, escenarios y contratos antes del trabajo con agentes; pruebas focalizadas e integración con servicios reales. | Acordar además el mecanismo de migración, persistencia, replay y composición, no solo el JSON de entrada/salida. |
| Se reasignó trabajo para no bloquear C al interrumpirse sesiones por cuotas. | Control intermedio al cambiar contratos y antes de agotar la cuota: registrar base, tarea, último diff, pruebas pendientes y responsable de continuidad. Acordar el traspaso antes de abrir una segunda implementación. |

## Secuencia de colaboración

1. **Explorar y especificar.** Identificar problema, autoridad y límites. Mantener en `openspec/changes/<change>/` propuesta, escenarios de las specs, diseño con alternativas y tareas verificables. Validar la estructura con `openspec validate <change> --strict`. Si una decisión reemplaza otra, conservar identificador ADR y estado histórico.
2. **Acordar el contrato.** Revisar [interfaces REST](docs/api/), [evento de publicación](docs/events/event.published.v1.schema.json) y [herramientas](docs/api/assistant-tools/README.md) con el consumidor. Usar fixtures para progresar por separado. No leer tablas de esquemas vecinos ni pasar identidad como argumento del modelo.
3. **Desarrollar en la base acordada.** Crear `feature/<alcance>`; no trabajar directamente sobre las ramas compartidas. En OpenCode especificar tarea, archivos permitidos, criterio de aceptación, comandos autorizados y dónde detenerse. Al cambiar de modelo o sesión, revisar `git status --short` y `git diff` antes de continuar; las salidas del agente son propuestas sujetas a revisión humana.
4. **Verificar por incremento.** Ruff y formato para el Python tocado; pytest del comportamiento modificado; pruebas DOM para web. Usar bases, colas y cuentas de prueba descartables. Distinguir unidad con doble, integración real de un componente y recorrido desplegado. Registrar errores, skips y limitaciones, no solo totales; correr la regresión general una vez al integrar.
5. **Revisar e integrar.** `git diff --check`, validación contractual, estado de OpenSpec y revisión del diff. Commits según Conventional Commits (`feat`, `fix`, `test`, `docs`, `ci`, `chore`). Proponer PR hacia la base aprobada, explicar incompatibilidades y obtener una revisión cruzada. Un check verde no ratifica una política de autorización ni autoriza un merge.
6. **Cerrar con evidencia.** Marcar una casilla solo si se cumplieron todos sus criterios. Si una verificación queda parcial o una decisión fue sustituida, consignar por qué y quién debe resolverla. Tras aprobación, el archivo normal de OpenSpec incorpora las specs al catálogo principal; mantener la deuda visible. [Preparación del archivo de ambas etapas](docs/bitacora-documentacion.md#archivo).

## Un repositorio, tres entornos

- **Edición:** en el servidor Ubuntu del proyecto, `/home/pablo/ticketera` se montó en `/workspace` del Dev Container. Git y OpenCode ven los mismos archivos que el host: `git pull` sirve para traer cambios remotos, no para copiar cambios locales entre esos directorios.
- **CI:** push/PR activa [.github/workflows/ci.yml](.github/workflows/ci.yml). Cada runner obtiene su copia, instala dependencias y ejecuta Ruff/pytest. Event y Sales usan PG17 descartable; Event instala `redis-server` y sus fixtures usan sockets privados. Identity incorpora las dependencias fijadas de B6 para su suite ordinaria. Assistant, frontend, 55 verificaciones de configuración y despliegue no son jobs de esa matriz.
- **Demo:** desde el host autorizado se construyen imágenes y se recrean contenedores mediante los runbooks [I](integration/etapa-1/README.md) y [II](integration/etapa-2/README.md). No hay CD desde Actions. Antes de ejecutar comprobar etapa, corrida y modo persistente; no usar `down` para pausar ni apuntar un benchmark a una base de demo.

Nunca versionar `.env`, claves PEM privadas, JWT, archivos del vault o cuerpos privados de compra. Para evidencia usar resultado, alcance, versión y correlación sanitizada. Registrar las decisiones en [DECISIONES-consolidado.md](DECISIONES-consolidado.md) y los pasos operativos en la bitácora correspondiente.
