"""07/12 (créateur : « notre bot n'est pas assez en fusion avec Gemini… au niveau du montage aucune amélioration ») :
Gemini REGARDE et ÉCOUTE la vidéo finie en entier (le contrôle IA d'avant ne voyait qu'une planche d'images fixes, sans
le son). Il rend les défauts (même format que le contrôle) et les retouches de montage qui gagneraient de la rétention.
Les retouches sont gardées dans data/analyse/monteur.jsonl : la ronde en tire les leçons de montage qui reviennent.

Clé gratuite d'abord, puis la clé payante (crédits de l'abonnement Google AI Pro). Une minute de Short ≈ 20 000 jetons."""
import base64, datetime, json, os, subprocess, tempfile, urllib.request
from pathlib import Path

from . import config, recette

MODELES = tuple(os.environ.get("MONTEUR_MODELES", "").split(",")) if os.environ.get("MONTEUR_MODELES") else (
    # 07/12 (comparatif sur 3 vraies vidéos) : Gemini 4 Carbon voit les vrais défauts (voix « loup » sur des castors,
    # bande noire, sous-titres sur les visages, nom prononcé de deux façons) là où 3.8 et Neon passaient à côté.
    "gemini-4-carbon", "gemini-4-neon", "gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite")
ACTIONS = ("couper", "raccourcir", "zoom", "ralenti", "accelerer", "son", "musique", "sous-titres", "ordre", "accroche", "fin")
GRAVITES = ("grave", "moyen", "conseil")
ERREURS = []


def _cles():
    pro = (os.environ.get("GEMINI_CLE_PRO") or "").strip()
    gratuit = (os.environ.get("GEMINI_API_KEY") or "").strip()
    # 07/12 (essai) : clé gratuite épuisée → flash-lite, trop indulgent (9/10 partout). Le bon modèle d'abord, payant s'il le
    # faut (~1 centime la vidéo), les petits modèles seulement en dernier recours.
    return [(c, m) for m in MODELES for c in (gratuit, pro) if c]


def alleger(mp4, dossier):
    """Copie 540 px de large, son gardé : moins de 20 Mo (limite d'un envoi direct) et moins de jetons."""
    sortie = Path(dossier) / "regard.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(mp4), "-vf", "scale=540:-2", "-c:v", "libx264", "-crf", "30",
                    "-preset", "veryfast", "-c:a", "aac", "-b:a", "64k", str(sortie)], check=True, capture_output=True, timeout=300)
    return sortie


def consigne(v):
    """12/12 (leçon ia-recoit-toutes-les-lecons) : les exigences en entier et TOUTES les leçons (avant : 2 500 caractères,
    soit les ~10 plus anciennes sur 164) ; nos cartes animées sont annoncées comme voulues (recette controle.COMMUN)."""
    txt = recette.texte("monteur.CONSIGNE") + "\n\n" + recette.texte("controle.COMMUN")
    ex = config.RACINE / "docs" / "exigences-montage.md"
    if ex.exists(): txt += "\n\nEXIGENCES DU CRÉATEUR :\n" + ex.read_text()
    try:
        from . import lecons
        txt += "\n\nLEÇONS DÉJÀ APPRISES (règles absolues) :\n" + lecons.regles("montage,ecriture,controle")
    except Exception: pass
    from . import incrustations
    if incrustations.mode() in ("observer","appliquer"):
        txt += ("\n\nSi un titre brûlé dans le CLIP SOURCE est encore visible dans la vidéo, distingue-le de notre "
                "habillage, de nos sous-titres, d'un filigrane et d'un objet du décor. Ne dis « titre de la source » "
                "que si l’origine est claire. Précise s'il est présent pendant toute la vidéo et donne l'intervalle.")
    c = config.comptes().get(v.get("compte")) or {}
    return (txt + f"\n\nCHAÎNE : {c.get('nom', v.get('compte'))} (thème {c.get('theme')})\nTITRE : {v.get('titre')}\n"
            f"SCRIPT DIT PAR LA VOIX :\n{(v.get('script') or '')[:1500]}")


