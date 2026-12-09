#!/usr/bin/env bash
set -eu
# Each migrator grants access only to its business objects, not Alembic.
PGPASSWORD=$EVENT_MIGRATOR psql -X -v ON_ERROR_STOP=1 -U event_migrator <<'SQL'
GRANT SELECT, INSERT, UPDATE ON events.events, events.outbox_messages TO event_app;
SQL
PGPASSWORD=$SALES_MIGRATOR psql -X -v ON_ERROR_STOP=1 -U sales_migrator <<'SQL'
GRANT SELECT, INSERT, UPDATE, DELETE ON sales.event_inventories, sales.zones, sales.seats, sales.reservations, sales.reservation_items, sales.idempotency_keys, sales.purchases, sales.tickets TO sales_app;
GRANT SELECT, INSERT ON sales.inbox_messages TO sales_app;
GRANT SELECT, INSERT, UPDATE ON sales.published_events TO sales_app;
SQL
