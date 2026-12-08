# Proposal

## Why

Identity ya registra clientes, autentica, publica JWKS y persiste roles múltiples, pero no tiene operaciones administrativas ni una vía operativa para el primer ADMIN. B7 habilita esa gestión conservando las identidades, contratos y JWT actuales, sobre el baseline B6 `cefde945d7f3ba01bbb85b2721200bcbfa8c0368`.

## What Changes

- Proponer tres operaciones aditivas: GET de roles y PUT/DELETE de una asignación bajo `/v1/admin/users/{userId}/roles`.
- Exigir ADMIN en el JWT y vigente en PostgreSQL; establecer precedencia de autenticación, autorización, validación/consulta del destino y negocio.
- Mantener asignaciones múltiples sin jerarquía, idempotencia y mínimo un rol; impedir revocar el último ADMIN.
- Especificar bootstrap CLI por UUID existente, con credencial operativa independiente, sin secretos por argumentos ni endpoint de inicialización.
- Serializar asignación, revocación y bootstrap mediante un bloqueo asesor transaccional común; reutilizar users/user_roles, sin migración estructural.
- Especificar auditoría JSON stdout no durable ni atómica con PostgreSQL y los permisos mínimos futuros, incluido DELETE solo en user_roles para la aplicación.
- Mantener RS256, claims, TTL y validación local de consumidores; no prometer revocación global inmediata.

Este BUILD solo crea artefactos y amplía el YAML como **propuesta pendiente de revisión contractual**. No implementa rutas, CLI, permisos o pruebas funcionales. La autorización de este trabajo no equivale a aprobación grupal del contrato ni autoriza automáticamente su implementación.

## Capabilities

### New Capabilities

- `identity-role-administration`: consulta y mutación autorizada de roles, invariantes/concurrencia, bootstrap inicial, auditoría y compatibilidad JWT.

### Modified Capabilities

Ninguna spec principal: `openspec/specs/` no contiene capacidades consolidadas. La capacidad en curso `authentication` pertenece al change compartido `etapa-1-core-ticketera` y permanece intacta. Su exclusión histórica de endpoints administrativos delimita aquel incremento; B7 es una ampliación separada, no una reescritura de ese historial.

## Impact

- Contrato: ampliar únicamente `docs/api/identity-openapi.yaml`; conservar íntegramente las cuatro operaciones y los esquemas/seguridad existentes. `/health` sigue en el código como endpoint técnico fuera de ese YAML.
- Implementación posterior: router/DTO administrativos, casos de uso, repositorio/UoW, CLI, auditoría y pruebas dentro de `services/identity-service/`, reutilizando autenticación y errores sanitizados.
- PostgreSQL: no requiere tablas nuevas ni cambios de revisión histórica. Aprovisionamiento futuro de DELETE exclusivo en identity.user_roles y cuenta independiente de bootstrap; no se aplica GRANT en esta fase.
- Integración: adaptar explícitamente la expectativa B6 de DELETE denegado sobre roles y preparar pruebas Docker Desktop sin ejecutarlas desde OpenCode.
- Compatibilidad: ninguna edición de Event/Sales, sus contratos, claims JWT o el change compartido. R-01/R-04 de B6 permanecen fuera de este incremento.
- Dependencias: no se prevén paquetes, brokers o microservicios adicionales.
