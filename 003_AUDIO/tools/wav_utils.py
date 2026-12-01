"""
wav_utils.py
-------------
Shared 16-bit PCM WAV read/write/downmix helpers. Pulled out of
002_detect_channel_slot.py, 004_build_multichannel_wav.py, and
003_extract_channel_to_stereo.py, which had each independently reimplemented
(and slightly duplicated) the same "open a WAV, validate it, deinterleave
channels" logic and the same "only 16-bit supported" error message.
Import this instead of re-implementing WAV I/O in a new tool.

Audio-only, no dependency on anything in 002_TEXT/ - this project keeps
the text and audio pipelines independently runnable (you shouldn't need
002_TEXT/ installed just to work on audio tools, or vice versa).
"""
from array import array
from dataclasses import dataclass
from pathlib import Path
import wave


@dataclass
class Wav16:
    """A fully-loaded 16-bit PCM WAV: raw interleaved samples plus the
    format info needed to interpret them. `samples` is a flat
    interleaved array.array('h') - index [frame * channels + channel]
    for a given frame/channel."""
    samples: array
    channels: int
    rate: int
    n_frames: int


def read_pcm16(path: Path) -> Wav16:
    """Reads a 16-bit PCM WAV file. Raises a specific, actionable error
    for every input problem seen in practice across this project's tools:
    missing file, non-WAV/corrupt file (including WAVE_FORMAT_EXTENSIBLE,
    which Python's stdlib `wave` module can't parse), wrong bit depth,
    or zero-length audio.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"{path} does not exist")

    try:
        with wave.open(str(path), "rb") as w:
            channels = w.getnchannels()
            rate = w.getframerate()
            sampwidth = w.getsampwidth()
            n = w.getnframes()
            raw = w.readframes(n)
    except wave.Error as exc:
        raise ValueError(
            f"{path} could not be parsed as a WAV file by Python's stdlib `wave` module ({exc}). "
            f"If this is a WAVE_FORMAT_EXTENSIBLE file or something else non-trivial, re-encode it "
            f"first, e.g.: ffmpeg -i \"{path}\" -c:a pcm_s16le fixed.wav"
        ) from exc

    if sampwidth != 2:
        raise ValueError(
            f"{path} is {sampwidth * 8}-bit PCM - only 16-bit is supported. "
            f"Re-encode first, e.g.: ffmpeg -i \"{path}\" -c:a pcm_s16le -sample_fmt s16 fixed.wav"
        )
    if n == 0:
        raise ValueError(f"{path} has zero frames - is it actually empty by mistake?")

    samples = array("h")
    samples.frombytes(raw)
    return Wav16(samples=samples, channels=channels, rate=rate, n_frames=n)


def write_pcm16(path: Path, samples: array, channels: int, rate: int) -> None:
    """Writes a flat interleaved array.array('h') out as a 16-bit PCM WAV.
    Creates parent directories if needed."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())


def deinterleave_channel(samples: array, channels: int, channel: int) -> array:
    """Pulls one channel's samples out of a flat interleaved array."""
    if not (0 <= channel < channels):
        raise ValueError(f"channel {channel} must be within [0, {channels}) for a {channels}-channel source")
    return samples[channel::channels]


def downmix_to_mono(samples: array, channels: int) -> array:
    """Downmixes a mono or stereo interleaved signal to mono (mono
    passes through unchanged; stereo is averaged L+R, clamped to avoid
    16-bit overflow). Raises ValueError for anything else - this
    project's tools only ever need to place a mono/stereo *source*
    recording into a multichannel *target* slot, never the reverse."""
    if channels == 1:
        return samples
    if channels == 2:
        left = samples[0::2]
        right = samples[1::2]
        n = len(left)
        mono = array("h", [0]) * n
        for i in range(n):
            v = (left[i] + right[i]) // 2
            mono[i] = max(-32768, min(32767, v))
        return mono
    raise ValueError(f"Source has {channels} channels - only mono or stereo source is supported (downmixed to mono)")
