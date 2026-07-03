"""Application configuration.

Settings are loaded from environment variables and an optional ``.env`` file
via pydantic-settings. Every field maps to an upper-case environment variable
of the same name (e.g. ``ollama_base_url`` -> ``OLLAMA_BASE_URL``).
"""

import os
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings

# Placeholder value shipped in .env.example; treated as "unset" for API keys.
PLACEHOLDER_API_KEY = "your-api-key-here"


class Settings(BaseSettings):
    """Runtime configuration, populated from the environment and ``.env``."""

    # --- Ollama (local) ---
    ollama_base_url: str = Field(
        default="http://localhost:11434", description="Ollama API base URL"
    )
    ollama_model: str = Field(default="qwen2.5:7b", description="Ollama LLM model name")
    ollama_embed_model: str = Field(
        default="nomic-embed-text", description="Ollama embedding model name"
    )

    # --- Gemini ---
    gemini_api_key: str = Field(default="", description="Google Gemini API key")
    gemini_model: str = Field(
        default="models/gemini-2.0-flash", description="Gemini LLM model name"
    )
    gemini_embed_model: str = Field(
        default="models/text-embedding-004", description="Gemini embedding model name"
    )

    # --- Anthropic Claude ---
    anthropic_api_key: str = Field(default="", description="Anthropic Claude API key")
    anthropic_model: str = Field(
        default="claude-3-5-sonnet-latest", description="Anthropic Claude LLM model name"
    )

    # --- OpenAI ---
    openai_api_key: str = Field(default="", description="OpenAI API key")
    openai_model: str = Field(default="gpt-4o-mini", description="OpenAI LLM model name")

    # --- Ollama Cloud ---
    ollama_cloud_url: str = Field(default="", description="Ollama Cloud API base URL")
    ollama_cloud_model: str = Field(default="qwen2.5:7b", description="Ollama Cloud LLM model name")

    # --- SSH sessions ---
    sessions_file: str = Field(
        default="./data/sessions.json", description="JSON file storing saved SSH sessions"
    )
    ssh_auto_add_host_keys: bool = Field(
        default=False,
        description=(
            "When true, unknown SSH host keys are auto-accepted (AutoAddPolicy). "
            "Insecure (enables MITM); intended only for throwaway lab clusters."
        ),
    )

    # --- Default provider ---
    default_provider: str = Field(
        default="ollama",
        description=(
            "Default LLM provider: 'ollama', 'gemini', 'claude', 'openai' or 'ollama-cloud'"
        ),
    )

    # --- ChromaDB ---
    chroma_persist_dir: str = Field(
        default="./data/chromadb", description="ChromaDB persistent storage directory"
    )

    # --- File upload ---
    upload_dir: str = Field(
        default="./data/uploads", description="Directory where uploaded files are stored"
    )
    max_file_size_mb: int = Field(default=10, description="Maximum upload size in megabytes")

    # --- Kubernetes ---
    kubeconfig_path: str = Field(
        default="~/.kube/config", description="Path to the kubeconfig file"
    )

    # --- Feature flags / access control ---
    enable_terminal: bool = Field(
        default=False,
        description=(
            "Enable the /api/terminal/execute endpoint. Disabled by default; when "
            "enabled, commands must still pass the kubectl allowlist validator."
        ),
    )
    api_key: str = Field(
        default="",
        description=(
            "Optional API key. When set, every /api/* request (except /api/health) "
            "must send a matching X-API-Key header. Empty disables the check."
        ),
    )
    allowed_origins: list[str] = Field(
        default=["http://localhost:8000"],
        description="CORS allowed origins. Use ['*'] only for local development.",
    )

    @property
    def has_kubeconfig(self) -> bool:
        """Return whether a kubeconfig file exists at the configured path."""
        expanded_path = os.path.expanduser(self.kubeconfig_path)
        return os.path.isfile(expanded_path)

    @property
    def max_file_size_bytes(self) -> int:
        """Return the maximum upload size in bytes."""
        return self.max_file_size_mb * 1024 * 1024

    @property
    def chroma_persist_path(self) -> Path:
        """Return the absolute path to the ChromaDB persistence directory."""
        return Path(self.chroma_persist_dir).resolve()

    @property
    def upload_path(self) -> Path:
        """Return the absolute path to the upload directory."""
        return Path(self.upload_dir).resolve()

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "case_sensitive": False,
        # Ignore unknown keys in .env (e.g. leftovers from older releases).
        "extra": "ignore",
    }


# Singleton instance shared across the application.
settings = Settings()
