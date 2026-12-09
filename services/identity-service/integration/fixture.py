"""Administrative SQL plans only. There is deliberately no executor or connector.

Private statements/bindings are secret-bearing execution material, never evidence.
A future reviewed administrative adapter must authenticate Docker provenance,
server identity and logging BEFORE materializing or executing this plan.
"""

from dataclasses import dataclass, field
from enum import Enum

from psycopg import sql
from pydantic import SecretStr

from integration.contracts import (
    ContractError,
    MigratorSecrets,
    RunManifest,
    VerificationOperation,
    revalidate_model,
)


class FixtureScenario(Enum):
    BASELINE = "baseline"
    MARKER_ABSENT = "marker_absent"
    MARKER_OWNER = "marker_owner"
    COLUMN_INSERT = "column_insert"
    COLUMN_UPDATE = "column_update"
    COLUMN_REFERENCES = "column_references"
    MAINTAIN = "maintain"
    PUBLIC_COLUMN_UPDATE = "public_column_update"
    INHERITED_COLUMN_UPDATE = "inherited_column_update"
    MEMBERSHIP = "membership"


class AdminScope(Enum):
    CLUSTER = "cluster"
    TARGET_DATABASE = "target_database"


class AdminPhase(Enum):
    ROLES = "roles"
    DATABASE = "database_autocommit"
    HARDEN = "harden"
    SCHEMAS = "schemas"
    MARKER = "marker"
    DECOYS = "decoys"
    NEGATIVE_SCENARIO = "negative_scenario"


@dataclass(frozen=True, repr=False)
class AdminStep:
    phase: AdminPhase
    scope: AdminScope
    autocommit: bool
    _sql: sql.Composable = field(repr=False)
    _bindings: tuple = field(default=(), repr=False)
    _password_role: str | None = field(default=None, repr=False)
    _password: SecretStr | None = field(default=None, repr=False)

    def _materialize(self):
        # CREATE/ALTER ROLE PASSWORD cannot use a server-side bind. Only this
        # fixed DDL uses client-side Literal, never string concatenation.
        if self._password_role is not None:
            statement = sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                sql.Identifier(self._password_role),
                sql.Literal(self._password.get_secret_value()),
            )
            return statement, ()
        bindings = tuple(
            value.get_secret_value() if isinstance(value, SecretStr) else value
            for value in self._bindings
        )
        return self._sql, bindings


@dataclass(frozen=True)
class FixtureRoles:
    administrator: str
    control_owner: str
    decoy_owner: str
    migrator: str
    membership_owner: str | None


@dataclass(frozen=True)
class BootstrapPlan:
    run_id: str
    database: str
    roles: FixtureRoles
    scenario: FixtureScenario
    steps: tuple[AdminStep, ...] = field(repr=False)

    def outline(self):
        """Public metadata only; cannot execute SQL or reveal parameters."""
        return tuple((step.phase, step.scope, step.autocommit) for step in self.steps)


_SCENARIO_OPERATION = {
    FixtureScenario.MARKER_ABSENT: VerificationOperation.MARKER_ABSENT,
    FixtureScenario.MARKER_OWNER: VerificationOperation.MARKER_OWNER,
    FixtureScenario.COLUMN_INSERT: VerificationOperation.COLUMN_INSERT,
    FixtureScenario.COLUMN_UPDATE: VerificationOperation.COLUMN_UPDATE,
    FixtureScenario.COLUMN_REFERENCES: VerificationOperation.COLUMN_REFERENCES,
    FixtureScenario.MAINTAIN: VerificationOperation.MAINTAIN,
    FixtureScenario.PUBLIC_COLUMN_UPDATE: VerificationOperation.PUBLIC_COLUMN_UPDATE,
    FixtureScenario.INHERITED_COLUMN_UPDATE: (
        VerificationOperation.INHERITED_COLUMN_UPDATE
    ),
    FixtureScenario.MEMBERSHIP: VerificationOperation.MEMBERSHIP,
}


def build_bootstrap_plan(
    manifest: RunManifest,
    secrets: MigratorSecrets,
    scenario: FixtureScenario = FixtureScenario.BASELINE,
) -> BootstrapPlan:
    """Build for an absent database, never execute. Errors contain no inputs."""
    try:
        return _build(manifest, secrets, scenario)
    except Exception:
        pass
    raise ContractError()


