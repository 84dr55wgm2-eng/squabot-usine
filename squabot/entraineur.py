"""Entraîneur (07/12, créateur : « que Gemini aide au montage en donnant de vraies nouvelles directives suite aux feedbacks,
pour que le bot s'améliore ; pas que Gemini fasse tout et que le bot ne fasse rien »).

Une fois par jour et par chaîne, l'IA (modèles gratuits d'abord) lit ce que la chaîne a raté et réussi :
- les défauts graves des vidéos jetées (contrôle mécanique + monteur) des 3 derniers jours ;
- les retouches du monteur Gemini qui reviennent (data/analyse/monteur.jsonl) ;
- les vidéos publiées qui marchent et celles qui floppent (palmarès : vues, engagement, format, heure) ;
- les commentaires du public.
Elle en tire au plus 6 DIRECTIVES concrètes, rangées par étape (écriture → rédacteur, montage → réalisateur). Le bot les
applique lui-même à chaque vidéo suivante (rédacteur.py et realisateur.py les relisent). Une directive qui revient 3 jours
de suite devient une leçon « à traiter » (règle 9) : la ronde la transforme en garde-fou dans le code + test, et elle sort
alors des directives (le code l'applique sans IA).
"""
import collections, datetime, json, re, unicodedata
from . import config, niche

DOSSIER = lambda: config.RACINE / "data" / "analyse" / "directives"
ETAPES = ("ecriture", "montage")
JOURS_POUR_LECON = 3


def _slug(t):
    t = unicodedata.normalize("NFD", str(t).lower()).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", t).split()[:6])


def matiere(compte, jours=3):
    """Ce que l'entraîneur doit lire pour une chaîne (dict compact, sans données personnelles)."""
    lim = (datetime.date.today() - datetime.timedelta(days=jours)).isoformat()
    defauts, rejets = collections.Counter(), 0
    for f in (config.RACINE / "data" / "videos").glob("*/video.json"):
        try: v = json.loads(f.read_text())
        except Exception: continue
        if v.get("compte") != compte or str(v.get("fabriquee_le") or v.get("rejet_auto") or f.parent.name)[:10] < lim: continue
        if not niche.video(compte, v): continue      # 12/12 (leçon niche-change-tout) : l'ancienne niche ne guide plus
        if v.get("statut") == "rejete": rejets += 1
        for p in (v.get("controle") or {}).get("problemes") or []:
            if p.get("gravite") == "grave": defauts[re.sub(r"\[contre-vérifié.*", "", str(p.get("quoi")))[:110]] += 1
    retouches = collections.Counter()
    f = config.RACINE / "data" / "analyse" / "monteur.jsonl"
    if f.exists():
        for l in f.read_text().splitlines()[-400:]:
            try: x = json.loads(l)
            except Exception: continue
            if x.get("compte") == compte and str(x.get("le", "")) >= lim and niche.valide(compte, x.get("le")):
                for m in x.get("montage") or []: retouches[f"{m.get('action')} : {str(m.get('quoi'))[:90]}"] += 1
    pub = []
    try:
        pal = niche.garder(compte, json.loads((config.RACINE / "data" / "analyse" / "palmares.json").read_text()).get(compte) or [])
        cle = lambda v: (v.get("vues") or 0)
        for v in sorted(pal, key=cle, reverse=True):
            pub.append({k: v.get(k) for k in ("titre", "vues", "likes", "engagement", "format", "duree_s", "clips", "heure_ottawa", "verdict")})
        pub = pub[:4] + pub[-4:] if len(pub) > 8 else pub
    except Exception: pass
    coms = []
    try:                                         # 12/12 (leçon niche-change-tout) : commentaires des vidéos de la niche actuelle
        try: par_yt = {x.get("youtube_id"): x for x in json.loads((config.RACINE / "data" / "analyse" / "palmares.json").read_text()).get(compte) or []}
        except Exception: par_yt = {}
        for c in json.loads((config.RACINE / "data" / "analyse" / "commentaires.json").read_text()).values():
            x = par_yt.get(c.get("video"))
            if c.get("compte") == compte and (niche.video(compte, x) if x else niche.valide(compte, c.get("date"))):
                coms.append(str(c.get("texte"))[:160])
    except Exception: pass
    return {"rejets": rejets, "defauts_graves": defauts.most_common(10), "retouches_monteur": retouches.most_common(10),
            "publiees_meilleures_et_pires": pub, "commentaires": coms[-8:]}


# La consigne de l'entraîneur est un savoir-faire privé : recettes/entraineur.CONSIGNE.txt (dépôt privé).


def lire(compte):
    try: return json.loads((DOSSIER() / f"{compte}.json").read_text())
    except Exception: return {"directives": [], "historique": []}


def a_jour(compte):
    """Les directives sont-elles de la niche actuelle de la chaîne ? (leçon niche-change-tout)"""
    e = lire(compte)
    return not e.get("le") or niche.valide(compte, e.get("le"), e.get("theme"))


