"""Kafka event bus shared by the microservices (JSON events on a single topic).

Kafka is optional: without KAFKA_BOOTSTRAP_SERVERS, `enabled()` is False and
publishing is a no-op, so services still run locally without a broker.
"""

import json
import os
import threading
import time
import uuid

TOPIC = os.environ.get("KAFKA_TOPIC", "game.events")
GAME_OVER = "game_over"


def bootstrap_servers() -> str:
    return os.environ.get("KAFKA_BOOTSTRAP_SERVERS", "").strip()


def enabled() -> bool:
    return bool(bootstrap_servers())


def make_event(event_type: str, payload: dict) -> dict:
    return {
        "id": str(uuid.uuid4()),
        "type": event_type,
        "timestamp": int(time.time() * 1000),
        "payload": payload,
    }


class EventPublisher:
    """Publishes events to Kafka; no-op when Kafka is not configured."""

    def __init__(self, producer=None, topic: str = TOPIC):
        self.topic = topic
        self._producer = producer
        if self._producer is None and enabled():
            from confluent_kafka import Producer

            self._producer = Producer(
                {"bootstrap.servers": bootstrap_servers(), "enable.idempotence": True}
            )

    @property
    def active(self) -> bool:
        return self._producer is not None

    def publish(self, event_type: str, payload: dict, key: str = "") -> bool:
        """Send an event; returns True when Kafka acknowledged it."""
        if self._producer is None:
            return False
        event = make_event(event_type, payload)
        delivered = []

        def on_delivery(err, _msg):
            delivered.append(err is None)
            if err is not None:
                print(f"[events] delivery failed: {err}")

        try:
            self._producer.produce(
                self.topic,
                key=key or None,
                value=json.dumps(event).encode(),
                callback=on_delivery,
            )
            self._producer.flush(5)
        except Exception as error:  # broker down, queue full...
            print(f"[events] publish failed: {error}")
            return False
        return bool(delivered) and all(delivered)


class EventConsumer:
    """Consumes events in a background thread and dispatches them to handlers."""

    def __init__(self, handlers: dict, group_id: str, consumer=None, topic: str = TOPIC):
        self.handlers = handlers
        self.topic = topic
        self._stop = threading.Event()
        self._thread = None
        self._consumer = consumer
        if self._consumer is None:
            from confluent_kafka import Consumer

            self._consumer = Consumer(
                {
                    "bootstrap.servers": bootstrap_servers(),
                    "group.id": group_id,
                    "auto.offset.reset": "earliest",
                    "enable.auto.commit": False,
                }
            )

    def handle(self, raw: bytes) -> None:
        """Decode one message and call the handler registered for its type.

        Malformed messages are skipped; handler errors propagate so the caller retries.
        """
        try:
            event = json.loads(raw)
            handler = self.handlers.get(event["type"])
            event_id, payload = event["id"], event["payload"]
        except (ValueError, KeyError, TypeError) as error:
            print(f"[events] skipping malformed event: {error}")
            return
        if handler is not None:
            handler(event_id, payload)

    def run(self) -> None:
        from confluent_kafka import TopicPartition

        self._consumer.subscribe([self.topic])
        while not self._stop.is_set():
            msg = self._consumer.poll(1.0)
            if msg is None:
                continue
            if msg.error():
                print(f"[events] consumer error: {msg.error()}")
                continue
            try:
                self.handle(msg.value())
            except Exception as error:  # rewind so the message is redelivered
                print(f"[events] handler failed, will retry: {error}")
                self._consumer.seek(TopicPartition(msg.topic(), msg.partition(), msg.offset()))
                time.sleep(1)
                continue
            self._consumer.commit(message=msg, asynchronous=False)
        self._consumer.close()

    def start(self) -> None:
        self._thread = threading.Thread(target=self.run, name="event-consumer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
