"""
KubeOwl v2 — Konuşma Hafızası Yöneticisi
Session başına ChatMemoryBuffer tutan in-memory yönetici.
"""

import logging
from typing import Optional

from llama_index.core.memory import ChatMemoryBuffer
from llama_index.core.llms import ChatMessage, MessageRole

logger = logging.getLogger(__name__)

# Token limit — Ollama 7B modelleri için makul sınır
_DEFAULT_TOKEN_LIMIT = 6000


class SessionMemoryManager:
    """
    Her session_id için ayrı bir ChatMemoryBuffer tutar.
    Çok turlu konuşmalarda önceki mesajları ajana aktarır.
    """

    def __init__(self, token_limit: int = _DEFAULT_TOKEN_LIMIT):
        self._token_limit = token_limit
        self._sessions: dict[str, ChatMemoryBuffer] = {}

    def get_or_create(self, session_id: str) -> ChatMemoryBuffer:
        """Varsa mevcut buffer'ı döndürür, yoksa yeni oluşturur."""
        if session_id not in self._sessions:
            self._sessions[session_id] = ChatMemoryBuffer.from_defaults(
                token_limit=self._token_limit
            )
            logger.info(f"Yeni session oluşturuldu: {session_id}")
        return self._sessions[session_id]

    def add_user_message(self, session_id: str, content: str) -> None:
        """Kullanıcı mesajını session buffer'ına ekler."""
        buf = self.get_or_create(session_id)
        buf.put(ChatMessage(role=MessageRole.USER, content=content))

    def add_assistant_message(self, session_id: str, content: str) -> None:
        """Asistan yanıtını session buffer'ına ekler."""
        buf = self.get_or_create(session_id)
        buf.put(ChatMessage(role=MessageRole.ASSISTANT, content=content))

    def get_messages(self, session_id: str) -> list[ChatMessage]:
        """Session için kayıtlı mesaj geçmişini döndürür."""
        if session_id not in self._sessions:
            return []
        return self._sessions[session_id].get()

    def get_history_as_str(self, session_id: str) -> str:
        """Mesaj geçmişini prompt'a eklenebilir düz metin olarak döndürür."""
        messages = self.get_messages(session_id)
        if not messages:
            return ""
        lines = []
        for msg in messages:
            role = "Kullanıcı" if msg.role == MessageRole.USER else "Asistan"
            lines.append(f"{role}: {msg.content}")
        return "\n".join(lines)

    def clear(self, session_id: str) -> None:
        """Session geçmişini temizler."""
        if session_id in self._sessions:
            del self._sessions[session_id]
            logger.info(f"Session temizlendi: {session_id}")

    def list_sessions(self) -> list[str]:
        """Aktif session ID'lerini listeler."""
        return list(self._sessions.keys())

    def session_count(self) -> int:
        """Aktif session sayısını döndürür."""
        return len(self._sessions)

    def get_session_info(self, session_id: str) -> Optional[dict]:
        """Session özet bilgisini döndürür."""
        if session_id not in self._sessions:
            return None
        messages = self.get_messages(session_id)
        return {
            "session_id": session_id,
            "message_count": len(messages),
            "has_history": len(messages) > 0,
        }


# Global singleton — tüm uygulama aynı yöneticiyi paylaşır
memory_manager = SessionMemoryManager()