def pour(compte, etape):
    """Texte des directives en cours d'une chaîne pour une étape (à coller dans la consigne du rédacteur / réalisateur)."""
    if not a_jour(compte): return ""
    ds = [d for d in lire(compte).get("directives") or [] if d.get("etape") == etape and d.get("regle")]
    if not ds: return ""
    return ("DIRECTIVES DE L'ENTRAÎNEUR POUR CETTE CHAÎNE (tirées des vidéos ratées et réussies, à appliquer) :\n"
            + "\n".join(f"- {d['regle']}" for d in ds))


def entrainer(compte, demander=None, jours=3):
    """Met à jour les directives d'une chaîne. → liste des directives (ou None si l'IA est indisponible)."""
    c = config.comptes().get(compte) or {}
    th = config.themes().get(c.get("theme"), {}) or {}
    faits = matiere(compte, jours)
    if not (faits["rejets"] or faits["publiees_meilleures_et_pires"] or faits["retouches_monteur"]): return None
    etat = lire(compte) if a_jour(compte) else {"directives": [], "historique": []}   # nouvelle niche : on repart de zéro
    from . import recette
    texte = recette.texte("entraineur.CONSIGNE").format(nom=c.get("nom", compte), description=th.get("description", ""), jours=jours,
                            faits=json.dumps(faits, ensure_ascii=False)[:6000],
                            actuelles=json.dumps(etat.get("directives") or [], ensure_ascii=False)[:2000] or "aucune")
    if demander is None:
        from .llm import demander as _d, extraire_json
        demander = lambda t: extraire_json(_d([{"role": "user", "content": t}], json_attendu=True, temperature=0.3)[0])
    try: rep = demander(texte)
    except Exception as e:
        print(f"  entraîneur {compte} : IA indisponible ({str(e)[:100]})", flush=True); return None
    ds = [{"etape": d.get("etape") if d.get("etape") in ETAPES else "montage", "regle": str(d.get("regle", "")).strip()[:300],
           "preuve": str(d.get("preuve", "")).strip()[:300]} for d in (rep or {}).get("directives") or [] if d.get("regle")][:6]
    if not ds: return None
    jour = datetime.date.today().isoformat()
    hist = [h for h in etat.get("historique") or [] if h.get("jour") != jour][-13:] + [{"jour": jour, "cles": [_slug(d["regle"]) for d in ds]}]
    DOSSIER().mkdir(parents=True, exist_ok=True)
    (DOSSIER() / f"{compte}.json").write_text(json.dumps({"le": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                                                          "theme": niche.theme(compte),
                                                          "faits": faits, "directives": ds, "historique": hist},
                                                         ensure_ascii=False, indent=1))
    return ds


def tenaces(compte):
    """Directives présentes JOURS_POUR_LECON jours de suite : à transformer en code (leçon à traiter)."""
    if not a_jour(compte): return []
    hist = lire(compte).get("historique") or []
    if len(hist) < JOURS_POUR_LECON: return []
    derniers = [set(h["cles"]) for h in hist[-JOURS_POUR_LECON:]]
    communes = set.intersection(*derniers)
    return [d for d in lire(compte).get("directives") or [] if _slug(d["regle"]) in communes]


def vers_lecons(lecons):
    """Directives tenaces → leçons « à traiter » (dédoublonnées). Modifie `lecons`, renvoie les ids ajoutés."""
    ajout = []
    for compte, c in config.comptes().items():
        if not c.get("actif", True): continue
        for d in tenaces(compte):
            lid = "entraineur-" + _slug(d["regle"]).replace(" ", "-")[:40]
            if any(x["id"] == lid for x in lecons): continue
            lecons.append({"id": lid, "date": datetime.date.today().isoformat(), "statut": "a_traiter", "etape": "a_definir",
                           "symptome": f"directive de l'entraîneur ({compte}) {JOURS_POUR_LECON} jours de suite : {d['regle']} — "
                                       f"preuve : {d.get('preuve', '')}", "regle": "", "garde": "", "motif": "", "exemples": [compte]})
            ajout.append(lid)
    return ajout


def tourner():
    """Toutes les chaînes actives (1 appel IA gratuit par chaîne et par jour)."""
    out = {}
    for compte, c in config.comptes().items():
        if not c.get("actif", True) or c.get("theme") == "drama-objets": continue
        f = DOSSIER() / f"{compte}.json"
        if f.exists() and lire(compte).get("le", "")[:10] == datetime.date.today().isoformat() and a_jour(compte):
            continue                                 # déjà fait aujourd'hui, et pour la niche actuelle
        ds = entrainer(compte)
        out[compte] = ds
        print(f"entraîneur {compte} : " + ("; ".join(d["regle"][:80] for d in ds) if ds else "rien de nouveau"), flush=True)
    return out
