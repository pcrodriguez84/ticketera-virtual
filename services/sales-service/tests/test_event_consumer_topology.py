import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TOPOLOGY_PATH = ROOT / "integration/etapa-1/topology.py"
SPEC = importlib.util.spec_from_file_location("etapa1_topology", TOPOLOGY_PATH)
topology = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(topology)


def test_management_paths_join_api_base_exactly_once(monkeypatch) -> None:
    calls = []
    monkeypatch.setenv("SALES_BROKER_PASSWORD", "fixture-password")
    monkeypatch.setattr(
        topology,
        "management_request",
        lambda method, path, payload: calls.append((method, path, payload)),
    )

    topology.provision_sales_consumer()

    base_url = "http://rabbitmq:15672/api"
    assert base_url + calls[0][1] == ("http://rabbitmq:15672/api/users/sales-consumer")
    assert base_url + calls[1][1] == (
        "http://rabbitmq:15672/api/permissions/%2F/sales-consumer"
    )
    assert calls[1][2] == {
        "configure": "^$",
        "write": "^$",
        "read": "^sales\\.event-published$",
    }


def test_sales_queue_and_dlq_are_durable_and_bound(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(topology, "provision_sales_consumer", lambda: None)
    channel = type(
        "Channel",
        (),
        {
            "exchange_declare": lambda self, **kwargs: calls.append(
                ("exchange", kwargs)
            ),
            "queue_declare": lambda self, **kwargs: calls.append(("queue", kwargs)),
            "queue_bind": lambda self, *args: calls.append(("binding", args)),
        },
    )()

    topology.declare_topology(channel)

    queues = {call[1]["queue"]: call[1] for call in calls if call[0] == "queue"}
    main = queues["sales.event-published"]
    assert main["durable"] is True
    assert main["arguments"] == {
        "x-dead-letter-exchange": "ticketera.sales.dead",
        "x-dead-letter-routing-key": "sales.event-published.dead",
    }
    assert queues["sales.event-published.dlq"]["durable"] is True
    bindings = [call[1] for call in calls if call[0] == "binding"]
    assert (
        "sales.event-published",
        "ticketera.events",
        "event.published.v1",
    ) in bindings
    assert (
        "sales.event-published.dlq",
        "ticketera.sales.dead",
        "sales.event-published.dead",
    ) in bindings
