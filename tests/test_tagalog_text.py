import unittest

import numpy as np

from diin.voice.align import allocate, monotonic_durations
from diin.voice.melspec import log_mel
from diin.voice.resample import resample_16k_to_24k
from diin.voice.tagalog_text import normalize_tagalog, phoneme_ids, phonemize


class TagalogTextTests(unittest.TestCase):
    def test_numbers_and_contractions(self):
        self.assertEqual(normalize_tagalog("21"), "dalawamput isa")
        self.assertEqual(normalize_tagalog("101"), "isang daan at isa")
        self.assertEqual(normalize_tagalog("1000"), "isang libo")
        self.assertEqual(normalize_tagalog("2026"), "dalawang libo dalawamput anim")
        self.assertEqual(normalize_tagalog("3.14"), "tatlo punto isa apat")
        self.assertEqual(normalize_tagalog("5%"), "lima porsiyento")
        self.assertEqual(normalize_tagalog("nguni't"), "ngunit")
        self.assertEqual(normalize_tagalog("kayo'y"), "kayo ay")

    def test_stress_and_digraphs_change_phonemes(self):
        self.assertEqual(phonemize("ng"), ["N"])
        self.assertEqual(phonemize("mga"), ["m", "g", "A"])
        self.assertEqual(phonemize("ang"), ["A", "N"])
        self.assertIn("N", phonemize("hanggang"))
        self.assertEqual(phonemize("pito"), ["p", "I", "t", "o"])
        self.assertEqual(phonemize("pitó"), ["p", "i", "t", "O"])
        self.assertEqual(phonemize("pi-TO"), ["p", "i", "t", "O"])
        self.assertEqual(phonemize("buhay"), ["b", "U", "h", "a", "y"])
        self.assertEqual(phonemize("buháy"), ["b", "u", "h", "A", "y"])
        self.assertEqual(phonemize("batà"), ["b", "A", "t", "a", "q"])
        self.assertEqual(phonemize("punô"), ["p", "u", "n", "O", "q"])
        self.assertNotEqual(phoneme_ids("pito"), phoneme_ids("pitó"))

    def test_punctuation_is_a_pause(self):
        self.assertEqual(phonemize("Aba."), ["A", "b", "a", "~", "~"])


class AlignTests(unittest.TestCase):
    def test_durations_cover_every_frame(self):
        durations = allocate(np.array([1.0, 2.0, 1.0]), 10)
        self.assertEqual(int(durations.sum()), 10)
        self.assertTrue(np.all(durations >= 1))

    def test_monotonic_path_follows_a_cheap_diagonal(self):
        cost = np.full((3, 6), 5.0)
        for index in range(3):
            cost[index, index * 2:index * 2 + 2] = 0.1
        durations = monotonic_durations(cost)
        self.assertIsNotNone(durations)
        self.assertEqual(durations.tolist(), [2, 2, 2])


class AudioMathTests(unittest.TestCase):
    def test_resample_keeps_a_low_tone(self):
        rate = 16000
        tone = np.sin(2 * np.pi * 220 * np.arange(rate) / rate).astype(np.float32)
        lifted = resample_16k_to_24k(tone)
        self.assertEqual(len(lifted), 24000)
        spectrum = np.abs(np.fft.rfft(lifted))
        peak = int(np.argmax(spectrum[1:])) + 1
        hz = peak * 24000 / len(lifted)
        self.assertAlmostEqual(hz, 220, delta=2)

    def test_log_mel_frame_count(self):
        wav = np.zeros(16000, dtype=np.float32)
        mel = log_mel(wav)
        self.assertEqual(mel.shape[1], 80)
        self.assertGreater(mel.shape[0], 50)
        self.assertTrue(np.isfinite(mel).all())
