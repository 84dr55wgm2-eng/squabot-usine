"""Voix de synthèse (Kokoro, gratuite, locale) puis calage mot à mot (Whisper) sur le texte du script."""
import difflib, os, re, unicodedata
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


def synthese_auto(texte, sortie, reglage, langue="fr", registre="jeune", accent=None, prononciation=None):
    """Voix choisie pour le compte, sur le texte « à dire » (oral.py), puis silences inutiles raccourcis."""
    from .oral import a_dire
    texte = a_dire(texte, langue, registre, accent, prononciation)
    pret = voix_pretes(texte, reglage)
    if reglage.get("modele") != "gemini" and pret.exists():                           # déjà faite sur la carte graphique de Kaggle (voir kaggle_voix.py)
        import subprocess
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(pret), "-ar", "48000", "-ac", "1", str(sortie)], check=True)
        print("  voix prête (Kaggle)", flush=True)
        from .conso import noter; noter("voix:voxcpm-kaggle")
        _tempo(sortie, reglage)
        return sf.info(str(sortie)).duration, "voxcpm-kaggle"
    duree, moteur = _synthese(texte, sortie, reglage, langue, registre)
    from .oral import resserrer
    import shutil
    resserrer(sortie, str(sortie) + ".tmp.wav"); shutil.move(str(sortie) + ".tmp.wav", sortie)
    _tempo(sortie, reglage, texte)
    from .conso import noter; noter("voix:" + str(moteur).split(" ")[0])
    return sf.info(str(sortie)).duration, moteur


DEBIT_MAX, TEMPO_MIN = 3.0, 0.85     # 14/12 (Vinícius : 197 mots/min malgré la consigne) : mots/s au plus, ralenti au plus


def _tempo(wav, reglage, texte=None):
    """Débit final (`tempo` du compte, 1.15 = 15 % plus vite, même timbre). Texte donné : la voix est mesurée, et
    au-dessus de DEBIT_MAX mots/s elle est ralentie (jamais sous TEMPO_MIN), leçon voix-debit-plafonne."""
    t = float(reglage.get("tempo") or 1)
    if texte:
        d = sf.info(str(wav)).duration
        debit = len(str(texte).split()) / d * t if d > 0 else 0
        plafond = float(reglage.get("debit_max") or DEBIT_MAX)
        if debit > plafond:
            t = max(TEMPO_MIN, t * plafond / debit)
            print(f"  voix trop rapide ({debit:.1f} mots/s) : ralentie ×{t:.2f}", flush=True)
    if abs(t - 1) < 0.01: return
    import subprocess, shutil
    tmp = str(wav) + ".tempo.wav"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(wav), "-filter:a", f"atempo={t:.3f}", tmp], check=True)
    shutil.move(tmp, wav)


GEMINI_TTS = ["gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts", "gemini-2.5-flash-tts"]
GEMINI_PLEINS = set()       # 05/12 (leçon quota-jour-memorise) : modèle à sa limite du JOUR → plus rappelé dans ce lancement
                            # (avant : 68 refus en un jour, chaque morceau de voix réessayait les 3 modèles)


# 07/12 (créateur, après le casting) : voix payante (clé GEMINI_CLE_PRO, crédits Google AI Pro) avec un modèle par chaîne
# (`modele_gemini` du compte : gemini-3.8-flash-tts pour les narrations, gemini-2.5-pro-preview-tts pour Frigo Drama).
# Sans clé ou crédits épuisés : on retombe sur les modèles gratuits (même voix), la vidéo sort quand même.
MODELE_PRO = {"nom": None}
MODELES_PRO_LANGUE = ("gemini-3.8-flash-tts", "gemini-2.5-pro-preview-tts")


def _paires():
    """(clé, modèle) dans l'ordre d'essai."""
    import os
    pro = (os.environ.get("GEMINI_CLE_PRO") or "").strip()
    gratuit = (os.environ.get("GEMINI_API_KEY") or "").strip()
    p = [(pro, MODELE_PRO["nom"])] if pro and MODELE_PRO["nom"] else []
    return p + [(gratuit, m) for m in GEMINI_TTS if gratuit]


def invite(consigne, texte, modele):
    """07/12 (leçon consigne-lue-a-voix-haute) : les modèles 3.x LISENT une consigne écrite en clair devant le texte
    (« Lis ce texte comme… » se retrouvait dans la voix). Balisée « à ne pas lire », elle est jouée sans être dite."""
    if not consigne: return texte
    if modele.startswith("gemini-3"): return f"[Consigne de jeu, à ne pas lire : {consigne.strip().rstrip(':')}]\n{texte}"
    return f"{consigne} :\n\n{texte}"


_SERVI, _PASSES, _ABSENTS = set(), set(), set()     # (clé, modèle) qui ont déjà donné une voix / passés sans attendre
_RYTHME = {"dernier": 0.0, "ecart": 0.0}   # 05/12 : 211 refus « par minute » en un jour → on s'espace après le 1er


