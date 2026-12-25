from server.transcription.cues import Cue
from server.transcription.exporters import clock, srt_time, to_markdown, to_srt, to_vtt, vtt_time
from server.transcription.schema import Word


def cue(index, start, end, text):
    return Cue(index=index, start_ms=start, end_ms=end, text=text, words=[Word(text, start, end)])


def test_time_formats():
    assert srt_time(0) == "00:00:00,000"
    assert srt_time(3_723_004) == "01:02:03,004"
    assert vtt_time(3_723_004) == "01:02:03.004"
    assert vtt_time(61_500) == "00:01:01.500"
    assert clock(61_000) == "1:01"
    assert clock(3_723_004) == "1:02:03"


def test_srt():
    cues = [cue(1, 0, 2340, "Hello  world."), cue(2, 2500, 3200, "Again.")]
    srt = to_srt(cues)
    assert srt.startswith("1\n00:00:00,000 --> 00:00:02,340\nHello world.\n")
    assert "\n2\n00:00:02,500 --> 00:00:03,200\nAgain.\n" in srt
    assert srt.endswith("\n")


def test_vtt():
    cues = [cue(1, 0, 2340, "Hello world.")]
    vtt = to_vtt(cues)
    assert vtt.startswith("WEBVTT\n\n1\n00:00:00.000 --> 00:00:02.340\nHello world.\n")


def test_markdown():
    cues = [cue(1, 0, 2340, "Hello world."), cue(2, 61_000, 62_000, "Next.")]
    md = to_markdown(cues, title="Demo")
    assert md.startswith("# Demo\n")
    assert "### 1. [0:00 → 0:02]\n\nHello world.\n" in md
    assert "### 2. [1:01 → 1:02]\n\nNext.\n" in md
