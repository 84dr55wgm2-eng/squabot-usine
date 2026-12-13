"""Voix VoxCPM2 (libre, Apache-2.0) : la plus naturelle. Tourne dans un Python 3.12 à part (voir fabriquer.yml) :
    python -m squabot.vox <texte.txt> <sortie.wav> <profil> [registre]
Chaque phrase est générée avec une émotion, sur le timbre de référence du profil (voix/references/<profil>.wav),
pour une voix identique d'une vidéo à l'autre. Sans référence, la description du profil crée la voix et la 1re
phrase devient la référence (enregistrée pour les vidéos suivantes)."""
import os
import sys, time
from pathlib import Path
import numpy as np, soundfile as sf
from .oral import phrases, emotion, resserrer

REFS = Path(__file__).resolve().parent.parent / "voix" / "references"
PROFILS = {
    "jeune-homme-energique": "A young French man in his twenties, energetic, fun and very expressive, fast lively pace, like a popular French YouTuber",
    "jeune-homme-pose": "A young French man, calm deep warm voice, intriguing storyteller, relaxed pace",
    "quebecois-jeune": "A young man from Quebec with a Quebec French accent, casual, funny and energetic",
    "jeune-femme-fun": "A young French woman in her twenties, playful, bright and lively voice, telling a crazy story to a friend with a smile",
    "femme-chaleureuse": "A young French woman in her twenties, medium-low pitch, warm and slightly husky voice, playful, natural conversational French",
    "femme-complice": "A young French woman, low-medium pitch, confident and fun, casually telling a crazy story to close friends",
    # voix validées par le créateur (29/11) : lues par blocs de 2-3 phrases, l'intonation suit la phrase
    "homme-naturel": "A young French man in his twenties, natural relaxed conversational tone, medium-low pitch, telling something to a friend",
    "femme-naturelle": "A young French woman in her twenties, medium-low pitch, warm natural conversational tone, telling something to a friend",
}
BLOCS = {"homme-naturel", "femme-naturelle"}


class Juge:
    """Réécoute un bloc (faster-whisper) et dit quelle part des mots du texte on entend vraiment."""
    def __init__(self):
        try:
            from faster_whisper import WhisperModel
            self.m = WhisperModel("small", device="cpu", compute_type="int8")
        except Exception as e:
            print("  contrôle par transcription indisponible :", str(e)[:100], flush=True); self.m = None

    @staticmethod
    def mots(t):
        import re, unicodedata
        t = unicodedata.normalize("NFD", t.lower()); t = "".join(c for c in t if unicodedata.category(c) != "Mn")
        return [x for x in re.findall(r"[a-z0-9]+", t) if len(x) > 1]

    def noter(self, w, sr, texte):
        # 13/12 (Chat, demande 13) : sans transcription, rien n'est vérifié — jamais « 100 % des mots entendus »
        if self.m is None: return None, []
        import difflib, numpy as np
        if sr != 16000:
            n = int(len(w) * 16000 / sr); w = np.interp(np.linspace(0, len(w) - 1, n), np.arange(len(w)), w).astype(np.float32)
        segs, _ = self.m.transcribe(w, language="fr", beam_size=1, vad_filter=False)
        from .oral import lisible
        # la transcription écrit « GTA 6 » là où le texte dit « gé-té-a six » : on la passe par la même règle d'oral
        entendu = self.mots(lisible(" ".join(s.text for s in segs))); attendu = self.mots(texte)
        if not attendu: return 1.0, []
        sm = difflib.SequenceMatcher(a=attendu, b=entendu, autojunk=False)
        vus = set()
        for b in sm.get_matching_blocks():
            vus.update(range(b.a, b.a + b.size))
        for i, mot in enumerate(attendu):            # orthographe proche (éclairs/éclair, agitée/agité) = mot bien dit
            if i not in vus and any(difflib.SequenceMatcher(a=mot, b=e).ratio() >= 0.8 for e in entendu): vus.add(i)
        manque = [attendu[i] for i in range(len(attendu)) if i not in vus]
        return len(vus) / len(attendu), manque

    def bords_manquants(self, manque, texte):
        a = self.mots(texte)
        return bool(a) and (a[0] in manque[:2] or a[-1] in manque[-2:])


