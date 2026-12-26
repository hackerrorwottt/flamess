"""Environment-backed application configuration."""

from dataclasses import dataclass
import os
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    """Runtime settings loaded from environment variables."""

    search_provider: str
    search_api_key: str
    llm_provider: str
    llm_api_key: str
    llm_model: str
    request_timeout_seconds: float
    max_search_results: int
    test_injection_path: str


def load_settings() -> Settings:
    """Load and return settings from the current environment."""
    load_dotenv()
    return Settings(
        search_provider=os.getenv("SEARCH_PROVIDER", "tavily").strip().lower(),
        search_api_key=os.getenv("SEARCH_API_KEY", "").strip(),
        llm_provider=os.getenv("LLM_PROVIDER", "gemini").strip().lower(),
        llm_api_key=os.getenv("LLM_API_KEY", "").strip(),
        llm_model=os.getenv("LLM_MODEL", "gemini-3.5-flash-lite").strip(),
        request_timeout_seconds=float(os.getenv("REQUEST_TIMEOUT_SECONDS", "8.0")),
        max_search_results=int(os.getenv("MAX_SEARCH_RESULTS", "5")),
        test_injection_path=os.getenv("TEST_INJECTION_PATH", "/test-injection").strip(),
    )
