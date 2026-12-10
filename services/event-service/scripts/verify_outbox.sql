-- Read-only verification for Etapa 7 integration DB (discardable)
SELECT id, aggregate_id, event_type, status, attempts, available_at, locked_by, last_error, created_at, published_at
FROM events.outbox_messages
ORDER BY created_at DESC
LIMIT 50;

SELECT id, status, version, published_at, updated_at
FROM events.events
ORDER BY updated_at DESC
LIMIT 50;
