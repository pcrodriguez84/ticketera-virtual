"""Administrative adapter. Production accreditation deliberately unavailable."""

import logging

import psycopg
from psycopg.pq import TransactionStatus

from integration.connections import IntegrationError, _client_environment
from integration.contracts import ErrorCode
from integration.fixture import AdminPhase as P
from integration.fixture import AdminScope as S
from integration.fixture import build_bootstrap_plan


def _accredit_setup(request):
    raise IntegrationError(ErrorCode.PROVENANCE_UNAVAILABLE)


def _connect(request, database, autocommit=False):
    d = request.manifest.destination
    return psycopg.connect(
        host=d.host,
        port=d.port,
        dbname=database,
        user=f"identity_admin_{request.manifest.run_id}",
        password=request.administrator_password,
        autocommit=autocommit,
        connect_timeout=5,
        sslmode="disable",
        gssencmode="disable",
        channel_binding="disable",
    )


def _validate(connection, request, database):
    d = request.manifest.destination
    admin = f"identity_admin_{request.manifest.run_id}"
    info = connection.info
    if (info.host, info.hostaddr, info.port, info.dbname, info.user) != (
        d.host,
        d.host,
        d.port,
        database,
        admin,
    ):
        raise IntegrationError(ErrorCode.DRIVER_MISMATCH)
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT current_database(), session_user, current_user, "
            "current_setting('server_version_num')::integer, system_identifier::text "
            "FROM pg_catalog.pg_control_system()"
        )
        row = cursor.fetchone()
        if (
            row != (database, admin, admin, row[3], request.cluster_system_identifier)
            or type(row[3]) is not int
            or row[3] // 10000 != 17
        ):
            raise IntegrationError(ErrorCode.UNTRUSTED_CONTEXT)
        cursor.execute(
            "SELECT name, setting FROM pg_catalog.pg_settings WHERE name IN "
            "('log_statement','log_parameter_max_length',"
            "'log_parameter_max_length_on_error','log_min_duration_statement',"
            "'log_min_duration_sample','log_transaction_sample_rate',"
            "'log_min_error_statement','shared_preload_libraries',"
            "'session_preload_libraries','local_preload_libraries')"
        )
        settings = dict(cursor.fetchall())
        if settings != {
            "log_statement": "none",
            "log_parameter_max_length": "0",
            "log_parameter_max_length_on_error": "0",
            "log_min_duration_statement": "-1",
            "log_min_duration_sample": "-1",
            "log_transaction_sample_rate": "0",
            "log_min_error_statement": "panic",
            "shared_preload_libraries": "",
            "session_preload_libraries": "",
            "local_preload_libraries": "",
        }:
            raise IntegrationError(ErrorCode.UNSAFE_LOGGING)


def _steps(connection, steps, request):
    from integration.contracts import RunManifest, revalidate_model

    with connection.cursor() as cursor:
        for step in steps:
            revalidate_model(RunManifest, request.manifest)
            statement, bindings = step._materialize()
            cursor.execute(statement, bindings)


def bootstrap(request):
    connections = []
    code = None
    try:
        from integration.contracts import revalidate_model
        from integration.runtime_contracts import SetupRequest
        from integration.selection import select_nodes

        request = revalidate_model(SetupRequest, request)
        select_nodes(request.manifest, request.scenario)
        _accredit_setup(request)
        _client_environment()
        if logging.getLogger("psycopg").isEnabledFor(logging.INFO):
            raise IntegrationError(ErrorCode.UNSAFE_LOGGING)
        plan = build_bootstrap_plan(
            request.manifest, request.secrets(), request.scenario
        )
        roles = tuple(s for s in plan.steps if s.phase is P.ROLES)
        database = tuple(s for s in plan.steps if s.phase is P.DATABASE)
        target = tuple(s for s in plan.steps if s.scope is S.TARGET_DATABASE)
        if (
            not roles
            or len(database) != 1
            or any(s.scope is not S.CLUSTER or s.autocommit for s in roles)
            or not database[0].autocommit
            or any(s.autocommit for s in target)
            or plan.steps != roles + database + target
        ):
            raise IntegrationError(ErrorCode.INVALID_CONTRACT)
        cluster = _connect(request, "postgres")
        connections.append(cluster)
        with cluster.transaction():
            _validate(cluster, request, "postgres")
            _steps(cluster, roles, request)
        create = _connect(request, "postgres", True)
        connections.append(create)
        _validate(create, request, "postgres")
        if create.info.transaction_status is not TransactionStatus.IDLE:
            raise IntegrationError(ErrorCode.UNSAFE_ENVIRONMENT)
        _steps(create, database, request)
        destination = _connect(request, plan.database)
        connections.append(destination)
        with destination.transaction():
            _validate(destination, request, plan.database)
            _steps(destination, target, request)
            revalidate_model(SetupRequest, request)
    except IntegrationError as error:
        code = error.code
    except Exception:
        code = ErrorCode.VERIFICATION_FAILED
    finally:
        for connection in reversed(connections):
            try:
                connection.close()
            except Exception:
                code = ErrorCode.CLEANUP_FAILED
    if code is not None:
        raise IntegrationError(code)
