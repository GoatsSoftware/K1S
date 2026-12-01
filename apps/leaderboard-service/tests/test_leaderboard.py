"""Leaderboard service tests."""

import leaderboard_pb2
import pytest


class TestLeaderboardService:
    """Test cases for leaderboard service."""

    def test_import_proto(self):
        """Test that proto messages can be imported."""
        req = leaderboard_pb2.RecordScoreRequest(player_name="Test Player", score=100)
        assert req.player_name == "Test Player"
        assert req.score == 100

    def test_score_entry_creation(self):
        """Test ScoreEntry message creation."""
        entry = leaderboard_pb2.ScoreEntry(
            player_name="Alice",
            score=250,
            timestamp=1234567890,
        )
        assert entry.player_name == "Alice"
        assert entry.score == 250
        assert entry.timestamp == 1234567890

    @pytest.mark.unit
    def test_get_top_scores_response(self):
        """Test GetTopScoresResponse message creation."""
        entry1 = leaderboard_pb2.ScoreEntry(
            player_name="Alice",
            score=300,
            timestamp=1234567890,
        )
        entry2 = leaderboard_pb2.ScoreEntry(
            player_name="Bob",
            score=250,
            timestamp=1234567891,
        )
        resp = leaderboard_pb2.GetTopScoresResponse(scores=[entry1, entry2])
        assert len(resp.scores) == 2
        assert resp.scores[0].player_name == "Alice"


class TestScoreStore:
    def test_top_is_sorted_and_capped(self):
        from store import ScoreStore

        store = ScoreStore()
        for i in range(15):
            store.record(f"p{i}", i)
        top = store.top()
        assert [s["score"] for s in top] == list(range(14, 4, -1))
        assert len(store.top(3)) == 3

    def test_record_is_idempotent_per_event(self):
        from store import ScoreStore

        store = ScoreStore()
        assert store.record("Alice", 5, event_id="e1") is True
        assert store.record("Alice", 5, event_id="e1") is False
        assert len(store.top()) == 1


class TestKafkaHandler:
    def test_game_over_event_is_recorded_once(self):
        from main import LeaderboardServicer
        from store import ScoreStore

        servicer = LeaderboardServicer(store=ScoreStore())
        payload = {"player_name": "Alice", "score": 42}
        servicer.on_game_over("evt-1", payload)
        servicer.on_game_over("evt-1", payload)
        resp = servicer.GetTopScores(leaderboard_pb2.GetTopScoresRequest(limit=10), None)
        assert [(e.player_name, e.score) for e in resp.scores] == [("Alice", 42)]
