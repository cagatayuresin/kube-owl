"""In-memory conversation memory: one ChatMemoryBuffer per session."""

import logging

from llama_index.core.llms import ChatMessage, MessageRole
from llama_index.core.memory import ChatMemoryBuffer

logger = logging.getLogger(__name__)

# Token limit — a reasonable bound for 7B-class local models.
_DEFAULT_TOKEN_LIMIT = 6000


class SessionMemoryManager:
    """Keeps a separate ``ChatMemoryBuffer`` per ``session_id``.

    Feeds prior messages back to the agent for multi-turn conversations.
    State is process-local and lost on restart.
    """

    def __init__(self, token_limit: int = _DEFAULT_TOKEN_LIMIT):
        self._token_limit = token_limit
        self._sessions: dict[str, ChatMemoryBuffer] = {}

    def get_or_create(self, session_id: str) -> ChatMemoryBuffer:
        """Return the existing buffer for a session, creating one if needed."""
        if session_id not in self._sessions:
            self._sessions[session_id] = ChatMemoryBuffer.from_defaults(
                token_limit=self._token_limit
            )
            logger.info("New session created: %s", session_id)
        return self._sessions[session_id]

    def add_user_message(self, session_id: str, content: str) -> None:
        """Append a user message to the session buffer."""
        buf = self.get_or_create(session_id)
        buf.put(ChatMessage(role=MessageRole.USER, content=content))

    def add_assistant_message(self, session_id: str, content: str) -> None:
        """Append an assistant message to the session buffer."""
        buf = self.get_or_create(session_id)
        buf.put(ChatMessage(role=MessageRole.ASSISTANT, content=content))

    def get_messages(self, session_id: str) -> list[ChatMessage]:
        """Return the stored message history for a session (empty if unknown)."""
        if session_id not in self._sessions:
            return []
        return self._sessions[session_id].get()

    def get_history_as_str(self, session_id: str) -> str:
        """Render the message history as plain text suitable for prompt injection."""
        messages = self.get_messages(session_id)
        if not messages:
            return ""
        lines = []
        for msg in messages:
            role = "User" if msg.role == MessageRole.USER else "Assistant"
            lines.append(f"{role}: {msg.content}")
        return "\n".join(lines)

    def clear(self, session_id: str) -> None:
        """Delete a session's history."""
        if session_id in self._sessions:
            del self._sessions[session_id]
            logger.info("Session cleared: %s", session_id)

    def list_sessions(self) -> list[str]:
        """Return the IDs of all active sessions."""
        return list(self._sessions.keys())

    def session_count(self) -> int:
        """Return the number of active sessions."""
        return len(self._sessions)

    def get_session_info(self, session_id: str) -> dict | None:
        """Return summary info for a session, or ``None`` if it does not exist."""
        if session_id not in self._sessions:
            return None
        messages = self.get_messages(session_id)
        return {
            "session_id": session_id,
            "message_count": len(messages),
            "has_history": len(messages) > 0,
        }


# Global singleton — the whole application shares one manager.
memory_manager = SessionMemoryManager()
