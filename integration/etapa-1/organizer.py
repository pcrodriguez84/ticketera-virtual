import os

from sqlalchemy import text

from integration.compose_runtime import TESTING, document, engine

# Uses B6's Identity-only fixture role. No elevated role in public registration.
db = engine(document(TESTING / 'credentials.json'))
with db.begin() as conn:
    result = conn.execute(text('''
        INSERT INTO identity.user_roles(user_id, role)
        SELECT id, 'EVENT_OWNER' FROM identity.users WHERE email = :email
    '''), {'email': os.environ['ETAPA_G_OWNER_EMAIL']})
    if result.rowcount != 1:
        raise SystemExit('expected exactly one organizer')
