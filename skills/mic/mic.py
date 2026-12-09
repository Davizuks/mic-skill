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


def reply_limit(value):
    number = seconds(value)
    # A follow-up recording runs under a five-minute limit that also has to fit
    # the longest recording and its transcription.
    if number > 120:
        raise ValueError("use 120 seconds at most")
    return number


# name: (environment variable that overrides the config file, default, parser, meaning)
OPTIONS = {
    "model": ("MIC_MODEL", "small", str, "Whisper model: tiny, base, small, medium, large-v3-turbo"),
    "language": ("MIC_LANG", "auto", str, "language code such as pt or en; auto follows the system locale; detect lets Whisper guess"),
    "silence": ("MIC_SILENCE", 1.5, seconds, "seconds of silence that end the recording"),
    "max": ("MIC_MAX", 75.0, recording_limit, "longest recording, in seconds (90 at most)"),
    "wait": ("MIC_WAIT", 10.0, seconds, "seconds to wait for the first word before giving up"),
    "sound": ("MIC_SOUND", True, switch, "chime when recording starts and stops: on or off"),
    "notify": ("MIC_NOTIFY", True, switch, "desktop notices, one when recording starts and one showing what was heard: on or off"),
    "prompt": ("MIC_PROMPT", "", str, "words Whisper should expect, such as names and jargon"),
    "continuous": ("MIC_CONTINUOUS", False, switch, "conversation mode, reopening the microphone after each answer: on or off"),
    "reply_wait": ("MIC_REPLY_WAIT", 30.0, reply_limit, "in conversation mode, seconds to wait for you to start talking after an answer (120 at most)"),
}

TEXTS = {
    "pt": {
        "listening": "Gravando. Pode falar.",
        "hint": "Paro depois de {s:g} s de silêncio.",
        "heard": "Ouvi",
        "nothing": "Não ouvi nada.",
    },
    "en": {
        "listening": "Listening. Go ahead.",
        "hint": "I stop after {s:g} s of silence.",
        "heard": "Heard",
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


def system_language():
    """Two-letter code of the language the operating system is set to, or ''."""
    system = platform.system()
    try:
        if system == "Windows":
            import ctypes

            # locale.getlocale() answers with names like Portuguese_Brazil here.
            return (locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage()) or "")[:2].lower()
        if system == "Darwin":
            # Terminals on macOS often export an English LANG whatever the system language is.
            answer = subprocess.run(["defaults", "read", "-g", "AppleLocale"], capture_output=True, text=True, timeout=3)
            if answer.stdout.strip():
                return answer.stdout.strip()[:2].lower()
    except Exception:
        pass
    return (locale.getlocale()[0] or os.environ.get("LANG") or "")[:2].lower()


def language():
    """Language to ask Whisper for, or None to let it detect."""
    chosen = setting("language").strip().lower()
    if chosen == "detect":
        return None
    if chosen != "auto":
        return chosen
    code = system_language()
    # An English or unset locale is the factory default on many machines whose
    # owners speak something else, so it is not evidence: detect instead.
    return code if code.isalpha() and code not in ("en", "c") else None


def text(key, **values):
    table = TEXTS["pt"] if language() == "pt" else TEXTS["en"]
    return table[key].format(**values)


def run_quietly(command, **options):
    try:
        subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **options)
    except OSError:
        pass


# Shown under PowerShell's own application id, the one id every Windows install
# has registered for notifications. Title and body arrive through the environment
# so no quoting of spoken or translated text is needed.
WINDOWS_TOAST = r"""
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
$xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$lines = $xml.GetElementsByTagName('text')
$lines.Item(0).AppendChild($xml.CreateTextNode($env:MIC_TOAST_TITLE)) | Out-Null
$lines.Item(1).AppendChild($xml.CreateTextNode($env:MIC_TOAST_BODY)) | Out-Null
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($xml))
"""


