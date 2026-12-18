"""Juge des voix (12/12, créateur : « les tests sont pas assez poussés »).

Mesure une voix sur le CPU, sans IA en ligne : intonation phrase par phrase (montée des questions comprise), débit,
trous, sifflantes, saturation, volume, et mots que la transcription n'entend pas. `problemes()` dit ce qui ne va pas
avec des seuils chiffrés ; `comparer()` départage deux voix sur le même texte (A/B à volume égal).
Une nouvelle voix (modèle, réglage, voix maison) ne passe en production que si son bulletin est propre.
"""
import json
import re
import subprocess
from pathlib import Path

import numpy as np

SR = 16000
HOP = 320                     # 20 ms
# Seuils réglés le 12/12 sur nos voix Gemini (la chaîne foot, Glitch2fou, Histoire) et des voix Edge plates (voir test).
SEUILS = {
    "intonation_min": 3.0,    # demi-tons (P90 - P10) en dessous desquels une phrase est plate
    "plates_max": 0.5,        # part de phrases plates tolérée
    "question_montee": 0.5,   # une question doit finir plus haut que son milieu (demi-tons)
    "debit_min": 3.6, "debit_max": 7.8,   # syllabes par seconde de parole
    "trou_max": 1.1,          # secondes de silence au milieu d'une phrase ou entre deux phrases
    "sifflantes_max": 3.0,    # dB des « s » les plus forts au-dessus du niveau médian de la voix (voix Gemini validées : -10 à +0,9)
    "sature_max": 0.001,      # part d'échantillons saturés
    "volume_min": -30.0, "volume_max": -9.0,    # dBFS moyens de la parole
    "non_entendus_max": 0.08, # part des mots du script que la transcription n'entend pas
}
VOYELLES = re.compile(r"[aeiouyàâäéèêëîïôöùûüœæ]+", re.I)


def charger(fichier, sr=SR):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(fichier), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def syllabes(texte):
    """Syllabes orales approchées : groupes de voyelles, e muet final retiré."""
    n = 0
    for m in re.findall(r"[^\W\d_]+", texte or ""):
        k = len(VOYELLES.findall(m))
        if k > 1 and re.search(r"[^aeiouy]es?$", m.lower()): k -= 1
        n += max(1, k)
    return n


def phrases(texte):
    return [p.strip() for p in re.split(r"(?<=[.!?…])\s+", (texte or "").strip()) if p.strip()]


def _hauteur(a):
    import librosa
    f0, voise, _ = librosa.pyin(a, fmin=60, fmax=420, sr=SR, frame_length=1280, hop_length=HOP)
    f0 = np.where(voise, f0, np.nan)
    return f0


def _demi_tons(f):
    f = f[np.isfinite(f)]
    if len(f) < 8: return None
    st = 12 * np.log2(f / np.median(f))
    return st


def _intervalles(n_trames, mots, texte):
    """Découpe en phrases : par le script calé (mots) si on l'a, sinon par les silences."""
    if mots and texte:
        out, i = [], 0
        for p in phrases(texte):
            k = len(p.split())
            bloc = mots[i:i + k]; i += k
            if bloc: out.append((p, bloc[0]["s"], bloc[-1]["e"]))
        return out
    return None


