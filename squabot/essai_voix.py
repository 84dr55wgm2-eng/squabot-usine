"""Comparatif de moteurs de voix sur un même texte au ton jeune. Écrit voix/essais/<moteur>-<n>.mp3.
    python -m squabot.essai_voix voxcpm|supertonic|gemini|edge"""
import base64, json, os, subprocess, sys, time, urllib.request, wave
from pathlib import Path

SORTIE = Path(__file__).resolve().parent.parent / "voix" / "essais"
TEXTE = ("Attends… tu savais qu'un simple bug a failli détruire l'un des jeux les plus vendus de l'histoire ? "
         "Franchement, c'est complètement dingue. Les développeurs avaient quarante-huit heures pour tout sauver. "
         "Et le pire ? Personne ne l'a jamais remarqué.")
TEXTE2 = ("Dans GTA 6, les météos changent tout. Brouillard, orage, ouragan : il y en a sept. "
          "Et la dernière ? Franchement, personne ne l'avait vue venir. Regarde bien jusqu'à la fin.")
VOXCPM = {
    "jeune-homme-energique": "A young French man in his twenties, energetic, fun and very expressive, fast lively pace, like a popular French YouTuber",
    "jeune-femme-fun": "A young French woman in her twenties, playful, bright and lively voice, telling a crazy story to a friend with a smile",
    "jeune-homme-pose": "A young French man, calm deep warm voice, intriguing storyteller, relaxed pace",
    "quebecois-jeune": "A young man from Quebec with a Quebec French accent, casual, funny and energetic",
}


def mp3(wav, nom):
    SORTIE.mkdir(parents=True, exist_ok=True)
    out = SORTIE / f"{nom}.mp3"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-ac", "1", "-b:a", "64k", str(out)], check=True)
    print("écrit", out, flush=True)


def vox_phrases(m, texte, desc, ref=None, registre="jeune"):
    """Phrase par phrase, avec une émotion par phrase (le ton ne retombe pas). Sans référence, la 1re phrase
    créée sert de référence aux suivantes : le timbre reste le même."""
    import numpy as np, soundfile as sf, torch
    from .oral import phrases, emotion
    sr = m.tts_model.sample_rate; morceaux = []
    for i, ph in enumerate(phrases(texte)):
        torch.manual_seed(7 + i)
        style = emotion(ph, registre)
        if ref:
            w = m.generate(text=f"({style}){ph}", reference_wav_path=ref, cfg_value=2.0, inference_timesteps=10)
        else:
            w = m.generate(text=f"({desc}, {style}){ph}", cfg_value=2.0, inference_timesteps=10)
            sf.write("/tmp/ref.wav", w, sr); ref = "/tmp/ref.wav"
        morceaux += [w, np.zeros(int(sr * 0.12), dtype=w.dtype)]
    return np.concatenate(morceaux), sr


V2 = {
    "homme-energique-v2": (None, "voix/essais/voxcpm-jeune-homme-energique.mp3"),
    "femme-chaleureuse": ("A young French woman in her twenties, medium-low pitch, warm and slightly husky voice, playful, natural conversational French", None),
    "femme-complice": ("A young French woman, low-medium pitch, confident and fun, casually telling a crazy story to close friends", None),
}


def voxcpm2():
    import soundfile as sf, subprocess, time
    from voxcpm import VoxCPM
    from .oral import a_dire
    m = VoxCPM.from_pretrained("openbmb/VoxCPM2", load_denoiser=False, optimize=False, device="cpu")
    texte = a_dire(TEXTE, "fr", "jeune")
    print("texte dit :", texte, flush=True)
    for nom, (desc, ref) in V2.items():
        t0 = time.time()
        if ref:
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", ref, "-ac", "1", "-ar", "16000", "/tmp/ref0.wav"], check=True); ref = "/tmp/ref0.wav"
        wav, sr = vox_phrases(m, texte, desc, ref)
        from .oral import resserrer
        sf.write("/tmp/v0.wav", wav, sr); resserrer("/tmp/v0.wav", "/tmp/v.wav"); mp3("/tmp/v.wav", f"voxcpm2-{nom}")
        print(f"  {nom} : {time.time() - t0:.0f} s de calcul pour {len(wav) / sr:.1f} s d'audio", flush=True)


