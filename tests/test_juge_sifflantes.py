"""15/12 : les « sifflantes fortes » sonnaient sur toutes les voix, même les voix Gemini validées (fausse alerte).
La mesure compare désormais les « s » au niveau de la voix : seul un « s » nettement plus fort que la voix est un défaut."""
import wave

import numpy as np


def _voix(chemin, gain_s):
    sr = 16000
    rng = np.random.default_rng(0)
    morceaux = []
    for _ in range(12):
        t = np.arange(int(0.25 * sr)) / sr
        voyelle = 0.3 * (np.sin(2 * np.pi * 140 * t) + 0.5 * np.sin(2 * np.pi * 700 * t) + 0.3 * np.sin(2 * np.pi * 1200 * t))
        bruit = rng.standard_normal(int(0.08 * sr))
        s = np.fft.irfft(np.fft.rfft(bruit) * (np.fft.rfftfreq(len(bruit), 1 / sr) > 4800), len(bruit))
        s = s / (np.abs(s).max() + 1e-9) * 0.3 * gain_s
        morceaux += [voyelle, s]
    a = np.clip(np.concatenate(morceaux) * 0.5, -1, 1)
    with wave.open(str(chemin), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((a * 32767).astype(np.int16).tobytes())


def test_s_normal_pas_un_defaut(tmp_path):
    from squabot import juge_voix as J
    _voix(tmp_path / "n.wav", 0.3)
    m = J.mesurer(str(tmp_path / "n.wav"))
    assert not any("sifflantes" in p[1] for p in J.problemes(m)), m


def test_s_trop_fort_est_un_defaut(tmp_path):
    from squabot import juge_voix as J
    _voix(tmp_path / "f.wav", 6.0)
    m = J.mesurer(str(tmp_path / "f.wav"))
    assert any("sifflantes" in p[1] for p in J.problemes(m)), m
