"""Unit tests for provider factory and dependency injection."""
import pytest

from app.config import Settings
from app.providers.embed_ollama import OllamaEmbedder
from app.providers.factory import ProviderFactory
from app.providers.llm_deepseek import DeepSeekLLM
from app.providers.mock import MockASR, MockTTS, ScriptedLLM, DemoMockLLM, HashEmbedder
from app.protocol.errors import ErrorCode, ProviderError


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
        assert embedder.dim == 4096

    def test_create_asr_azure_requires_credentials(self):
        """Azure ASR requires api_key and region."""
        settings = Settings(
            provider_mode="real",
            asr_provider="azure",
            azure_speech_key="",  # Missing
            azure_speech_region=""  # Missing
        )
        factory = ProviderFactory(settings)

        with pytest.raises(ProviderError) as exc_info:
            factory.create_asr()

        assert "AZURE_SPEECH_KEY" in exc_info.value.message or "未配置" in exc_info.value.message

    def test_create_tts_azure_requires_credentials(self):
        """Azure TTS requires api_key and region."""
        settings = Settings(
            provider_mode="real",
            tts_provider="azure",
            azure_speech_key="",  # Missing
            azure_speech_region=""  # Missing
        )
        factory = ProviderFactory(settings)

        with pytest.raises(ProviderError) as exc_info:
            factory.create_tts()

        assert "AZURE_SPEECH_KEY" in exc_info.value.message or "未配置" in exc_info.value.message

    def test_create_llm_real_raises(self):
        """Real LLM requires LLM_PROVIDER to be configured."""
        settings = Settings(provider_mode="real", llm_provider="")
        factory = ProviderFactory(settings)

        with pytest.raises(ProviderError) as exc_info:
            factory.create_llm()

        assert "not configured" in exc_info.value.message

    def test_create_embedder_real_raises(self):
        """Real embedder requires EMBED_PROVIDER to be configured."""
        settings = Settings(provider_mode="real", embed_provider="")
        factory = ProviderFactory(settings)

        with pytest.raises(ProviderError) as exc_info:
            factory.create_embedder()

        assert "not configured" in exc_info.value.message

    def test_mock_mode_ignores_real_providers(self):
        """PROVIDER_MODE=mock returns mocks even when real providers are configured."""
        settings = Settings(
            provider_mode="mock",
            llm_provider="deepseek",
            deepseek_api_key="sk-test",
            embed_provider="ollama",
        )
        factory = ProviderFactory(settings)

        assert isinstance(factory.create_llm(), ScriptedLLM)
        assert isinstance(factory.create_llm(for_demo=True), DemoMockLLM)
        assert isinstance(factory.create_embedder(), HashEmbedder)

    def test_create_llm_deepseek(self):
        """Real mode with LLM_PROVIDER=deepseek builds DeepSeekLLM and does not call the network."""
        settings = Settings(
            provider_mode="real",
            llm_provider="deepseek",
            deepseek_api_key="sk-test",
            deepseek_base_url="https://api.deepseek.com",
            deepseek_model="deepseek-flash",
        )
        llm = ProviderFactory(settings).create_llm(for_demo=True)

        assert isinstance(llm, DeepSeekLLM)
        assert llm.name == "deepseek"
        assert llm.model == "deepseek-flash"

    def test_create_llm_deepseek_requires_key(self):
        """A missing DeepSeek key fails before any request."""
        settings = Settings(
            provider_mode="real",
            llm_provider="deepseek",
            deepseek_api_key="",
        )
        factory = ProviderFactory(settings)

        with pytest.raises(ProviderError) as exc_info:
            factory.create_llm()

        assert exc_info.value.code == ErrorCode.LLM_FAILED
        assert exc_info.value.retryable is False

    def test_create_embedder_ollama(self):
        """Real mode with EMBED_PROVIDER=ollama builds the local embedder."""
        settings = Settings(
            provider_mode="real",
            embed_provider="ollama",
            ollama_host="http://localhost:11434",
            embed_model="bge-m3",
        )
        embedder = ProviderFactory(settings).create_embedder()

        assert isinstance(embedder, OllamaEmbedder)
        assert embedder.name == "ollama"
        assert embedder.dim == 1024
        assert embedder.model == "bge-m3"
        assert embedder.host == "http://localhost:11434"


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

        # Should be mock implementations (default PROVIDER_MODE=mock).
        # Runtime deps use the demo LLM so live mock turns can answer arbitrary
        # input (ScriptedLLM with no script would raise "No more scripted rounds").
        assert isinstance(deps1.asr, MockASR)
        assert isinstance(deps1.tts, MockTTS)
        assert isinstance(deps1.llm, DemoMockLLM)
        assert isinstance(deps1.embedder, HashEmbedder)
