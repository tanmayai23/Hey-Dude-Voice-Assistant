"""Hears whole sentences. The speech library alone loses softly spoken words."""
import math

import speech_recognition as sr

QUIETEST = 150  # below this level it is never speech


class Ears(sr.Recognizer):
    """energy_threshold is the loudness that counts as speech.

    The library raises it to 1.5 times your own voice while you speak, so quieter words after loud
    ones count as silence. Here it rises slowly: enough to follow a noisier room, not one sentence.
    """
    _threshold = 300.0
    _rise = math.inf

    def __init__(self, pause):
        super().__init__()
        self.pause_threshold = pause
        self.non_speaking_duration = pause  # keep the quiet end of a sentence

    @property
    def energy_threshold(self):
        return self._threshold

    @energy_threshold.setter
    def energy_threshold(self, value):
        self._threshold = max(QUIETEST, min(value, self._threshold * self._rise))

    def calibrate(self, source, duration=0.4, room=None):
        """Measure how loud the room is. Call once after opening the microphone.

        room is that loudness if it is already known; then no time, and none of your words, go into measuring.
        """
        self._rise = 1.09 ** (source.CHUNK / source.SAMPLE_RATE)  # 9% a second
        if room is not None:
            self._threshold = max(QUIETEST, min(room * self.dynamic_energy_ratio, 1500.0))
            return
        self._rise = math.inf
        usual, self.dynamic_energy_adjustment_damping = self.dynamic_energy_adjustment_damping, 0.01
        self.adjust_for_ambient_noise(source, duration=duration)
        self.dynamic_energy_adjustment_damping = usual
        self._rise = 1.09 ** (source.CHUNK / source.SAMPLE_RATE)  # 9% a second
