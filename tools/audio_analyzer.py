"""Lightweight audio feature extraction for local sample packs.

This module intentionally avoids third-party dependencies so the agent can run
on a plain Python install. It focuses on relative musical signals that help
sample selection: brightness, low-end weight, punch, and tail length.
"""

from __future__ import annotations

import cmath
import math
import struct
import sys
import wave
from array import array
from dataclasses import dataclass
from pathlib import Path

try:
    import aifc  # type: ignore
except ModuleNotFoundError:  # Python 3.13 removed aifc.
    aifc = None


MAX_ANALYSIS_SECONDS = 2.0
SPECTRAL_WINDOW_SIZE = 2048
AUDIO_ANALYZER_VERSION = 3


@dataclass
class AudioMeta:
    sample_rate: int | None = None
    channels: int | None = None
    frames: int | None = None
    duration_seconds: float | None = None
    sample_width_bytes: int | None = None
    analyzed_seconds: float | None = None
    peak_dbfs: float | None = None
    rms_dbfs: float | None = None
    crest_factor_db: float | None = None
    zero_crossing_rate: float | None = None
    spectral_centroid_hz: float | None = None
    spectral_rolloff_85_hz: float | None = None
    low_energy_ratio: float | None = None
    low_mid_energy_ratio: float | None = None
    mid_energy_ratio: float | None = None
    high_energy_ratio: float | None = None
    transient_strength: float | None = None
    tail_rms_dbfs: float | None = None
    tone_brightness: str | None = None
    low_weight: str | None = None
    punch: str | None = None
    tail: str | None = None


def set_analysis_seconds(seconds: float) -> None:
    global MAX_ANALYSIS_SECONDS
    MAX_ANALYSIS_SECONDS = max(0.25, seconds)


def dbfs(value: float) -> float | None:
    if value <= 0:
        return None
    return round(20 * math.log10(max(value, 1e-12)), 2)


def pcm_to_mono(samples: bytes, sample_width: int, channels: int) -> list[float]:
    if not samples or channels <= 0:
        return []

    frame_width = sample_width * channels
    usable = len(samples) - (len(samples) % frame_width)
    samples = samples[:usable]

    if sample_width == 2:
        ints = array("h")
        ints.frombytes(samples)
        if sys.byteorder != "little":
            ints.byteswap()
        if channels == 1:
            return [max(-1.0, min(1.0, value / 32768.0)) for value in ints]
        values = []
        for offset in range(0, len(ints), channels):
            values.append(max(-1.0, min(1.0, sum(ints[offset : offset + channels]) / channels / 32768.0)))
        return values

    if sample_width == 4:
        ints = array("i")
        ints.frombytes(samples)
        if sys.byteorder != "little":
            ints.byteswap()
        if channels == 1:
            return [max(-1.0, min(1.0, value / 2147483648.0)) for value in ints]
        values = []
        for offset in range(0, len(ints), channels):
            values.append(max(-1.0, min(1.0, sum(ints[offset : offset + channels]) / channels / 2147483648.0)))
        return values

    values: list[float] = []
    max_i24 = float(2**23)
    for offset in range(0, usable, frame_width):
        total = 0.0
        for channel in range(channels):
            pos = offset + channel * sample_width
            chunk = samples[pos : pos + sample_width]
            if sample_width == 1:
                value = (chunk[0] - 128) / 128.0
            elif sample_width == 2:
                value = struct.unpack_from("<h", chunk)[0] / 32768.0
            elif sample_width == 3:
                raw = int.from_bytes(chunk, byteorder="little", signed=False)
                if raw & 0x800000:
                    raw -= 0x1000000
                value = raw / max_i24
            elif sample_width == 4:
                value = struct.unpack_from("<i", chunk)[0] / 2147483648.0
            else:
                return []
            total += value
        values.append(max(-1.0, min(1.0, total / channels)))
    return values


def next_power_of_two(value: int) -> int:
    power = 1
    while power < value:
        power <<= 1
    return power


