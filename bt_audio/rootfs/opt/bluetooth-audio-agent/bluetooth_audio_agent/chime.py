"""Test sound: three short notes played with pacat straight to a speaker's PulseAudio sink.

It bypasses Music Assistant and Snapcast, so it shows which speaker a card belongs to and whether the Bluetooth part
of the audio path works.
"""

from __future__ import annotations

import asyncio
import math
import os
import sys
from array import array

RATE = 44100
LEVEL = 0.25  # of full scale: clearly audible, not startling
LEAD_IN = 0.6  # s of silence: a suspended A2DP stream swallows the first moments
NOTES = (523.25, 659.25, 783.99)  # C5 E5 G5
NOTE_SECONDS = 0.28
FADE = 0.02  # s, against clicks
TIMEOUT = 15  # s
MIN_VOLUME = 30  # %: with software volume and the zone's slider near zero the test must still be heard


class ChimeError(RuntimeError):
    """pacat could not play the sound; the message is its own."""


def notes_buffer() -> bytes:
    """Mono s16le: the lead-in, the notes and a short tail."""
    samples = array('h', bytes(2 * int(RATE * LEAD_IN)))
    length = int(RATE * NOTE_SECONDS)
    fade = int(RATE * FADE)
    for freq in NOTES:
        for i in range(length):
            envelope = min(1.0, i / fade, (length - 1 - i) / fade)
            samples.append(round(32767 * LEVEL * envelope * math.sin(2 * math.pi * freq * i / RATE)))
    samples.extend(bytes(int(RATE * 0.2)))
    if sys.byteorder == 'big':
        samples.byteswap()
    return samples.tobytes()


def stream_volume(percent: int | None) -> int:
    """pacat --volume (0…65536). None = the speaker's own volume decides (hardware volume)."""
    return 65536 if percent is None else round(65536 * max(MIN_VOLUME, min(100, percent)) / 100)


class Chime:
    def __init__(self, audio):
        self.audio = audio
        self.spawn = asyncio.create_subprocess_exec
        self.playing: set[str] = set()  # sinks playing it right now

    async def play(self, sink: str, percent: int | None = None) -> None:
        """Returns when the sound has been played; raises ChimeError with pacat's message."""
        if sink in self.playing:
            return  # a second click while it plays
        self.playing.add(sink)
        try:
            await self._play(sink, percent)
        finally:
            self.playing.discard(sink)

    async def _play(self, sink: str, percent: int | None) -> None:
        env = os.environ.copy()
        env['PULSE_SERVER'] = self.audio.pulse_server()
        try:
            process = await self.spawn(
                'pacat',
                '--playback',
                f'--device={sink}',
                '--format=s16le',
                f'--rate={RATE}',
                '--channels=1',
                f'--volume={stream_volume(percent)}',
                '--client-name=bt-audio-test-sound',
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )
        except OSError as exc:  # e.g. pacat missing
            raise ChimeError(f'{type(exc).__name__}: {exc}') from exc
        try:
            _, err = await asyncio.wait_for(process.communicate(notes_buffer()), TIMEOUT)
        except asyncio.TimeoutError as exc:
            process.kill()
            await process.wait()
            raise ChimeError(f'pacat did not finish within {TIMEOUT} s') from exc
        if process.returncode:
            raise ChimeError(err.decode(errors='ignore').strip() or f'pacat exited with code {process.returncode}')
