"""
KubeOwl v2 — Konuşma Hafızası Testleri
SessionMemoryManager ve ChatMemoryBuffer testleri.
"""

import pytest


class TestSessionMemoryManager:
    """Konuşma hafızası yönetici testleri."""

    def test_create_new_session(self, memory_mgr):
        """Yeni session oluşturulmalı."""
        buf = memory_mgr.get_or_create("session-1")
        assert buf is not None
        assert memory_mgr.session_count() == 1

    def test_same_session_returns_same_buffer(self, memory_mgr):
        """Aynı session_id aynı buffer döndürmeli."""
        buf1 = memory_mgr.get_or_create("session-abc")
        buf2 = memory_mgr.get_or_create("session-abc")
        assert buf1 is buf2

    def test_add_and_get_messages(self, memory_mgr):
        """Mesaj eklenip geri alınabilmeli."""
        memory_mgr.get_or_create("session-2")
        memory_mgr.add_user_message("session-2", "Podlar neden crash atıyor?")
        memory_mgr.add_assistant_message("session-2", "CrashLoopBackOff olabilir.")

        messages = memory_mgr.get_messages("session-2")
        assert len(messages) == 2

    def test_history_as_str_empty(self, memory_mgr):
        """Mesaj yoksa boş string döndürmeli."""
        result = memory_mgr.get_history_as_str("nonexistent-session")
        assert result == ""

    def test_history_as_str_with_messages(self, memory_mgr):
        """Mesajlar string olarak formatlanmalı."""
        memory_mgr.add_user_message("session-3", "Node NotReady nedir?")
        memory_mgr.add_assistant_message("session-3", "Kubelet sorunu olabilir.")

        history = memory_mgr.get_history_as_str("session-3")
        assert "Node NotReady" in history
        assert "Kubelet" in history
        assert "Kullanıcı:" in history
        assert "Asistan:" in history

    def test_clear_session(self, memory_mgr):
        """Session temizlenebilmeli."""
        memory_mgr.get_or_create("session-4")
        memory_mgr.add_user_message("session-4", "test")
        assert memory_mgr.session_count() == 1

        memory_mgr.clear("session-4")
        assert memory_mgr.session_count() == 0
        assert memory_mgr.get_history_as_str("session-4") == ""

    def test_list_sessions(self, memory_mgr):
        """Session listesi doğru dönmeli."""
        memory_mgr.get_or_create("s1")
        memory_mgr.get_or_create("s2")
        memory_mgr.get_or_create("s3")

        sessions = memory_mgr.list_sessions()
        assert "s1" in sessions
        assert "s2" in sessions
        assert "s3" in sessions
        assert len(sessions) == 3

    def test_session_info(self, memory_mgr):
        """Session bilgisi doğru dönmeli."""
        memory_mgr.get_or_create("info-session")
        memory_mgr.add_user_message("info-session", "test")

        info = memory_mgr.get_session_info("info-session")
        assert info is not None
        assert info["session_id"] == "info-session"
        assert info["has_history"] is True

    def test_nonexistent_session_info(self, memory_mgr):
        """Olmayan session için None dönmeli."""
        assert memory_mgr.get_session_info("ghost") is None

    def test_multi_turn_context_accumulation(self, memory_mgr):
        """Çok turlu konuşmada geçmiş birikmeli."""
        sid = "multi-turn"

        # Tur 1
        memory_mgr.add_user_message(sid, "OOMKilled ne demek?")
        memory_mgr.add_assistant_message(sid, "Bellek yetersizliğinden pod öldürüldü.")

        # Tur 2
        memory_mgr.add_user_message(sid, "Nasıl düzeltirim?")
        memory_mgr.add_assistant_message(sid, "Memory limit artırın.")

        messages = memory_mgr.get_messages(sid)
        assert len(messages) == 4, "4 mesaj birikmiş olmalı"

        history = memory_mgr.get_history_as_str(sid)
        assert "OOMKilled" in history
        assert "Memory limit" in history