class QuotaVoix(RuntimeError):
    """Refus explicite du fournisseur, sans réessai immédiat par la fabrique."""
    def __init__(self, message, quotidienne):
        super().__init__(message)
        self.quotidienne = quotidienne


def _quota_jour(corps):
    return bool(re.search(r"per[_ -]?day|requests?[_ -]?per[_ -]?day|daily[_ -]?(?:requests?|quota)", corps, re.I))


def _gemini_audio(corps, consigne=None, texte=None):
    """Appel Gemini TTS → PCM 24 kHz. Limite par minute (429) : on attend et on relance plutôt que de changer de moteur ;
    limite du jour atteinte : modèle suivant. Une réponse sans audio est relancée une fois.
    texte donné : l'invite est construite pour chaque modèle (consigne balisée pour les 3.x)."""
    import base64, copy, json, os, time, urllib.request, urllib.error
    paires = _paires()
    if not paires: raise RuntimeError("GEMINI_API_KEY absente")
    err = []
    indisponibles, transitoires, autres = set(), set(), set()
    gabarit = corps
    # 11/12 (mesuré : 4 min d'une fabrication de 16 min à attendre 35 s, sept fois, un modèle qui refusait dès le premier
    # appel) : un modèle qui refuse d'entrée sans avoir jamais servi est passé SANS attendre ; on ne revient l'attendre
    # (patient) que si aucun autre n'a donné la voix.
    for cle, modele, patient in [(c, m, False) for c, m in paires] + [(c, m, True) for c, m in paires]:
        k = (cle, modele)
        if k in GEMINI_PLEINS or modele in GEMINI_PLEINS: continue
        if k in _ABSENTS:
            indisponibles.add(k)
            continue
        if patient and (cle, modele) not in _PASSES: continue
        corps = copy.deepcopy(gabarit)
        if texte is not None: corps["contents"] = [{"parts": [{"text": invite(consigne, texte, modele)}]}]
        sc = (corps.get("generationConfig") or {}).get("speechConfig") or {}
        if modele in MODELES_PRO_LANGUE and "voiceConfig" in sc: sc["languageCode"] = "fr-FR"
        for essai in range(4):
            attente = _RYTHME["dernier"] + _RYTHME["ecart"] - time.time()
            if attente > 0: time.sleep(attente)
            _RYTHME["dernier"] = time.time()
            req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{modele}:generateContent",
                                         json.dumps(corps).encode(), {"Content-Type": "application/json", "x-goog-api-key": cle})
            try:
                from . import budget       # 07/12 : clé payante comptée et plafonnée aux crédits de l'abonnement
                if not budget.autorise(cle, vital=True): err.append(f"{modele}: crédits du mois épuisés"); continue
                with urllib.request.urlopen(req, timeout=300) as r: d = json.load(r)
                if budget.est_pro(cle): budget.noter(modele, d.get("usageMetadata"))
                c = (d.get("candidates") or [{}])[0]
                parts = (c.get("content") or {}).get("parts") or []
                audio = next((p["inlineData"]["data"] for p in parts if p.get("inlineData")), None)
                if audio: _SERVI.add((cle, modele)); return base64.b64decode(audio)
                autres.add(k)
                err.append(f"{modele}: pas d'audio ({c.get('finishReason')})")
                if essai >= 1: break
            except urllib.error.HTTPError as e:
                corps_err = e.read(16384).decode(errors="ignore")
                jour = e.code == 429 and _quota_jour(corps_err)
                err.append(f"{modele}: HTTP {e.code}")
                if e.code == 429:
                    from .conso import noter; noter("voix:gemini-tts", refus=True, jour=jour)
                    if jour:
                        GEMINI_PLEINS.add(k)
                        transitoires.discard(k)
                        break
                    transitoires.add(k)
                elif e.code == 404:
                    indisponibles.add(k)
                    _ABSENTS.add(k)
                else:
                    autres.add(k)
                if e.code in (402, 403) and "billing" in corps_err.lower(): GEMINI_PLEINS.add((cle, modele))   # crédits épuisés
                if e.code == 429 and not jour: _RYTHME["ecart"] = min(40.0, max(21.0, _RYTHME["ecart"] * 1.5))
                if e.code == 429 and not jour and essai == 0 and not patient and (cle, modele) not in _SERVI:
                    _PASSES.add((cle, modele)); print(f"  Gemini {modele} : refuse d'entrée, modèle suivant sans attendre", flush=True); break
                if e.code == 429 and not jour and essai == 0:
                    print(f"  Gemini {modele} : limite par minute, attente 35 s", flush=True); time.sleep(35); continue
                break
            except Exception as e:
                autres.add(k)
                err.append(f"{modele}: {e}"); break
    message = "Gemini TTS : " + " | ".join(err)[:400]
    pleins = {k for k in paires if k in GEMINI_PLEINS or k[1] in GEMINI_PLEINS}
    valides = set(paires) - indisponibles
    if valides and valides <= pleins and not (autres & valides):
        raise QuotaVoix(message, quotidienne=True)
    if transitoires and valides <= pleins | transitoires and not (autres & valides):
        raise QuotaVoix(message, quotidienne=False)
    raise RuntimeError(message)


