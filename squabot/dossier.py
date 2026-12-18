"""Dossier de contexte (11/12, créateur : « le bot a les outils mais ne les fait pas travailler ensemble ; il ne comprend
ni les tenants ni les aboutissants »). Avant d'écrire une actu, le bot rassemble ce qu'il sait déjà obtenir — les paroles
du clip, les articles lus, les réactions du public, une recherche sur ce qu'il y avait AVANT — et en tire une fiche :
la déclaration ou le fait, la question posée, le contexte, les antécédents, ce que ça implique, qui est visible, le
verdict que la vidéo défend. Le script s'écrit à partir de cette fiche. La consigne vit dans les recettes privées."""
import json
from . import recette

CHAMPS = ("fait", "question", "contexte", "antecedents", "enjeu", "verdict")


def _paroles(clips, n=1800):
    out = []
    for o in clips or []:
        for m in (o.get("vu") or {}).get("medias", []):
            t = " ".join(p.get("texte", "") for p in (m.get("paroles") or []) if p.get("texte"))
            if t: out.append(t)
    return " ".join(out)[:n]


def _reactions(clips, n=8):
    out = []
    for o in clips or []:
        out += [r.get("texte", "")[:140] for r in (((o.get("vu") or {}).get("post") or {}).get("reponses") or []) if len(r.get("texte", "")) > 12]
    return out[:n]


ROLES = {"journaliste", "traducteur", "staff", "animateur", "animatrice", "arbitre", "intervieweur", "cameraman", "caméraman", "commentateur",
         "survivants", "supporter", "supporters", "joueur", "joueurs", "public", "narrateur", "présentateur", "presentateur", "homme", "femme",
         "equipe", "équipe", "team", "défenseur", "defenseur", "attaquant", "gardien", "membre", "entourage", "camp"}
GENERIQUE = ("le ", "la ", "l'", "l’", "les ", "un ", "une ", "des ", "the ", "a ", "an ")


def sujet_des_clips(clips):
    """11/12 (créateur : « on connaît Speed, mais Uncle Gus ? » ; « le bot applique ce qu'il apprend à TOUTES les chaînes ») :
    un clip viral où l'œil a reconnu des personnes NOMMÉES a droit au même dossier qu'une actu. → sujet à chercher,
    ou "" quand personne n'est nommé (animaux, cuisine, anonymes : rien à présenter, aucun appel dépensé)."""
    noms, posts = [], []
    for o in clips or []:
        v = o.get("vu") or {}
        t = str((v.get("post") or {}).get("texte") or o.get("texte") or "").strip()
        if t: posts.append(" ".join(t.split())[:160])
        for m in v.get("medias") or []:
            c = m.get("comprendre") or {}
            for p in (c.get("personnages") or []) if isinstance(c, dict) else []:
                n = str(p.get("nom") or "").split("(")[0].strip() if isinstance(p, dict) else ""
                if len(n) >= 3 and n[0].isalpha() and "/" not in n and n.lower().split()[0] not in ROLES and not n.lower().startswith(GENERIQUE) and (n[0].isupper() or any(ch.isupper() for ch in n[1:])) and n not in noms:
                    noms.append(n)
    return (", ".join(noms[:3]) + " : " + " / ".join(posts[:2])).strip(" :/") if noms else ""


