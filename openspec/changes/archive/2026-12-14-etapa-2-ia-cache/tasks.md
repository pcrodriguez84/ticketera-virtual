# Tareas de Etapa II

Los identificadores A/B/C son independientes. Cada bloque parte de la misma base contractual de `test`, usa fixtures antes de la integración y solicita revisión de cualquier archivo compartido según `design.md`.

## 1. A — Assistant Service y recomendación
- [x] 1.1 A-01 Crear servicio, puertos, composición, rol y migraciones pgvector; verificar arranque e imposibilidad de leer esquemas ajenos.
- [x] 1.2 A-02 Empaquetar encoder multilingüe CPU con revisión fija; comprobar dimensión 384 sin descargar pesos en la demo.
- [x] 1.3 A-03 Implementar carga inicial y barridos configurables; probar doble ejecución, actualización, baja, fallo a mitad, recuperación y cambio de modelo sin mezcla.
- [x] 1.4 A-04 Implementar ranking de historial y preferencias con proveedores simulados de C; demostrar ambos controles independientes, top 3, vacío y fallo de historial.
- [x] 1.5 A-05 Exponer chat y recomendaciones según OpenAPI; probar JWT, RAG con citas verificadas, timeout LLM, plantilla sin proveedor y filtrado de datos privados.
- [x] 1.6 A-06 Documentar configuración y ejemplos de proveedor real y degradado; comprobar trazas sin secretos y llamadas al registro simulado conformes al esquema.

## 2. B — Redis y experimento
- [x] 2.1 B-01 Preparar dataset y carga repetible; entregar comando y medición base sin caché con contador de lecturas al origen.
- [x] 2.2 B-02 Incorporar caché con TTL y claves por página/tamaño; probar igualdad de cuerpos con Redis frío, caliente y apagado.
- [x] 2.3 B-03 Invalidar tras commit e implementar bypass; verificar concurrencia de lector/escritor, token inválido con caché caliente, mine=true, timeout Redis y ausencia de claves privadas.
- [x] 2.4 B-04 Publicar datos crudos de tres corridas por modo y cálculo reproducible de p95; informar si se alcanzó el objetivo experimental del 20 %, sin ajustar el criterio al resultado.

## 3. C — Herramientas, Sales y web
- [x] 3.1 C-01 Exponer GET de historial propio en Sales; probar dos clientes con fechas empatadas, páginas sin duplicados, cursor ajeno/inválido, sin sesión y lista vacía desde otro navegador.
- [x] 3.2 C-02 Registrar siete handlers con `register_tools`; sustituir dobles de Event/Sales por HTTP, probar errores correlacionados y rechazar nombres, identidades o argumentos no declarados.
- [x] 3.3 C-03 Preparar borradores persistentes con datos autoritativos; probar cantidad/asientos, titular y vencimiento sin invocar escrituras de Sales.
- [x] 3.4 C-04 Implementar confirmación separada con replay; verificar otra identidad, cambio de condiciones, doble clic, timeout tras commit y recuperación tras reinicio sin duplicar reserva, compra ni tickets.
- [x] 3.5 C-05 Integrar el frontend con Assistant simulado; probar tarjetas, cancelación, dos confirmaciones, precio no informado, recuperación de resultado desconocido y texto no interpretado como HTML.
- [x] 3.6 C-06 Documentar el flujo y sus límites con ejemplos reproducibles contra APIs reales; comprobar que ningún prompt ni llamado de herramienta puede confirmar.

## 4. I — Integración coordinada
- [ ] 4.1 I-01 Integrar proxy, variables, grants y Compose revisados por productores/consumidores; demostrar arranque y mismo contrato contra fixtures y servicios reales.
- [x] 4.2 I-02 Ejecutar recorrido completo desde Nginx con cliente autenticado hasta ticket e historial en otro navegador; conservar evidencias sin JWT o datos privados.
- [ ] 4.3 I-03 Registrar pruebas con fallos independientes de Redis, Sales y LLM y regresión de Etapa I; revisar PR de cada bloque hacia `test` y anexar resultados y limitaciones para la entrega.

## 5. A9 — Interacción natural
- [x] 5.1 A9.1 Interpretar el turno con Gemini mediante esquema cerrado; probar minimización del envío y logs, rechazo de salidas inválidas y degradación con transporte controlado.
- [x] 5.2 A9.2 Resolver evento exacto o parcial único, cantidad, zona y reserva propia elegible; probar cero, una y varias opciones y asientos requeridos.
- [x] 5.3 A9.3 Integrar registro, foco efímero y presentación sin UUID innecesarios; probar aclaración entre turnos, cambio de sesión, fallback y máximo de una llamada por turno.
- [ ] 5.4 A9.4 **Parcialmente validada:** contratos, recorrido real y regresión final local verificados; pendiente la compra solicitada íntegramente en lenguaje natural en el entorno desplegado.

**Revisión para archivo: 20/23 → 20/23.** I-01 tiene arranque, proxy, grants, compatibilidad ejercida en fixtures y recorridos reales; falta constancia formal productor–consumidor. Para I-03 hay caída real de Redis, degradación LLM, regresión local y CI #26 verde; faltan caída independiente desplegada de Sales y revisión de PR por bloque hacia `test` (la integración efectiva fue por merges en otra rama). `run.sh check` no sustituye esas pruebas. A9.4 mantiene el límite indicado arriba. Estabilizar el proveedor se difiere; A10 y Etapa III no están implementadas ni son requisitos cumplidos de este change. Ver [evidencias](../../../../docs/bitacora-integracion-etapa-2.md) y [preparación del archivo](../../../../docs/bitacora-documentacion.md#archivo).