def mesurer(fichier, texte=None, mots=None):
    """Bulletin chiffré d'une voix. `mots` = calage [{w,s,e,x?}] (voix.calage) ; sans lui, pas de mots non entendus."""
    a = charger(fichier)
    duree = len(a) / SR
    if duree < 1: return {"duree": round(duree, 2), "vide": True}
    rms = np.sqrt(np.convolve(a ** 2, np.ones(HOP) / HOP, mode="same")[::HOP] + 1e-12)
    db = 20 * np.log10(rms + 1e-9)
    parle = db > max(-45.0, np.percentile(db, 95) - 30)
    m = {"duree": round(duree, 2)}
    m["sature"] = round(float(np.mean(np.abs(a) > 0.985)), 5)
    m["volume"] = round(float(np.mean(db[parle])), 1) if parle.any() else -99.0
    # trous : plus longue suite de trames muettes entre le premier et le dernier son
    idx = np.flatnonzero(parle)
    if len(idx):
        x = parle[idx[0]:idx[-1] + 1]; lg = best = 0
        for v in x:
            lg = 0 if v else lg + 1; best = max(best, lg)
        m["trou"] = round(best * HOP / SR, 2)
        m["parole"] = round(float(parle.sum()) * HOP / SR, 2)
    # sifflantes (15/12 : l'ancienne part d'aigus valait ~0,9 sur tout « s », même les voix Gemini validées) :
    # niveau des « s » les plus forts (P95 de l'énergie au-dessus de 4,5 kHz) moins le niveau médian de la voix, en dB
    spec = np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(a, 512)[::HOP] * np.hanning(512), axis=1)) ** 2
    hz = np.fft.rfftfreq(512, 1 / SR)
    tot = 10 * np.log10(spec[:, hz > 80].sum(1) + 1e-12)
    haut = 10 * np.log10(spec[:, hz > 4500].sum(1) + 1e-12)
    voix = tot > np.percentile(tot, 90) - 30
    if voix.any(): m["sifflantes"] = round(float(np.percentile(haut[voix], 95) - np.median(tot[voix])), 1)
    # débit : syllabes du script / temps de parole
    if texte and m.get("parole"): m["debit"] = round(syllabes(texte) / max(0.5, m["parole"]), 2)
    # intonation phrase par phrase
    f0 = _hauteur(a)
    t = np.arange(len(f0)) * HOP / SR
    blocs = _intervalles(len(f0), mots, texte) or []
    res = []
    for p, s, e in blocs:
        f = f0[(t >= s) & (t <= e)]
        st = _demi_tons(f)
        if st is None: continue
        r = {"phrase": p[:60], "etendue": round(float(np.percentile(st, 90) - np.percentile(st, 10)), 2)}
        if p.rstrip().endswith("?"):
            v = st[np.isfinite(st)]
            q = max(3, len(v) // 4)
            r["question"] = round(float(np.median(v[-q:]) - np.median(v[len(v) // 3: 2 * len(v) // 3])), 2)
        res.append(r)
    if not blocs:
        st = _demi_tons(f0)
        if st is not None: res.append({"phrase": "(tout)", "etendue": round(float(np.percentile(st, 90) - np.percentile(st, 10)), 2)})
    m["phrases"] = res
    if res:
        e = [r["etendue"] for r in res]
        m["intonation"] = round(float(np.median(e)), 2)
        m["plates"] = round(sum(x < SEUILS["intonation_min"] for x in e) / len(e), 2)
    if mots:
        from .voix import _neutre, fautes_orales, mal_dit
        jug = [o for o in mots if not _neutre(o["w"])]
        m["non_entendus"] = round(sum(1 for o in jug if o.get("x")) / max(1, len(jug)), 3)
        m["deraille"] = bool(mal_dit(mots))
        if texte: m["fautes"] = [list(f) for f in fautes_orales(texte)]
    return m


def problemes(m, seuils=None):
    """[(gravité, message)] ; gravité 'grave' = son cassé (règle 2), 'defaut' = à corriger, jamais jeté pour ça."""
    S = dict(SEUILS, **(seuils or {}))
    out = []
    if m.get("vide"): return [("grave", "voix vide")]
    if m.get("sature", 0) > S["sature_max"]: out.append(("grave", f"son saturé ({m['sature']:.2%} d'échantillons)"))
    if m.get("deraille"): out.append(("grave", "la voix déraille (5 mots de suite introuvables)"))
    if m.get("fautes"): out.append(("defaut", "genre ou nombre mal dit : " + ", ".join(f"{a}→{b}" for a, b in m["fautes"][:4])))
    if m.get("non_entendus", 0) > S["non_entendus_max"]: out.append(("defaut", f"{m['non_entendus']:.0%} des mots mal articulés"))
    if m.get("plates", 0) > S["plates_max"]: out.append(("defaut", f"voix plate : {m['plates']:.0%} des phrases sous {S['intonation_min']} demi-tons"))
    qs = [r for r in m.get("phrases", []) if "question" in r]
    ratees = [r for r in qs if r["question"] < S["question_montee"]]
    if qs and len(ratees) > len(qs) / 2: out.append(("defaut", f"questions dites comme des affirmations ({len(ratees)}/{len(qs)})"))
    d = m.get("debit")
    if d and d < S["debit_min"]: out.append(("defaut", f"débit lent ({d} syllabes/s)"))
    if d and d > S["debit_max"]: out.append(("defaut", f"débit trop rapide ({d} syllabes/s)"))
    if m.get("trou", 0) > S["trou_max"]: out.append(("defaut", f"trou de {m['trou']} s"))
    if m.get("sifflantes", 0) > S["sifflantes_max"]: out.append(("defaut", f"sifflantes fortes (+{m['sifflantes']} dB)"))
    v = m.get("volume")
    if v is not None and not (S["volume_min"] <= v <= S["volume_max"]): out.append(("defaut", f"volume {v} dBFS"))
    return out


def note(m):
    """Note sur 100 pour comparer deux voix (100 = aucun défaut, intonation vivante)."""
    p = problemes(m)
    n = 100 - 40 * sum(g == "grave" for g, _ in p) - 10 * sum(g == "defaut" for g, _ in p)
    n += min(10, max(-10, (m.get("intonation", 4) - 4) * 3))
    return round(max(0, min(100, n)), 1)


def comparer(a, b, texte=None, mots_a=None, mots_b=None):
    """A/B sur le même texte : chaque critère, le gagnant, et la note globale."""
    ma, mb = mesurer(a, texte, mots_a), mesurer(b, texte, mots_b)
    lignes = []
    for k, mieux in (("intonation", "haut"), ("plates", "bas"), ("non_entendus", "bas"), ("sifflantes", "bas"), ("trou", "bas")):
        if k in ma and k in mb and ma[k] != mb[k]:
            g = "A" if (ma[k] > mb[k]) == (mieux == "haut") else "B"
            lignes.append((k, ma[k], mb[k], g))
    na, nb = note(ma), note(mb)
    return {"A": ma, "B": mb, "criteres": lignes, "notes": (na, nb), "gagnant": "A" if na > nb else "B" if nb > na else "égalité"}


def bulletin(fichier, texte=None, mots=None):
    m = mesurer(fichier, texte, mots)
    l = [f"{Path(fichier).name} : {m.get('duree')} s, note {note(m)}/100"]
    for k in ("intonation", "plates", "debit", "trou", "sifflantes", "volume", "sature", "non_entendus"):
        if k in m: l.append(f"  {k} : {m[k]}")
    p = problemes(m)
    l += [f"  ✗ [{g}] {t}" for g, t in p] or ["  ✓ aucun défaut"]
    return "\n".join(l), m


def depuis_video(dossier):
    """Juge la voix d'une vidéo fabriquée (voix.wav/ogg + mots.json + script de video.json)."""
    d = Path(dossier)
    f = next((d / n for n in ("voix.wav", "voix.ogg", "voix.mp3") if (d / n).exists()), None)
    if not f: return None
    v = json.loads((d / "video.json").read_text()) if (d / "video.json").exists() else {}
    mo = json.loads((d / "mots.json").read_text()) if (d / "mots.json").exists() else None
    mots = mo.get("mots") if isinstance(mo, dict) else mo
    texte = v.get("script")
    if mots and texte and len(mots) != len(texte.split()): mots = None    # calage d'une autre version du script
    return bulletin(f, texte, mots)