def blocs(texte, max_car=230):
    """Regroupe les phrases par 2-3 (≤ max_car) : assez long pour une intonation naturelle, assez court pour rester stable."""
    out = []
    for ph in phrases(texte):
        if out and len(out[-1]) + len(ph) + 1 <= max_car: out[-1] += " " + ph
        else: out.append(ph)
    return out


def generer(texte, sortie, profil, registre="jeune"):
    import torch
    from voxcpm import VoxCPM
    m = VoxCPM.from_pretrained("openbmb/VoxCPM2", load_denoiser=False, optimize=False, device=os.environ.get("SQUABOT_VOX_DEVICE", "cpu"))
    sr = m.tts_model.sample_rate
    ref = REFS / f"{profil}.wav"
    ref = str(ref) if ref.exists() else None
    desc = PROFILS.get(profil, PROFILS["jeune-homme-energique"])
    morceaux, t0 = [], time.time()
    if (profil in BLOCS or profil.startswith("gemini-")) and ref:   # gemini-<Voix> : clone la voix principale de la chaîne
        texte_ref = REFS / f"{profil}.txt"
        prompt = texte_ref.read_text().strip() if texte_ref.exists() else None
        juge = Juge()
        for i, bl in enumerate(blocs(texte)):
            meilleur = None
            for essai in range(3):                     # jusqu'à 3 tentatives si la transcription montre un mot avalé
                torch.manual_seed(7 + i + 100 * essai + int(os.environ.get("SQUABOT_VOX_GRAINE", 0)))
                if prompt:                              # « clonage ultime » : la voix continue la référence (moins de mots avalés)
                    w = m.generate(text=bl, prompt_wav_path=ref, prompt_text=prompt, reference_wav_path=ref,
                                   cfg_value=2.0, inference_timesteps=12)
                else:
                    w = m.generate(text=f"({desc}){bl}", reference_wav_path=ref, cfg_value=2.0, inference_timesteps=12)
                w = np.asarray(w, dtype=np.float32)
                note, manque = juge.noter(w, sr, bl)
                if note is None:                        # pas de transcription : une prise, marquée non vérifiée
                    meilleur = (0.0, w, manque); print(f"  bloc {i + 1} : non vérifié (transcription indisponible)", flush=True); break
                if meilleur is None or note > meilleur[0]: meilleur = (note, w, manque)
                print(f"  bloc {i + 1} essai {essai + 1} : {note:.0%} des mots entendus" + (f" (manque : {', '.join(manque[:5])})" if manque else ""), flush=True)
                if note >= 0.9 and not juge.bords_manquants(manque, bl): break
            w = meilleur[1]
            fondu = int(sr * 0.015)                     # mini fondus : pas de clic au raccord
            w[:fondu] *= np.linspace(0, 1, fondu); w[-fondu:] *= np.linspace(1, 0, fondu)
            morceaux += [w, np.zeros(int(sr * 0.14), dtype=np.float32)]
            print(f"  bloc {i + 1} gardé ({time.time() - t0:.0f} s)", flush=True)
        sf.write(str(sortie) + ".brut.wav", np.concatenate(morceaux), sr)
        resserrer(str(sortie) + ".brut.wav", sortie)
        Path(str(sortie) + ".brut.wav").unlink()
        return
    for i, ph in enumerate(phrases(texte)):
        torch.manual_seed(7 + i + int(os.environ.get("SQUABOT_VOX_GRAINE", 0)))
        style = emotion(ph, registre)
        if ref:
            w = m.generate(text=f"({style}){ph}", reference_wav_path=ref, cfg_value=2.0, inference_timesteps=10)
        else:
            w = m.generate(text=f"({desc}, {style}){ph}", cfg_value=2.0, inference_timesteps=10)
            REFS.mkdir(parents=True, exist_ok=True)
            sf.write("/tmp/ref24.wav", w, sr)
            import subprocess
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", "/tmp/ref24.wav", "-ac", "1", "-ar", "16000",
                            str(REFS / f"{profil}.wav")], check=True)
            ref = str(REFS / f"{profil}.wav")
        morceaux += [np.asarray(w, dtype=np.float32), np.zeros(int(sr * 0.1), dtype=np.float32)]
        print(f"  phrase {i + 1} ({time.time() - t0:.0f} s)", flush=True)
    sf.write(str(sortie) + ".brut.wav", np.concatenate(morceaux), sr)
    resserrer(str(sortie) + ".brut.wav", sortie)
    Path(str(sortie) + ".brut.wav").unlink()


