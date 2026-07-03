"""Tests for the conversation memory manager (SessionMemoryManager)."""


class TestSessionMemoryManager:
    def test_create_new_session(self, memory_mgr):
        buf = memory_mgr.get_or_create("session-1")
        assert buf is not None
        assert memory_mgr.session_count() == 1

    def test_same_session_returns_same_buffer(self, memory_mgr):
        buf1 = memory_mgr.get_or_create("session-abc")
        buf2 = memory_mgr.get_or_create("session-abc")
        assert buf1 is buf2

    def test_add_and_get_messages(self, memory_mgr):
        memory_mgr.get_or_create("session-2")
        memory_mgr.add_user_message("session-2", "Why do my pods keep crashing?")
        memory_mgr.add_assistant_message("session-2", "It could be CrashLoopBackOff.")

        messages = memory_mgr.get_messages("session-2")
        assert len(messages) == 2

    def test_history_as_str_empty(self, memory_mgr):
        result = memory_mgr.get_history_as_str("nonexistent-session")
        assert result == ""

    def test_history_as_str_with_messages(self, memory_mgr):
        memory_mgr.add_user_message("session-3", "What is Node NotReady?")
        memory_mgr.add_assistant_message("session-3", "It may be a kubelet problem.")

        history = memory_mgr.get_history_as_str("session-3")
        assert "Node NotReady" in history
        assert "kubelet" in history
        assert "User:" in history
        assert "Assistant:" in history

    def test_clear_session(self, memory_mgr):
        memory_mgr.get_or_create("session-4")
        memory_mgr.add_user_message("session-4", "test")
        assert memory_mgr.session_count() == 1

        memory_mgr.clear("session-4")
        assert memory_mgr.session_count() == 0
        assert memory_mgr.get_history_as_str("session-4") == ""

    def test_clear_unknown_session_is_noop(self, memory_mgr):
        memory_mgr.clear("never-existed")  # must not raise
        assert memory_mgr.session_count() == 0

    def test_list_sessions(self, memory_mgr):
        memory_mgr.get_or_create("s1")
        memory_mgr.get_or_create("s2")
        memory_mgr.get_or_create("s3")

        sessions = memory_mgr.list_sessions()
        assert {"s1", "s2", "s3"} <= set(sessions)
        assert len(sessions) == 3

    def test_session_info(self, memory_mgr):
        memory_mgr.get_or_create("info-session")
        memory_mgr.add_user_message("info-session", "test")

        info = memory_mgr.get_session_info("info-session")
        assert info is not None
        assert info["session_id"] == "info-session"
        assert info["has_history"] is True

    def test_nonexistent_session_info(self, memory_mgr):
        assert memory_mgr.get_session_info("ghost") is None

    def test_multi_turn_context_accumulation(self, memory_mgr):
        sid = "multi-turn"

        # Turn 1
        memory_mgr.add_user_message(sid, "What does OOMKilled mean?")
        memory_mgr.add_assistant_message(sid, "The pod was killed for running out of memory.")

        # Turn 2
        memory_mgr.add_user_message(sid, "How do I fix it?")
        memory_mgr.add_assistant_message(sid, "Increase the memory limit.")

        messages = memory_mgr.get_messages(sid)
        assert len(messages) == 4

        history = memory_mgr.get_history_as_str(sid)
        assert "OOMKilled" in history
        assert "memory limit" in history
