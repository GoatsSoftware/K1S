"""Event bus tests (no broker needed)."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import events  # noqa: E402


class FakeProducer:
    def __init__(self, fail=False):
        self.fail = fail
        self.messages = []

    def produce(self, topic, key, value, callback):
        self.messages.append((topic, key, json.loads(value)))
        callback(RuntimeError("boom") if self.fail else None, None)

    def flush(self, timeout):
        return 0


def test_publish_is_noop_without_kafka(monkeypatch):
    monkeypatch.delenv("KAFKA_BOOTSTRAP_SERVERS", raising=False)
    publisher = events.EventPublisher()
    assert publisher.active is False
    assert publisher.publish("game_over", {"score": 1}) is False


def test_publish_sends_json_event():
    producer = FakeProducer()
    assert events.EventPublisher(producer=producer).publish("game_over", {"score": 3}, key="a")
    topic, key, event = producer.messages[0]
    assert (topic, key, event["type"], event["payload"]) == (
        events.TOPIC,
        "a",
        "game_over",
        {"score": 3},
    )
    assert event["id"]


def test_publish_reports_delivery_failure():
    assert not events.EventPublisher(producer=FakeProducer(fail=True)).publish("x", {})


def test_consumer_dispatches_and_skips_malformed():
    received = []
    consumer = events.EventConsumer(
        {"game_over": lambda event_id, payload: received.append((event_id, payload))},
        group_id="test",
        consumer=object(),
    )
    consumer.handle(b"not json")
    consumer.handle(json.dumps({"id": "1", "type": "other", "payload": {}}).encode())
    consumer.handle(json.dumps({"id": "2", "type": "game_over", "payload": {"score": 9}}).encode())
    assert received == [("2", {"score": 9})]
