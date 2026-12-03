"""Integration test fixtures for Lexicon API.

The integration tests run against the library Lexicon has open, and several of
them delete every track in it. They need Lexicon v1.12 or newer with Multi
Library turned on and an empty library created for them; the developer switches
Lexicon to it before the run and back afterwards. The harness never switches
libraries, quits or launches Lexicon, or touches Lexicon's files.

The session fixture below (see library_guard.py) runs before the first test:
    1. Connects as the app named in TEST_APP_NAME. The first run shows Lexicon's
       approval popup for it, and the connection waits for the answer. Lexicon
       keeps approvals outside the libraries, so the test library is covered too.
    2. Stops the whole run unless the open library has no tracks at all, archived
       ones included. A failure to connect or to check also stops it.
    3. Deletes the playlists, tags and tag categories an interrupted run left.
After the last test, whether the tests passed, failed or were interrupted, it
deletes every track and the suite's playlists, tags and tag categories, and
reports a failure to do so as an error.
"""

import array
import math
import random
import struct
import wave
from pathlib import Path

import pytest

from lexicon import Lexicon

from . import library_guard

TEST_APP_NAME = "lexicon-python integration tests"


def _connect() -> Lexicon:
    return Lexicon(app_name=TEST_APP_NAME)


@pytest.fixture(scope="session", autouse=True)
def lexicon():
    """Session-scoped client for the empty test library.

    Autouse, so the empty check runs before any test in this directory, whether
    or not the test asks for the client.
    """
    try:
        client = library_guard.open_test_library(_connect)
    except library_guard.LibraryRefused as exc:
        pytest.exit(f"Integration tests refused to run.\n\n{exc}")

    try:
        yield client
    finally:
        problems = library_guard.clean_up(client)
    if problems:
        pytest.fail(
            "Cleaning up the test library failed; the next run may be refused or "
            "find leftovers:\n  - " + "\n  - ".join(problems),
            pytrace=False,
        )


TEST_DIR = Path(__file__).resolve().parent


def _create_silent_wav(path: Path, duration_s: float = 8.0) -> Path:
    """Create a silent WAV file at the given path."""
    sample_rate = 48000
    channels = 1
    sample_width = 2  # 16-bit
    total_frames = int(duration_s * sample_rate)
    chunk_frames = 4096
    silence_chunk = struct.pack("<h", 0) * chunk_frames
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sample_width)
        wf.setframerate(sample_rate)
        frames_remaining = total_frames
        while frames_remaining > 0:
            frames = min(chunk_frames, frames_remaining)
            wf.writeframes(silence_chunk[: frames * sample_width])
            frames_remaining -= frames
    return path


@pytest.fixture(scope="session")
def create_audio_file():
    """Factory fixture that creates silent WAV files and cleans them up after."""
    created: list[Path] = []

    def _create(name: str, duration_s: float = 8.0) -> Path:
        path = TEST_DIR / name
        _create_silent_wav(path, duration_s)
        created.append(path)
        return path

    yield _create

    for path in created:
        path.unlink(missing_ok=True)


def _create_beat_wav(path: Path, duration_s: float = 30.0, bpm: int = 128) -> Path:
    """Create a WAV file with a synthetic drum pattern at the given tempo.

    Lexicon's beat tracker needs a chain of at least 8 detected beats from a
    steady onset stream; an 8 s file of 5 ms clicks produced no beatgrid at all.
    Every beat carries a decaying 55 Hz kick and every eighth note a short noise
    burst, which the onset detector treats like a drum loop.
    """
    sample_rate = 48000
    channels = 1
    sample_width = 2  # 16-bit
    beat_frames = int(sample_rate * 60 / bpm)
    total_frames = int(duration_s * sample_rate)

    kick_frames = int(sample_rate * 0.25)
    kick = [
        0.9
        * math.exp(-frame / (sample_rate * 0.05))
        * math.sin(2 * math.pi * 55 * frame / sample_rate)
        for frame in range(kick_frames)
    ]
    noise = random.Random(0)
    hat_frames = int(sample_rate * 0.03)
    hat = [
        0.3 * math.exp(-frame / (sample_rate * 0.008)) * noise.uniform(-1.0, 1.0)
        for frame in range(hat_frames)
    ]

    samples = [0.0] * total_frames
    for start in range(0, total_frames, beat_frames):
        for offset, value in enumerate(kick[: total_frames - start]):
            samples[start + offset] += value
    for start in range(0, total_frames, beat_frames // 2):
        for offset, value in enumerate(hat[: total_frames - start]):
            samples[start + offset] += value

    frames = array.array(
        "h", (int(max(-1.0, min(1.0, value)) * 32767) for value in samples)
    )
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sample_width)
        wf.setframerate(sample_rate)
        wf.writeframes(frames.tobytes())
    return path


@pytest.fixture(scope="session")
def create_beat_file():
    """Factory fixture that creates drum-pattern WAV files and cleans them up after."""
    created: list[Path] = []

    def _create(name: str, duration_s: float = 30.0, bpm: int = 128) -> Path:
        path = TEST_DIR / name
        _create_beat_wav(path, duration_s, bpm)
        created.append(path)
        return path

    yield _create

    for path in created:
        path.unlink(missing_ok=True)
