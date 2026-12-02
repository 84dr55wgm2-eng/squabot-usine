"""Voix de synthèse (Kokoro, gratuite, locale) puis calage mot à mot (Whisper) sur le texte du script."""
import difflib, re, unicodedata
import numpy as np, soundfile as sf
from pathlib import Path
from . import modeles

PAUSE = 0.25


def synthese_edge(texte, sortie, voix="fr-FR-HenriNeural", vitesse=1.05):
    """Voix neuronale Microsoft (service gratuit, sans clé, non officiel). Lève une erreur si le service refuse."""
    import asyncio, subprocess, tempfile, edge_tts
    taux = f"{int(round((vitesse - 1) * 100)):+d}%"
    mp3 = tempfile.mktemp(suffix=".mp3")
    async def go():
        await edge_tts.Communicate(" ".join(l.strip() for l in texte.strip().split("\n") if l.strip()), voix, rate=taux).save(mp3)
    asyncio.run(go())
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", mp3, "-ar", "24000", "-ac", "1", str(sortie)], check=True)
    import soundfile as sf
    return sf.info(str(sortie)).duration


KOKORO = {"fr": ("ff_siwis", "fr-fr"), "en": ("af_heart", "en-us"), "es": ("ef_dora", "es")}


def voix_pretes(texte_oral, reglage):
    """Fichier où Kaggle dépose la voix d'un texte (clé = profil + texte à dire)."""
    import hashlib
    from . import config
    cle = hashlib.sha1(f"{reglage.get('profil')}|{texte_oral}".encode()).hexdigest()[:20]
    return config.RACINE / "data" / "voix-pretes" / f"{cle}.flac"


def synthese_auto(texte, sortie, reglage, langue="fr", registre="jeune", accent=None):
    """Voix choisie pour le compte, sur le texte « à dire » (oral.py), puis silences inutiles raccourcis."""
    from .oral import a_dire
    texte = a_dire(texte, langue, registre, accent)
    pret = voix_pretes(texte, reglage)
    if reglage.get("modele") != "gemini" and pret.exists():                           # déjà faite sur la carte graphique de Kaggle (voir kaggle_voix.py)
        import subprocess
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(pret), "-ar", "48000", "-ac", "1", str(sortie)], check=True)
        print("  voix prête (Kaggle)", flush=True)
        _tempo(sortie, reglage)
        return sf.info(str(sortie)).duration, "voxcpm-kaggle"
    duree, moteur = _synthese(texte, sortie, reglage, langue, registre)
    from .oral import resserrer
    import shutil
    resserrer(sortie, str(sortie) + ".tmp.wav"); shutil.move(str(sortie) + ".tmp.wav", sortie)
    _tempo(sortie, reglage)
    return sf.info(str(sortie)).duration, moteur


def _tempo(wav, reglage):
    """Débit final (`tempo` du compte, 1.15 = 15 % plus vite, même timbre) : les Shorts viraux parlent vite."""
    t = float(reglage.get("tempo") or 1)
    if abs(t - 1) < 0.01: return
    import subprocess, shutil
    tmp = str(wav) + ".tempo.wav"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(wav), "-filter:a", f"atempo={t:.3f}", tmp], check=True)
    shutil.move(tmp, wav)


GEMINI_TTS = ["gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts", "gemini-2.5-flash-tts"]


