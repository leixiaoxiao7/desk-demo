"""Application settings loaded from environment variables."""
from typing import Literal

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
    enable_filler: bool = Field(default=False, alias="ENABLE_FILLER")
    continuous_mode: bool = Field(default=True, alias="ENABLE_CONTINUOUS_MODE")
    # Endpointing silence. Shorter than ~700ms cuts a caller off mid-thought:
    # a hesitation reads as the end of the sentence.
    speech_end_ms: int = Field(default=700, alias="SPEECH_END_MS")
    noise_floor_multiplier: float = Field(default=3.0, alias="NOISE_FLOOR_MULTIPLIER")
    # Gate while assistant audio plays. Speech RMS is roughly 1000-3000, so a
    # multiplier much above 4 sits over normal speech and an interruption
    # never registers.
    playback_threshold_multiplier: float = Field(
        default=4.0, alias="PLAYBACK_THRESHOLD_MULTIPLIER"
    )
    barge_in_duration_ms: int = Field(default=200, alias="BARGE_IN_DURATION_MS")
    # Silence after the caller stops before the assistant answers, measured
    # from the real end of speech (so speech_end_ms counts inside it). A
    # caller who resumes within the window is answered once, in full.
    turn_hold_ms: int = Field(default=1500, alias="TURN_HOLD_MS")
    # ASR results below this confidence are hallucinated noise/echo, not
    # speech: they count as empty turns (no bubble, no LLM, no reprompt).
    asr_min_confidence: float = Field(default=0.5, alias="ASR_MIN_CONFIDENCE")
    enable_speaker_recognition: bool = Field(
        default=False, alias="ENABLE_SPEAKER_RECOGNITION"
    )
    speaker_similarity_threshold: float = Field(
        default=0.65, alias="SPEAKER_SIMILARITY_THRESHOLD"
    )
    speaker_action: Literal["log_only", "warn_user", "block"] = Field(
        default="log_only", alias="SPEAKER_ACTION"
    )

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
    azure_speech_key: str = Field(default="", alias="AZURE_SPEECH_KEY")
    azure_speech_region: str = Field(default="", alias="AZURE_SPEECH_REGION")
    azure_speech_endpoint: str = Field(default="", alias="AZURE_SPEECH_ENDPOINT")
    tts_voice_yue: str = Field(default="zh-HK-HiuMaanNeural", alias="TTS_VOICE_YUE")
    tts_voice_en: str = Field(default="en-HK-YanNeural", alias="TTS_VOICE_EN")
    tts_voice_zh: str = Field(default="zh-CN-XiaoxiaoNeural", alias="TTS_VOICE_ZH")
    llm_provider: str = Field(default="deepseek", alias="LLM_PROVIDER")
    llm_api_key: str = Field(default="", alias="LLM_API_KEY")
    llm_model: str = Field(default="", alias="LLM_MODEL")
    deepseek_api_key: str = Field(default="", alias="DEEPSEEK_API_KEY")
    deepseek_base_url: str = Field(
        default="https://api.deepseek.com", alias="DEEPSEEK_BASE_URL"
    )
    deepseek_model: str = Field(default="deepseek-flash", alias="DEEPSEEK_MODEL")
    embed_provider: str = Field(default="ollama", alias="EMBED_PROVIDER")
    embed_api_key: str = Field(default="", alias="EMBED_API_KEY")
    embed_model: str = Field(default="bge-m3", alias="EMBED_MODEL")
    ollama_host: str = Field(default="http://localhost:11434", alias="OLLAMA_HOST")

    # RAG settings
    # 6, not 4: the mock HashEmbedder's hash-collision noise pushes exact-match
    # chunks to rank ~5 (eval harness already runs with 6 — eval/run.py).
    rag_top_k: int = Field(default=6, alias="RAG_TOP_K")
    rag_score_threshold: float = Field(default=0.35, alias="RAG_SCORE_THRESHOLD")

    # Static files
    serve_frontend: bool = Field(default=True, alias="SERVE_FRONTEND")

    # Database path
    db_path: str = Field(default="data/voicedesk.db", alias="DB_PATH")


# Singleton instance
settings = Settings()
