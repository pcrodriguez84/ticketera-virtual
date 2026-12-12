"""Hand off the two empty B6 decoy schemas after Identity's guarded migration."""

import os
from pathlib import Path

import psycopg
from psycopg import sql

from integration.compose_runtime import ADMIN, HOST, document, private_logging


def main():
    private_logging()
    admin = document(ADMIN / 'credentials.json')
    run = admin['run_id']
    if run != os.environ['IDENTITY_B6_RUN_ID']:
        raise ValueError('different run')
    database = 'identity_b6_test_' + run
    with psycopg.connect(host=HOST, dbname=database, user='identity_admin_' + run,
                         password=admin['password'], connect_timeout=5) as conn:
        if conn.execute('SELECT run_id, nonce FROM identity_fixture.marker').fetchall() != [(run, admin['marker'])]:
            raise ValueError('wrong fixture')
        for schema, domain in [('events', 'event'), ('sales', 'sales')]:
            ns = sql.Identifier(schema)
            for suffix in ('migrator', 'app'):
                role = sql.Identifier(f'{domain}_{suffix}')
                password = os.environ[f'{domain}_{suffix}'.upper()]
                conn.execute(sql.SQL('CREATE ROLE {} LOGIN NOINHERIT PASSWORD {}').format(role, sql.Literal(password)))
                conn.execute(sql.SQL('GRANT CONNECT ON DATABASE {} TO {}').format(sql.Identifier(database), role))
            migrator = sql.Identifier(domain + '_migrator')
            runtime = sql.Identifier(domain + '_app')
            # These exact tables were just created by the B6 setup job. No CASCADE.
            conn.execute(sql.SQL('DROP TABLE {}.probe, {}.alembic_version').format(ns, ns))
            conn.execute(sql.SQL('REVOKE USAGE ON SCHEMA {} FROM {}').format(ns, sql.Identifier('identity_migrator_' + run)))
            conn.execute(sql.SQL('ALTER SCHEMA {} OWNER TO {}').format(ns, migrator))
            conn.execute(sql.SQL('GRANT USAGE ON SCHEMA {} TO {}').format(ns, runtime))
        if os.environ.get('PROVISION_ASSISTANT') == '1':
            conn.execute(Path('/jobs/assistant-provision.sql').read_text())
            for name in ('assistant_migrator', 'assistant_runtime'):
                conn.execute(sql.SQL('ALTER ROLE {} PASSWORD {}').format(
                    sql.Identifier(name), sql.Literal(os.environ[name.upper()])))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        raise SystemExit('domain setup failed: ' + type(exc).__name__) from None
