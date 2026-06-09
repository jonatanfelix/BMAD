from abc import ABC, abstractmethod


class LLMPort(ABC):
    """
    Port: defines how the domain calls an LLM.
    Adapters (GeminiCliLLMAdapter, OpenClawGLMAdapter) implement this.
    The domain core never imports subprocess or provider details.
    """

    @abstractmethod
    def generate(self, prompt: str, timeout_sec: int = 60) -> str:
        """
        Send prompt to the LLM and return the raw text response.

        Adapter is responsible for:
        - Retry logic
        - Rate limiting
        - Provider-specific error handling

        Raises:
            LLMError: on unrecoverable failure after retries
        """


class LLMError(Exception):
    """Raised by LLM adapters on unrecoverable failure."""
