"""Tests for the /api/agent endpoints."""

import json
from unittest import mock


def _query_payload(**overrides):
    payload = {"query": "why is my pod crashing?"}
    payload.update(overrides)
    return payload


class TestAgentQuery:
    def test_successful_query(self, app_client):
        fake_result = {
            "answer": "The pod was OOMKilled.",
            "steps": [],
            "sources": ["oomkilled.md"],
            "provider": "ollama",
            "model": "qwen2.5:7b",
            "duration_ms": 12,
            "session_id": None,
            "agent_mode": "single-agent",
        }
        with mock.patch(
            "backend.api.agent.query_agent", new=mock.AsyncMock(return_value=fake_result)
        ):
            resp = app_client.post("/api/agent/query", json=_query_payload())

        assert resp.status_code == 200
        body = resp.json()
        assert body["answer"] == "The pod was OOMKilled."
        assert body["sources"] == ["oomkilled.md"]

    def test_empty_query_rejected(self, app_client):
        resp = app_client.post("/api/agent/query", json={"query": ""})
        assert resp.status_code == 422

    def test_missing_query_rejected(self, app_client):
        resp = app_client.post("/api/agent/query", json={})
        assert resp.status_code == 422

    def test_value_error_maps_to_400(self, app_client):
        with mock.patch(
            "backend.api.agent.query_agent",
            new=mock.AsyncMock(side_effect=ValueError("bad provider")),
        ):
            resp = app_client.post("/api/agent/query", json=_query_payload())
        assert resp.status_code == 400

    def test_connection_error_maps_to_503(self, app_client):
        with mock.patch(
            "backend.api.agent.query_agent",
            new=mock.AsyncMock(side_effect=ConnectionError("no ollama")),
        ):
            resp = app_client.post("/api/agent/query", json=_query_payload())
        assert resp.status_code == 503

    def test_timeout_maps_to_504(self, app_client):
        with mock.patch(
            "backend.api.agent.query_agent",
            new=mock.AsyncMock(side_effect=TimeoutError()),
        ):
            resp = app_client.post("/api/agent/query", json=_query_payload())
        assert resp.status_code == 504

    def test_unexpected_error_maps_to_500(self, app_client):
        with mock.patch(
            "backend.api.agent.query_agent",
            new=mock.AsyncMock(side_effect=RuntimeError("boom")),
        ):
            resp = app_client.post("/api/agent/query", json=_query_payload())
        assert resp.status_code == 500


class FakeAnswer:
    def __init__(self, text: str):
        self._text = text

    def __str__(self) -> str:
        return self._text


class FakeAgentNoStream:
    """An agent whose run() is awaitable but has no event stream (fallback path)."""

    class _Result:
        def __init__(self, text):
            self._text = text

        def __await__(self):
            async def _get():
                return FakeAnswer(self._text)

            return _get().__await__()

    def run(self, query):
        return self._Result("streamed final answer from runbook.md")


class TestAgentQueryStream:
    def _collect_events(self, response) -> list[dict]:
        events = []
        for line in response.text.splitlines():
            if line.startswith("data: "):
                events.append(json.loads(line[len("data: ") :]))
        return events

    def test_stream_fallback_produces_answer(self, app_client):
        with mock.patch("backend.api.agent.get_supervisor_agent", return_value=FakeAgentNoStream()):
            resp = app_client.post("/api/agent/query/stream", json=_query_payload())

        assert resp.status_code == 200
        events = self._collect_events(resp)
        types = [e["type"] for e in events]
        assert types[0] == "start"
        assert "answer" in types
        assert types[-1] == "done"
        answer_event = next(e for e in events if e["type"] == "answer")
        assert "streamed final answer" in answer_event["content"]

    def test_stream_records_session_history(self, app_client):
        from backend.core.memory import memory_manager

        with mock.patch("backend.api.agent.get_supervisor_agent", return_value=FakeAgentNoStream()):
            resp = app_client.post(
                "/api/agent/query/stream", json=_query_payload(session_id="stream-conv")
            )

        assert resp.status_code == 200
        assert "streamed final answer" in memory_manager.get_history_as_str("stream-conv")

    def test_stream_error_event(self, app_client):
        with mock.patch(
            "backend.api.agent.get_supervisor_agent", side_effect=RuntimeError("fail early")
        ):
            resp = app_client.post("/api/agent/query/stream", json=_query_payload())

        events = self._collect_events(resp)
        assert any(e["type"] == "error" for e in events)


class TestSessionEndpoints:
    def test_list_sessions_empty(self, app_client):
        resp = app_client.get("/api/agent/sessions")
        assert resp.status_code == 200
        assert resp.json()["total"] == 0

    def test_list_sessions_after_activity(self, app_client):
        from backend.core.memory import memory_manager

        memory_manager.add_user_message("visible", "hello")
        resp = app_client.get("/api/agent/sessions")
        body = resp.json()
        assert body["total"] == 1
        assert body["sessions"][0]["session_id"] == "visible"

    def test_clear_session(self, app_client):
        from backend.core.memory import memory_manager

        memory_manager.add_user_message("to-clear", "hello")
        resp = app_client.delete("/api/agent/sessions/to-clear")
        assert resp.status_code == 200
        assert memory_manager.get_session_info("to-clear") is None