FEMMES = ["Kore", "Aoede", "Leda", "Zephyr", "Despina", "Callirrhoe", "Autonoe", "Erinome", "Laomedeia", "Vindemiatrix",
          "Achernar", "Gacrux", "Pulcherrima", "Sulafat"]


def dossiers_refs():
    """Références figées (usine) + références enregistrées automatiquement à chaque voix Gemini réussie (données)."""
    d = [REFS]
    if os.environ.get("SQUABOT_DONNEES"): d.append(Path(os.environ["SQUABOT_DONNEES"]).resolve() / "data" / "voix-references")
    return d


def ref_gemini(voix):
    """(wav, texte exact ou None) de la voix Gemini enregistrée, ou None si elle n'a jamais été enregistrée."""
    for d in dossiers_refs():
        f = d / f"gemini-{voix}.wav"
        if f.exists():
            t = f.with_suffix(".txt")
            return f, (t.read_text().strip() if t.exists() else None)
    return None


def timbre(voix):
    """Référence du timbre : la voix Gemini enregistrée, sinon une voix du même genre (jamais un homme pour une femme)."""
    r = ref_gemini(voix)
    if r: return r[0]
    if voix in FEMMES:
        dispo = [REFS / f"{n}.wav" for n in ("femme-chaleureuse", "jeune-femme-fun", "femme-naturelle") if (REFS / f"{n}.wav").exists()]
        if dispo: return dispo[FEMMES.index(voix) % len(dispo)]
    return REFS / "gemini-Charon.wav"


def repliques(fichier_json, dossier):
    """05/12 (leçon dialogue-secours-expressif) : secours du dialogue drama quand Gemini est à court. Chaque réplique
    est jouée sur le timbre Gemini du personnage (voix/references/gemini-<Voix>.wav) avec son émotion (« ton ») ;
    réécoutée, 2e tirage si des mots manquent. Entrée : [{"texte", "voix", "ton"}] → dossier/r<i>.wav"""
    import json, torch
    from voxcpm import VoxCPM
    lignes = json.loads(Path(fichier_json).read_text())
    m = VoxCPM.from_pretrained("openbmb/VoxCPM2", load_denoiser=False, optimize=False, device=os.environ.get("SQUABOT_VOX_DEVICE", "cpu"))
    sr = m.tts_model.sample_rate; juge = Juge(); Path(dossier).mkdir(parents=True, exist_ok=True)
    for i, l in enumerate(lignes):
        if l.get("garder"): continue                         # 2e passage : seules les répliques au mauvais timbre
        g = ref_gemini(l.get("voix") or "Charon")
        ref = str(g[0] if g else timbre(l.get("voix") or "Charon")); prompt = g[1] if g else None
        style = "expressive French cartoon voice actor, big emotions" + (f", {l['ton']}" if l.get("ton") else "")
        meilleur = None
        for essai in range(2):
            torch.manual_seed(11 + i + 100 * essai + int(l.get("graine") or 0))
            # 06/12 (créateur : « toujours la même voix ») : clonage complet (la voix CONTINUE l'enregistrement Gemini du
            # perso) dès que son texte exact est connu : timbre fidèle ; le ton écrit ne sert que sans enregistrement
            if prompt:
                w = m.generate(text=l["texte"], prompt_wav_path=ref, prompt_text=prompt, reference_wav_path=ref,
                               cfg_value=2.0, inference_timesteps=12)
            else:
                w = m.generate(text=f"({style}){l['texte']}", reference_wav_path=ref, cfg_value=2.0, inference_timesteps=12)
            w = np.asarray(w, dtype=np.float32)
            note, manque = juge.noter(w, sr, l["texte"])
            if note is None: meilleur = (None, w); break          # pas de transcription : non vérifié
            if meilleur is None or note > meilleur[0]: meilleur = (note, w)
            if note >= 0.9: break
        print(f"  réplique {i + 1} : " + ("non vérifiée (transcription indisponible)" if meilleur[0] is None
                                          else f"{meilleur[0]:.0%} des mots entendus"), flush=True)
        sf.write(str(Path(dossier) / f"r{i}.wav"), meilleur[1], sr)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "repliques": repliques(a[1], a[2]); sys.exit(0)
    generer(Path(a[0]).read_text(), a[1], a[2], a[3] if len(a) > 3 else "jeune")