def voxcpm():
    import soundfile as sf
    from voxcpm import VoxCPM
    m = VoxCPM.from_pretrained("openbmb/VoxCPM2", load_denoiser=False, optimize=False, device="cpu")
    for nom, desc in VOXCPM.items():
        t0 = time.time()
        import torch; torch.manual_seed(7)
        wav = m.generate(text=f"({desc}){TEXTE}", cfg_value=2.0, inference_timesteps=10)
        sf.write("/tmp/v.wav", wav, m.tts_model.sample_rate); mp3("/tmp/v.wav", f"voxcpm-{nom}")
        print(f"  {nom} : {time.time() - t0:.0f} s de calcul pour {len(wav) / m.tts_model.sample_rate:.1f} s d'audio", flush=True)


def supertonic():
    import soundfile as sf
    from supertonic import TTS
    tts = TTS(auto_download=True)
    for v in ("M1", "M2", "M3", "M4", "M5", "F1", "F2", "F3", "F4", "F5"):
        try:
            wav, _ = tts.synthesize(TEXTE, lang="fr", voice_style=tts.get_voice_style(voice_name=v))
            import numpy as np
            sf.write("/tmp/s.wav", np.asarray(wav).squeeze(), tts.sample_rate if hasattr(tts, "sample_rate") else 44100)
            mp3("/tmp/s.wav", f"supertonic-{v}")
        except Exception as e:
            print("échec", v, e, flush=True)


GEMINI_VOIX = {"Puck": "énergique", "Fenrir": "excité", "Leda": "jeune", "Zephyr": "lumineuse", "Aoede": "légère", "Charon": "posé"}
GEMINI_MODELES = ["gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts", "gemini-2.5-flash-tts"]