def synthese_gemini(texte, sortie, voix="Charon", consigne=""):
    """Voix Gemini (gratuite, clé GEMINI_API_KEY), choisie par le créateur le 01/12 : Charon (posé), Leda (jeune femme)."""
    import base64, json, os, urllib.request, urllib.error, wave
    cle = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not cle: raise RuntimeError("GEMINI_API_KEY absente")
    consigne = consigne or "Lis ce texte en français de France, naturellement, comme un conteur vivant qui raconte une histoire vraie à un ami"
    corps = {"contents": [{"parts": [{"text": f"{consigne} :\n\n{texte}"}]}],
             "generationConfig": {"responseModalities": ["AUDIO"],
                                  "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voix}}}}}
    err = []
    for modele in GEMINI_TTS:
        req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{modele}:generateContent",
                                     json.dumps(corps).encode(), {"Content-Type": "application/json", "x-goog-api-key": cle})
        try:
            with urllib.request.urlopen(req, timeout=300) as r: d = json.load(r)
            pcm = base64.b64decode(d["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
        except Exception as e:
            err.append(f"{modele}: {e}"); continue
        with wave.open(str(sortie), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(pcm)
        return sf.info(str(sortie)).duration
    raise RuntimeError("Gemini TTS : " + " | ".join(err)[:400])


def _synthese(texte, sortie, reglage, langue="fr", registre="jeune"):
    """Gemini (si choisi) ou VoxCPM2 (Python à part) puis, en secours, Edge ; si Edge refuse, Kokoro (jamais d'arrêt)."""
    if reglage.get("modele") == "gemini":
        try:
            return synthese_gemini(texte, sortie, reglage.get("voix_gemini", "Charon"), reglage.get("consigne", "")), "gemini"
        except Exception as e:
            print("  voix Gemini indisponible, repli :", str(e)[:200], flush=True)
            reglage = {**reglage, "modele": "voxcpm"}
    if reglage.get("modele") == "voxcpm":
        import os, subprocess, tempfile
        py = os.environ.get("SQUABOT_VOX_PYTHON")
        if py and Path(py).exists():
            f = tempfile.mktemp(suffix=".txt"); Path(f).write_text(texte)
            r = subprocess.run([py, "-m", "squabot.vox", f, str(sortie), reglage.get("profil", "jeune-homme-energique"), registre],
                               cwd=Path(__file__).resolve().parent.parent)
            if r.returncode == 0 and Path(sortie).exists():
                return sf.info(str(sortie)).duration, "voxcpm"
            print("  VoxCPM2 indisponible, repli sur Edge", flush=True)
        else:
            print("  VoxCPM2 non installé ici, repli sur Edge", flush=True)
        reglage = {"modele": "edge", "voix": reglage.get("secours", "fr-FR-RemyMultilingualNeural"), "vitesse": reglage.get("vitesse", 1.06)}
    if reglage.get("modele") == "edge":
        try:
            return synthese_edge(texte, sortie, reglage.get("voix", "fr-FR-HenriNeural"), reglage.get("vitesse", 1.05)), "edge"
        except Exception as e:
            print("  voix Edge indisponible, repli sur Kokoro :", str(e)[:120], flush=True)
    defaut, lang = KOKORO.get(langue, KOKORO["fr"])
    return synthese(texte, sortie, reglage.get("voix_kokoro", defaut) if reglage.get("modele") == "edge" else reglage.get("voix", defaut),
                    reglage.get("vitesse_kokoro", 1.1), lang), "kokoro"


def synthese(texte, sortie, voix="ff_siwis", vitesse=1.1, lang="fr-fr"):
    from kokoro_onnx import Kokoro
    k = Kokoro(modeles.chemin("kokoro.onnx"), modeles.chemin("voices.bin"))
    morceaux, sr = [], 24000
    for ligne in [l.strip() for l in texte.strip().split("\n") if l.strip()]:
        a, sr = k.create(ligne, voice=voix, speed=vitesse, lang=lang)
        morceaux += [a, np.zeros(int(sr * PAUSE), dtype=a.dtype)]
    audio = np.concatenate(morceaux)
    sf.write(sortie, audio, sr)
    return len(audio) / sr


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFD", s.lower()))


def calage(wav, texte, modele="small", langue="fr"):
    """Renvoie [{w, s, e}] pour chaque mot du script (le script fait foi, Whisper donne les temps)."""
    from faster_whisper import WhisperModel
    a, sr = sf.read(wav, dtype="float32")
    if a.ndim > 1: a = a.mean(1)
    if sr != 16000:
        a = np.interp(np.arange(0, len(a), sr / 16000), np.arange(len(a)), a).astype("float32")
    m = WhisperModel(modele, device="cpu", compute_type="int8")
    segs, _ = m.transcribe(a, language=langue, word_timestamps=True)
    W = [{"w": w.word.strip(), "s": w.start, "e": w.end} for s in segs for w in s.words]
    # alignement caractère par caractère entre le script et la transcription
    script = texte.split()
    sc = "".join(_norm(w) for w in script)
    wc, ct = "", []
    for w in W:
        n = _norm(w["w"]); wc += n
        ct += [w["s"] + (w["e"] - w["s"]) * i / max(1, len(n)) for i in range(len(n))]
    corr = {}
    for x, y, n in difflib.SequenceMatcher(None, sc, wc, autojunk=False).get_matching_blocks():
        for k in range(n): corr[x + k] = y + k
    out, pos = [], 0
    for w in script:
        n = len(_norm(w)); idx = [corr[i] for i in range(pos, pos + n) if i in corr]
        out.append({"w": w, "s": ct[idx[0]] if idx else None, "e": ct[idx[-1]] if idx else None, "x": not idx}); pos += n
    for i, o in enumerate(out):
        if o["s"] is None: o["s"] = out[i - 1]["e"] if i else 0.0
        if o["e"] is None: o["e"] = o["s"] + 0.2
    for i in range(len(out) - 1):
        out[i]["e"] = max(out[i]["e"], min(out[i + 1]["s"], out[i]["e"] + 0.15))
    return [dict({"w": o["w"], "s": round(o["s"], 3), "e": round(o["e"], 3)}, **({"x": 1} if o["x"] else {})) for o in out]


NOMBRES = set("zero un une deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize vingt "
              "vingts trente quarante cinquante soixante cent cents mille million millions milliard milliards et".split())


def _neutre(w):
    """Mot qu'on ne peut pas juger : nombre écrit en lettres (Whisper l'écrit en chiffres) ou ponctuation seule."""
    parts = [x for x in re.split(r"[-\s]+", _norm_garde_tiret(w)) if x]
    return not parts or all(x in NOMBRES for x in parts)


def _norm_garde_tiret(s):
    return re.sub(r"[^a-z0-9\- ]", "", unicodedata.normalize("NFD", s.lower()))


def mal_dit(mots, seuil=5):
    """Plus longue suite de mots du script introuvables dans la voix (voix qui déraille). Les nombres en lettres ne
    comptent pas : Whisper écrit « 641 000 » là où le script dit « six cent quarante et un mille »."""
    m = n = 0
    for o in mots:
        if _neutre(o["w"]): continue
        n = n + 1 if o.get("x") else 0; m = max(m, n)
    return m >= seuil


def trouver(mots, fragment, apres=0):
    """Index du premier mot où commence `fragment` (à partir du mot `apres`)."""
    cible = [_norm(x) for x in fragment.split() if _norm(x)]
    if not cible: return apres
    n = [_norm(m["w"]) for m in mots]
    for i in range(apres, len(n)):
        if n[i:i + len(cible)] == cible: return i
    for i in range(apres, len(n)):          # tolérance : premier mot seulement (« d'enlever » contient « enlever »)
        if n[i] == cible[0] or (len(cible[0]) > 3 and n[i].endswith(cible[0])): return i
    raise ValueError(f"« {fragment} » introuvable dans le script après le mot {apres}")


def _morceaux(dialogue):
    """Répliques consécutives regroupées par morceaux d'au plus 2 personnages (limite de Gemini multi-voix)."""
    out = []
    for r in dialogue:
        if out and len({x["qui"] for x in out[-1]} | {r["qui"]}) <= 2: out[-1].append(r)
        else: out.append([r])
    return out


def _gemini_multi(lignes, sortie, voix_persos, consigne):
    """Un morceau de dialogue (1 ou 2 personnages) en un seul appel Gemini."""
    import base64, json, os, urllib.request, wave
    cle = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not cle: raise RuntimeError("GEMINI_API_KEY absente")
    qui = list(dict.fromkeys(r["qui"] for r in lignes))
    nom = lambda q: re.sub(r"[^A-Za-z]", "", unicodedata.normalize("NFKD", q).encode("ascii", "ignore").decode()).capitalize() or "Perso"
    texte = "\n".join(f"{nom(r['qui'])}: {r['dit']}" for r in lignes)
    styles = "\n".join(f"- {nom(q)} : {(voix_persos.get(q) or {}).get('jeu', '')}" for q in qui)
    invite = f"{consigne}\n{styles}\n\n{texte}"
    vg = lambda q: (voix_persos.get(q) or {}).get("gemini", "Charon")
    if len(qui) == 1: sc = {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": vg(qui[0])}}}
    else: sc = {"multiSpeakerVoiceConfig": {"speakerVoiceConfigs": [
        {"speaker": nom(q), "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": vg(q)}}} for q in qui]}}
    corps = {"contents": [{"parts": [{"text": invite}]}], "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": sc}}
    err = []
    for modele in GEMINI_TTS:
        req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{modele}:generateContent",
                                     json.dumps(corps).encode(), {"Content-Type": "application/json", "x-goog-api-key": cle})
        try:
            with urllib.request.urlopen(req, timeout=300) as r: d = json.load(r)
            pcm = base64.b64decode(d["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
        except Exception as e:
            err.append(f"{modele}: {e}"); continue
        with wave.open(str(sortie), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(pcm)
        return
    raise RuntimeError(" | ".join(err)[:300])


def synthese_dialogue(dialogue, sortie, voix_persos, consigne=""):
    """Dialogue joué à plusieurs voix : Gemini multi-voix par morceaux de 2 personnages ; si Gemini refuse (quota),
    chaque réplique en voix Edge propre au personnage. Renvoie (durée, moteur)."""
    import subprocess, tempfile
    consigne = consigne or ("Joue cette scène de dessin animé en français de France, comme des comédiens de doublage : "
                            "vraies émotions, rythme vif, aucune lecture monotone. Les personnages :")
    tmp = Path(tempfile.mkdtemp()); parts, moteur = [], "gemini-multi"
    try:
        for i, m in enumerate(_morceaux(dialogue)):
            f = tmp / f"m{i}.wav"; _gemini_multi(m, f, voix_persos, consigne); parts.append(f)
    except Exception as e:
        print("  dialogue Gemini indisponible, voix Edge par personnage :", str(e)[:200], flush=True)
        parts, moteur = [], "edge-multi"
        for i, r in enumerate(dialogue):
            vp = voix_persos.get(r["qui"]) or {}
            f = tmp / f"r{i}.wav"
            try: synthese_edge(r["dit"], f, vp.get("edge", "fr-FR-HenriNeural"), vp.get("vitesse", 1.05))
            except Exception: synthese(r["dit"], f, "ff_siwis", 1.1, "fr-fr"); moteur = "kokoro"
            parts.append(f)
    liste = tmp / "liste.txt"
    sil = tmp / "sil.wav"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", "0.25", str(sil)], check=True)
    norm = []
    for k, p in enumerate(parts):
        q = tmp / f"n{k}.wav"
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(p), "-ar", "24000", "-ac", "1", str(q)], check=True)
        norm += [q, sil]
    liste.write_text("".join(f"file '{q}'\n" for q in norm))
    brut = tmp / "brut.wav"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(liste), str(brut)], check=True)
    from .oral import resserrer
    resserrer(brut, sortie, pause_max=0.35)
    return sf.info(str(sortie)).duration, moteur
