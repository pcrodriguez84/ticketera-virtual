"""Best-effort, JSON-only stdout audit, independent of HTTP log levels."""

import json
import re
import sys
from datetime import UTC, datetime
from uuid import UUID

from app.domain.user import Role

ACTIONS = {"ROLE_READ", "ROLE_ASSIGN", "ROLE_REVOKE", "ADMIN_BOOTSTRAP"}
RESULTS = {
    "READ",
    "APPLIED",
    "NO_CHANGE",
    "DENIED",
    "CONFLICT",
    "VALIDATION_ERROR",
    "ERROR",
    "UNKNOWN",
}


class JsonAudit:
    def emit(self, event):
        try:
            context = event.context
            if (
                not isinstance(context.actor_id, UUID)
                or not isinstance(context.operation_id, UUID)
                or context.actor_type not in ("USER", "OPERATOR")
                or event.action not in ACTIONS
                or event.result not in RESULTS
                or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", context.correlation_id)
                or (
                    event.target_id is not None
                    and not isinstance(event.target_id, UUID)
                )
                or (event.role is not None and not isinstance(event.role, Role))
            ):
                return False
            payload = {
                "timestamp": datetime.now(UTC).isoformat(),
                "actorId": str(context.actor_id),
                "actorType": context.actor_type,
                "targetUserId": str(event.target_id) if event.target_id else None,
                "action": event.action,
                "role": event.role.value if event.role else None,
                "result": event.result,
                "correlationId": context.correlation_id,
                "operationId": str(context.operation_id),
            }
            sys.stdout.write(json.dumps(payload) + "\n")
            sys.stdout.flush()
            return True
        except Exception:
            # In particular, never print an arbitrary stdout exception message.
            return False