def gemini():
    cle = os.environ["GEMINI_API_KEY"]
    for voix in GEMINI_VOIX:
        corps = {"contents": [{"parts": [{"text": "Dis ce texte en français de France, comme un jeune YouTubeur de 25 ans qui raconte "
                                                   "une anecdote folle à ses potes : énergique, fun, rythmé, naturel, avec le sourire : " + TEXTE}]}],
                 "generationConfig": {"responseModalities": ["AUDIO"],
                                      "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voix}}}}}
        for modele in GEMINI_MODELES:
            req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{modele}:generateContent",
                                         json.dumps(corps).encode(), {"Content-Type": "application/json", "x-goog-api-key": cle})
            try:
                with urllib.request.urlopen(req, timeout=120) as r: d = json.load(r)
            except urllib.error.HTTPError as e:
                print(modele, voix, e.code, e.read()[:200], flush=True); continue
            pcm = base64.b64decode(d["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
            with wave.open("/tmp/g.wav", "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(pcm)
            mp3("/tmp/g.wav", f"gemini-{voix}"); print("  modèle", modele, flush=True)
            break
        time.sleep(7)


# 04/12 (créateur) : voix d'HOMME partout, une voix fixe par chaîne, énergique et rapide (Shorts sportifs, WTF).
ENERGIE = ("Lis ce texte en français de France avec une voix GRAVE d'homme adulte de 30 à 35 ans, posée et assurée, "
           "comme un commentateur de Shorts captivant : rythme vif mais sans précipitation, énergie qui monte sur les "
           "moments forts, aucun temps mort, jamais endormi ni récité, jamais aigu ni enfantin")
TEXTE_SPORT = ("Elle part dernière. Sept ans, des rollers aux pieds, et tout le groupe devant elle. "
               "Et là, dernier virage : elle prend l'intérieur. Une, deux, trois… elle les double TOUTES. "
               "Remontada totale. Franchement, elle a quel âge déjà ?")


def hommes():
    import sys; sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from squabot.voix import synthese_gemini
    for voix in ("Sadaltager", "Schedar", "Algieba", "Umbriel", "Zubenelgenubi", "Achird"):   # même style que Charon / Rasalgethi (créateur)
        try:
            synthese_gemini(TEXTE_SPORT, "/tmp/h.wav", voix, ENERGIE)
            ref = SORTIE.parent / "references" / f"gemini-{voix}"     # timbre de secours : VoxCPM2 clone cette voix
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", "/tmp/h.wav", "-ar", "16000", "-ac", "1", f"{ref}.wav"], check=True)
            Path(f"{ref}.txt").write_text(TEXTE_SPORT)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", "/tmp/h.wav", "-filter:a", "atempo=1.04", "/tmp/h2.wav"], check=True)
            mp3("/tmp/h2.wav", f"homme-{voix}")
        except Exception as e: print(voix, e, flush=True)
        time.sleep(7)


def gamer():
    """08/12 : nouveau casting Glitch2fou (créateur : l'original Sadachbia « pas fou ») — ton gamer énergique."""
    import sys; sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from squabot.voix import synthese_gemini
    for voix in ("Fenrir", "Charon", "Iapetus", "Enceladus", "Rasalgethi", "Algenib", "Zubenelgenubi"):
        try:
            synthese_gemini(TEXTE, "/tmp/g.wav", voix, ENERGIE + " Ton de gamer passionné, complice, un peu moqueur.")
            mp3("/tmp/g.wav", f"glitch-{voix}")
        except Exception as e: print(voix, e, flush=True)
        time.sleep(7)


def references():
    """06/12 (leçon toujours-la-meme-voix) : enregistre une fois chaque voix Gemini des dramas qui n'a pas encore de
    référence (voix de femmes surtout) : le secours VoxCPM2 la clonera à l'identique."""
    import sys; sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from squabot.voix import synthese_gemini
    from squabot.drama import VOIX_HOMMES, VOIX_FEMMES
    texte = ("Attends, tu ne vas jamais croire ce qui vient de se passer. Il est entré, il a tout renversé, "
             "et franchement, personne n'a rien vu venir. Alors maintenant, tu m'écoutes bien.")
    for voix in VOIX_FEMMES + VOIX_HOMMES:
        ref = SORTIE.parent / "references" / f"gemini-{voix}"
        if Path(f"{ref}.wav").exists(): continue
        try:
            synthese_gemini(texte, "/tmp/r.wav", voix, "Joue ce texte en français de France comme une comédienne ou un comédien "
                            "de doublage : naturel, vivant, émotion vraie")
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", "/tmp/r.wav", "-ar", "16000", "-ac", "1", f"{ref}.wav"], check=True)
            Path(f"{ref}.txt").write_text(texte); print("référence", voix, flush=True)
        except Exception as e: print(voix, str(e)[:150], flush=True)
        time.sleep(22)


def edge():
    import asyncio, edge_tts
    for v in ("fr-FR-RemyMultilingualNeural", "fr-FR-VivienneMultilingualNeural", "fr-FR-HenriNeural", "fr-FR-DeniseNeural",
              "fr-FR-EloiseNeural", "fr-CA-AntoineNeural", "fr-CA-JeanNeural", "fr-CA-SylvieNeural"):
        try:
            asyncio.run(edge_tts.Communicate(TEXTE2, v, rate="+6%").save("/tmp/e.mp3"))
            mp3("/tmp/e.mp3", "edge2-" + v[3:].replace("MultilingualNeural", "").replace("Neural", ""))
        except Exception as e: print("échec", v, e, flush=True)


def voxcpm2_final():
    """La chaîne réelle : texte « à dire » (sigles, nombres) puis VoxCPM2 par blocs sur les voix validées."""
    from .oral import a_dire
    from . import vox
    t = a_dire("Pas de pluie dans ton GTA 6 ? T'es pas le seul.\nNormalement, le ciel change tout : brouillard, forte pluie, mer agitée.\n"
               "Puis les éclairs, l'orage, et même l'ouragan.\nL'astuce qui tourne : PS5 en mode sans échec, et on reconstruit la base de données.\n"
               "Abonne-toi pour les prochaines astuces GTA 6, et dis-moi en commentaire si t'as la pluie chez toi.", "fr", "jeune")
    print("texte dit :", t, flush=True)
    for profil in ("homme-naturel", "femme-naturelle"):
        vox.generer(t, "/tmp/vf.wav", profil); mp3("/tmp/vf.wav", f"v2-{profil}")


def cloudflare():
    """MeloTTS français, gratuit via Cloudflare Workers AI (même clé que les dessins)."""
    import re
    compte = os.environ["CLOUDFLARE_ACCOUNT_ID"].strip(); jeton = os.environ["CLOUDFLARE_API_TOKEN"].strip()
    m = re.search(r"Bearer\s+([A-Za-z0-9_.\-]+)", jeton); jeton = m.group(1) if m else jeton
    req = urllib.request.Request(f"https://api.cloudflare.com/client/v4/accounts/{compte}/ai/run/@cf/myshell-ai/melotts",
                                 json.dumps({"prompt": TEXTE2, "lang": "fr"}).encode(),
                                 {"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r: d = json.load(r)
    open("/tmp/c.mp3", "wb").write(base64.b64decode(d["result"]["audio"])); mp3("/tmp/c.mp3", "cloudflare-melotts")


def kokoro():
    import soundfile as sf
    from kokoro import KPipeline
    p = KPipeline(lang_code="f")
    import numpy as np
    for v in ("ff_siwis",):
        w = np.concatenate([a for _, _, a in p(TEXTE2, voice=v, speed=1.05)])
        sf.write("/tmp/k.wav", w, 24000); mp3("/tmp/k.wav", f"kokoro-{v}")


def chatterbox():
    import torchaudio
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS
    m = ChatterboxMultilingualTTS.from_pretrained(device="cpu")
    for nom, ex in (("neutre", 0.5), ("expressif", 0.8)):
        w = m.generate(TEXTE2, language_id="fr", exaggeration=ex, cfg_weight=0.5)
        torchaudio.save("/tmp/cb.wav", w, m.sr); mp3("/tmp/cb.wav", f"chatterbox-{nom}")


def voxcpm2_bloc():
    """VoxCPM2 sur le texte entier d'un coup (l'intonation suit la phrase, au lieu de phrase par phrase)."""
    import soundfile as sf, torch
    from voxcpm import VoxCPM
    m = VoxCPM.from_pretrained("openbmb/VoxCPM2", load_denoiser=False, optimize=False, device="cpu")
    for nom, desc in (("homme", "A young French man in his twenties, natural relaxed conversational tone, medium-low pitch, telling something to a friend"),
                      ("femme", "A young French woman in her twenties, medium-low pitch, warm natural conversational tone, telling something to a friend")):
        torch.manual_seed(7)
        w = m.generate(text=f"({desc}){TEXTE2}", cfg_value=2.0, inference_timesteps=12)
        sf.write("/tmp/vb.wav", w, m.tts_model.sample_rate); mp3("/tmp/vb.wav", f"voxcpm2-bloc-{nom}")


def drama():
    """05/12 : secours expressif du dialogue drama (VoxCPM2 par perso + ton) comparé à l'ancien secours Edge."""
    import asyncio, tempfile, edge_tts
    from .vox import repliques
    d = [("JUGE", "Quarante ans de loyer impayés ? Tu paieras en jus !", "en hurlant, solennel", "Charon", "fr-FR-HenriNeural"),
         ("ANANAS", "En jus ?! Je suis un ananas, pas une boisson !", "paniqué", "Fenrir", "fr-FR-RemyMultilingualNeural"),
         ("PATATE", "Un verre par jour, mon grand. Pendant quarante ans.", "calme et malicieux", "Algenib", "fr-FR-HenriNeural"),
         ("AVOCATE", "Bar à jus d'Ananas, ouvert ! Pressé à froid ce matin !", "enjouée, en criant", "Kore", "fr-FR-VivienneMultilingualNeural"),
         ("ANANAS", "Doucement avec la presse ! C'est ma couronne, ça !", "en râlant", "Fenrir", "fr-FR-RemyMultilingualNeural")]
    tmp = Path(tempfile.mkdtemp())
    (tmp / "r.json").write_text(json.dumps([{"texte": t, "voix": g, "ton": ton} for _, t, ton, g, _ in d], ensure_ascii=False))
    repliques(tmp / "r.json", tmp / "vox")
    for k, (_, t, _, _, e) in enumerate(d):
        asyncio.run(edge_tts.Communicate(t, e).save(str(tmp / f"e{k}.mp3")))
    for nom, fichiers in (("drama-secours-voxcpm", [tmp / "vox" / f"r{k}.wav" for k in range(len(d))]),
                          ("drama-secours-edge-ancien", [tmp / f"e{k}.mp3" for k in range(len(d))])):
        liste = tmp / f"{nom}.txt"; norm = []
        for k, f in enumerate(fichiers):
            q = tmp / f"{nom}{k}.wav"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(f), "-af", "apad=pad_dur=0.3", "-ar", "24000", "-ac", "1", str(q)], check=True)
            norm.append(q)
        liste.write_text("".join(f"file '{q}'\n" for q in norm))
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(liste), str(tmp / f"{nom}.wav")], check=True)
        mp3(tmp / f"{nom}.wav", nom)


if __name__ == "__main__":
    if sys.argv[1] == "drama": drama(); sys.exit(0)
    if sys.argv[1] == "references": references(); sys.exit(0)
    {"voxcpm": voxcpm, "voxcpm2": voxcpm2, "supertonic": supertonic, "gemini": gemini, "hommes": hommes, "gamer": gamer, "edge": edge,
     "cloudflare": cloudflare, "kokoro": kokoro, "chatterbox": chatterbox, "voxcpm2-bloc": voxcpm2_bloc, "voxcpm2-final": voxcpm2_final}[sys.argv[1]]()
