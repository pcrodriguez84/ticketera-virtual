import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import quote

import pika

EVENT_EXCHANGE = "ticketera.events"
EVENT_ROUTING_KEY = "event.published.v1"
SALES_QUEUE = "sales.event-published"
SALES_DLX = "ticketera.sales.dead"
SALES_DLQ = "sales.event-published.dlq"
SALES_DLQ_ROUTING_KEY = "sales.event-published.dead"


def connect():
    # Rabbit's node can answer ping before its AMQP listener accepts clients.
    for _attempt in range(30):
        try:
            return pika.BlockingConnection(pika.URLParameters(os.environ["AMQP_URL"]))
        except pika.exceptions.AMQPConnectionError:
            time.sleep(1)
    raise SystemExit("AMQP unavailable")


def management_request(method, path, payload):
    base_url = os.environ.get(
        "AMQP_MANAGEMENT_URL", "http://rabbitmq:15672/api"
    ).rstrip("/")
    credentials = (
        f"{os.environ['BROKER_USERNAME']}:{os.environ['BROKER_PASSWORD']}"
    ).encode()
    request = urllib.request.Request(
        f"{base_url}{path}",
        data=json.dumps(payload).encode(),
        method=method,
        headers={
            "Authorization": "Basic " + base64.b64encode(credentials).decode(),
            "Content-Type": "application/json",
        },
    )
    for _attempt in range(30):
        try:
            with urllib.request.urlopen(request, timeout=3) as response:
                if response.status not in (200, 201, 204):
                    raise SystemExit("RabbitMQ management provisioning failed")
                return
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, TimeoutError):
            time.sleep(1)
    raise SystemExit("RabbitMQ management unavailable")


def provision_sales_consumer():
    management_request(
        "PUT",
        "/users/" + quote("sales-consumer", safe=""),
        {"password": os.environ["SALES_BROKER_PASSWORD"], "tags": ""},
    )
    management_request(
        "PUT",
        "/permissions/%2F/" + quote("sales-consumer", safe=""),
        {
            "configure": "^$",
            "write": "^$",
            "read": "^sales\\.event-published$",
        },
    )


def declare_topology(channel):
    channel.exchange_declare(
        exchange=EVENT_EXCHANGE, exchange_type="topic", durable=True
    )
    channel.queue_declare(queue="etapa1.probe", durable=True)
    channel.queue_bind("etapa1.probe", EVENT_EXCHANGE, EVENT_ROUTING_KEY)

    channel.exchange_declare(exchange=SALES_DLX, exchange_type="direct", durable=True)
    channel.queue_declare(queue=SALES_DLQ, durable=True)
    channel.queue_bind(SALES_DLQ, SALES_DLX, SALES_DLQ_ROUTING_KEY)
    channel.queue_declare(
        queue=SALES_QUEUE,
        durable=True,
        arguments={
            "x-dead-letter-exchange": SALES_DLX,
            "x-dead-letter-routing-key": SALES_DLQ_ROUTING_KEY,
        },
    )
    channel.queue_bind(SALES_QUEUE, EVENT_EXCHANGE, EVENT_ROUTING_KEY)
    provision_sales_consumer()


def observe(channel, threshold):
    # Passive observation: no consumer and no acknowledgements in the probe.
    for _attempt in range(30):
        count = channel.queue_declare("etapa1.probe", passive=True).method.message_count
        if threshold == "count" or count > int(threshold):
            print(count)
            return
        time.sleep(1)
    raise SystemExit("FAIL outbox: no new message in probe queue")


def main():
    with connect() as connection:
        channel = connection.channel()
        if len(sys.argv) > 1:
            observe(channel, sys.argv[1])
        else:
            declare_topology(channel)


if __name__ == "__main__":
    main()
