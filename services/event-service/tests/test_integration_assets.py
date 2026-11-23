from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_integration_compose_exists_and_uses_isolated_project():
    text = (ROOT / "docker-compose.integration.yml").read_text()
    assert "name: ticketera-es7" in text
    assert "postgres-integration:" in text
    assert "event-service-api:" in text
    assert "event-service-worker:" in text
    assert "ticketera_es7_postgres_data" in text
    assert (
        "EVENT_SERVICE_RABBITMQ_EXCHANGE: "
        "${EVENT_SERVICE_RABBITMQ_EXCHANGE:-es7.integration.events}" in text
    )
    assert "ticketera_shared:" in text
    assert "external: true" in text
    assert "name: ticketera_default" in text
    assert "smoke-runner:" in text
    assert 'profiles: ["smoke"]' in text
    assert "@rabbitmq:5672/" in text
    assert "host.docker.internal" not in text


def test_env_example_has_no_real_credentials_and_targets_discardable_db():
    text = (ROOT / "env.integration.example").read_text()
    assert "event_service_integration" in text
    assert "postgres-integration:5432" in text
    assert "es7.integration.events" in text
    assert "@rabbitmq:5672/" in text
    assert "cambiar_password_rabbitmq" in text
    assert "ticketera_dev" not in text
    assert "host.docker.internal" not in text


def test_mocks_exist():
    assert (ROOT / "integration/jwks-mock/server.py").exists()
    assert (ROOT / "integration/sales-mock/server.py").exists()
    assert (ROOT / "scripts/smoke_integration.py").exists()
