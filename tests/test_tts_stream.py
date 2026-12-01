"""Every voice provider can stream: by default the whole clip as one 8 kHz mu-law piece."""

from crossline.providers.fake import FakeTextToSpeech


async def test_default_stream_is_the_whole_clip_as_phone_audio():
    tts = FakeTextToSpeech()  # 10 ms of 16 kHz silence per character
    pieces = [piece async for piece in tts.stream("hello world", "en")]  # 11 chars = 110 ms
    assert len(pieces) == 1
    assert abs(len(pieces[0]) - 880) <= 8  # 110 ms at 8 kHz, 1 byte per sample (mu-law)
