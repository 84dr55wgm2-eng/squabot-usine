"""Vérifie (essai 3) la clé payante GEMINI_CLE_PRO (créateur, 07/12 : abonnement Google AI Pro + crédits Cloud).
N'affiche jamais la clé. Écrit le résultat dans les données privées : data/analyse/gemini_pro.json + un court essai de voix."""
import base64, json, os, sys, time, urllib.request, urllib.error, wave
from pathlib import Path

CLE = (os.environ.get("GEMINI_CLE_PRO") or "").strip()
DON = Path(os.environ.get("SQUABOT_DONNEES", "donnees"))
BASE = "https://generativelanguage.googleapis.com/v1beta"


def appel(chemin, corps=None):
    req = urllib.request.Request(f"{BASE}/{chemin}", json.dumps(corps).encode() if corps else None,
                                 {"Content-Type": "application/json", "x-goog-api-key": CLE})
    try:
        with urllib.request.urlopen(req, timeout=180) as r: return 200, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:500]
    except Exception as e:
        return 0, str(e)[:300]


res = {"date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "cle_presente": bool(CLE)}
if CLE:
    code, d = appel("models?pageSize=200")
    res["modeles"] = {"code": code, "nb": len(d.get("models", [])) if code == 200 else 0,
                      "pro_tts": sorted(m["name"] for m in d.get("models", []) if "tts" in m["name"]) if code == 200 else d}
    code, d = appel("models/gemini-3-flash-preview:generateContent",
                    {"contents": [{"parts": [{"text": "Réponds seulement : OK"}]}]})
    res["texte"] = {"code": code, "reponse": d["candidates"][0]["content"]["parts"][0]["text"][:40] if code == 200 else d}
    # Casting (créateur, 07/12 : « ça fait pas humain, pas français de France, on dirait un Québécois ») :
    # vrai script de la chaîne, accent de France imposé, 10 voix à écouter.
    consigne = ("Lis ce texte comme un jeune Parisien de 25 ans qui raconte un truc dingue à un pote, en vidéo. "
                "Accent de France métropolitaine, parisien, surtout pas québécois ni canadien. Français oral et naturel, "
                "débit rapide, énergie, petites respirations, sourire dans la voix, aucune emphase de publicité. "
                "La toute première phrase est l'accroche : attaque-la fort, avec une vraie surprise dans la voix, "
                "comme si tu n'en revenais pas, pour qu'on ait envie d'écouter la suite. Puis garde l'énergie jusqu'au bout :\n\n")
    texte = ("Il lui reste combien de buts avant mille ? Cristiano Ronaldo vient de marquer le neuf cent quatre-vingt-huitième. "
             "Vendredi soir, à Riyad, tout le stade d'Al-Nassr explose. En face, Al-Qadsiah, qui les avait battus cinq fois "
             "de suite en championnat. Ronaldo, lui, se marre avec ses coéquipiers.")
    # Tour 2 (créateur, 07/12) : Puck, Fenrir, Orus retenus ; accroche trop molle → consigne d'attaque, et modèle 3.8.
    for voix, modele in [(v, m) for v in ("Puck", "Fenrir", "Orus") for m in ("gemini-2.5-pro-preview-tts", "gemini-3.8-flash-tts")]:
        code, d = appel(f"models/{modele}:generateContent", {
            "contents": [{"parts": [{"text": consigne + texte}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"languageCode": "fr-FR",
                                                  "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voix}}}}})
        ok = code == 200 and any(p.get("inlineData") for p in d["candidates"][0]["content"]["parts"])
        res[f"voix_{voix}_{modele}"] = {"code": code, "ok": ok, "detail": None if ok else (d if code != 200 else "pas d'audio")}
        if ok:
            pcm = base64.b64decode(next(p["inlineData"]["data"] for p in d["candidates"][0]["content"]["parts"] if p.get("inlineData")))
            f = DON / "voix" / "essais" / "casting-gemini-2" / f"{voix}-{modele}.wav"
            f.parent.mkdir(parents=True, exist_ok=True)
            with wave.open(str(f), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(pcm)
            res[f"voix_{voix}_{modele}"]["secondes"] = round(len(pcm) / 48000, 1)
# Résumé lisible dans les annotations GitHub (sans la clé).
for k, v in res.items():
    if isinstance(v, dict):
        court = {a: (str(b)[:160] if a in ("detail", "reponse") else b) for a, b in v.items() if a != "pro_tts"}
        print(f"::notice title={k}::{json.dumps(court, ensure_ascii=False)}")
    else:
        print(f"::notice title={k}::{v}")
(DON / "data" / "analyse").mkdir(parents=True, exist_ok=True)
(DON / "data" / "analyse" / "gemini_pro.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
print(json.dumps({k: (v if k != "modeles" else {"code": v["code"], "nb": v["nb"]}) for k, v in res.items()}, ensure_ascii=False, indent=1))
sys.exit(0 if any(v.get("ok") for k, v in res.items() if k.startswith("voix_")) else 1)
