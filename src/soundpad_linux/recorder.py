import array
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from .constants import APP_NAME, MIX_SINK, VIRTUAL_MIC
from .files import safe_filename
from .i18n import tr

RATE = 48000
CHANNELS = 2
FRAME_BYTES = 2 * CHANNELS
DEFAULT_MONITOR = "@DEFAULT_MONITOR@"
STREAM_PREFIX = "stream:"
TRIM_THRESHOLD = "-50dB"

FORMATS = {
    "mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
    "ogg": ["-c:a", "libvorbis", "-q:a", "6"],
    "wav": ["-c:a", "pcm_s16le"],
}

def missing_tools():
    """The programs recording needs that aren't installed."""
    return [t for t in ("parec", "ffmpeg") if not shutil.which(t)]


def _pactl_json(*args):
    """A pactl list as JSON, or an empty list if it fails."""
    try:
        r = subprocess.run(["pactl", "-f", "json", "list", *args], capture_output=True, text=True, timeout=5)
        data = json.loads(r.stdout or "[]")
        return data if isinstance(data, list) else []
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


def parse_streams(items):
    """Turns the playing app streams into recording sources, labeled with app and title.
    Our own streams are left out.

    Returns:
        (source key, label) pairs. The key is stream:<index>.
    """
    result = []
    for item in items:
        if not isinstance(item, dict) or "index" not in item:
            continue
        props = item.get("properties") or {}
        app = props.get("application.name") or props.get("node.description") or props.get("node.name") or ""
        if app == APP_NAME or str(props.get("node.name", "")).startswith(MIX_SINK):
            continue
        media = props.get("media.name") or ""
        label = f"{app} – {media}" if app and media and media != app else (app or media or f"#{item['index']}")
        result.append((f"{STREAM_PREFIX}{item['index']}", label))
    return result


def build_sources(sinks, sources, streams):
    """All sources that can be recorded: everything you hear, each output, each microphone
    and each playing app.

    Returns:
        (source, label) pairs for the source list.
    """
    own = {MIX_SINK, f"{MIX_SINK}.monitor", VIRTUAL_MIC}
    result = [(DEFAULT_MONITOR, tr("Everything I hear (default output)"))]
    result += [(f"{name}.monitor", tr("Output: {device}", device=desc)) for name, desc in sinks if name not in own]
    result += [
        (name, tr("Input: {device}", device=desc))
        for name, desc in sources
        if name not in own and not name.endswith(".monitor")
    ]
    result += [(key, tr("App: {app}", app=label)) for key, label in streams]
    return result


def list_sources(router):
    """The recording sources, see build_sources(). Only "everything you hear" if pactl is missing."""
    if not router.available():
        return [(DEFAULT_MONITOR, tr("Everything I hear (default output)"))]
    return build_sources(
        router.list_devices("sinks"), router.list_devices("sources"), parse_streams(_pactl_json("sink-inputs")),
    )


def record_command(source):
    """The parec command that records the source as raw 48 kHz stereo.
    App streams are recorded with --monitor-stream.
    """
    command = [
        "parec", "--raw", "--format=s16le", f"--rate={RATE}", f"--channels={CHANNELS}",
        f"--client-name={APP_NAME}", f"--stream-name={tr('Recording')}", "--latency-msec=50",
    ]
    if source.startswith(STREAM_PREFIX):
        command.append(f"--monitor-stream={source[len(STREAM_PREFIX):]}")
    else:
        command.append(f"--device={source or DEFAULT_MONITOR}")
    return command


def trim_filter(threshold=TRIM_THRESHOLD):
    """An ffmpeg filter that cuts the silence at the start and, by reversing twice, at the end."""
    remove = f"silenceremove=start_periods=1:start_threshold={threshold}:start_silence=0.05"
    return f"{remove},areverse,{remove},areverse"


def encode_command(raw, target, fmt, trim):
    """The ffmpeg command that turns the raw recording into the format, optionally trimmed."""
    command = [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "s16le", "-ar", str(RATE), "-ac", str(CHANNELS), "-i", str(raw),
    ]
    if trim:
        command += ["-af", trim_filter()]
    return command + FORMATS.get(fmt, FORMATS["mp3"]) + [str(target)]