def _build(manifest, secrets, scenario):
    manifest = revalidate_model(RunManifest, manifest)
    secrets = revalidate_model(MigratorSecrets, secrets)
    if type(scenario) is not FixtureScenario or secrets.run_id != manifest.run_id:
        raise ContractError()
    public = manifest.model_dump_json(warnings="error")
    if any(
        value.get_secret_value() in public
        for value in (secrets.password, secrets.fixture_nonce)
    ):
        raise ContractError()
    negative = _SCENARIO_OPERATION.get(scenario)
    if negative is not None and manifest.operations != (negative,):
        raise ContractError()
    if negative is None and any(
        op in _SCENARIO_OPERATION.values() for op in manifest.operations
    ):
        raise ContractError()
    run_id = manifest.run_id
    roles = FixtureRoles(
        administrator=f"identity_admin_{run_id}",
        control_owner=manifest.destination.fixture_owner,
        decoy_owner=f"identity_decoy_{run_id}",
        migrator=manifest.destination.username,
        membership_owner=f"identity_group_{run_id}"
        if scenario
        in (
            FixtureScenario.MEMBERSHIP,
            FixtureScenario.INHERITED_COLUMN_UPDATE,
        )
        else None,
    )
    return _sql_plan(run_id, manifest.destination.database, roles, scenario, secrets)


def build_compose_bootstrap_plan(
    run_id: str, secrets: MigratorSecrets
) -> BootstrapPlan:
    """Baseline SQL only; Docker inspection belongs to the Compose launcher.

    Does not grant a B3 capability or accept invented resource manifests.
    """
    secrets = revalidate_model(MigratorSecrets, secrets)
    if run_id != secrets.run_id:
        raise ContractError()
    roles = FixtureRoles(
        administrator=f"identity_admin_{run_id}",
        control_owner=f"identity_fixture_{run_id}",
        decoy_owner=f"identity_decoy_{run_id}",
        migrator=f"identity_migrator_{run_id}",
        membership_owner=None,
    )
    return _sql_plan(
        run_id, f"identity_b6_test_{run_id}", roles, FixtureScenario.BASELINE, secrets
    )


