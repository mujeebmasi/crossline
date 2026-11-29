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

    # Bridge mode: set these to phone a human agent and translate both ways.
    agent_number: str | None = None  # e.g. "+9198xxxxxxxx" (on a Twilio trial: a verified number)
    twilio_account_sid: str | None = None
    twilio_auth_token: str | None = None
    twilio_number: str | None = None  # your Twilio number, used as caller ID for the agent call
    caller_stt: str | None = None  # optional override for the caller -> agent direction
    # Played to the caller (in their language) while the agent's phone rings.
    # Native speakers: please check this sentence.
    hold_message: str | None = "దయచేసి వేచి ఉండండి, మిమ్మల్ని మా బృందంతో కలుపుతున్నాము."
    briefing_max_age_s: float = 120.0  # a transfer summary older than this isn't used
    # Required in the X-Crossline-Token header to start calls with POST /bridge/start.
    # Leave unset to turn that endpoint off (it places real, paid calls).
    admin_token: str | None = None

    @property
    def bridge_mode(self) -> bool:
        return all(
            (self.agent_number, self.twilio_account_sid, self.twilio_auth_token, self.twilio_number)
        )