def category_folder(sounds, category):
    """The folder most of the category's sounds are in, to save a new recording next to them.
    None if the category has no sounds in an existing folder.
    """
    if not category:
        return None
    folders = Counter(Path(s["path"]).parent for s in sounds if s.get("category") == category and s.get("path"))
    for folder, _count in folders.most_common():
        if folder.is_dir():
            return folder
    return None


def safe_name(name):
    """A file name from the title, "Recording" if nothing usable is left."""
    return safe_filename(name) or tr("Recording")


def unique_path(folder, stem, ext):
    """A path in the folder that doesn't exist yet, adding (2), (3) and so on to the name."""
    folder = Path(folder)
    candidate = folder / f"{stem}.{ext}"
    n = 2
    while candidate.exists():
        candidate = folder / f"{stem} ({n}).{ext}"
        n += 1
    return candidate


def peak(data):
    """The peak level of raw 16-bit samples, from 0 to 1."""
    usable = len(data) - len(data) % 2
    if usable <= 0:
        return 0.0
    samples = array.array("h")
    samples.frombytes(bytes(data[:usable]))
    if sys.byteorder != "little":
        samples.byteswap()
    return max(max(samples), -min(samples)) / 32768


def level_percent(value, floor_db=-60.0):
    """Turns a level from 0 to 1 into percent for the meter, on a dB scale from floor_db to 0."""
    if value <= 0:
        return 0
    db = 20 * math.log10(value)
    return max(0, min(100, round((db - floor_db) * 100 / -floor_db)))


class RecordError(Exception):
    pass


class Recording:
    def __init__(self, source):
        self.source = source
        fd, path = tempfile.mkstemp(prefix=f"{APP_NAME}-", suffix=".raw")
        self.raw = Path(path)
        self._out = os.fdopen(fd, "wb")
        self._err = tempfile.TemporaryFile()
        try:
            self.proc = subprocess.Popen(
                record_command(source), stdout=self._out, stderr=self._err, stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as e:
            self._close()
            self.discard()
            raise RecordError(str(e)) from e

    def running(self):
        """Whether parec is still recording."""
        return self.proc.poll() is None

    def size(self):
        try:
            return self.raw.stat().st_size
        except OSError:
            return 0

    def seconds(self):
        """How long the recording is so far, from the size of the raw file."""
        return self.size() / (RATE * FRAME_BYTES)

    def level(self, window=0.05):
        """The current level, from the last few milliseconds of the raw file."""
        size = self.size()
        length = int(RATE * window) * FRAME_BYTES
        try:
            with self.raw.open("rb") as f:
                f.seek(max(0, size - length - size % FRAME_BYTES))
                return peak(f.read(length))
        except OSError:
            return 0.0

    def error_text(self):
        """What parec wrote to stderr, for the error message."""
        try:
            self._err.seek(0)
            return self._err.read().decode("utf-8", "replace").strip()
        except (OSError, ValueError):
            return ""

    def _close(self):
        for f in (self._out, self._err):
            try:
                f.close()
            except OSError:
                pass

    def stop(self):
        """Stops recording.

        Raises:
            RecordError: If nothing was recorded. The raw file is deleted then.
        """
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        error = self.error_text()
        self._close()
        if self.size() < FRAME_BYTES:
            self.discard()
            raise RecordError(error or tr("Nothing was recorded."))

    def discard(self):
        """Deletes the raw recording."""
        try:
            self.raw.unlink()
        except OSError:
            pass


def _duration(path):
    """The length of an audio file in seconds, 0 if it can't be read."""
    from .player import probe_duration

    return probe_duration(str(path)) or 0.0


def encode(raw, target, fmt, trim):
    """Saves the raw recording in the format. If trimming leaves nothing, e.g. because the recording
    is all quiet, it's saved again without trimming.

    Returns:
        The target path.

    Raises:
        RecordError: If ffmpeg fails.
    """
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    attempts = [True, False] if trim else [False]
    error = ""
    for use_trim in attempts:
        try:
            r = subprocess.run(encode_command(raw, target, fmt, use_trim), capture_output=True, text=True)
        except OSError as e:
            raise RecordError(str(e)) from e
        if r.returncode == 0 and target.is_file() and (not use_trim or _duration(target) >= 0.05):
            return target
        error = r.stderr.strip()
    try:
        target.unlink()
    except OSError:
        pass
    raise RecordError(error or tr("The recording could not be saved."))
