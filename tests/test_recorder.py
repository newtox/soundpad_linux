import array
import sys

import pytest

from soundpad_linux import recorder
from soundpad_linux.constants import APP_NAME, MIX_SINK, VIRTUAL_MIC


def pcm(*samples):
    data = array.array("h", samples)
    if sys.byteorder != "little":
        data.byteswap()
    return data.tobytes()


def test_parse_streams_labels_and_skips_own():
    items = [
        {"index": 42, "properties": {"application.name": "Firefox", "media.name": "YouTube"}},
        {"index": 43, "properties": {"application.name": "Spotify", "media.name": "Spotify"}},
        {"index": 44, "properties": {"application.name": APP_NAME, "media.name": "bruh"}},
        {"index": 45, "properties": {"node.name": "vlc"}},
        {"properties": {}},
        "junk",
    ]
    assert recorder.parse_streams(items) == [
        ("stream:42", "Firefox – YouTube"),
        ("stream:43", "Spotify"),
        ("stream:45", "vlc"),
    ]


def test_build_sources():
    sinks = [("alsa_out", "Headphones"), (MIX_SINK, "Mix")]
    sources = [("mic", "Rode"), ("alsa_out.monitor", "Monitor of Headphones"), (VIRTUAL_MIC, "Virtual")]
    streams = [("stream:7", "Firefox")]
    keys = [key for key, _label in recorder.build_sources(sinks, sources, streams)]
    assert keys == [recorder.DEFAULT_MONITOR, "alsa_out.monitor", "mic", "stream:7"]


def test_record_command_device_and_stream():
    assert recorder.record_command("alsa_out.monitor")[-1] == "--device=alsa_out.monitor"
    assert recorder.record_command("")[-1] == f"--device={recorder.DEFAULT_MONITOR}"
    assert recorder.record_command("stream:42")[-1] == "--monitor-stream=42"
    assert recorder.record_command("mic")[0] == "parec"


@pytest.mark.parametrize("trim", [True, False])
def test_encode_command(trim):
    command = recorder.encode_command("/tmp/a.raw", "/tmp/out.mp3", "mp3", trim)
    assert command[0] == "ffmpeg"
    assert command[-1] == "/tmp/out.mp3"
    assert "libmp3lame" in command
    assert ("-af" in command) is trim


def test_encode_command_unknown_format_falls_back_to_mp3():
    assert "libmp3lame" in recorder.encode_command("a.raw", "b.xyz", "xyz", False)


@pytest.mark.parametrize(
    ("name", "expected"),
    [("bruh", "bruh"), ("a/b:c", "a_b_c"), ("  .hidden. ", "hidden"), ("", "Recording"), ("...", "Recording")],
)
def test_safe_name(name, expected):
    assert recorder.safe_name(name) == expected


def test_unique_path(tmp_path):
    assert recorder.unique_path(tmp_path, "x", "mp3") == tmp_path / "x.mp3"
    (tmp_path / "x.mp3").touch()
    assert recorder.unique_path(tmp_path, "x", "mp3") == tmp_path / "x (2).mp3"
    (tmp_path / "x (2).mp3").touch()
    assert recorder.unique_path(tmp_path, "x", "mp3") == tmp_path / "x (3).mp3"


def test_peak():
    assert recorder.peak(b"") == 0.0
    assert recorder.peak(pcm(0, 0, 0)) == 0.0
    assert recorder.peak(pcm(100, -16384, 50)) == 0.5
    assert recorder.peak(pcm(32767) + b"\x01") == pytest.approx(1.0, abs=1e-4)


def test_level_percent():
    assert recorder.level_percent(0) == 0
    assert recorder.level_percent(1.0) == 100
    assert recorder.level_percent(0.001) == 0
    assert 40 < recorder.level_percent(0.03) < 60


def test_cli_record_command():
    from soundpad_linux.app import build_parser, command_from_args

    assert command_from_args(build_parser().parse_args(["--record"])) == {"cmd": "record"}


@pytest.mark.skipif(recorder.shutil.which("ffmpeg") is None or recorder.shutil.which("ffprobe") is None,
                    reason="needs ffmpeg")
@pytest.mark.parametrize(("trim", "low", "high"), [(True, 0.9, 1.3), (False, 2.9, 3.1)])
def test_encode_trims_silence(tmp_path, trim, low, high):
    import math

    from soundpad_linux.player import probe_duration

    rate = recorder.RATE
    silence = [0] * rate * 2
    tone = []
    for i in range(rate):
        v = int(12000 * math.sin(2 * math.pi * 440 * i / rate))
        tone += [v, v]
    raw = tmp_path / "rec.raw"
    raw.write_bytes(pcm(*silence) + pcm(*tone) + pcm(*silence))
    out = recorder.encode(raw, tmp_path / "out" / "clip.wav", "wav", trim)
    assert low < probe_duration(str(out)) < high


@pytest.mark.skipif(recorder.shutil.which("ffmpeg") is None or recorder.shutil.which("ffprobe") is None,
                    reason="needs ffmpeg")
def test_encode_all_silence_keeps_recording(tmp_path):
    raw = tmp_path / "rec.raw"
    raw.write_bytes(pcm(*([0] * recorder.RATE * 2)))
    out = recorder.encode(raw, tmp_path / "clip.wav", "wav", True)
    assert out.is_file()


def test_category_folder(tmp_path):
    memes, monte, gone = tmp_path / "Memes", tmp_path / "Monte", tmp_path / "gone"
    memes.mkdir()
    monte.mkdir()
    sounds = [
        {"path": str(memes / "a.mp3"), "category": "Memes"},
        {"path": str(memes / "b.mp3"), "category": "Memes"},
        {"path": str(monte / "c.mp3"), "category": "Memes"},
        {"path": str(gone / "d.mp3"), "category": "Old"},
        {"path": str(monte / "e.mp3"), "category": "Monte"},
    ]
    assert recorder.category_folder(sounds, "Memes") == memes
    assert recorder.category_folder(sounds, "Monte") == monte
    assert recorder.category_folder(sounds, "Old") is None
    assert recorder.category_folder(sounds, "Empty") is None
    assert recorder.category_folder(sounds, "") is None
    assert recorder.category_folder(sounds, None) is None
