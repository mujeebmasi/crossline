"""One utterance goes through STT -> translate -> TTS, timed per stage."""

from crossline.pipeline.chained import ChainedPipeline
from crossline.providers.base import Translator
from crossline.providers.fake import FakeSpeechToText, FakeTextToSpeech, FakeTranslator

AUDIO = b"\x01\x00" * 1600  # 0.1 s of (non-silent) 16 kHz audio


def _pipeline(**kwargs) -> ChainedPipeline:
    return ChainedPipeline(
        kwargs.get("stt", FakeSpeechToText()),
        kwargs.get("translator", FakeTranslator()),
        kwargs.get("tts", FakeTextToSpeech()),
        source="te",
        target="en",
    )


async def test_translates_and_speaks_one_turn():
    result = await _pipeline().translate_turn(AUDIO, 16000)
    assert result.source_text == "naa order inka raaledu"
    assert result.translated_text == "my order hasn't arrived yet"
    assert result.speech is not None and result.speech.sample_rate == 16000


async def test_records_time_for_each_stage():
    p = _pipeline(
        stt=FakeSpeechToText(delay_s=0.02),
        translator=FakeTranslator(delay_s=0.03),
        tts=FakeTextToSpeech(delay_s=0.01),
    )
    t = (await p.translate_turn(AUDIO, 16000)).timings
    assert t.stt_ms >= 20 and t.translate_ms >= 30 and t.tts_ms >= 10
    assert t.total_ms == t.stt_ms + t.translate_ms + t.tts_ms


async def test_noise_with_no_words_is_not_translated_or_spoken():
    result = await _pipeline(stt=FakeSpeechToText(text="  ")).translate_turn(AUDIO, 16000)
    assert result.speech is None and result.translated_text == ""
    assert result.timings.translate_ms == 0 and result.timings.tts_ms == 0


class RecordingTranslator(Translator):
    def __init__(self) -> None:
        self.contexts: list[list[str]] = []

    async def translate(self, text, source, target, context=None) -> str:
        self.contexts.append(list(context or []))
        return f"t{len(self.contexts)}"


async def test_passes_only_the_last_few_translations_as_context():
    translator = RecordingTranslator()
    p = _pipeline(translator=translator)
    for _ in range(5):
        await p.translate_turn(AUDIO, 16000)
    assert translator.contexts[0] == []
    assert translator.contexts[4] == ["t2", "t3", "t4"]  # last 3, oldest first


class EnglishSTT(FakeSpeechToText):
    async def transcribe(self, pcm16, sample_rate, language):
        result = await super().transcribe(pcm16, sample_rate, language)
        return type(result)(text="my order hasn't come", language="en")


class FailingTranslator(Translator):
    async def translate(self, text, source, target, context=None):
        raise AssertionError("translator should be skipped")


async def test_skips_translation_when_stt_already_outputs_the_target_language():
    p = _pipeline(stt=EnglishSTT(), translator=FailingTranslator())
    result = await p.translate_turn(AUDIO, 16000)
    assert result.translated_text == "my order hasn't come"
    assert result.timings.translate_ms == 0


class HeardHindi(FakeSpeechToText):
    """Listens in whatever language it's asked for, and reports it heard Hindi."""

    def __init__(self) -> None:
        super().__init__("khana khaya kya")
        self.asked: list[str] = []

    async def transcribe(self, pcm16, sample_rate, language):
        self.asked.append(language)
        transcript = await super().transcribe(pcm16, sample_rate, language)
        return type(transcript)(text=transcript.text, language="hi")


class SpyTranslator(FakeTranslator):
    def __init__(self) -> None:
        super().__init__({"khana khaya kya": "did you eat?"})
        self.sources: list[str] = []

    async def translate(self, text, source, target, context=None):
        self.sources.append(source)
        return await super().translate(text, source, target, context)


async def test_detected_language_is_what_gets_translated():
    stt, translator = HeardHindi(), SpyTranslator()
    p = ChainedPipeline(stt, translator, FakeTextToSpeech(), "te", "en", stt_language="auto")
    result = await p.translate_turn(AUDIO, 16000)
    assert stt.asked == ["auto"]  # listen for any language
    assert translator.sources == ["hi"]  # translate from what was actually said
    assert result.translated_text == "did you eat?"


async def test_understood_turn_carries_the_detected_language():
    from crossline.pipeline.chained import ChainedPipeline
    from crossline.providers.fake import FakeSpeechToText, FakeTextToSpeech, FakeTranslator

    p = ChainedPipeline(
        FakeSpeechToText(detected="hi"), FakeTranslator(), FakeTextToSpeech(), "te", "en"
    )
    result = await p.understand(b"\x01\x00" * 1600, 16000)
    assert result.detected == "hi"
