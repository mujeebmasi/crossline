"""Settings, from environment variables prefixed CROSSLINE_ (or a .env file)."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CROSSLINE_", env_file=".env", extra="ignore")

    stt: str = "fake"  # e.g. "sarvam" or "sarvam-translate"
    translator: str = "fake"  # e.g. "sarvam"
    tts: str = "fake"  # e.g. "sarvam"
    source_language: str = "te"
    target_language: str = "en"
    public_url: str | None = None  # e.g. "https://abc.ngrok-free.app"; used to build the stream URL