def nettoyer(d):
    """Garde ce qui est exploitable ; les défauts portent « (IA) » comme ceux du contrôle sur planche."""
    if not isinstance(d, dict): return None
    pbs = [dict(gravite=p["gravite"], quoi="(IA) " + str(p.get("quoi", ""))[:300], ou=str(p.get("ou", ""))[:40],
                **({"nature": str(p["nature"])[:20].lower()} if p.get("nature") else {}))
           for p in d.get("problemes") or [] if isinstance(p, dict) and p.get("gravite") in GRAVITES][:10]
    try: from .controle import recopie        # 12/12 (leçon ia-recopie-les-consignes) : une consigne recopiée n'est ni un défaut ni une retouche
    except Exception: recopie = lambda q: False
    pbs = [p for p in pbs if not recopie(p["quoi"])]
    mtg = [dict(ou=str(m.get("ou", ""))[:40], action=m["action"], quoi=str(m.get("quoi", ""))[:300])
           for m in d.get("montage") or [] if isinstance(m, dict) and m.get("action") in ACTIONS
           and not recopie(m.get("quoi", ""))][:8]
    try: note = max(0.0, min(10.0, float(d.get("note_spectateur"))))
    except Exception: note = None
    return {"note_spectateur": note, "accroche": str(d.get("accroche") or "")[:300],
            "decroche_a": d.get("decroche_a"), "problemes": pbs, "montage": mtg}


def regarder(v, mp4, envoyer=None):
    """→ {"note_spectateur", "accroche", "decroche_a", "problemes", "montage", "modele"} ou None si Gemini n'a pas pu regarder."""
    if not _cles() or not Path(mp4).exists(): return None
    with tempfile.TemporaryDirectory() as d:
        try: f = alleger(mp4, d)
        except Exception as e:
            print("  monteur : vidéo illisible :", str(e)[:120], flush=True); return None
        b64 = base64.b64encode(f.read_bytes()).decode()
    corps = {"contents": [{"parts": [{"inline_data": {"mime_type": "video/mp4", "data": b64}}, {"text": consigne(v)}]}],
             "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2, "maxOutputTokens": 3000,
                                  "thinkingConfig": {"thinkingLevel": "low"}}}   # 07/12 : la réflexion coûtait plus que la vidéo
    envoyer = envoyer or _envoyer
    for cle, modele in _cles():
        try:
            d = envoyer(cle, modele, corps)
            texte = "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"])
            r = nettoyer(json.loads(texte[texte.find("{"): texte.rfind("}") + 1]))
            if r is None: continue
            r["modele"] = modele + (" (payant)" if cle == (os.environ.get("GEMINI_CLE_PRO") or "").strip() else "")
            garder(v, r)
            return r
        except Exception as e:
            msg = getattr(e, "read", lambda: b"")()[:300]
            ERREURS.append(f"{modele} : {msg!r} {str(e)[:80]}")
            print("  monteur " + ERREURS[-1], flush=True)
    return None


def _envoyer(cle, modele, corps):
    from . import budget                       # 07/12 : clé payante comptée et plafonnée aux crédits de l'abonnement
    return budget.gemini(cle, modele, corps, 300)


def garder(v, r):
    try:
        f = config.RACINE / "data" / "analyse" / "monteur.jsonl"
        f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("a") as o:
            o.write(json.dumps({"le": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "id": v.get("id"),
                                "compte": v.get("compte"), **{k: r[k] for k in ("note_spectateur", "decroche_a", "montage")}},
                               ensure_ascii=False) + "\n")
    except Exception: pass


def retouches_frequentes(jours=7, mini=3):
    """Retouches de montage qui reviennent sur une chaîne (même action) : matière pour les leçons de la ronde."""
    import collections
    f = config.RACINE / "data" / "analyse" / "monteur.jsonl"
    if not f.exists(): return []
    seuil = (datetime.date.today() - datetime.timedelta(days=jours)).isoformat()
    n = collections.Counter()
    for l in f.read_text().splitlines():
        try: x = json.loads(l)
        except Exception: continue
        if str(x.get("le", "")) < seuil: continue
        for m in x.get("montage") or []: n[(x.get("compte"), m.get("action"))] += 1
    return [(c, a, k) for (c, a), k in n.most_common() if k >= mini]
