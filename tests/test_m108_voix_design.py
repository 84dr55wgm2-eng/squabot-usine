import json
import math
import shutil
import struct
import wave

import pytest

from outils.banc_voix_design import contraintes, distance, mots, noter, preparer
from outils.rendre_voix_design import valider


def lot(phase="pilote"):
    n = 6 if phase == "pilote" else 24
    return {"phase": phase, "scripts": [
        dict(id=f"s{i}", chaine=f"c{i//(3 if n == 6 else 6)}", gemini="base.wav",
             dit=f"Thierry Henry marque le but au numéro {i}", critiques=["Thierry Henry"],
             voix=[dict(profil=f"p{j}", modele="qwen", audio=f"{i}_{j}.wav")
                   for j in range(3 if n == 6 else 1)])
        for i in range(n)]}


def wav(p, f):
    with wave.open(str(p), "wb") as w:
        w.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        w.writeframes(b"".join(struct.pack("<h", int(1500 * math.sin(2*math.pi*i*f/8000)))
                               for i in range(4800)))


def donnees(tmp, phase):
    d = lot(phase)
    w = tmp / "wav"
    w.mkdir()
    for i, name in enumerate(["base.wav"] + [c["audio"] for s in d["scripts"] for c in s["voix"]]):
        wav(w / name, 200 + 11*i)
    return d, w


def votes(cle):
    return {s["code"]: {"pref": s["candidat"], **{a: {
        "asr": s["dit"], "critiques": {"Thierry Henry": True}} for a in "AB"}}
            for s in cle["paires"]}


def test_wer():
    assert mots("Équipe, 1–2 !") == ["équipe", "1", "2"]
    assert distance("il a marqué".split(), "il marque".split()) == 2
    assert distance([], ["dup"]) == 1


@pytest.mark.parametrize("change", ["dup", "profil", "critiques"])
def test_invalide(change):
    d = lot()
    s = d["scripts"]
    if change == "dup":
        s[1]["dit"] = s[0]["dit"]
    elif change == "profil":
        s[1]["voix"][0]["profil"] = "different"
    else:
        s[0]["critiques"] = []
    with pytest.raises(ValueError):
        contraintes(d)


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg")
@pytest.mark.parametrize("phase,n", [("pilote", 18), ("validation", 24)])
def test_banc_tonalite(tmp_path, phase, n):
    d, w = donnees(tmp_path, phase)
    out = tmp_path / "lot"
    assert preparer(d, w, out) == n
    ecoute = out / "ecoute"
    cle = json.loads((out / "cle.json").read_text())
    assert len(list(ecoute.glob("*.wav"))) == 2*n
    assert len(json.loads((ecoute/"ordre.json").read_text())) == n
    v = votes(cle)
    resultat = noter(cle, v, ecoute)
    assert resultat["seuil_lot"] == (phase == "validation")
    assert not resultat["publication_autorisee"]
    premier = cle["paires"][0]
    x, a = premier["code"], premier["candidat"]
    v[x]["pref"] = "egal"
    v[x][a]["critiques"]["Thierry Henry"] = False
    resultat = noter(cle, v, ecoute)
    assert resultat["groupes"]["ensemble"]["egal"] == 1
    assert not resultat["seuil_lot"]
    (ecoute/f"{x}_A.wav").write_bytes(b"changement")
    with pytest.raises(ValueError, match="modifié"):
        noter(cle, v, ecoute)


def test_refus_audio_hors_racine(tmp_path):
    d, w = donnees(tmp_path, "pilote")
    cible = tmp_path/"autre.wav"
    wav(cible, 300)
    d["scripts"][0]["voix"][0]["audio"] = "../autre.wav"
    with pytest.raises(ValueError, match="hors"):
        preparer(d, w, tmp_path/"out")


def test_rendu_sans_reference():
    j = dict(id="essai", dit="Voilà une phrase.", description="Voix chaleureuse, rythme posé.",
             seed=3)
    valider({"jobs": [j]})
    with pytest.raises(ValueError, match="référence"):
        valider({"jobs": [{**j, "ref_audio": "interdite.wav"}]})


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg")
def test_gain_constante_et_silence(tmp_path):
    from outils.banc_voix_design import paire, sonie
    a, b = tmp_path / "a.wav", tmp_path / "b.wav"
    wav(a, 230)
    wav(b, 740)
    x, y = tmp_path / "x.wav", tmp_path / "y.wav"
    p = paire(a, b, x, y)
    assert abs(p["A"][0] - p["B"][0]) <= 1
    assert max(p["A"][1], p["B"][1]) <= -1.40
    silence = tmp_path / "silence.wav"
    with wave.open(str(silence), "wb") as w:
        w.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
        w.writeframes(b"\x00" * 9600)
    with pytest.raises(ValueError, match="muet"):
        sonie(silence)
