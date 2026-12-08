"""Static node policy. Caller supplied pytest expressions are never accepted."""

from dataclasses import dataclass

from integration.contracts import ContractError, RunManifest, revalidate_model
from integration.contracts import VerificationOperation as V
from integration.fixture import FixtureScenario as S


@dataclass(frozen=True)
class Node:
    path: str
    operations: tuple[V, ...]
    scenario: S = S.BASELINE


def _node(module, function, *operations, scenario=S.BASELINE):
    return Node(f"integration/{module}.py::{function}", operations, scenario)


NODES = (
    _node(
        "test_migration_transactions",
        "test_upgrade_atomicity_and_new_connection_audit",
        V.UPGRADE_ROLLBACK,
        V.UPGRADE_ROLLBACK_AUDIT,
    ),
    _node(
        "test_migration_transactions",
        "test_downgrade_atomicity_and_new_connection_audit",
        V.DOWNGRADE_ROLLBACK,
        V.DOWNGRADE_ROLLBACK_AUDIT,
    ),
    _node(
        "test_migrations_postgres",
        "test_upgrade_current_check_and_downgrade_cycle",
        V.CYCLE,
    ),
    _node("test_migrations_postgres", "test_catalog_and_version_table", V.CATALOG),
    _node(
        "test_migrations_postgres",
        "test_current_check_and_foreign_isolation",
        V.READ_ONLY_ISOLATION,
    ),
    _node(
        "test_migrations_postgres",
        "test_controlled_autogeneration_difference_is_detected_and_restored",
        V.AUTOGENERATION_DIVERGENCE,
    ),
    _node(
        "test_postgres_constraints", "test_pk_fk_unique_check_not_null", V.CONSTRAINTS
    ),
    _node(
        "test_postgres_constraints",
        "test_uuid_timestamptz_collation_and_unicode",
        V.TYPES_COLLATION,
    ),
    *(
        _node(
            "test_postgres_privileges",
            f"test_marker_accreditation[VerificationOperation.{op.name}]",
            op,
            scenario=scenario,
        )
        for op, scenario in (
            (V.MARKER_VALID, S.BASELINE),
            (V.MARKER_INVALID, S.BASELINE),
            (V.MARKER_ABSENT, S.MARKER_ABSENT),
            (V.MARKER_OWNER, S.MARKER_OWNER),
        )
    ),
    *(
        _node(
            "test_postgres_privileges",
            f"test_excessive_privileges_are_rejected[VerificationOperation.{op.name}]",
            op,
            scenario=S(op.value.removeprefix("verify_")),
        )
        for op in (
            V.COLUMN_INSERT,
            V.COLUMN_UPDATE,
            V.COLUMN_REFERENCES,
            V.PUBLIC_COLUMN_UPDATE,
            V.INHERITED_COLUMN_UPDATE,
            V.MAINTAIN,
            V.MEMBERSHIP,
        )
    ),
)


def select_nodes(manifest, scenario):
    manifest = revalidate_model(RunManifest, manifest)
    if type(scenario) is not S or any(type(op) is not V for op in manifest.operations):
        raise ContractError()
    permitted = set(manifest.operations)
    selected = tuple(
        n for n in NODES if n.scenario is scenario and set(n.operations) <= permitted
    )
    covered = {op for node in selected for op in node.operations}
    if (
        covered != permitted
        or not selected
        or (scenario is not S.BASELINE and len(selected) != 1)
    ):
        raise ContractError()
    return selected
