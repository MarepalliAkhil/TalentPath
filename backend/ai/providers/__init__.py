"""Provider adapter: one interface for chat (tool calls, streaming) and embeddings (Prompt 8)."""

from django.conf import settings

from .base import ChatResult, Message, NotConfigured, Provider, ProviderError, StreamEvent, ToolCall, ToolSpec

__all__ = [
    "ChatResult",
    "Message",
    "NotConfigured",
    "Provider",
    "ProviderError",
    "StreamEvent",
    "ToolCall",
    "ToolSpec",
    "chat_provider",
    "embed_provider",
    "chat_model",
    "embed_model",
]


def _make(name: str) -> Provider:
    if name == "anthropic":
        from .anthropic import AnthropicProvider

        return AnthropicProvider()
    if name == "gemini":
        from .gemini import GeminiProvider

        return GeminiProvider()
    if name == "openai-compatible":
        from .openai_compat import OpenAICompatibleProvider

        return OpenAICompatibleProvider()
    from .fake import FakeProvider

    return FakeProvider()


def chat_provider() -> Provider:
    return _make(settings.AI_PROVIDER)


def embed_provider() -> Provider:
    return _make(settings.AI_EMBED_PROVIDER)


def chat_model() -> str:
    return settings.AI_CHAT_MODEL or ("fake-chat" if settings.AI_PROVIDER == "fake" else "")


def draft_model() -> str:
    """The stronger model for drafting (job descriptions, summaries, messages); the chat model if unset."""
    return settings.AI_DRAFT_MODEL or chat_model()


def embed_model() -> str:
    return settings.AI_EMBED_MODEL or ("fake-embed-256" if settings.AI_EMBED_PROVIDER == "fake" else "")
