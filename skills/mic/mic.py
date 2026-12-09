"""Record the microphone until the speaker stops, transcribe locally, print the text.

`rec` and `retry` print only a status tag ([mic:ok], [mic:no-speech], [mic:error]) and
the transcript, because the skill inlines that output into the prompt. Everything the
libraries have to say goes to the log.
"""

import json
import locale
import os
import platform
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import wave

RATE = 16000
DATA = os.environ.get("MIC_SKILL_HOME") or os.path.join(
    os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "mic-skill"
)
CONFIG = os.path.join(DATA, "config.json")
LAST_WAV = os.path.join(DATA, "last.wav")
LOG = os.path.join(DATA, "mic.log")


def switch(value):
    word = str(value).strip().lower()
    if word in ("1", "on", "true", "yes"):
        return True
    if word in ("0", "off", "false", "no"):
        return False
    raise ValueError("use on or off")


def seconds(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = 0
    if number <= 0:
        raise ValueError("use a number of seconds above zero")
    return number


def recording_limit(value):
    number = seconds(value)
    # Claude Code stops a skill's inlined command at two minutes, and that window
    # also has to fit the transcription.
    if number > 90:
        raise ValueError("use 90 seconds at most")
    return number


# name: (environment variable that overrides the config file, default, parser, meaning)
OPTIONS = {
    "model": ("MIC_MODEL", "small", str, "Whisper model: tiny, base, small, medium, large-v3-turbo"),
    "language": ("MIC_LANG", "auto", str, "language code such as pt or en; auto follows the system locale; detect lets Whisper guess"),
    "silence": ("MIC_SILENCE", 2.5, seconds, "seconds of silence that end the recording"),
    "max": ("MIC_MAX", 75.0, recording_limit, "longest recording, in seconds (90 at most)"),
    "wait": ("MIC_WAIT", 10.0, seconds, "seconds to wait for the first word before giving up"),
    "sound": ("MIC_SOUND", True, switch, "chime when recording starts and stops: on or off"),
    "prompt": ("MIC_PROMPT", "", str, "words Whisper should expect, such as names and jargon"),
}

TEXTS = {
    "pt": {
        "listening": "Gravando. Pode falar.",
        "hint": "Paro depois de {s:g} s de silêncio.",
        "transcribing": "Transcrevendo…",
        "nothing": "Não ouvi nada.",
    },
    "en": {
        "listening": "Listening. Go ahead.",
        "hint": "I stop after {s:g} s of silence.",
        "transcribing": "Transcribing…",
        "nothing": "Heard nothing.",
    },
}


def read_config():
    try:
        with open(CONFIG, encoding="utf-8") as source:
            stored = json.load(source)
        return stored if isinstance(stored, dict) else {}
    except (OSError, ValueError):
        return {}


def write_config(config):
    os.makedirs(DATA, exist_ok=True)
    draft = CONFIG + ".tmp"
    with open(draft, "w", encoding="utf-8") as out:
        json.dump(config, out, indent=2, ensure_ascii=False)
        out.write("\n")
    os.replace(draft, CONFIG)


def setting(name):
    variable, default, parse, _ = OPTIONS[name]
    for candidate in (os.environ.get(variable), read_config().get(name)):
        if candidate not in (None, ""):
            try:
                return parse(candidate)
            except ValueError:
                continue
    return default


def language():
    """Language forced on Whisper, or None to let it detect."""
    chosen = setting("language").strip().lower()
    if chosen == "detect":
        return None
    if chosen != "auto":
        return chosen
    code = (locale.getlocale()[0] or os.environ.get("LANG") or "")[:2].lower()
    # An English or unset locale is the factory default on many machines whose
    # owners speak something else, so it is not evidence: detect instead.
    return code if code.isalpha() and code not in ("en", "c") else None


def text(key, **values):
    table = TEXTS["pt"] if language() == "pt" else TEXTS["en"]
    return table[key].format(**values)


def run_quietly(command):
    try:
        subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def quote_applescript(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def notify(title, body=""):
    if platform.system() == "Darwin":
        script = f"display notification {quote_applescript(body)} with title {quote_applescript(title)}"
        run_quietly(["osascript", "-e", script])
    elif shutil.which("notify-send"):
        run_quietly(
            [
                "notify-send",
                "--app-name=mic",
                "--expire-time=4000",
                # Same hint on every call, so each notice replaces the previous one.
                "--hint=string:x-canonical-private-synchronous:mic-skill",
                title,
                body,
            ]
        )


def chime(kind):
    if not setting("sound"):
        return
    if platform.system() == "Darwin":
        name = "Pop" if kind == "start" else "Tink"
        run_quietly(["afplay", f"/System/Library/Sounds/{name}.aiff"])
        return
    name = "message-new-instant" if kind == "start" else "complete"
    path = f"/usr/share/sounds/freedesktop/stereo/{name}.oga"
    if not os.path.exists(path):
        return
    for player in ("pw-play", "paplay"):
        if shutil.which(player):
            run_quietly([player, path])
            return


def pipewire_sources():
    try:
        dump = json.loads(subprocess.run(["pw-dump"], capture_output=True, timeout=5).stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []
    default = None
    sources = []
    for item in dump:
        kind = item.get("type", "")
        props = (item.get("info") or {}).get("props") or {}
        if kind.endswith(":Metadata") and item.get("props", {}).get("metadata.name") == "default":
            for entry in item.get("metadata", []):
                if entry.get("key") == "default.audio.source" and isinstance(entry.get("value"), dict):
                    default = entry["value"].get("name")
        elif kind.endswith(":Node") and str(props.get("media.class", "")).startswith("Audio/Source"):
            sources.append({"id": props.get("node.name"), "label": props.get("node.description") or props.get("node.name")})
    for source in sources:
        source["default"] = source["id"] == default
    return [source for source in sources if source["id"]]


def alsa_sources():
    try:
        listing = subprocess.run(["arecord", "-L"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    sources = []
    lines = listing.splitlines()
    for position, line in enumerate(lines):
        # plughw devices convert to the sample rate asked for; raw hw devices refuse it.
        if line.startswith("plughw:"):
            described = lines[position + 1].strip(" ,") if position + 1 < len(lines) else ""
            sources.append({"id": line.strip(), "label": f"{described} ({line.strip()})", "default": False})
    return sources


def portaudio_sources():
    try:
        import sounddevice
    except (ImportError, OSError):
        return []
    default = sounddevice.default.device[0]
    return [
        {"id": device["name"], "label": device["name"], "default": index == default}
        for index, device in enumerate(sounddevice.query_devices())
        if device["max_input_channels"] > 0
    ]


def list_devices():
    """The recording backend this machine uses and the microphones it offers."""
    if shutil.which("pw-record") and shutil.which("pw-dump"):
        sources = pipewire_sources()
        if sources:
            return "pw-record", sources
    if shutil.which("arecord"):
        return "arecord", alsa_sources()
    return "sounddevice", portaudio_sources()


def recorder_command(backend, device_id=None):
    if backend == "pw-record":
        target = ["--target", device_id] if device_id else []
        return ["pw-record", *target, "--rate", str(RATE), "--channels", "1", "--format", "s16", "--raw", "-"]
    target = ["-D", device_id] if device_id else []
    return ["arecord", "-q", *target, "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "raw"]


class Capture:
    """Microphone audio as 16 kHz mono signed 16-bit samples, accumulated in memory."""

    def __init__(self):
        self._chunks = []
        self._lock = threading.Lock()
        self._process = None
        self._stream = None
        self.source = None

    def start(self):
        custom = os.environ.get("MIC_CAPTURE_CMD")
        chosen = read_config().get("device")
        if custom:
            if not self._start_command(shlex.split(custom)):
                raise RuntimeError("the command in MIC_CAPTURE_CMD produced no audio")
            self.source = "MIC_CAPTURE_CMD"
        elif chosen:
            self._start_chosen(chosen)
        else:
            self._start_default()

    def _start_chosen(self, chosen):
        backend, sources = list_devices()
        # pw-record given a target that is gone records silence instead of failing,
        # so the device has to be looked up before it is used.
        if backend != chosen.get("backend") or chosen.get("id") not in [source["id"] for source in sources]:
            raise RuntimeError(
                f"the chosen microphone ({chosen.get('label')}) is not connected; "
                "plug it in or pick another with /mic-config"
            )
        if backend == "sounddevice":
            self._start_portaudio(chosen["id"])
        elif not self._start_command(recorder_command(backend, chosen["id"])):
            raise RuntimeError(f"could not record from {chosen.get('label')}")
        self.source = chosen.get("label")

    def _start_default(self):
        for backend in ("pw-record", "arecord"):
            if shutil.which(backend) and self._start_command(recorder_command(backend)):
                self.source = f"system default input ({backend})"
                return
        self._start_portaudio(None)
        self.source = "system default input (sounddevice)"

    def _start_command(self, command):
        try:
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError:
            return False
        threading.Thread(target=self._pump, args=(process,), daemon=True).start()
        # A recorder with no sound server to talk to exits at once or stays mute.
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if self.seconds() > 0:
                self._process = process
                return True
            if process.poll() is not None:
                break
            time.sleep(0.02)
        process.kill()
        return False

    def _pump(self, process):
        while True:
            data = process.stdout.read1(8192)
            if not data:
                return
            with self._lock:
                self._chunks.append(data)

    def _start_portaudio(self, device):
        try:
            import sounddevice
        except (ImportError, OSError) as problem:
            raise RuntimeError(
                "found no way to record: install PipeWire (pw-record) or alsa-utils (arecord), "
                "or set MIC_CAPTURE_CMD to a command that writes 16 kHz mono s16le audio to stdout"
            ) from problem

        def collect(data, frames, when, status):
            with self._lock:
                self._chunks.append(bytes(data))

        self._stream = sounddevice.RawInputStream(
            device=device, samplerate=RATE, channels=1, dtype="int16", callback=collect
        )
        self._stream.start()

    def stop(self):
        if self._process:
            self._process.terminate()
            try:
                self._process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._process.kill()
        if self._stream:
            self._stream.stop()
            self._stream.close()

    def alive(self):
        return self._process is None or self._process.poll() is None

    def seconds(self):
        with self._lock:
            return sum(len(chunk) for chunk in self._chunks) / 2 / RATE

    def samples(self, last_seconds=None):
        import numpy

        with self._lock:
            data = b"".join(self._chunks)
            self._chunks = [data]
        data = data[: len(data) - len(data) % 2]
        if last_seconds is not None:
            data = data[-int(last_seconds * RATE) * 2 :]
        return numpy.frombuffer(data, dtype=numpy.int16).astype(numpy.float32) / 32768


def load_model(offline_first=True):
    from faster_whisper import WhisperModel

    options = dict(device="cpu", compute_type="int8", cpu_threads=max(1, min(8, (os.cpu_count() or 2) // 2)))
    if offline_first:
        try:
            return WhisperModel(setting("model"), local_files_only=True, **options)
        except Exception:
            pass
    return WhisperModel(setting("model"), **options)


def transcribe(model, audio):
    segments, _ = model.transcribe(
        audio,
        language=language(),
        initial_prompt=setting("prompt") or None,
        vad_filter=True,
        condition_on_previous_text=False,
    )
    return " ".join(segment.text.strip() for segment in segments).strip()


def listen(capture):
    """Block until the speaker has been quiet long enough. Returns whether anyone spoke."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    options = VadOptions(min_silence_duration_ms=200, speech_pad_ms=0)
    silence, longest, patience = setting("silence"), setting("max"), setting("wait")
    spoke = False
    parent = os.getppid()
    # A cancelled /mic can kill the wrapper without signalling this process, which
    # would otherwise keep the microphone open with nobody waiting for the result.
    while capture.alive() and os.getppid() == parent:
        time.sleep(0.2)
        elapsed = capture.seconds()
        if get_speech_timestamps(capture.samples(last_seconds=silence), options):
            spoke = True
        elif spoke or elapsed >= patience:
            break
        if elapsed >= longest:
            break
    return spoke


def save_wav(audio):
    import numpy

    with wave.open(LAST_WAV, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes((numpy.clip(audio, -1, 1) * 32767).astype(numpy.int16).tobytes())


def load_wav():
    import numpy

    with wave.open(LAST_WAV, "rb") as source:
        data = source.readframes(source.getnframes())
    return numpy.frombuffer(data, dtype=numpy.int16).astype(numpy.float32) / 32768


def tagged(spoken):
    return f"[mic:ok]\n{spoken}" if spoken else "[mic:no-speech]"


def record():
    capture = Capture()
    capture.start()
    chime("start")
    notify(text("listening"), text("hint", s=setting("silence")))

    # Imported here, on one thread, before the loader starts: importing the package
    # from two threads at once deadlocks on its module locks.
    import faster_whisper  # noqa: F401

    loaded = {}
    loader = threading.Thread(target=lambda: loaded.update(model=load_model()), daemon=True)
    loader.start()

    try:
        spoke = listen(capture)
    finally:
        capture.stop()
    chime("stop")
    if not spoke:
        notify(text("nothing"))
        return "[mic:no-speech]"

    audio = capture.samples()
    # Kept until the transcript is out, so a crash or a timeout does not cost the take.
    save_wav(audio)
    notify(text("transcribing"))
    loader.join()
    spoken = transcribe(loaded.get("model") or load_model(), audio)
    os.remove(LAST_WAV)
    return tagged(spoken)


def retry():
    if not os.path.exists(LAST_WAV):
        return "[mic:error] there is no kept recording to transcribe"
    spoken = transcribe(load_model(), load_wav())
    os.remove(LAST_WAV)
    return tagged(spoken)


def devices():
    backend, sources = list_devices()
    chosen = read_config().get("device") or {}
    lines = [f"recording backend: {backend}"]
    for number, source in enumerate(sources, start=1):
        marks = [mark for mark, on in (("system default", source["default"]), ("in use", source["id"] == chosen.get("id"))) if on]
        lines.append(f"{number}. {source['label']}" + (f"  [{', '.join(marks)}]" if marks else ""))
    if not sources:
        lines.append("no microphones found")
    if not chosen:
        lines.append("in use: whichever microphone is the system default")
    elif chosen.get("id") not in [source["id"] for source in sources]:
        lines.append(f"in use: {chosen.get('label')}, which is NOT connected right now")
    return "\n".join(lines)


def show_config():
    stored = read_config()
    chosen = stored.get("device")
    lines = [f"config file: {CONFIG}", f"device: {chosen['label'] if chosen else 'system default'}"]
    for name, (variable, default, _, meaning) in OPTIONS.items():
        value = setting(name)
        shown = ("on" if value else "off") if isinstance(value, bool) else (f"{value:g}" if isinstance(value, float) else value or "(none)")
        origin = f"from ${variable}" if os.environ.get(variable) else ("set" if name in stored else "default")
        lines.append(f"{name}: {shown}  [{origin}]  {meaning}")
    lines.append(f"language in effect: {language() or 'detected from each recording'}")
    return "\n".join(lines)


def change(name, value):
    stored = read_config()
    if name == "device":
        if value == "default":
            stored.pop("device", None)
            write_config(stored)
            return "device: system default"
        backend, sources = list_devices()
        if not value.isdigit() or not 1 <= int(value) <= len(sources):
            return f"error: pick a number from the list\n{devices()}"
        source = sources[int(value) - 1]
        stored["device"] = {"backend": backend, "id": source["id"], "label": source["label"]}
        write_config(stored)
        return f"device: {source['label']}"
    if name not in OPTIONS:
        return f"error: unknown option {name!r}; options are device, {', '.join(OPTIONS)}"
    if value == "default":
        stored.pop(name, None)
        write_config(stored)
        return f"{name}: back to the default"
    try:
        parsed = OPTIONS[name][2](value)
    except ValueError as problem:
        return f"error: {name} does not accept {value!r} ({problem})"
    stored[name] = parsed
    write_config(stored)
    note = "; run `mic.sh setup` to download it if it is not on this machine yet" if name == "model" else ""
    return f"{name}: {value}{note}"


def doctor():
    import numpy

    import faster_whisper

    lines = [
        f"system: {platform.system()} {platform.machine()}, Python {platform.python_version()}",
        f"faster-whisper: {faster_whisper.__version__}",
        f"model: {setting('model')}, language: {language() or 'detected from each recording'}",
        f"stops after {setting('silence'):g} s of silence, records at most {setting('max'):g} s",
    ]
    capture = Capture()
    try:
        capture.start()
        time.sleep(2)
        capture.stop()
        audio = capture.samples()
        peak = float(numpy.abs(audio).max()) if audio.size else 0.0
        verdict = "silent: the microphone is muted or not delivering sound" if peak < 0.002 else "ok"
        lines.append(f"microphone: {capture.source}")
        lines.append(f"2 s level test: peak {peak:.3f} of 1.0 ({verdict})")
    except Exception as problem:
        lines.append(f"microphone: FAILED, {problem}")
    try:
        from faster_whisper import WhisperModel

        WhisperModel(setting("model"), device="cpu", compute_type="int8", local_files_only=True)
        lines.append("model files: present")
    except Exception:
        lines.append("model files: missing, run `mic.sh setup`")
    return "\n".join(lines)


def main():
    os.makedirs(DATA, exist_ok=True)
    action, arguments = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("rec", [])
    if action == "download":
        print(f"Speech model: {setting('model')}")
        load_model(offline_first=False)
        return
    # The libraries write warnings to stderr and the caller may fold stderr into the
    # prompt, so the descriptor itself is pointed at the log.
    log = open(LOG, "w")
    os.dup2(log.fileno(), 2)
    for stop in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(stop, lambda *_: sys.exit(130))
    actions = {
        "rec": record,
        "retry": retry,
        "doctor": doctor,
        "devices": devices,
        "config": show_config,
        "set": lambda: change(*arguments) if len(arguments) == 2 else "error: usage is `mic.sh set <option> <value>`",
    }
    if action not in actions:
        print(f"[mic:error] unknown action {action!r}; use rec, retry, doctor, devices, config, set or setup")
        return
    try:
        print(actions[action]())
    except Exception as problem:
        import traceback

        traceback.print_exc()
        kept = " The recording was kept; `mic.sh retry` transcribes it again." if os.path.exists(LAST_WAV) else ""
        print(f"[mic:error] {problem}.{kept} Log: {LOG}")


if __name__ == "__main__":
    main()
