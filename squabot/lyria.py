"""07/12 (créateur : « notre musique est trop forte et les musiques sont guez ») : musiques ORIGINALES par chaîne, créées par
Google Lyria (clé payante, crédits de l'abonnement AI Pro ; aucun droit d'auteur, aucune musique en commun avec les autres
chaînes YouTube). Chaque morceau est écouté par Gemini et gardé seulement s'il colle à la chaîne (note ≥ NOTE_MINI).

Banque : musiques/lyria/<compte>/<id>.mp3 + index.json (dépôt privé). Le style de chaque chaîne vient du thème
(`lyria: [prompts…]`) ; la fabrique pioche dedans sans reprendre les 12 derniers morceaux de la chaîne."""
import base64, datetime, hashlib, json, os, random, urllib.request
from pathlib import Path

from . import config, niche

MODELE = os.environ.get("LYRIA_MODELE", "lyria-3-clip-preview")
JUGE = ("gemini-3.8-flash", "gemini-4-hydrogen")
NOTE_MINI = 7


def banque(compte):
    return config.RACINE / "musiques" / "lyria" / compte


def index(compte):
    f = banque(compte) / "index.json"
    try: return json.loads(f.read_text())
    except Exception: return []


def du_style(compte, x):
    """12/12 (leçon niche-change-tout) : un morceau sert la niche actuelle s'il en porte le thème, s'il vient d'un prompt
    du thème actuel, ou s'il a été fait depuis le changement de niche (Frigo Drama gardait sa musique « vidéo de bouffe »)."""
    prompts = (config.themes().get(niche.theme(compte)) or {}).get("lyria") or []
    if x.get("theme"): return x["theme"] == niche.theme(compte)
    return x.get("prompt") in prompts or niche.valide(compte, x.get("le"))


def _appel(cle, modele, corps, timeout=300):
    from . import budget                       # clé payante comptée et plafonnée aux crédits de l'abonnement
    return budget.gemini(cle, modele, corps, timeout)


def creer(prompt, cle=None):
    """→ octets mp3 ou None. Clé payante seulement (la gratuite n'a pas de quota Lyria)."""
    cle = cle or (os.environ.get("GEMINI_CLE_PRO") or "").strip()
    if not cle: return None
    d = _appel(cle, MODELE, {"contents": [{"parts": [{"text": prompt}]}]})
    for p in ((d.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []:
        b = p.get("inlineData") or p.get("inline_data")
        if b: return base64.b64decode(b["data"])
    return None


def juger(mp3, chaine, description, envoyer=None):
    """Gemini écoute le morceau → (note 0-10, avis). Clé gratuite d'abord."""
    consigne = (f"Tu es directeur musical de Shorts viraux. Écoute ce morceau : il servira de musique de FOND, sous une voix, "
                f"pour la chaîne « {chaine} » ({description}). Note-le de 0 à 10 : colle-t-il à la chaîne, a-t-il de "
                "l'énergie sans couvrir une voix, sonne-t-il moderne (2026) et pas « musique de banque d'images ringarde », "
                "est-il propre (pas de voix chantée, pas de défaut audio) ? Réponds en JSON : {\"note\": n, \"avis\": \"une phrase\"}")
    corps = {"contents": [{"parts": [{"inline_data": {"mime_type": "audio/mpeg", "data": base64.b64encode(mp3).decode()}},
                                     {"text": consigne}]}],
             "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}}
    envoyer = envoyer or _appel
    for m in JUGE:
        for cle in ((os.environ.get("GEMINI_API_KEY") or "").strip(), (os.environ.get("GEMINI_CLE_PRO") or "").strip()):
            if not cle: continue
            try:
                d = envoyer(cle, m, corps)
                t = "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"])
                r = json.loads(t[t.find("{"): t.rfind("}") + 1])
                return float(r.get("note", 0)), str(r.get("avis", ""))[:200]
            except Exception as e:
                print(f"  juge {m} : {str(e)[:80]}", flush=True)
    return None, "pas d'écoute"


def remplir(par_chaine=2, maxi=15):
    """Ajoute jusqu'à `par_chaine` morceaux gardés par chaîne active (banque plafonnée à `maxi`).
    07/12 (créateur : « je veux plus que tu gaspilles bêtement mes jetons ») : plus aucune création sans son accord
    explicite (LYRIA_AUTORISE=1 posé à la main pour un passage) ; on utilise les morceaux déjà faits."""
    import os
    if os.environ.get("LYRIA_AUTORISE") != "1":
        print("Lyria : création coupée (accord du créateur requis) — on réutilise la banque existante", flush=True); return
    for cid, c in config.comptes().items():
        if not c.get("actif", True): continue
        th = config.themes().get(c.get("theme"), {}) or {}
        prompts = th.get("lyria") or []
        if not prompts: continue
        idx = index(cid)
        gardes = [x for x in idx if (x.get("note") or 0) >= NOTE_MINI and du_style(cid, x)]
        if len(gardes) >= maxi: print(f"{cid} : banque pleine ({len(gardes)})"); continue
        essais = 0
        while sum(1 for x in idx if (x.get("note") or 0) >= NOTE_MINI and du_style(cid, x)) < len(gardes) + par_chaine and essais < par_chaine * 2:
            essais += 1
            prompt = random.choice(prompts)
            try: mp3 = creer(prompt)
            except Exception as e:
                print(f"::warning::Lyria {cid} : {getattr(e, 'read', lambda: b'')()[:200]!r} {str(e)[:80]}")
                if "PlafondAtteint" in type(e).__name__: return
                continue
            if not mp3: continue
            note, avis = juger(mp3, c.get("nom", cid), th.get("description", ""))
            mid = hashlib.md5(mp3).hexdigest()[:10]
            x = {"id": mid, "le": datetime.date.today().isoformat(), "prompt": prompt, "note": note, "avis": avis,
                 "theme": niche.theme(cid)}
            if (note or 0) >= NOTE_MINI:
                banque(cid).mkdir(parents=True, exist_ok=True)
                (banque(cid) / f"{mid}.mp3").write_bytes(mp3)
            idx.append(x)
            print(f"::notice title=Lyria {cid}::{note}/10 {'gardée' if (note or 0) >= NOTE_MINI else 'jetée'} — {avis}", flush=True)
        banque(cid).mkdir(parents=True, exist_ok=True)
        (banque(cid) / "index.json").write_text(json.dumps(idx, ensure_ascii=False, indent=1))


def choisir(compte, graine, eviter=()):
    """→ (chemin, crédit) d'un morceau original de la chaîne, ou (None, None) si la banque est vide."""
    bons = [x for x in index(compte) if (x.get("note") or 0) >= NOTE_MINI and du_style(compte, x)
            and (banque(compte) / f"{x['id']}.mp3").exists()]
    if not bons: return None, None
    frais = [x for x in bons if not any(x["id"] in str(e) for e in eviter)] or bons
    x = frais[int(hashlib.md5(graine.encode()).hexdigest(), 16) % len(frais)]
    return str(banque(compte) / f"{x['id']}.mp3"), f"Musique originale ({x['id']})"
