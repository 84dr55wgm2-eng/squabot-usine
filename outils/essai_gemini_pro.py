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
    # Vérification de la vraie chaîne de fabrication (07/12) : synthese_auto avec le réglage de chaque compte.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    os.environ.setdefault("SQUABOT_DONNEES", str(DON))
    from squabot import config, voix
    texte = ("Il lui reste combien de buts avant mille ? Cristiano Ronaldo vient de marquer le neuf cent quatre-vingt-huitième. "
             "Vendredi soir, à Riyad, tout le stade d'Al-Nassr explose.")
    for compte in ("story2fou", "glitch2fou", "wtfclub"):
        c = config.compte(compte)
        voix.MODELE_PRO["nom"] = c["voix"].get("modele_gemini")
        f = DON / "voix" / "essais" / "chaines" / f"{compte}.wav"
        f.parent.mkdir(parents=True, exist_ok=True)
        try:
            duree, moteur = voix.synthese_auto(texte, str(f), c["voix"], c.get("langue", "fr"), c.get("registre", "jeune"), c.get("accent"))
            mots = voix.calage(str(f), texte)
            res[f"voix_{compte}"] = {"ok": True, "secondes": round(duree, 1), "moteur": moteur,
                                     "consigne_lue": voix.consigne_lue(texte, c["voix"].get("consigne", "")),
                                     "entendu": " ".join(voix.ENTENDU)[:200]}
        except Exception as e:
            res[f"voix_{compte}"] = {"ok": False, "detail": str(e)[:300]}
# Résumé lisible dans les annotations GitHub (sans la clé).
for k, v in res.items():
    if isinstance(v, dict):
        court = {a: (str(b)[:220] if a in ("detail", "reponse", "entendu") else b) for a, b in v.items() if a != "pro_tts"}
        print(f"::notice title={k}::{json.dumps(court, ensure_ascii=False)}")
    else:
        print(f"::notice title={k}::{v}")
(DON / "data" / "analyse").mkdir(parents=True, exist_ok=True)
(DON / "data" / "analyse" / "gemini_pro.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
print(json.dumps({k: (v if k != "modeles" else {"code": v["code"], "nb": v["nb"]}) for k, v in res.items()}, ensure_ascii=False, indent=1))
sys.exit(0 if any(v.get("ok") for k, v in res.items() if k.startswith("voix_")) else 1)
