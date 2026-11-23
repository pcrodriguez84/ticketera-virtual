import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "smoke_integration.py"


def load_module():
    spec = importlib.util.spec_from_file_location("smoke_integration", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_smoke_script_loads_and_has_commands():
    mod = load_module()
    assert hasattr(mod, "cmd_smoke")
    assert hasattr(mod, "cmd_unroutable")
    cfg = mod.Config.from_env()
    assert cfg.exchange == "es7.integration.events"
    assert cfg.routing_key == "event.published.v1"
    assert cfg.api_base == "http://event-service-api:8000"
    assert cfg.rabbitmq_url.startswith("amqp://")
    assert "@rabbitmq:5672/" in cfg.rabbitmq_url


def test_assert_publish_contract_accepts_expected_payload():
    mod = load_module()
    msg = {
        "messageId": "m1",
        "eventId": "e1",
        "version": 1,
        "occurredAt": "2026-11-22T00:00:00Z",
        "data": {
            "title": "T",
            "startsAt": "2026-11-22T01:00:00Z",
            "endsAt": "2026-11-22T02:00:00Z",
            "venue": {"name": "V", "city": "C"},
        },
    }
    mod.assert_publish_contract(msg, "e1")
