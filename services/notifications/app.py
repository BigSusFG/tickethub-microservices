import json
import os
import threading
import time
from collections import deque

import pika
from fastapi import FastAPI

RABBITMQ_URL = os.getenv("RABBITMQ_URL", "amqp://guest:guest@rabbitmq:5672/")
QUEUE = "tickethub.events"
app = FastAPI(title="Notification Service", version="1.0.0")
messages = deque(maxlen=100)


def consume():
    while True:
        try:
            connection = pika.BlockingConnection(pika.URLParameters(RABBITMQ_URL))
            channel = connection.channel()
            channel.queue_declare(queue=QUEUE, durable=True)

            def callback(ch, method, properties, body):
                event = json.loads(body.decode())
                payload = event.get("payload", {})
                messages.appendleft(
                    {
                        "event_type": event.get("event_type"),
                        "user_email": payload.get("user_email"),
                        "order_id": payload.get("id"),
                        "status": payload.get("status"),
                    }
                )
                print(f"Notification event: {event}", flush=True)
                ch.basic_ack(delivery_tag=method.delivery_tag)

            channel.basic_qos(prefetch_count=10)
            channel.basic_consume(queue=QUEUE, on_message_callback=callback)
            channel.start_consuming()
        except Exception as exc:
            print(f"Notification consumer retry: {exc}", flush=True)
            time.sleep(2)


threading.Thread(target=consume, daemon=True).start()


@app.get("/health")
def health():
    return {"service":"notifications","status":"UP"}


@app.get("/notifications")
def list_notifications(user_email: str | None = None):
    items = list(messages)
    if user_email:
        items = [m for m in items if m.get("user_email") == user_email]
    return items