def synthese_gemini(texte, sortie, voix="Charon", consigne=""):
    """Voix Gemini (gratuite, clé GEMINI_API_KEY), choisie par le créateur le 01/12 : Charon (posé), Leda (jeune femme)."""
    import base64, json, os, urllib.request, urllib.error, wave
    consigne = consigne or "Lis ce texte en français de France, naturellement, comme un conteur vivant qui raconte une histoire vraie à un ami"
    corps = {"generationConfig": {"responseModalities": ["AUDIO"],
                                  "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voix}}}}}
    import wave
    pcm = _gemini_audio(corps, consigne, texte)
    with wave.open(str(sortie), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(pcm)
    return sf.info(str(sortie)).duration


def synthese_pocket(texte, sortie, voix="estelle", langue="french_24l"):
    """Pocket TTS (Kyutai, MIT) : voix sur processeur, sans quota ni clé. « estelle » 24 couches validée par le créateur
    le 03/12. Installée dans un Python à part (SQUABOT_POCKET = chemin de l'exécutable)."""
    import os, subprocess
    exe = Path(os.environ.get("SQUABOT_POCKET") or "/nonexistent")
    if not exe.exists(): raise RuntimeError("pocket-tts non installé ici")
    r = subprocess.run([str(exe), "generate", "--language", langue, "--voice", voix, "--text", texte, "--output-path", str(sortie)],
                       capture_output=True, text=True, timeout=1800)
    if r.returncode or not Path(sortie).exists(): raise RuntimeError((r.stderr or r.stdout)[-300:])
    return sf.info(str(sortie)).duration


def synthese_eleven(texte, sortie, voix_id, modele="eleven_multilingual_v2", reglages=None):
    """07/12 (créateur : abonnement ElevenLabs pour les voix, « vraiment humaines ») : voix ElevenLabs de la chaîne
    (clé ELEVENLABS_API_KEY, secret GitHub). PCM 24 kHz → wav."""
    import json, os, urllib.request, wave
    cle = (os.environ.get("ELEVENLABS_API_KEY") or "").strip()
    if not cle: raise RuntimeError("ELEVENLABS_API_KEY absente")
    corps = {"text": texte, "model_id": modele, "language_code": "fr",
             "voice_settings": {"stability": 0.4, "similarity_boost": 0.8, "style": 0.35, "use_speaker_boost": True, **(reglages or {})}}
    req = urllib.request.Request(f"https://api.elevenlabs.io/v1/text-to-speech/{voix_id}?output_format=pcm_24000",
                                 data=json.dumps(corps).encode(), method="POST",
                                 headers={"xi-api-key": cle, "Content-Type": "application/json", "Accept": "audio/pcm"})
    with urllib.request.urlopen(req, timeout=300) as r: pcm = r.read()
    if len(pcm) < 24000: raise RuntimeError(f"ElevenLabs : réponse trop courte ({len(pcm)} octets)")
    with wave.open(str(sortie), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(pcm)
    from .conso import noter; noter("voix:elevenlabs")
    return sf.info(str(sortie)).duration


class VoixAttendue(RuntimeError):
    """La voix de la chaîne (Gemini) n'est pas disponible : on ne fabrique pas avec une autre voix (leçon voix-gemini-seule)."""


def _synthese(texte, sortie, reglage, langue="fr", registre="jeune"):
    """Gemini (si choisi) ou VoxCPM2 (Python à part) puis, en secours, Edge ; si Edge refuse, Kokoro (jamais d'arrêt)."""
    if reglage.get("voix_eleven") and os.environ.get("ELEVENLABS_API_KEY"):
        try:      # 07/12 : ElevenLabs d'abord (voix choisie au casting) ; Gemini en secours tant que la clé est là
            return synthese_eleven(texte, sortie, reglage["voix_eleven"], reglage.get("modele_eleven", "eleven_multilingual_v2"),
                                   reglage.get("reglages_eleven")), "elevenlabs"
        except Exception as e: print("  voix ElevenLabs indisponible :", str(e)[:200], flush=True)
    if reglage.get("modele") == "gemini":
        try:
            return synthese_gemini(texte, sortie, reglage.get("voix_gemini", "Charon"), reglage.get("consigne", "")), "gemini"
        except Exception as e:
            # 06/12 (créateur, après écoute : secours VoxCPM2 « saccadé, prononciation bof, on sent l'IA », Edge « trop
            # robotique ») : seule la voix Gemini est publiée. Sans elle, la fabrication échoue et réessaie (toutes les
            # 30 min) : la vidéo ATTEND sa voix. Le secours ne sert qu'aux essais (SQUABOT_VOIX_SECOURS=1).
            if os.environ.get("SQUABOT_VOIX_SECOURS") != "1":
                raise VoixAttendue(f"voix Gemini indisponible ({str(e)[:160]}) : la vidéo attend sa voix") from e
            print("  voix Gemini indisponible, repli :", str(e)[:200], flush=True)
            # 04/12 (créateur) : UNE voix par chaîne — le secours clone la voix Gemini de la chaîne (référence enregistrée)
            clone = Path(__file__).resolve().parent.parent / "voix" / "references" / f"gemini-{reglage.get('voix_gemini', 'Charon')}.wav"
            if clone.exists(): reglage = {**reglage, "profil": clone.stem, "timbre": reglage.get("voix_gemini", "Charon")}
            if reglage.get("pocket") and not clone.exists():       # 06/12 : Pocket = une autre voix, seulement sans clone
                try: return synthese_pocket(texte, sortie, reglage["pocket"]), "pocket"
                except Exception as e2: print("  Pocket TTS indisponible :", str(e2)[:200], flush=True)
            reglage = {**reglage, "modele": "voxcpm"}
    if reglage.get("modele") == "voxcpm":
        import subprocess, tempfile
        py = os.environ.get("SQUABOT_VOX_PYTHON")
        if py and Path(py).exists():
            f = tempfile.mktemp(suffix=".txt"); Path(f).write_text(texte)
            for essai in range(2):
                if essai: os.environ["SQUABOT_VOX_GRAINE"] = str(int(os.environ.get("SQUABOT_VOX_GRAINE") or 0) + 5000)
                r = subprocess.run([py, "-m", "squabot.vox", f, str(sortie), reglage.get("profil", "jeune-homme-energique"), registre],
                                   cwd=Path(__file__).resolve().parent.parent)
                if r.returncode != 0 or not Path(sortie).exists(): break
                if not reglage.get("timbre"):              # pas d'enregistrement de la voix Gemini : ce n'est pas la même voix
                    return sf.info(str(sortie)).duration, "voxcpm-autre"
                ok, sim, autre = meme_timbre(sortie, reglage["timbre"])
                print(f"  timbre du secours : {sim} (meilleure autre voix {autre})", flush=True)
                if ok: return sf.info(str(sortie)).duration, "voxcpm"
            if r.returncode == 0 and Path(sortie).exists():
                return sf.info(str(sortie)).duration, "voxcpm-timbre"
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


def consigne_lue(script, consigne):
    """07/12 (leçon consigne-lue-a-voix-haute) : la voix a-t-elle dit la consigne de jeu (« jeune Parisien, accent de
    France… ») ? Repéré sur ce que Whisper a entendu (ENTENDU, rempli par calage) : au moins 4 mots longs de la consigne,
    absents du script, au début de l'audio."""
    if not consigne or not ENTENDU: return False
    dit = {_norm(w) for w in script.split()}
    cles = {_norm(w) for w in re.findall(r"\w{6,}", consigne)} - dit
    entendu = [_norm(w) for w in ENTENDU]
    return sum(1 for w in entendu[:max(40, len(entendu) // 3)] if w in cles) >= 4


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
    ENTENDU[:] = [w["w"] for w in W]          # ce que la voix a VRAIMENT dit (sert à fautes_orales)
    # 13/12 (leçon nombres-entendus-mot-a-mot) : Whisper écrit « 2 » là où le script dit « deux » ; sans cette mise en
    # lettres, aucun nombre ne s'alignait (la moitié des vidéos) et un nombre faux passait sans être vu.
    W = en_lettres(W)
    ENTENDU_LETTRES[:] = [w["w"] for w in W]
    # alignement caractère par caractère entre le script et la transcription
    script = texte.split()
    sc = "".join(_norm(dit(w)) for w in script)          # un nombre écrit en chiffres s'aligne sur sa forme dite
    wc, ct = "", []
    for w in W:
        n = _norm(w["w"]); wc += n
        ct += [w["s"] + (w["e"] - w["s"]) * i / max(1, len(n)) for i in range(len(n))]
    corr = {}
    for x, y, n in difflib.SequenceMatcher(None, sc, wc, autojunk=False).get_matching_blocks():
        for k in range(n): corr[x + k] = y + k
    out, pos = [], 0
    for w in script:
        n = len(_norm(dit(w))); idx = [corr[i] for i in range(pos, pos + n) if i in corr]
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


ENTENDU = []
ENTENDU_LETTRES = []


def en_lettres(W):
    """Mots de la transcription → comme le script les écrit : chiffres en lettres (« 641 » + « 000 » réunis), « % »,
    « € », « $ », « 3e ». Les années (4 chiffres, 1000 à 2099) restent en chiffres, comme oral.lisible les laisse."""
    out, i = [], 0
    while i < len(W):
        w, t = dict(W[i]), str(W[i]["w"]).strip()
        while re.fullmatch(r"\d{1,3}", t) and i + 1 < len(W) and re.fullmatch(r"\d{3}[.,!?]?", str(W[i + 1]["w"]).strip()):
            t += str(W[i + 1]["w"]).strip(); w["e"] = W[i + 1]["e"]; i += 1
        w["w"] = dit(t); out.append(w); i += 1
    return out


def dit(t):
    """Un mot tel que la voix le prononce : chiffres en lettres (sauf années), « % », « € », « $ », « 3e »."""
    if not re.search(r"\d", str(t)): return t
    from .oral import nombre_fr
    def nb(x):
        n = int(x.group(0))
        return x.group(0) if len(x.group(0)) == 4 and 1000 <= n <= 2099 else nombre_fr(n)
    t = re.sub(r"(\d+)\s*%", r"\1 pour cent", str(t))
    t = re.sub(r"\b(\d+)(?:e|ème)\b", lambda x: "premier" if x.group(1) == "1" else nombre_fr(int(x.group(1))).rstrip("e") + "ième", t)
    return re.sub(r"\d+", nb, t).replace("€", " euros").replace("$", " dollars")


def _jetons(t):
    return [x for x in re.split(r"[^a-z0-9]+", unicodedata.normalize("NFD", str(t).lower()).encode("ascii", "ignore").decode()) if x]


def nombres_non_entendus(texte, entendus=None):
    """13/12 (Chat, demande 13 : « aucun nombre omis ou inventé ») : nombres du script (en lettres ou en chiffres) que
    la voix n'a pas dits MOT POUR MOT. L'alignement lettre par lettre de calage() est trop indulgent pour un nombre
    (« quatre » s'y retrouve dans « cinq à trois ») ; ici on compare des mots entiers. « un » / « une » sont presque
    toujours des articles : fautes_orales s'en charge."""
    s = [(i, j) for i, w in enumerate(texte.split()) for j in _jetons(dit(w))]      # « 8 848 » écrit en chiffres
    e = [j for w in (ENTENDU_LETTRES if entendus is None else entendus) for j in _jetons(w)]
    vus = set()
    for b in difflib.SequenceMatcher(None, [j for _, j in s], e, autojunk=False).get_matching_blocks():
        vus.update(range(b.a, b.a + b.size))
    mots, out = texte.split(), []
    for k, (i, j) in enumerate(s):
        if k in vus or j in ("un", "une"): continue
        if (j in NOMBRES or j.isdigit()) and j != "et" and mots[i] not in out: out.append(mots[i])
    return out
# 03/12 (créateur) : « une verre » au lieu de « un verre » est une faute qu'on entend. Ces mots changent le genre ou le
# nombre : s'ils diffèrent entre le script et ce que dit la voix, c'est une faute (Whisper les entend bien).
GENRE = [{"un", "une"}, {"le", "la", "les"}, {"il", "elle", "ils", "elles"}, {"mon", "ma", "mes"}, {"ton", "ta", "tes"},
         {"son", "sa", "ses"}, {"du", "de", "des"}, {"au", "aux"}, {"ce", "cette", "ces"}, {"lui", "leur"}]


# 06/12 (fausse alerte Story2fou « aux » dit « au ») : ces paires se PRONONCENT pareil ; la transcription les confond,
# ce n'est jamais une faute de la voix
HOMOPHONES = [{"au", "aux"}, {"il", "ils"}, {"elle", "elles"}, {"leur", "leurs"}]


def fautes_orales(texte, entendu=None):
    """[(dit dans le script, entendu dans la voix)] pour les mots de genre/nombre substitués (un → une…)."""
    a = [_norm(w) for w in texte.replace("'", "' ").split() if _norm(w)]
    b = [_norm(w) for w in (ENTENDU if entendu is None else entendu) for w in w.replace("'", "' ").split() if _norm(w)]
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "replace": continue
        for x, y in zip(a[i1:i2], b[j1:j2]):
            if x != y and {x, y} not in HOMOPHONES and any(x in g and y in g for g in GENRE): out.append((x, y))
    return out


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


LOCUTEUR = "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/wespeaker_en_voxceleb_resnet34.onnx"
_EXTRACTEUR = []


def empreinte_vocale(wav):
    """Empreinte du timbre (sherpa-onnx + WeSpeaker, gratuit, local) : vecteur normé, ou None si le modèle manque."""
    import os, urllib.request
    try:
        if not _EXTRACTEUR:
            import sherpa_onnx
            m = Path(os.environ.get("LOCUTEUR_ONNX") or Path.home() / ".cache/squabot/locuteur/wespeaker.onnx")
            if not m.exists():
                m.parent.mkdir(parents=True, exist_ok=True); urllib.request.urlretrieve(LOCUTEUR, m)
            _EXTRACTEUR.append(sherpa_onnx.SpeakerEmbeddingExtractor(sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(m))))
        a, sr = sf.read(str(wav), dtype="float32")
        if a.ndim > 1: a = a.mean(1)
        ex = _EXTRACTEUR[0]; st = ex.create_stream(); st.accept_waveform(sr, a); st.input_finished()
        e = np.array(ex.compute(st)); return e / (np.linalg.norm(e) + 1e-9)
    except Exception as e:
        print("  empreinte vocale indisponible :", str(e)[:150], flush=True); return None


def ecarts_timbre(fichiers):
    """Ressemblance de chaque réplique au timbre moyen du perso (1 = identique). Répliques < 2 s ignorées (trop courtes)."""
    E = [(f, empreinte_vocale(f), sf.info(str(f)).duration) for f in fichiers]
    ok = [e for _, e, d in E if e is not None and d >= 2.0]
    if len(ok) < 2: return [1.0] * len(fichiers)
    c = np.mean(ok, 0); c /= np.linalg.norm(c)
    return [round(float(e @ c), 3) if e is not None and d >= 2.0 else 1.0 for _, e, d in E]


def _couper(wav, n, textes):
    """Coupe un enregistrement de n répliques aux n-1 plus longs silences. None si le découpage n'est pas crédible."""
    a, sr = sf.read(str(wav), dtype="float32")
    if n == 1: return [a], sr
    pas = int(sr * 0.02); en = np.array([np.sqrt(np.mean(a[i:i + pas] ** 2) + 1e-12) for i in range(0, len(a) - pas, pas)])
    calme = 20 * np.log10(en / (en.max() + 1e-9)) < -38
    runs, i = [], 0
    while i < len(calme):
        if calme[i]:
            j = i
            while j < len(calme) and calme[j]: j += 1
            if i > 0 and j < len(calme): runs.append((j - i, i, j))
            i = j
        else: i += 1
    runs = sorted(sorted(runs, reverse=True)[:n - 1], key=lambda r: r[1])
    if len(runs) < n - 1 or min(r[0] for r in runs) * 0.02 < 0.3: return None
    bornes = [0] + [(r[1] + r[2]) // 2 * pas for r in runs] + [len(a)]
    morceaux = [a[bornes[k]:bornes[k + 1]] for k in range(n)]
    attendu = np.array([max(len(t), 4) for t in textes], float); dur = np.array([len(m) / sr for m in morceaux])
    r = dur / attendu; r = r / np.median(r)
    if r.max() > 2.5 or r.min() < 0.4: return None            # un morceau trop long ou trop court : mauvais découpage
    return morceaux, sr


def _couper_calage(wav, textes):
    """Découpe par calage mot à mot (Whisper) : coupe entre le dernier mot d'une réplique et le premier de la suivante."""
    try:
        mots = calage(str(wav), " ".join(textes))
    except Exception as e:
        print("  calage impossible :", str(e)[:120], flush=True); return None
    a, sr = sf.read(str(wav), dtype="float32")
    n = [len(t.split()) for t in textes]
    if sum(n) != len(mots) or sum(1 for m in mots if m.get("x")) > 0.25 * len(mots): return None
    bornes, i = [0], 0
    for k in n[:-1]:
        i += k; bornes.append(int((mots[i - 1]["e"] + mots[i]["s"]) / 2 * sr))
    bornes.append(len(a))
    if any(b2 - b1 < 0.3 * sr for b1, b2 in zip(bornes, bornes[1:])): return None
    return [a[b1:b2] for b1, b2 in zip(bornes, bornes[1:])], sr


def _voix_fixes(dialogue, voix_persos, tmp):
    """Une voix FIXE par perso (défaut du 1er drama : le timbre changeait d'un morceau à l'autre). Toutes les répliques
    d'un perso sont dites en UN appel Gemini (même timbre), découpées aux silences, vérifiées par empreinte vocale
    (un 2e tirage si une réplique s'écarte), puis remises dans l'ordre du dialogue."""
    nom = lambda q: q.capitalize()
    par = {}
    for i, r in enumerate(dialogue): par.setdefault(r["qui"], []).append(i)
    fichiers = {}
    for q, idx in par.items():
        vp = voix_persos.get(q) or {}; textes = [dialogue[i]["dit"].strip() for i in idx]
        tons = [str(dialogue[i].get("ton") or "").strip() for i in idx]
        # 05/12 (méthode courts dramas) : chaque réplique a son ton, donné à part pour qu'il soit joué et jamais lu
        jeu_tons = ("Le ton de chaque réplique, dans l'ordre : " + " ; ".join(f"{k + 1}) {t}" for k, t in enumerate(tons) if t)
                    + ". Ne lis jamais ces indications. ") if any(tons) else ""
        consigne = (f"Tu es un comédien de doublage français. Tu joues {nom(q)} : {vp.get('jeu', '')}. {jeu_tons}Voici ses répliques "
                    "dans l'ordre de l'histoire, une par ligne. Joue chacune avec sa vraie émotion, en français de France, et "
                    "laisse un silence d'une seconde entre deux répliques. Ne lis pas les numéros")
        meilleur = None
        for essai in range(2):
            f = tmp / f"{q}_{essai}.wav"
            synthese_gemini("\n".join(textes), f, vp.get("gemini", "Charon"), consigne)
            c = _couper(f, len(textes), textes) or _couper_calage(f, textes)
            if c is None and essai == 0:
                print(f"  {q} : découpage incertain, 2e tirage", flush=True); continue
            if c is None:
                print(f"  {q} : découpage incertain, une réplique par appel (même voix)", flush=True)
                out = []
                for k, t in enumerate(textes):
                    g = tmp / f"{q}_{essai}_{k}.wav"
                    une = f"Tu es un comédien de doublage français. Tu joues {nom(q)} : {vp.get('jeu', '')}" + \
                          (f". Dis cette réplique {tons[k]}, sans lire cette indication" if tons[k] else "")
                    synthese_gemini(t, g, vp.get("gemini", "Charon"), une); out.append(g)
            else:
                out = []
                for k, m in enumerate(c[0]):
                    g = tmp / f"{q}_{essai}_{k}.wav"; sf.write(str(g), m, c[1]); out.append(g)
            sim = ecarts_timbre(out); pire = min(sim)
            print(f"  {q} essai {essai + 1} : timbre {sim}", flush=True)
            if meilleur is None or pire > meilleur[0]: meilleur = (pire, out)
            if pire >= 0.88: break
        for k, i in enumerate(idx): fichiers[i] = meilleur[1][k]
        if meilleur[0] >= 0.88:
            try: garder_reference(vp.get("gemini", "Charon"), meilleur[1], textes)
            except Exception as e: print("  référence non enregistrée :", str(e)[:120], flush=True)
    return [fichiers[i] for i in range(len(dialogue))]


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
    qui = list(dict.fromkeys(r["qui"] for r in lignes))
    nom = lambda q: re.sub(r"[^A-Za-z]", "", unicodedata.normalize("NFKD", q).encode("ascii", "ignore").decode()).capitalize() or "Perso"
    texte = "\n".join(f"{nom(r['qui'])}: {r['dit']}" for r in lignes)
    styles = "\n".join(f"- {nom(q)} : {(voix_persos.get(q) or {}).get('jeu', '')}" for q in qui)
    tons = "; ".join(f"{k + 1}) {r['ton']}" for k, r in enumerate(lignes) if r.get("ton"))
    jeu = f"{consigne}\n{styles}\n" + (f"Ton de chaque réplique dans l'ordre (à jouer, jamais à lire) : {tons}\n" if tons else "")
    vg = lambda q: (voix_persos.get(q) or {}).get("gemini", "Charon")
    if len(qui) == 1: sc = {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": vg(qui[0])}}}
    else: sc = {"multiSpeakerVoiceConfig": {"speakerVoiceConfigs": [
        {"speaker": nom(q), "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": vg(q)}}} for q in qui]}}
    corps = {"generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": sc}}
    pcm = _gemini_audio(corps, jeu, texte)
    with wave.open(str(sortie), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(pcm)


def meme_timbre(wav, voix):
    """06/12 (créateur : « que ce soit la voix principale ou de secours, toujours la même voix ») : la voix de secours
    ressemble-t-elle à la voix Gemini `voix` plus qu'à toutes les autres voix enregistrées ? (ok, ressemblance, meilleure
    autre). Les voix Gemini se ressemblent entre elles (0,75 à 0,94) : on juge le RANG, pas un seuil seul.
    Sans référence ou sans modèle d'empreinte : (True, None, None) — rien pour juger, on ne bloque pas."""
    from .vox import dossiers_refs
    refs = {}
    for d in dossiers_refs():
        for f in sorted(d.glob("gemini-*.wav")): refs.setdefault(f.stem[7:], f)
    if voix not in refs: return True, None, None
    e = empreinte_vocale(wav)
    if e is None: return True, None, None
    sims = {}
    for v, f in refs.items():
        r = empreinte_vocale(f)
        if r is not None: sims[v] = float(e @ r)
    autre = max((x for v, x in sims.items() if v != voix), default=0.0)
    return sims.get(voix, 0) >= autre - 0.02 and sims.get(voix, 0) >= 0.7, round(sims.get(voix, 0), 3), round(autre, 3)


def garder_reference(voix, fichiers, textes, cible=12.0):
    """Première voix Gemini réussie d'un perso : ses premières répliques (≈ 12 s) + leur texte exact deviennent sa
    référence (données/voix-references) ; le secours VoxCPM2 la clone ensuite à l'identique."""
    from .vox import ref_gemini
    from . import config
    if ref_gemini(voix): return None
    morceaux, dits, sr, t = [], [], None, 0.0
    for f, txt in zip(fichiers, textes):
        a, r = sf.read(str(f), dtype="float32")
        if a.ndim > 1: a = a.mean(1)
        if sr and r != sr: continue
        sr = r; morceaux += [a, np.zeros(int(0.2 * r), dtype=np.float32)]; dits.append(txt.strip()); t += len(a) / r
        if t >= cible: break
    if t < 3.0: return None
    d = config.RACINE / "data" / "voix-references"; d.mkdir(parents=True, exist_ok=True)
    sf.write(str(d / f"gemini-{voix}.wav"), np.concatenate(morceaux), sr)
    (d / f"gemini-{voix}.txt").write_text(" ".join(dits) + "\n")
    print(f"  référence de la voix {voix} enregistrée ({t:.0f} s)", flush=True)
    return d / f"gemini-{voix}.wav"


def _vox_repliques(dialogue, voix_persos, tmp):
    """05/12 (leçon dialogue-secours-expressif) : secours expressif du dialogue (VoxCPM2, timbre Gemini de chaque perso
    + ton de la réplique) avant la voix Edge plate. [] si VoxCPM2 n'est pas installé ou échoue."""
    import json, os, subprocess
    py = os.environ.get("SQUABOT_VOX_PYTHON")
    if not py or not Path(py).exists(): return []
    entree = tmp / "repliques.json"; dossier = tmp / "vox"
    entree.write_text(json.dumps([{"texte": r["dit"], "voix": (voix_persos.get(r["qui"]) or {}).get("gemini", "Charon"),
                                   "ton": r.get("ton") or ""} for r in dialogue], ensure_ascii=False))
    lignes = json.loads(entree.read_text())
    for passage in range(2):        # 06/12 : chaque réplique vérifiée sur le timbre de SA voix Gemini, 2e tirage sinon
        r = subprocess.run([py, "-m", "squabot.vox", "repliques", str(entree), str(dossier)], cwd=Path(__file__).resolve().parent.parent)
        out = [dossier / f"r{i}.wav" for i in range(len(dialogue))]
        if r.returncode != 0 or not all(f.exists() for f in out): return []
        faux = []
        for i, (l, f) in enumerate(zip(lignes, out)):
            if l.get("garder") or sf.info(str(f)).duration < 2.0: l["garder"] = True; continue   # < 2 s : trop court pour juger
            ok, sim, autre = meme_timbre(f, l["voix"])
            if ok: l["garder"] = True
            else: faux.append(i); l["graine"] = 1000 * (passage + 1); print(f"  réplique {i + 1} : timbre {sim} < autre voix {autre}", flush=True)
        if not faux: return out
        entree.write_text(json.dumps(lignes, ensure_ascii=False))
    print("  secours VoxCPM2 : timbre différent de la voix Gemini du perso → pas de voix de secours", flush=True)
    return []


def synthese_dialogue(dialogue, sortie, voix_persos, consigne=""):
    """Dialogue joué à plusieurs voix : Gemini multi-voix par morceaux de 2 personnages ; si Gemini refuse (quota),
    chaque réplique en voix Edge propre au personnage. Renvoie (durée, moteur)."""
    import subprocess, tempfile
    consigne = consigne or ("Joue cette scène de dessin animé en français de France, comme des comédiens de doublage : "
                            "vraies émotions, rythme vif, aucune lecture monotone. Les personnages :")
    tmp = Path(tempfile.mkdtemp()); parts, moteur = [], "gemini-fixe"
    try:
        parts = _voix_fixes(dialogue, voix_persos, tmp)
    except Exception as e:
        print("  voix fixes impossibles, Gemini multi-voix :", str(e)[:200], flush=True)
        parts, moteur = [], "gemini-multi"
    try:
        for i, m in enumerate(_morceaux(dialogue) if not parts else []):
            f = tmp / f"m{i}.wav"; _gemini_multi(m, f, voix_persos, consigne); parts.append(f)
    except Exception as e:
        print("  dialogue Gemini indisponible :", str(e)[:200], flush=True)
        if os.environ.get("SQUABOT_VOIX_SECOURS") != "1":           # 06/12 : leçon voix-gemini-seule
            raise VoixAttendue(f"dialogue Gemini indisponible ({str(e)[:160]}) : l'épisode attend ses voix") from e
        parts = _vox_repliques(dialogue, voix_persos, tmp)
        moteur = "voxcpm-multi" if parts else "edge-multi"
        if not parts: print("  VoxCPM2 indisponible : voix Edge (autre voix → vidéo bloquée au contrôle, voix refaite)", flush=True)
        for i, r in enumerate(dialogue if not parts else []):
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
