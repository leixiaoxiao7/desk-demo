"""Application settings loaded from environment variables."""
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    # Provider mode
    provider_mode: str = Field(default="mock", alias="PROVIDER_MODE")

    # Demo time override
    demo_now: str = Field(default="", alias="DEMO_NOW")

    # Memory backend: mem0 or local
    memory_backend: str = Field(default="local", alias="MEMORY_BACKEND")

    # Graph runner
    use_langgraph: bool = Field(default=True, alias="USE_LANGGRAPH")

    # Feature flags
    enable_reschedule: bool = Field(default=False, alias="ENABLE_RESCHEDULE")
    enable_voice_confirm: bool = Field(default=False, alias="ENABLE_VOICE_CONFIRM")
    enable_vad: bool = Field(default=False, alias="ENABLE_VAD")

    # Mock provider settings
    mock_asr_text: str = Field(default="你好", alias="MOCK_ASR_TEXT")

    # Session settings
    session_resume_s: int = Field(default=600, alias="SESSION_RESUME_S")
    max_sessions: int = Field(default=100, alias="MAX_SESSIONS")
    rate_limit_per_min: int = Field(default=30, alias="RATE_LIMIT_PER_MIN")

    # Provider credentials (only used when provider_mode=real)
    asr_provider: str = Field(default="", alias="ASR_PROVIDER")
    asr_api_key: str = Field(default="", alias="ASR_API_KEY")
    tts_provider: str = Field(default="", alias="TTS_PROVIDER")
    tts_api_key: str = Field(default="", alias="TTS_API_KEY")
    llm_provider: str = Field(default="", alias="LLM_PROVIDER")
    llm_api_key: str = Field(default="", alias="LLM_API_KEY")
    llm_model: str = Field(default="", alias="LLM_MODEL")
    embed_provider: str = Field(default="", alias="EMBED_PROVIDER")
    embed_api_key: str = Field(default="", alias="EMBED_API_KEY")
    embed_model: str = Field(default="", alias="EMBED_MODEL")

    # Static files
    serve_frontend: bool = Field(default=True, alias="SERVE_FRONTEND")


# Singleton instance
settings = Settings()