def preparer(matiere, demander=None, chercher=None):
    """→ fiche {fait, question, contexte, antecedents, enjeu, verdict, personnes: [{nom, role}]} ou {} si rien d'exploitable."""
    sujet = str(matiere.get("sujet") or "")
    if not sujet: return {}
    arts = list(matiere.get("articles") or [])
    try:                                    # ce qu'il y avait AVANT : une recherche de plus, que le rédacteur ne faisait pas
        if chercher is None:
            from .redacteur import articles as chercher
        if not arts: arts = list(chercher(sujet.split(" : ")[0], 2) or [])      # clip viral : aucun article lu d'avance
        deja = {a.get("lien") for a in arts}
        avant = [a for a in chercher(sujet + " contexte polémique avant", 2) if a.get("lien") not in deja]
    except Exception as e: print("  dossier, recherche du contexte :", str(e)[:80], flush=True); avant = []
    if not avant:                           # 11/12 : rien dans les flux d'articles → recherche web gratuite (Monid), 2 pages lues
        try:
            from . import monid
            deja = {a.get("lien") for a in arts}
            r = [x for x in monid.recherche(sujet.split(" : ")[0] + " contexte", 4) if x["lien"] not in deja]
            pages = monid.lire([x["lien"] for x in r[:2]]) if r else {}
            avant = [{"titre": x["titre"], "lien": x["lien"], "texte": pages.get(x["lien"]) or x["texte"]} for x in r[:3]]
            if avant: print(f"  dossier : {len(avant)} page(s) de contexte par la recherche web", flush=True)
        except Exception as e: print("  dossier, recherche web :", str(e)[:80], flush=True)
    corps = (f"SUJET : {sujet}\n\nPAROLES DU CLIP : {_paroles(matiere.get('clips')) or 'aucune'}\n\nRÉACTIONS DU PUBLIC : "
             + (" | ".join(_reactions(matiere.get("clips"))) or "aucune")
             + "\n\nARTICLES :\n" + "\n\n".join(f"{a.get('titre')}\n{str(a.get('texte'))[:1400]}" for a in arts[:3])
             + "\n\nCE QU'IL Y AVAIT AVANT :\n" + ("\n\n".join(f"{a.get('titre')}\n{str(a.get('texte'))[:1200]}" for a in avant) or "rien trouvé"))
    if demander is None:
        from .llm import demander
    try:
        rep, _ = demander([{"role": "system", "content": recette.texte("dossier.CONSIGNE")}, {"role": "user", "content": corps}],
                          json_attendu=True, temperature=0.2, max_tokens=900, leger=True)
        f = json.loads(rep) if isinstance(rep, str) else rep
    except Exception as e: print("  dossier de contexte indisponible :", str(e)[:100], flush=True); return {}
    if not isinstance(f, dict): return {}
    fiche = {k: str(f.get(k) or "").strip()[:400] for k in CHAMPS}
    fiche["personnes"] = [{"nom": str(p.get("nom"))[:60], "role": str(p.get("role") or "")[:90],
                           "visible": p.get("visible") if isinstance(p.get("visible"), bool) else None}
                          for p in (f.get("personnes") or []) if isinstance(p, dict) and p.get("nom")][:5]
    if not suffisant(fiche): return {}
    try:                                    # le tableau de situation : qui est vraiment à l'image, rôles manquants
        from . import situation
        fiche, journal = situation.completer(matiere, fiche, chercher=chercher, demander=demander)
        if journal: fiche["journal"] = journal[:8]
    except Exception as e: print("  situation :", str(e)[:100], flush=True)
    return fiche


def suffisant(f):
    """Une fiche sert si elle dit au moins le fait, son contexte et pourquoi ça compte."""
    return bool(f and all(len(f.get(k) or "") >= 15 for k in ("fait", "contexte", "enjeu")))


def texte(f):
    """La fiche telle que le rédacteur la lit, en tête de sa matière."""
    if not suffisant(f): return ""
    noms = {"fait": "LE FAIT OU LA DÉCLARATION (mot pour mot si c'est une phrase)", "question": "La question posée / ce qui l'a déclenché",
            "contexte": "Le contexte (qui, où, juste après quoi)", "antecedents": "Ce qu'il y avait avant",
            "enjeu": "Pourquoi ça compte, ce que ça implique", "verdict": "L'avis que la vidéo défend"}
    l = ["DOSSIER DE CONTEXTE (préparé par Squabot à partir des paroles, des articles et des réactions — le script SUIT ce "
         "dossier, dans cet ordre, et n'invente rien au-delà) :"]
    l += [f"- {noms[k]} : {f[k]}" for k in CHAMPS if f.get(k)]
    if f.get("personnes"):
        l.append("- Personnes à présenter en quelques mots la première fois (celles qu'on ne voit pas dans le clip auront leur photo à l'écran quand leur nom est dit) : "
                 + " ; ".join(f"{p['nom']} ({p['role']})" if p.get("role") else p["nom"] for p in f["personnes"]))
    return "\n".join(l)
