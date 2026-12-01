"""Leaderboard service implementation."""

import os
import sys
from concurrent import futures
from pathlib import Path

import grpc
import leaderboard_pb2
import leaderboard_pb2_grpc
from store import ScoreStore

# Shared code lives in apps/common (monorepo) or next to main.py (Docker image).
_common = Path(__file__).resolve().parent.parent / "common"
if _common.is_dir():
    sys.path.append(str(_common))

import events  # noqa: E402


class LeaderboardServicer(leaderboard_pb2_grpc.LeaderboardServiceServicer):
    """Leaderboard service implementation."""

    def __init__(self, store=None):
        self.store = store if store is not None else ScoreStore()

    def RecordScore(self, request, context):
        """Record a player's score."""
        if not request.player_name or request.score < 0:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid player name or score")

        self.store.record(request.player_name, request.score)
        return leaderboard_pb2.RecordScoreResponse(
            success=True, message=f"Score recorded for {request.player_name}"
        )

    def GetTopScores(self, request, context):
        """Get top scores from leaderboard."""
        entries = [leaderboard_pb2.ScoreEntry(**score) for score in self.store.top(request.limit)]
        return leaderboard_pb2.GetTopScoresResponse(scores=entries)

    def on_game_over(self, event_id, payload):
        """Kafka handler: record the final score published by the game service."""
        score = int(payload["score"])
        name = str(payload.get("player_name") or "Anonymous")[:32]
        if self.store.record(name, score, event_id=event_id):
            print(f"[leaderboard] recorded {name}: {score} (event {event_id})")


def serve():
    """Start the gRPC server."""
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    servicer = LeaderboardServicer()
    leaderboard_pb2_grpc.add_LeaderboardServiceServicer_to_server(servicer, server)
    server.add_insecure_port("[::]:50052")
    print("Leaderboard Service listening on port 50052...")
    server.start()

    consumer = None
    if events.enabled():
        consumer = events.EventConsumer(
            {events.GAME_OVER: servicer.on_game_over},
            group_id=os.environ.get("KAFKA_GROUP_ID", "leaderboard-service"),
        )
        consumer.start()
        print(f"Consuming '{events.TOPIC}' from Kafka at {events.bootstrap_servers()}")
    print(f"Score storage: {servicer.store.backend}")

    try:
        server.wait_for_termination()
    finally:
        if consumer is not None:
            consumer.stop()


if __name__ == "__main__":
    serve()
