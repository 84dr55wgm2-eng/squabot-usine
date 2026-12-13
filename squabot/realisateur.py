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
    ret = ""
    if v.get("retouches_monteur"):
        ret = ("\n\nRETOUCHES DEMANDÉES PAR LE MONTEUR après avoir regardé et écouté la 1re version (applique celles qui passent "
               "par des bruitages et des zooms, avec les plans et les mots qui tombent à ces secondes) :\n"
               + "\n".join(f"- {m.get('ou')} {m.get('action')} : {m.get('quoi')}" for m in v["retouches_monteur"]))
    try:                                   # 07/12 (leçon entraineur-directives) : directives de montage de la chaîne
        from . import entraineur
        dr = entraineur.pour(v.get("compte"), "montage")
        if dr: ret += "\n\n" + dr
    except Exception: pass
    return (recette.texte("realisateur.CONSIGNE") + ret + f"\n\nBIBLE DE MONTAGE DE LA CHAÎNE :\n{json.dumps(bible, ensure_ascii=False)[:3000] or 'pas encore'}"
            f"\n\nTITRE : {v.get('titre')}\nSCRIPT :\n{v.get('script', '')}\n\nPLANS :\n{plans}\n\nCATALOGUE DES BRUITAGES :\n{catalogue()}")


def demander(texte, envoyer=None):
    corps = {"contents": [{"parts": [{"text": texte}]}],
             "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3, "maxOutputTokens": 4000,
                                  "thinkingConfig": {"thinkingLevel": "low"}}}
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
    from . import budget                       # 07/12 : clé payante comptée et plafonnée aux crédits de l'abonnement
    return budget.gemini(cle, modele, corps, 180)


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
            if isinstance(w, dict) and not w.get("zoom"): w["zoom"] = round(f, 2); w["zoom_par"] = "realisateur"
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


MUSIQUE_BAS = re.compile(r"baiss|plus bas|moins fort|trop fort|couvre|écrase|ecrase", re.I)
MUSIQUE_HAUT = re.compile(r"monte|plus fort|plus haut|remonte|trop bas|inaudible", re.I)
SON_ORIGINE = re.compile(r"son d.origine|audio orig|son du clip|piste audio orig|on n.entend (pas|jamais)|réintégr|reintegr", re.I)


def a_retoucher(v, maintenant=None, marge_h=3):
    """07/12 (créateur : « les retours de Gemini ne peuvent pas améliorer les vidéos jusqu'à être parfaites ? ») : une vidéo
    bonne mais perfectible (retouches du monteur, aucun défaut grave) est remontée UNE fois avec ses retouches : réglages de
    mixage appliqués par le code, bruitages et zooms reposés par le réalisateur, puis regardée de nouveau par le monteur.
    Pas de retouche si le créneau est à moins de 3 h (la vidéo part telle quelle)."""
    import datetime
    from zoneinfo import ZoneInfo
    m = ((v.get("controle") or {}).get("monteur") or {})
    # 13/12 (leçon une-seule-refabrication : vidéo Speed fabriquée 3 fois, 61 min de machine — recalage, puis retouches
    # du monteur au passage suivant) : déjà remontée pour une autre raison → les retouches partent dans la même refabrication
    if v.get("retouchee") or v.get("statut_force") not in (None, "a_fabriquer") or v.get("alerte") or not m.get("montage"): return False
    try: quand = datetime.datetime.strptime(str(v.get("date_prevue"))[:16], "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("Europe/Paris"))
    except ValueError: return False
    maintenant = maintenant or datetime.datetime.now(ZoneInfo("Europe/Paris"))
    if quand < maintenant + datetime.timedelta(hours=marge_h): return False
    mix = dict(v.get("mix") or {})
    for r in m["montage"]:
        q = f"{r.get('action')} {r.get('quoi')}"
        if SON_ORIGINE.search(q): mix["ratio_clips"] = 3
        elif r.get("action") == "musique" and MUSIQUE_BAS.search(q): mix["musique"] = 0.7
        elif r.get("action") == "musique" and MUSIQUE_HAUT.search(q): mix["musique"] = 1.3
    for p in v.get("plans") or []:                   # le réalisateur repart de zéro, avec les retouches en plus
        if isinstance(p.get("bruit"), list):
            p["bruit"] = [b for b in p["bruit"] if not (isinstance(b, dict) and b.get("par") == "realisateur")] or None
            if p["bruit"] is None: p.pop("bruit")
        for w in p.get("visuels") or []:
            if isinstance(w, dict) and w.get("zoom_par") == "realisateur": w.pop("zoom", None); w.pop("zoom_par")
    v.update(retouchee=1, retouches_monteur=m["montage"], mix=mix, note_v1=m.get("note_spectateur"))
    v.pop("realisateur", None)
    return True
