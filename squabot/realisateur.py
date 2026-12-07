"""07/12 (créateur : « Gemini peut pas aider à la création pour éviter les essais ratés ? il nous manque des effets,
des sound effects et du montage 2026 ») : avant le rendu, Gemini lit le script et ses plans avec la bible de montage
de la chaîne (montage_viral.py) et le catalogue de 320 bruitages (sons/kit, CC0), puis pose les bruitages sur leurs
mots, les zooms des moments forts, et signale les plans dont l'image ne colle pas à la voix."""
import json, os, re, urllib.request
from . import config, recette, son

MODELES = ("gemini-4-carbon", "gemini-3.8-flash", "gemini-4-neon")
MAX_BRUITS = 10


def catalogue():
    """Une ligne par son : id, catégorie, à quoi il sert (court) — ce que Gemini choisit."""
    l = []
    for i, k in son.kit().items():
        usage = "; ".join(k.get("use_for") or [])[:110]
        evite = " [pas sur la voix]" if any(str(a).lower().startswith("on top of speech") for a in k.get("avoid_for") or []) else ""
        l.append(f"{i} ({k.get('category')}) : {usage}{evite}")
    return "\n".join(l)


def invite(v):
    from . import montage_viral
    bible = montage_viral.pour(v.get("compte"))
    plans = "\n".join(f"plan {i} — commence sur « {p.get('a', '')} » — visuels : "
                      + "; ".join(str(w.get("description") or w.get("recherche") or w.get("x") or w)[:120] for w in (p.get("visuels") or [])[:3])
                      for i, p in enumerate(v.get("plans") or []))
    return (recette.texte("realisateur.CONSIGNE") + f"\n\nBIBLE DE MONTAGE DE LA CHAÎNE :\n{json.dumps(bible, ensure_ascii=False)[:3000] or 'pas encore'}"
            f"\n\nTITRE : {v.get('titre')}\nSCRIPT :\n{v.get('script', '')}\n\nPLANS :\n{plans}\n\nCATALOGUE DES BRUITAGES :\n{catalogue()}")


def demander(texte, envoyer=None):
    corps = {"contents": [{"parts": [{"text": texte}]}],
             "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3, "maxOutputTokens": 4000}}
    cles = [c for c in ((os.environ.get("GEMINI_API_KEY") or "").strip(), (os.environ.get("GEMINI_CLE_PRO") or "").strip()) if c]
    for m in MODELES:
        for cle in cles:
            try:
                d = (envoyer or _envoyer)(cle, m, corps)
                t = "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"])
                return json.loads(t[t.find("{"): t.rfind("}") + 1])
            except Exception as e:
                print(f"  réalisateur {m} : {getattr(e, 'read', lambda: b'')()[:160]!r} {str(e)[:60]}", flush=True)
    return None


def _envoyer(cle, modele, corps):
    req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{modele}:generateContent",
                                 data=json.dumps(corps).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": cle})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.load(r)


def appliquer(v, d):
    """Pose les choix valides dans les plans (bruit / zoom) ; renvoie le résumé. Ce que le rédacteur a déjà posé est gardé."""
    if not isinstance(d, dict): return {}
    plans, cat, script = v.get("plans") or [], son.kit(), (v.get("script") or "").lower()
    poses, zooms = [], []
    for b in d.get("bruits") or []:
        try: i = int(b["plan"])
        except Exception: continue
        if not (0 <= i < len(plans)) or b.get("son") not in cat or len(poses) >= MAX_BRUITS: continue
        a = str(b.get("a") or "").strip()
        if not a or a.lower() not in script: continue          # le mot doit exister dans le script
        p = plans[i]
        ex = [p["bruit"]] if isinstance(p.get("bruit"), dict) else list(p.get("bruit") or [])
        if any(isinstance(x, dict) and x.get("a") == a for x in ex): continue
        ex.append({"son": b["son"], "a": a, "gain": 0.5, "par": "realisateur"}); p["bruit"] = ex
        poses.append(f"{a} → {b['son']}")
    precedent = -9
    for z in sorted(d.get("zooms") or [], key=lambda z: int(z.get("plan", -1)) if str(z.get("plan", "")).lstrip("-").isdigit() else -1):
        try: i, f = int(z["plan"]), max(1.0, min(1.3, float(z["zoom"])))
        except Exception: continue
        if not (0 <= i < len(plans)) or i == precedent + 1 or f <= 1.0: continue
        for w in plans[i].get("visuels") or []:
            if isinstance(w, dict) and not w.get("zoom"): w["zoom"] = round(f, 2)
        zooms.append(f"plan {i} ×{f:.2f}"); precedent = i
    alertes = [f"plan {a.get('plan')} : {str(a.get('quoi'))[:160]}" for a in d.get("alertes") or [] if isinstance(a, dict)][:5]
    v["realisateur"] = {"bruits": poses, "zooms": zooms, "alertes": alertes}
    return v["realisateur"]


def realiser(v, envoyer=None):
    if v.get("realisateur") or not v.get("plans") or not son.kit(): return v.get("realisateur")
    d = demander(invite(v), envoyer)
    r = appliquer(v, d) if d else None
    if r: print(f"  réalisateur : {len(r['bruits'])} bruitages, {len(r['zooms'])} zooms, {len(r['alertes'])} alertes", flush=True)
    return r
