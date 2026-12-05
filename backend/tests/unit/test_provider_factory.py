"""Unit tests for provider factory and dependency injection."""
import pytest

from app.config import Settings
from app.providers.factory import ProviderFactory
from app.providers.mock import MockASR, MockTTS, ScriptedLLM, DemoMockLLM, HashEmbedder
from app.protocol.errors import ProviderError


class TestProviderFactory:
    """Test ProviderFactory."""

    def test_create_asr_mock(self):
        """Should create MockASR in mock mode."""
        settings = Settings(provider_mode="mock")
        factory = ProviderFactory(settings)

        asr = factory.create_asr()

        assert isinstance(asr, MockASR)
        assert asr.name == "mock_asr"

    def test_create_asr_with_custom_text(self):
        """Should use MOCK_ASR_TEXT setting."""
        settings = Settings(provider_mode="mock", mock_asr_text="自定义文本")
        factory = ProviderFactory(settings)

        asr = factory.create_asr()

        assert isinstance(asr, MockASR)
        assert asr.default_text == "自定义文本"

    def test_create_tts_mock(self):
        """Should create MockTTS in mock mode."""
        settings = Settings(provider_mode="mock")
        factory = ProviderFactory(settings)

        tts = factory.create_tts()

        assert isinstance(tts, MockTTS)
        assert tts.name == "mock_tts"

    def test_create_llm_mock(self):
        """Should create ScriptedLLM in mock mode."""
        settings = Settings(provider_mode="mock")
        factory = ProviderFactory(settings)

        llm = factory.create_llm()

        assert isinstance(llm, ScriptedLLM)
        assert llm.name == "scripted_llm"

    def test_create_llm_demo(self):
        """Should create DemoMockLLM when for_demo=True."""
        settings = Settings(provider_mode="mock")
        factory = ProviderFactory(settings)

        llm = factory.create_llm(for_demo=True)

        assert isinstance(llm, DemoMockLLM)
        assert llm.name == "demo_mock_llm"

    def test_create_embedder_mock(self):
        """Should create HashEmbedder in mock mode."""
        settings = Settings(provider_mode="mock")
        factory = ProviderFactory(settings)

        embedder = factory.create_embedder()

        assert isinstance(embedder, HashEmbedder)
        assert embedder.name == "hash_embedder"
        assert embedder.dim == 256

    def test_create_asr_real_raises(self):
        """Should raise ProviderError for real ASR (not implemented)."""
        settings = Settings(provider_mode="real")
        factory = ProviderFactory(settings)

        with pytest.raises(ProviderError) as exc_info:
            factory.create_asr()

        assert "not yet implemented" in exc_info.value.message

    def test_create_tts_real_raises(self):
        """Should raise ProviderError for real TTS (not implemented)."""
        settings = Settings(provider_mode="real")
        factory = ProviderFactory(settings)

        with pytest.raises(ProviderError) as exc_info:
            factory.create_tts()

        assert "not yet implemented" in exc_info.value.message

    def test_create_llm_real_raises(self):
        """Should raise ProviderError for real LLM (not implemented)."""
        settings = Settings(provider_mode="real")
        factory = ProviderFactory(settings)

        with pytest.raises(ProviderError) as exc_info:
            factory.create_llm()

        assert "not yet implemented" in exc_info.value.message

    def test_create_embedder_real_raises(self):
        """Should raise ProviderError for real embedder (not implemented)."""
        settings = Settings(provider_mode="real")
        factory = ProviderFactory(settings)

        with pytest.raises(ProviderError) as exc_info:
            factory.create_embedder()

        assert "not yet implemented" in exc_info.value.message


class TestDeps:
    """Test dependency injection module."""

    def test_get_deps_creates_singletons(self):
        """Should create singletons on first call."""
        # Reset global state
        import app.deps

        app.deps._deps = None

        # Import here to pick up reset state
        from app.deps import get_deps

        deps1 = get_deps()
        deps2 = get_deps()

        # Should be the same instance
        assert deps1 is deps2

        # Should have all providers
        assert deps1.asr is not None
        assert deps1.tts is not None
        assert deps1.llm is not None
        assert deps1.embedder is not None

        # Should be mock implementations (default PROVIDER_MODE=mock)
        assert isinstance(deps1.asr, MockASR)
        assert isinstance(deps1.tts, MockTTS)
        assert isinstance(deps1.llm, ScriptedLLM)
        assert isinstance(deps1.embedder, HashEmbedder)
