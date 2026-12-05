"""Settings, from environment variables prefixed CROSSLINE_ (or a .env file)."""

from pydantic_settings import BaseSettings, SettingsConfigDict

from crossline.messages import ACK_EN, HOLD_EN, UNAVAILABLE_EN


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CROSSLINE_", env_file=".env", extra="ignore")

    stt: str = "fake"  # e.g. "sarvam" or "sarvam-translate"
    translator: str = "fake"  # e.g. "sarvam"
    tts: str = "fake"  # e.g. "sarvam"
    source_language: str = "te"  # the caller's language when nothing says otherwise
    target_language: str = "en"
    public_url: str | None = None  # e.g. "https://abc.ngrok-free.app"; used to build the stream URL

    # Bridge mode: set these to phone a human agent and translate both ways.
    agent_number: str | None = None  # e.g. "+9198xxxxxxxx" (on a Twilio trial: a verified number)
    twilio_account_sid: str | None = None
    twilio_auth_token: str | None = None
    # Refuse Twilio webhooks that aren't signed with the auth token, so nobody who
    # finds the public URL can fake a call (and make Crossline phone the agent).
    verify_twilio_signatures: bool = True
    twilio_number: str | None = None  # your Twilio number, used as caller ID for the agent call
    # Browser agent console (GET /agent): set agent_number to "client:agent" and give
    # a Twilio API key (Console -> API keys); the agent then answers in a browser.
    twilio_api_key_sid: str | None = None  # "SK..."
    twilio_api_key_secret: str | None = None
    caller_stt: str | None = None  # optional override for the caller -> agent direction
    # Words speech-to-text should expect, comma-separated: brand, product and
    # place names, e.g. "QuickKart" (Sarvam's keyterms; up to 50).
    stt_keyterms: str | None = None
    # If a translation takes longer than this (ms), send it again and use whichever
    # answer comes first: trims the occasional 2-3 s stall. 0 turns it off.
    translate_hedge_ms: int = 1000
    # Voice speed (Sarvam Bulbul, 0.5-2.0). A little above 1 means each person spends
    # less time listening to the translation before they can reply.
    tts_pace: float = 1.15
    # How long the line must be quiet before a sentence counts as finished (ms).
    # Shorter answers sooner but may cut people off mid-sentence.
    end_of_turn_ms: int = 500
    # The agent's replies, clause by clause: once the agent has spoken for
    # agent_phrase_min_ms, a pause this long (ms) ends a piece, which is translated
    # while they carry on; half a clause is held for the next piece. 0 = off (whole
    # turns). 180 ms split call 14's replies only at sentence ends; 140 ms cut one
    # mid-clause ("this is Mujib from." | "Cart support.").
    agent_phrase_pause_ms: int = 0
    agent_phrase_min_ms: int = 1000
    # The first piece of each reply is cut sooner (the caller times the opening
    # words); 0 = the same rules as every piece.
    agent_first_phrase_pause_ms: int = 0
    agent_first_phrase_min_ms: int = 0
    # On the agent's leg, a sound this many dB quieter than the agent's own voice is
    # noise, not a sentence (call 14: a laptop mic's room noise became "Quick." and
    # "Yes."). 0 = off.
    agent_quiet_turn_db: int = 0
    # How long someone must talk over a translation before it stops and the rest of
    # that reply is dropped (ms). Shorter speech ("haan", "okay", a cough) lets it
    # play on (call 16: short words cut replies off). 300 = the old behaviour.
    interrupt_ms: int = 1000
    # A later piece of a caller's turn (never the first: it always goes out at once)
    # is held this many ms after it ends; if they start again meanwhile, both pieces
    # are translated as one (call 16: halves translated apart lost their meaning;
    # senior review: 350 ms, first piece exempt). 0 = off.
    caller_rejoin_ms: int = 350
    # Reuse the translation and voice of phrases agents repeat ("How can I help
    # you?"), shared by all calls on this server; common ones are made ahead when a
    # call connects (about Rs 1 per language each time the server starts).
    phrase_cache: bool = False
    # Approved openings, separated by "|": agents pick one, and it is made ahead and
    # matched even when speech-to-text spells a name differently (senior review:
    # free-form greetings miss the cache, and they're where the caller's clock starts).
    agent_openings: str | None = None
    # Stream the agent's speech to Saaras realtime while they talk: finished sentences
    # are translated before they stop, and each piece's text comes ~100 ms after it
    # ends (REST: ~220 ms). Falls back to REST if the stream fails.
    agent_streaming_stt: bool = False
    # The caller's mic is closed while a translation plays to them (no interrupting),
    # instead of their speech stopping it (interrupt_ms). Either way, a reply they talk
    # over has its pending pieces dropped. For calls with many overlaps.
    caller_half_duplex: bool = False
    # Ask Twilio to record the calls Crossline places, one channel per direction
    # (what the person said / what they heard): for measuring delays. Costs a little.
    record_calls: bool = False

    @property
    def keyterms(self) -> list[str]:
        return [t.strip() for t in (self.stt_keyterms or "").split(",") if t.strip()]

    # Follow the caller: speech-to-text detects their language, each call starts
    # in the language of Bolna's summary and switches when the caller speaks
    # another Indian language. Off: the caller is always spoken to in source_language.
    detect_caller_language: bool = False
    # Play the translated voice piece by piece as it's made (Sarvam streaming),
    # instead of waiting for the whole clip.
    stream_tts: bool = False
    # Early start: begin speech-to-text and translation after this much quiet (ms),
    # instead of waiting for the whole 500 ms end-of-turn pause; the work is dropped
    # if the speaker carries on. Saves up to ~300 ms a turn; mid-sentence pauses
    # cost a few extra Sarvam requests. 0 turns it off.
    early_start_ms: int = 200
    # Played to the caller while the agent's phone rings, and if the agent is busy
    # or doesn't answer (then the caller is hung up). Written in English; the caller
    # hears them in their language (Telugu and Hindi written out, others translated).
    hold_message: str | None = HOLD_EN
    # Said to the caller (in their language) once per turn, the moment they finish,
    # so the wait for the agent's answer isn't dead air. Empty: off.
    ack_message: str | None = ACK_EN
    unavailable_message: str | None = UNAVAILABLE_EN
    # Played to the agent (in their language) if the caller can't be reached
    # (only when Crossline phones the caller itself, with POST /bridge/start).
    caller_unreachable_message: str | None = "Sorry, the caller couldn't be reached. Goodbye."
    ring_timeout_s: int = 30  # stop ringing a phone Crossline calls after this long
    briefing_max_age_s: float = 120.0  # a transfer summary older than this isn't used
    # Required in the X-Crossline-Token header to start calls with POST /bridge/start.
    # Leave unset to turn that endpoint off (it places real, paid calls).
    admin_token: str | None = None
    # Required on POST /bolna/pre-transfer, so nobody can attach a forged summary
    # to a live call. Bolna sends no custom headers or signature, so it goes in the
    # webhook address set in Bolna: .../bolna/pre-transfer?secret=<this>
    # (an X-Crossline-Webhook-Secret header works too). Unset: the webhook is open,
    # which is only for local testing.
    bolna_webhook_secret: str | None = None

    @property
    def agent_client_identity(self) -> str | None:
        """The browser console's identity ("agent" for "client:agent"), or None."""
        if self.agent_number and self.agent_number.startswith("client:"):
            return self.agent_number.removeprefix("client:") or None
        return None

    @property
    def agent_console_enabled(self) -> bool:
        return all(
            (
                self.agent_client_identity,
                self.twilio_account_sid,
                self.twilio_api_key_sid,
                self.twilio_api_key_secret,
                self.admin_token,
            )
        )

    @property
    def bridge_mode(self) -> bool:
        return all(
            (self.agent_number, self.twilio_account_sid, self.twilio_auth_token, self.twilio_number)
        )
