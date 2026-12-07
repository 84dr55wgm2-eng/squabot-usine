"""07/12 (créateur : « les musiques sont guez ») : essai de Lyria (musique originale, sans droits d'auteur) pour chaque chaîne.
Écrit essais/lyria/<chaine>.<ext> ; Gemini écoute ensuite chaque morceau et le note (ambiance, énergie, qualité)."""
import base64, json, os, sys, urllib.request
from pathlib import Path

PROMPTS = {
    "frigodrama": "Playful, bouncy instrumental for a funny food video: pizzicato, light percussion, ukulele, quirky hits, 110 bpm, no vocals, loopable, stays in the background under speech.",
    "story2fou": "Energetic modern sports highlight instrumental: punchy drums, deep 808 bass, stadium energy, rising tension, 140 bpm trap-phonk feel, no vocals, loopable, leaves room for a voice-over.",
    "glitch2fou": "Gaming montage instrumental: glitchy synth arps, chiptune touches, hard-hitting electronic drums, 128 bpm, no vocals, loopable, background under speech.",
    "wtfclub": "Comedic meme-style instrumental for absurd viral clips: bouncy bass, cartoonish synths, light funk groove, 115 bpm, no vocals, loopable, background under speech.",
}
sortie = Path("essais/lyria"); sortie.mkdir(parents=True, exist_ok=True)
cles = [c for c in ((os.environ.get("GEMINI_API_KEY") or "").strip(), (os.environ.get("GEMINI_CLE_PRO") or "").strip()) if c]
modeles = (os.environ.get("LYRIA_MODELES") or "lyria-3-clip-preview,lyria-3.5,lyria-3-pro-preview").split(",")


def appel(cle, modele, corps):
    req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{modele}:generateContent",
                                 data=json.dumps(corps).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": cle})
    return json.load(urllib.request.urlopen(req, timeout=300))


for chaine, prompt in PROMPTS.items():
    fait = False
    for modele in modeles:
        for i, cle in enumerate(cles):
            try:
                d = appel(cle, modele, {"contents": [{"parts": [{"text": prompt}]}]})
                parts = d["candidates"][0]["content"]["parts"]
                for p in parts:
                    b = p.get("inlineData") or p.get("inline_data")
                    if b:
                        ext = {"audio/mpeg": "mp3", "audio/wav": "wav", "audio/x-wav": "wav", "audio/ogg": "ogg"}.get(b.get("mimeType") or b.get("mime_type"), "bin")
                        f = sortie / f"{chaine}-{modele}.{ext}"
                        f.write_bytes(base64.b64decode(b["data"]))
                        print(f"::notice title=Lyria {chaine}::{modele} ({'payante' if i else 'gratuite'}) → {f} {f.stat().st_size // 1024} Ko, {b.get('mimeType') or b.get('mime_type')} ; usage {d.get('usageMetadata')}")
                        fait = True
                    elif p.get("text"): print(f"  texte {modele} : {p['text'][:200]}")
                if fait: break
            except Exception as e:
                msg = getattr(e, "read", lambda: b"")()[:300]
                print(f"::warning title=Lyria {chaine}::{modele} ({'payante' if i else 'gratuite'}) : {msg!r} {str(e)[:80]}")
        if fait: break