def fft(values: list[complex]) -> list[complex]:
    n = len(values)
    if n <= 1:
        return values

    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            values[i], values[j] = values[j], values[i]

    size = 2
    while size <= n:
        half = size // 2
        step = cmath.exp(-2j * math.pi / size)
        for start in range(0, n, size):
            factor = 1 + 0j
            for offset in range(start, start + half):
                even = values[offset]
                odd = values[offset + half] * factor
                values[offset] = even + odd
                values[offset + half] = even - odd
                factor *= step
        size *= 2
    return values


def spectral_features(mono: list[float], sample_rate: int) -> dict[str, float | str | None]:
    if sample_rate <= 0 or len(mono) < 512:
        return {}

    window_size = min(SPECTRAL_WINDOW_SIZE, next_power_of_two(min(len(mono), SPECTRAL_WINDOW_SIZE)))
    start = 0
    if len(mono) > window_size:
        hop = max(256, window_size // 4)
        best_energy = -1.0
        for candidate in range(0, len(mono) - window_size + 1, hop):
            segment = mono[candidate : candidate + window_size]
            energy = sum(sample * sample for sample in segment)
            if energy > best_energy:
                best_energy = energy
                start = candidate

    segment = mono[start : start + window_size]
    if len(segment) < window_size:
        segment += [0.0] * (window_size - len(segment))

    prepared = [
        complex(sample * (0.5 - 0.5 * math.cos(2 * math.pi * idx / (window_size - 1))), 0.0)
        for idx, sample in enumerate(segment)
    ]
    spectrum = fft(prepared)
    half = window_size // 2
    powers = [(spectrum[idx].real**2 + spectrum[idx].imag**2) for idx in range(1, half)]
    total_power = sum(powers)
    if total_power <= 0:
        return {}

    bin_hz = sample_rate / window_size
    centroid = sum((idx + 1) * bin_hz * power for idx, power in enumerate(powers)) / total_power

    running = 0.0
    rolloff = 0.0
    for idx, power in enumerate(powers):
        running += power
        if running >= total_power * 0.85:
            rolloff = (idx + 1) * bin_hz
            break

    def band_ratio(low: float, high: float) -> float:
        low_bin = max(1, int(low / bin_hz))
        high_bin = min(len(powers), max(low_bin + 1, int(high / bin_hz)))
        return sum(powers[low_bin - 1 : high_bin - 1]) / total_power

    low_ratio = band_ratio(20, 180)
    low_mid_ratio = band_ratio(180, 600)
    mid_ratio = band_ratio(600, 2500)
    high_ratio = band_ratio(5000, sample_rate / 2)

    if centroid < 900:
        brightness = "dark"
    elif centroid < 2200:
        brightness = "balanced"
    elif centroid < 4200:
        brightness = "bright"
    else:
        brightness = "sharp"

    if low_ratio > 0.55:
        low_weight = "sub-heavy"
    elif low_ratio > 0.28:
        low_weight = "weighty"
    elif low_ratio < 0.08:
        low_weight = "thin"
    else:
        low_weight = "normal"

    return {
        "spectral_centroid_hz": round(centroid, 1),
        "spectral_rolloff_85_hz": round(rolloff, 1),
        "low_energy_ratio": round(low_ratio, 4),
        "low_mid_energy_ratio": round(low_mid_ratio, 4),
        "mid_energy_ratio": round(mid_ratio, 4),
        "high_energy_ratio": round(high_ratio, 4),
        "tone_brightness": brightness,
        "low_weight": low_weight,
    }


def transient_features(mono: list[float], sample_rate: int) -> dict[str, float | str | None]:
    if sample_rate <= 0 or len(mono) < 256:
        return {}

    frame = max(64, int(sample_rate * 0.01))
    energies = []
    for start in range(0, len(mono) - frame + 1, frame):
        segment = mono[start : start + frame]
        energies.append(math.sqrt(sum(sample * sample for sample in segment) / len(segment)))
    if len(energies) < 3:
        return {}

    max_energy = max(energies)
    median_energy = sorted(energies)[len(energies) // 2]
    transient = max_energy / max(median_energy, 1e-7)
    if transient > 12:
        punch = "very punchy"
    elif transient > 6:
        punch = "punchy"
    elif transient > 3:
        punch = "soft punch"
    else:
        punch = "sustained"

    tail_size = max(1, min(len(mono), int(sample_rate * 0.25)))
    tail_segment = mono[-tail_size:]
    tail_rms = math.sqrt(sum(sample * sample for sample in tail_segment) / len(tail_segment))
    tail_rms_db = dbfs(tail_rms)
    duration = len(mono) / sample_rate
    if tail_rms_db is None or tail_rms_db < -45 or duration < 0.35:
        tail = "short"
    elif tail_rms_db < -30:
        tail = "medium"
    else:
        tail = "long"

    return {
        "transient_strength": round(transient, 2),
        "tail_rms_dbfs": tail_rms_db,
        "punch": punch,
        "tail": tail,
    }


def analyze_wave(frames: int, rate: int, channels: int, sample_width: int, handle: wave.Wave_read) -> AudioMeta:
    max_frames = int(min(frames, rate * MAX_ANALYSIS_SECONDS)) if rate else frames
    raw = handle.readframes(max_frames)
    mono = pcm_to_mono(raw, sample_width, channels)
    meta = AudioMeta(
        sample_rate=rate,
        channels=channels,
        frames=frames,
        duration_seconds=round(frames / rate, 3) if rate else None,
        sample_width_bytes=sample_width,
        analyzed_seconds=round(len(mono) / rate, 3) if rate else None,
    )
    if not mono:
        return meta

    peak = max(abs(sample) for sample in mono)
    rms = math.sqrt(sum(sample * sample for sample in mono) / len(mono))
    peak_db = dbfs(peak)
    rms_db = dbfs(rms)
    meta.peak_dbfs = peak_db
    meta.rms_dbfs = rms_db
    meta.crest_factor_db = round(peak_db - rms_db, 2) if peak_db is not None and rms_db is not None else None

    crossings = 0
    previous = mono[0]
    for sample in mono[1:]:
        if (previous >= 0 > sample) or (previous < 0 <= sample):
            crossings += 1
        previous = sample
    meta.zero_crossing_rate = round(crossings / max(1, len(mono) - 1), 5)

    for key, value in spectral_features(mono, rate).items():
        setattr(meta, key, value)
    for key, value in transient_features(mono, rate).items():
        setattr(meta, key, value)
    return meta


def read_audio_meta(path: Path) -> AudioMeta:
    try:
        if path.suffix.lower() == ".wav":
            with wave.open(str(path), "rb") as handle:
                return analyze_wave(
                    handle.getnframes(),
                    handle.getframerate(),
                    handle.getnchannels(),
                    handle.getsampwidth(),
                    handle,
                )
        if aifc and path.suffix.lower() in {".aif", ".aiff"}:
            with aifc.open(str(path), "rb") as handle:
                frames = handle.getnframes()
                rate = handle.getframerate()
                return AudioMeta(
                    sample_rate=rate,
                    channels=handle.getnchannels(),
                    frames=frames,
                    duration_seconds=round(frames / rate, 3) if rate else None,
                    sample_width_bytes=handle.getsampwidth(),
                )
    except Exception:
        return AudioMeta()
    return AudioMeta()


def audio_meta_from_dict(data: dict | None) -> AudioMeta:
    if not isinstance(data, dict):
        return AudioMeta()
    allowed = AudioMeta.__dataclass_fields__.keys()
    return AudioMeta(**{key: data.get(key) for key in allowed})


def audio_fingerprint(path: Path) -> str:
    stat = path.stat()
    return f"v{AUDIO_ANALYZER_VERSION}:{MAX_ANALYSIS_SECONDS:g}:{stat.st_size}:{int(stat.st_mtime)}"
