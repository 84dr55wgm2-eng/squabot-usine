"""Expériences : chaque chaîne teste UNE variable à la fois (accroche, durée, titre…), deux versions en alternance.
Quand chaque version a ≥ 3 vidéos mûres (48 h), on compare la médiane de leurs indices (vues ÷ médiane de la chaîne) :
- écart ≥ ×1,5 → la gagnante devient une RÈGLE APPRISE (relue par le rédacteur), on passe à la variable suivante ;
- sinon, au bout de 5 vidéos chacune → « pas de différence », on passe à la suivante.
Une règle de plus de 45 jours est remise en test (le public change). Idée reprise de darkzOGx/youtube-automation-agent
(expériences contrôlées, 24 h / 7 j, seuil de preuve), adaptée : pas de bascule de titre en ligne, des vidéos différentes.

    data/analyse/experiences.json  {cid: {"en_cours": {...}, "historique": [...], "regles": {variable: {...}}}}"""
import datetime, json, statistics
from . import config, niche

VARIABLES = {
    "accroche": {"question": "Première phrase = une QUESTION intrigante qui promet la réponse (« Comment … ? »).",
                 "choc": "Première phrase = le fait le plus choquant ou le chiffre fort, affirmé direct, sans question."},
    "duree": {"court": "Script COURT : 45 à 60 mots (vidéo de 20 à 30 s).",
              "long": "Script complet : 80 à 100 mots (vidéo de 40 à 55 s)."},
    "titre": {"nom": "Titre qui commence par le NOM (personne, animal, lieu) puis l'action.",
              "promesse": "Titre qui promet un résultat ou une surprise sans dire lequel (curiosité)."},
    "fin": {"question": "Dernière ligne = une question au spectateur pour qu'il commente (pas d'« abonne-toi »).",
            "boucle": "Dernière phrase qui se raccorde à la première (la vidéo boucle), sans appel à l'action."},
}
ORDRE = ["accroche", "duree", "titre", "fin"]
F = lambda: config.RACINE / "data" / "analyse" / "experiences.json"


def _lire():
    try: return json.loads(F().read_text())
    except Exception: return {}


def _ecrire(e):
    F().parent.mkdir(parents=True, exist_ok=True)
    F().write_text(json.dumps(e, ensure_ascii=False, indent=1) + "\n")


def _suivante(c, cid=None):
    """12/12 (leçon niche-change-tout) : une règle ou un essai fini sur l'ancienne niche ne compte plus : on re-teste."""
    faites = {h["variable"] for h in c.get("historique", [])[-len(ORDRE):] if not cid or niche.valide(cid, h.get("fini_le"))}
    aujourd = datetime.date.today()
    for var in ORDRE:
        r = c.get("regles", {}).get(var)
        vieille = r and ((aujourd - datetime.date.fromisoformat(r["le"])).days > 45 or (cid and not niche.valide(cid, r.get("le"))))
        if var not in faites and (not r or vieille): return var
    return ORDRE[len(c.get("historique", [])) % len(ORDRE)]


def _de_l_essai(v, ec):
    """Une vidéo compte pour l'essai en cours seulement si elle en porte l'étiquette, ou (anciennes vidéos sans
    étiquette) si elle a été écrite depuis son début : un essai précédent sur la même variable ne pollue plus le nouveau."""
    exp = v.get("experience") or {}
    if exp.get("variable") != ec["variable"]: return False
    if v.get("compte") and not niche.video(v["compte"], v): return False      # vidéo d'une ancienne niche : hors essai
    if exp.get("essai"): return exp["essai"] == ec.get("id")
    return (v.get("id") or "")[:10] >= ec.get("depuis", "")


def consigne(cid, vids):
    """Choisit la version de la vidéo à écrire → (texte à ajouter à la consigne, {"variable", "valeur"})."""
    e = _lire(); c = e.setdefault(cid, {})
    if not c.get("en_cours"):
        c["en_cours"] = {"variable": _suivante(c, cid), "depuis": datetime.date.today().isoformat()}
    ec = c["en_cours"]
    if not ec.get("id"):
        ec["id"] = f"{ec['variable']}-{ec['depuis']}"; _ecrire(e)
    var = ec["variable"]
    n = {k: sum(1 for v in vids if v.get("compte") == cid and _de_l_essai(v, ec)
                and v["experience"].get("valeur") == k and v.get("statut") != "rejete") for k in VARIABLES[var]}
    val = min(n, key=lambda k: (n[k], k))                    # la version la moins essayée
    txt = f"EXPÉRIENCE EN COURS ({var}) — pour cette vidéo, applique : {VARIABLES[var][val]}"
    regles = [f"- {r['consigne']} (gagné ×{r['ecart']} sur {r['n']} vidéos)" for k, r in c.get("regles", {}).items()
              if k != var and niche.valide(cid, r.get("le"))]
    if regles: txt = "RÈGLES APPRISES SUR CETTE CHAÎNE (les respecter) :\n" + "\n".join(regles) + "\n\n" + txt
    return txt, {"variable": var, "valeur": val, "essai": ec["id"]}


def evaluer(par):
    """Appelé après le palmarès : clôt les expériences qui ont assez de preuves."""
    e = _lire(); change = []
    for cid, c in e.items():
        ec = c.get("en_cours")
        if not ec: continue
        var = ec["variable"]
        groupes = {}
        for x in par.get(cid, []):
            if _de_l_essai(x, ec) and not x["jeune"]: groupes.setdefault(x["experience"]["valeur"], []).append(x["indice"])
        if len(groupes) < 2 or min(len(g) for g in groupes.values()) < 3: continue
        med = {k: statistics.median(g) for k, g in groupes.items()}
        gagne, perd = max(med, key=med.get), min(med, key=med.get)
        ecart = round(med[gagne] / max(med[perd], 0.05), 1)
        n = sum(len(g) for g in groupes.values())
        res = {"variable": var, "medianes": med, "n": n, "fini_le": datetime.date.today().isoformat()}
        if ecart >= 1.5:
            c.setdefault("regles", {})[var] = {"valeur": gagne, "consigne": VARIABLES[var][gagne], "ecart": ecart, "n": n,
                                                "le": datetime.date.today().isoformat()}
            res["gagnant"] = gagne
        elif min(len(g) for g in groupes.values()) < 5: continue
        else: res["gagnant"] = None
        c.setdefault("historique", []).append(res); c["en_cours"] = None
        change.append(f"{cid} : {var} → " + (f"« {gagne} » gagne (×{ecart})" if res["gagnant"] else "pas de différence"))
    if change: _ecrire(e)
    for l in change: print("  expérience close :", l, flush=True)
    return change
