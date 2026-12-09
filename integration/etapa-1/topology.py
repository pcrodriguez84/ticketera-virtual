import os
import sys
import time

import pika

# Rabbit's node can answer ping before its AMQP listener accepts clients.
for attempt in range(30):
    try:
        conn = pika.BlockingConnection(pika.URLParameters(os.environ['AMQP_URL']))
        break
    except pika.exceptions.AMQPConnectionError:
        time.sleep(1)
else:
    raise SystemExit('AMQP unavailable')

with conn:
    channel = conn.channel()
    if len(sys.argv) > 1:
        # Passive observation: no consumer and no acknowledgements in Block A.
        for _ in range(30):
            count = channel.queue_declare('etapa1.probe', passive=True).method.message_count
            if sys.argv[1] == 'count' or count > int(sys.argv[1]):
                print(count)
                break
            time.sleep(1)
        else:
            raise SystemExit('FAIL outbox: no new message in probe queue')
        sys.exit(0)
    channel.exchange_declare(exchange='ticketera.events', exchange_type='topic', durable=True)
    channel.queue_declare(queue='etapa1.probe', durable=True)
    channel.queue_bind('etapa1.probe', 'ticketera.events', 'event.published.v1')