def _sql_plan(run_id, database, roles, scenario, secrets):
    steps = []

    def add(phase, template, *identifiers, bindings=()):
        steps.append(
            AdminStep(
                phase=phase,
                scope=AdminScope.CLUSTER
                if phase in (AdminPhase.ROLES, AdminPhase.DATABASE)
                else AdminScope.TARGET_DATABASE,
                autocommit=phase is AdminPhase.DATABASE,
                _sql=sql.SQL(template).format(
                    *(sql.Identifier(name) for name in identifiers)
                ),
                _bindings=bindings,
            )
        )

    # The administrator already exists, created by the isolated server bootstrap.
    # It is neither created nor granted to the migrator here.
    add(AdminPhase.ROLES, "SET LOCAL password_encryption='scram-sha-256'")
    for owner in (roles.control_owner, roles.decoy_owner, roles.membership_owner):
        if owner:
            add(
                AdminPhase.ROLES,
                "CREATE ROLE {} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                "NOREPLICATION NOBYPASSRLS",
                owner,
            )
    add(
        AdminPhase.ROLES,
        "CREATE ROLE {} LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE "
        "NOREPLICATION NOBYPASSRLS",
        roles.migrator,
    )
    steps.append(
        AdminStep(
            AdminPhase.ROLES,
            AdminScope.CLUSTER,
            False,
            sql.SQL(""),
            _password_role=roles.migrator,
            _password=secrets.password,
        )
    )
    add(
        AdminPhase.DATABASE,
        "CREATE DATABASE {} OWNER {} TEMPLATE template0 ENCODING 'UTF8' "
        "LC_COLLATE 'C' LC_CTYPE 'C' LOCALE_PROVIDER libc",
        database,
        roles.administrator,
    )
    add(
        AdminPhase.HARDEN,
        "REVOKE ALL ON DATABASE {} FROM PUBLIC",
        database,
    )
    add(
        AdminPhase.HARDEN,
        "GRANT CONNECT ON DATABASE {} TO {}",
        database,
        roles.migrator,
    )
    add(AdminPhase.HARDEN, "REVOKE CREATE ON SCHEMA public FROM PUBLIC")
    # PostgreSQL 17 grants PUBLIC UPDATE on this view in template0. Remove it
    # only in the new fixture database; keep the foreign-write guard exhaustive.
    add(AdminPhase.HARDEN, "REVOKE UPDATE ON pg_catalog.pg_settings FROM PUBLIC")
    for schema, owner in (
        ("identity", roles.migrator),
        ("identity_fixture", roles.control_owner),
        ("events", roles.decoy_owner),
        ("sales", roles.decoy_owner),
    ):
        add(AdminPhase.SCHEMAS, "CREATE SCHEMA {} AUTHORIZATION {}", schema, owner)
        add(AdminPhase.SCHEMAS, "REVOKE ALL ON SCHEMA {} FROM PUBLIC", schema)
    add(
        AdminPhase.MARKER,
        """
CREATE TABLE identity_fixture.marker (
    singleton smallint PRIMARY KEY DEFAULT 1 CHECK (singleton = 1),
    run_id text NOT NULL UNIQUE, nonce text COLLATE "C" NOT NULL
)
""",
    )
    marker_owner = (
        roles.decoy_owner
        if scenario is FixtureScenario.MARKER_OWNER
        else roles.control_owner
    )
    add(
        AdminPhase.MARKER,
        "ALTER TABLE identity_fixture.marker OWNER TO {}",
        marker_owner,
    )
    if scenario is not FixtureScenario.MARKER_ABSENT:
        add(
            AdminPhase.MARKER,
            "INSERT INTO identity_fixture.marker(singleton, run_id, nonce) "
            "VALUES (1, %s, %s)",
            bindings=(run_id, secrets.fixture_nonce),
        )
    add(AdminPhase.MARKER, "REVOKE ALL ON identity_fixture.marker FROM PUBLIC")
    add(
        AdminPhase.MARKER,
        "GRANT USAGE ON SCHEMA identity_fixture TO {}",
        roles.migrator,
    )
    add(
        AdminPhase.MARKER,
        "GRANT SELECT ON identity_fixture.marker TO {}",
        roles.migrator,
    )
    for schema in ("events", "sales"):
        add(
            AdminPhase.DECOYS,
            "CREATE TABLE {}.probe (id integer PRIMARY KEY, payload text NOT NULL)",
            schema,
        )
        add(
            AdminPhase.DECOYS,
            "ALTER TABLE {}.probe OWNER TO {}",
            schema,
            roles.decoy_owner,
        )
        add(AdminPhase.DECOYS, "REVOKE ALL ON {}.probe FROM PUBLIC", schema)
        add(
            AdminPhase.DECOYS,
            "CREATE TABLE {}.alembic_version (version_num varchar(32) PRIMARY KEY)",
            schema,
        )
        add(
            AdminPhase.DECOYS,
            "ALTER TABLE {}.alembic_version OWNER TO {}",
            schema,
            roles.decoy_owner,
        )
        add(AdminPhase.DECOYS, "REVOKE ALL ON {}.alembic_version FROM PUBLIC", schema)
        add(AdminPhase.DECOYS, "GRANT USAGE ON SCHEMA {} TO {}", schema, roles.migrator)
    grants = {
        FixtureScenario.COLUMN_INSERT: "GRANT INSERT(payload) ON events.probe TO {}",
        FixtureScenario.COLUMN_UPDATE: "GRANT UPDATE(payload) ON events.probe TO {}",
        FixtureScenario.COLUMN_REFERENCES: (
            "GRANT REFERENCES(payload) ON events.probe TO {}"
        ),
        FixtureScenario.MAINTAIN: "GRANT MAINTAIN ON events.probe TO {}",
    }
    if scenario in grants:
        add(AdminPhase.NEGATIVE_SCENARIO, grants[scenario], roles.migrator)
    elif scenario is FixtureScenario.PUBLIC_COLUMN_UPDATE:
        add(
            AdminPhase.NEGATIVE_SCENARIO,
            "GRANT UPDATE(payload) ON events.probe TO PUBLIC",
        )
    if roles.membership_owner:
        if scenario is FixtureScenario.INHERITED_COLUMN_UPDATE:
            add(
                AdminPhase.NEGATIVE_SCENARIO,
                "GRANT UPDATE(payload) ON events.probe TO {}",
                roles.membership_owner,
            )
            add(
                AdminPhase.NEGATIVE_SCENARIO,
                "GRANT {} TO {} WITH INHERIT TRUE, SET FALSE",
                roles.membership_owner,
                roles.migrator,
            )
        else:
            add(
                AdminPhase.NEGATIVE_SCENARIO,
                "GRANT {} TO {} WITH INHERIT FALSE, SET FALSE",
                roles.membership_owner,
                roles.migrator,
            )
    return BootstrapPlan(run_id, database, roles, scenario, tuple(steps))