def quote_applescript(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def notify(title, body="", stay=3):
    """A desktop notice that replaces the previous one and leaves after `stay` seconds."""
    if not setting("notify"):
        return
    if platform.system() == "Darwin":
        script = f"display notification {quote_applescript(body)} with title {quote_applescript(title)}"
        run_quietly(["osascript", "-e", script])
    elif platform.system() == "Windows":
        run_quietly(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", WINDOWS_TOAST],
            env=dict(os.environ, MIC_TOAST_TITLE=title, MIC_TOAST_BODY=body),
            creationflags=0x08000000,  # CREATE_NO_WINDOW: no console flashing on screen
        )
    elif shutil.which("notify-send"):
        run_quietly(
            [
                "notify-send",
                "--app-name=mic",
                f"--expire-time={stay * 1000}",
                # Shown and gone: it must not pile up in the notification list.
                "--hint=int:transient:1",
                "--hint=string:x-canonical-private-synchronous:mic-skill",
                title,
                body,
            ]
        )


CHIMES = {"start": (659.3, 880.0), "stop": (880.0, 659.3)}  # rising to open, falling to close


def chime_file(kind):
    """A two-note chime as a WAV file, written on first use.

    The skill brings its own sounds: the ones a system ships differ in loudness by
    a factor of five, and some systems ship none.
    """
    import math
    import struct

    path = os.path.join(DATA, f"chime-{kind}-1.wav")
    if os.path.exists(path):
        return path
    rate, note, fade = 44100, 0.11, 0.012
    frames = []
    for pitch in CHIMES[kind]:
        for index in range(int(rate * note)):
            moment = index / rate
            # Fading in and out keeps each note from starting and ending with a click.
            level = min(1.0, moment / fade, (note - moment) / fade)
            frames.append(int(32767 * 0.45 * level * math.sin(2 * math.pi * pitch * moment)))
    with wave.open(path, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(struct.pack(f"<{len(frames)}h", *frames))
    return path


def chime(kind):
    if not setting("sound"):
        return
    try:
        path = chime_file(kind)
        if platform.system() == "Windows":
            import winsound

            winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
            return
    except Exception:
        return
    players = ("afplay",) if platform.system() == "Darwin" else ("pw-play", "paplay", "aplay")
    for player in players:
        if shutil.which(player):
            run_quietly([player, path] if player != "aplay" else [player, "-q", path])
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


def portaudio_inputs():
    """(index, name, is the default) of each microphone PortAudio offers."""
    import sounddevice

    # Windows lists every device once per audio API; the default API is the one
    # that converts sample rates, and keeping to it leaves each microphone once.
    api = sounddevice.default.hostapi
    default = sounddevice.default.device[0]
    return [
        (index, device["name"], index == default)
        for index, device in enumerate(sounddevice.query_devices())
        if device["max_input_channels"] > 0 and device["hostapi"] == api
    ]


def portaudio_sources():
    try:
        return [{"id": name, "label": name, "default": default} for _, name, default in portaudio_inputs()]
    except (ImportError, OSError):
        return []


def to_whisper_rate(audio, rate):
    """Speech-grade conversion to 16 kHz, for microphones that will not record at it."""
    import numpy

    if rate == RATE or not audio.size:
        return audio
    width = max(1, round(rate / RATE))
    if width > 1:
        # Averaging neighbours first, twice over, keeps sound above the new limit
        # from folding down into the range where speech lives.
        box = numpy.full(width, 1 / width, dtype=numpy.float32)
        audio = numpy.convolve(audio, numpy.convolve(box, box), mode="same")
    wanted = numpy.arange(0, audio.size, rate / RATE)
    return numpy.interp(wanted, numpy.arange(audio.size), audio).astype(numpy.float32)


def forced_backend():
    wanted = os.environ.get("MIC_BACKEND", "").strip().lower()
    return wanted if wanted in ("pw-record", "arecord", "sounddevice") else None


def list_devices():
    """The recording backend this machine uses and the microphones it offers."""
    forced = forced_backend()
    if forced in (None, "pw-record") and shutil.which("pw-record") and shutil.which("pw-dump"):
        sources = pipewire_sources()
        if sources:
            return "pw-record", sources
    if forced in (None, "arecord") and shutil.which("arecord"):
        return "arecord", alsa_sources()
    return "sounddevice", portaudio_sources()


def recorder_command(backend, device_id=None):
    if backend == "pw-record":
        target = ["--target", device_id] if device_id else []
        return ["pw-record", *target, "--rate", str(RATE), "--channels", "1", "--format", "s16", "--raw", "-"]
    target = ["-D", device_id] if device_id else []
    return ["arecord", "-q", *target, "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "raw"]


class Capture:
    """Microphone audio as mono signed 16-bit samples, accumulated in memory."""

    def __init__(self):
        self.rate = RATE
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
        forced = forced_backend()
        for backend in ("pw-record", "arecord"):
            if forced in (None, backend) and shutil.which(backend) and self._start_command(recorder_command(backend)):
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

    def _start_portaudio(self, name):
        try:
            import sounddevice
        except (ImportError, OSError) as problem:
            raise RuntimeError(
                "found no way to record: on Linux install PipeWire (pw-record) or alsa-utils (arecord); "
                "elsewhere run `mic.sh setup` again; or set MIC_CAPTURE_CMD to a command that writes "
                "16 kHz mono s16le audio to stdout"
            ) from problem

        device = None
        if name:
            device = next(index for index, known, _ in portaudio_inputs() if known == name)

        def collect(data, frames, when, status):
            with self._lock:
                self._chunks.append(bytes(data))

        # Most systems convert to 16 kHz on request. Where the device refuses, record
        # at its own rate and convert afterwards.
        own_rate = int(sounddevice.query_devices(device, "input")["default_samplerate"])
        failure = None
        for rate in dict.fromkeys((RATE, own_rate)):
            try:
                stream = sounddevice.RawInputStream(
                    device=device, samplerate=rate, channels=1, dtype="int16", callback=collect
                )
                stream.start()
            except sounddevice.PortAudioError as problem:
                failure = problem
                continue
            self._stream, self.rate = stream, rate
            return
        raise RuntimeError(f"could not open the microphone: {failure}")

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
            return sum(len(chunk) for chunk in self._chunks) / 2 / self.rate

    def samples(self, last_seconds=None):
        import numpy

        with self._lock:
            data = b"".join(self._chunks)
            self._chunks = [data]
        data = data[: len(data) - len(data) % 2]
        if last_seconds is not None:
            data = data[-int(last_seconds * self.rate) * 2 :]
        audio = numpy.frombuffer(data, dtype=numpy.int16).astype(numpy.float32) / 32768
        return to_whisper_rate(audio, self.rate)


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
    wanted = language()
    segments, _ = model.transcribe(
        audio,
        # A code Whisper does not know would abort the transcription; detecting is the better failure.
        language=wanted if wanted in model.supported_languages else None,
        initial_prompt=setting("prompt") or None,
        vad_filter=True,
        condition_on_previous_text=False,
    )
    return " ".join(segment.text.strip() for segment in segments).strip()


def mark(event, since=[time.monotonic()]):
    print(f"{time.monotonic() - since[0]:6.2f}s  {event}", file=sys.stderr, flush=True)


PAUSE = 0.3  # seconds of quiet at which the words so far are worth transcribing
STRETCH = 15  # seconds of audio after which the text so far is settled


class Transcriber:
    """Transcribes in the background while the recording goes on.

    Waiting out the closing silence and only then transcribing makes the user pay
    for both. Whisper also costs about the same for two seconds of audio as for
    fifteen. So at each pause the whole stretch since the last settled point is
    transcribed again, context included, and the newest text replaces the previous
    one. When a stretch grows long its text is settled and a new stretch begins.
    By the time the closing silence has run out, the text is usually ready.
    """

    def __init__(self):
        self.heard = 0  # sample up to which the audio has been handed over
        self._start = 0  # sample where the current stretch begins
        self._settled = []
        self._latest = ""
        self._job = None
        self._busy = True  # until the model is loaded
        self._closing = False
        self._error = None
        self._turn = threading.Condition()
        threading.Thread(target=self._work, daemon=True).start()

    def idle(self):
        with self._turn:
            return not self._busy and self._job is None

    def hand_over(self, audio):
        """Transcribe the current stretch as it stands; `audio` is the whole recording so far."""
        stretch = audio[self._start :]
        settle = stretch.size >= STRETCH * RATE
        with self._turn:
            self._job = (stretch, settle)
            self._turn.notify_all()
        self.heard = audio.size
        if settle:
            self._start = audio.size

    def finish(self, audio, pending):
        """The text of the whole recording. `pending` tells of speech not handed over yet."""
        with self._turn:
            self._turn.wait_for(lambda: self._error or (not self._busy and self._job is None))
        if pending and not self._error:
            self.hand_over(audio)
            with self._turn:
                self._turn.wait_for(lambda: self._error or (not self._busy and self._job is None))
        if self._error:
            raise self._error
        return " ".join(part for part in (*self._settled, self._latest) if part).strip()

    def _work(self):
        try:
            model = load_model()
            mark("model loaded")
            while True:
                with self._turn:
                    self._busy = False
                    self._turn.notify_all()
                    self._turn.wait_for(lambda: self._job is not None)
                    (stretch, settle), self._job = self._job, None
                    self._busy = True
                began = time.monotonic()
                words = transcribe(model, stretch)
                mark(f"transcribed {stretch.size / RATE:.1f} s of audio in {time.monotonic() - began:.2f} s")
                if settle:
                    self._settled.append(words)
                    self._latest = ""
                else:
                    self._latest = words
        except Exception as problem:
            with self._turn:
                self._error = problem
                self._turn.notify_all()


def listen(capture, transcriber, patience):
    """Block until the speaker has been quiet long enough, or `patience` seconds pass with no word.

    Returns the recording, whether anyone spoke, and whether there is speech the
    transcriber has not been handed yet.
    """
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    options = VadOptions(min_silence_duration_ms=200, speech_pad_ms=0)
    silence, longest = setting("silence"), setting("max")
    spoke = pending = False
    parent = os.getppid()
    audio = capture.samples()
    # A cancelled /mic can kill the wrapper without signalling this process, which
    # would otherwise keep the microphone open with nobody waiting for the result.
    while capture.alive() and os.getppid() == parent:
        time.sleep(0.1)
        audio = capture.samples()
        recent = audio[-int(silence * RATE) :]
        speech = get_speech_timestamps(recent, options)
        if speech:
            if not spoke:
                mark("first words heard")
            spoke = True
            last_word = audio.size - recent.size + speech[-1]["end"]
            pending = pending or last_word > transcriber.heard
            if pending and audio.size - last_word >= PAUSE * RATE and transcriber.idle():
                transcriber.hand_over(audio)
                pending = False
        elif spoke or audio.size >= patience * RATE:
            break
        if audio.size >= longest * RATE:
            break
    return audio, spoke, pending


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


def shorten(words, limit):
    return words if len(words) <= limit else words[: limit - 1].rstrip() + "…"


def tagged(spoken):
    if not spoken:
        return "[mic:no-speech]"
    # On the tag line, where no spoken words can imitate it.
    mode = " [mic:continuous]" if setting("continuous") else ""
    return f"[mic:ok]{mode}\n{spoken}"


def record(follow_up=False):
    """One recording. A follow-up is the microphone reopening after an answer in conversation mode."""
    capture = Capture()
    capture.start()
    mark(f"recording from {capture.source}")
    chime("start")
    if not follow_up:
        # Once per conversation is enough; the chime marks every reopening.
        notify(text("listening"), text("hint", s=setting("silence")))

    # Imported here, on one thread, before the transcriber starts: importing the
    # package from two threads at once deadlocks on its module locks.
    import faster_whisper  # noqa: F401

    transcriber = Transcriber()
    try:
        audio, spoke, pending = listen(capture, transcriber, setting("reply_wait" if follow_up else "wait"))
    finally:
        capture.stop()
    mark("recording stopped")
    chime("stop")
    if not spoke:
        notify(text("nothing"))
        return "[mic:no-speech]"

    # Kept until the transcript is out, so a crash or a timeout does not cost the take.
    save_wav(audio)
    spoken = transcriber.finish(audio, pending)
    mark("text ready")
    os.remove(LAST_WAV)
    # The chat shows nothing until the model answers, so this is how the speaker
    # learns at once whether they were understood.
    notify(text("heard"), shorten(spoken, 300), stay=7) if spoken else notify(text("nothing"))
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


SILENT_HINT = {
    "Linux": "the microphone is muted or is not the one in use",
    "Darwin": "allow your terminal under System Settings > Privacy & Security > Microphone, then restart it",
    "Windows": "turn on Settings > Privacy & security > Microphone > Let desktop apps access your microphone",
}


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
        verdict = "ok" if peak >= 0.002 else "silent: " + SILENT_HINT.get(platform.system(), SILENT_HINT["Linux"])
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
    # Windows would otherwise encode the transcript in a legacy code page.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    action, arguments = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("rec", [])
    if action == "download":
        print(f"Speech model: {setting('model')}")
        load_model(offline_first=False)
        return
    # The libraries write warnings to stderr and the caller may fold stderr into the
    # prompt, so the descriptor itself is pointed at the log.
    log = open(LOG, "w", encoding="utf-8")
    os.dup2(log.fileno(), 2)
    for name in ("SIGTERM", "SIGHUP", "SIGINT"):
        if hasattr(signal, name):  # Windows has no SIGHUP
            signal.signal(getattr(signal, name), lambda *_: sys.exit(130))
    actions = {
        "rec": record,
        "next": lambda: record(follow_up=True),
        "retry": retry,
        "doctor": doctor,
        "devices": devices,
        "config": show_config,
        "set": lambda: change(*arguments) if len(arguments) == 2 else "error: usage is `mic.sh set <option> <value>`",
    }
    if action not in actions:
        print(f"[mic:error] unknown action {action!r}; use rec, next, retry, doctor, devices, config, set or setup")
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
