"""Expériences : une variable par chaîne. L'alternance historique reste exploratoire.
Une règle n'est candidate qu'après un essai prospectif apparié et mûr à 48 h.
L'intégrateur peut autoriser une règle candidate par validation explicite de l'essai.
Une règle de plus de 45 jours est remise en test.
"""
import datetime, hashlib, json
from . import config, niche, preuves_performance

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
        if r and r.get("preuve_schema") != 1: r = None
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


def consigne(cid, vids, unite=None):
    """Choisit la version de la vidéo à écrire → (texte à ajouter à la consigne, {"variable", "valeur"})."""
    e = _lire(); c = e.setdefault(cid, {})
    if not c.get("en_cours"):
        c["en_cours"] = {"variable": _suivante(c, cid), "depuis": datetime.date.today().isoformat()}
    ec = c["en_cours"]
    if not ec.get("id"):
        ec["id"] = f"{ec['variable']}-{ec['depuis']}"; _ecrire(e)
    var = ec["variable"]
    plan = ec.get("preuve_plan")
    if isinstance(plan, dict) and plan.get("essai") == ec["id"] and plan.get("variantes") == list(VARIABLES[var]):
        for paire in plan.get("paires") or []:
            if not isinstance(paire, dict) or (paire.get("strate") or [None])[0] != cid:
                continue
            for index, bras in enumerate(("A", "B")):
                if unite and paire.get(bras) == unite:
                    val = plan["variantes"][index]
                    return (f"EXPÉRIENCE PRÉENREGISTRÉE ({var}) — {VARIABLES[var][val]}",
                            {"variable": var, "valeur": val, "essai": ec["id"], "unite": unite})
        return "", None  # une vidéo normale ne remplit jamais une case du plan
    n = {k: sum(1 for v in vids if v.get("compte") == cid and _de_l_essai(v, ec)
                and v["experience"].get("valeur") == k and v.get("statut") != "rejete") for k in VARIABLES[var]}
    val = min(n, key=lambda k: (n[k], k))                    # la version la moins essayée
    txt = f"EXPÉRIENCE EN COURS ({var}) — pour cette vidéo, applique : {VARIABLES[var][val]}"
    regles = [f"- {r['consigne']} (gagné ×{r['ecart']} sur {r['n']} vidéos)" for k, r in c.get("regles", {}).items()
              if k != var and r.get("preuve_schema") == 1 and niche.valide(cid, r.get("le"))]
    if regles: txt = "RÈGLES APPRISES SUR CETTE CHAÎNE (les respecter) :\n" + "\n".join(regles) + "\n\n" + txt
    return txt, {"variable": var, "valeur": val, "essai": ec["id"]}


def empreinte_resultat(plan, resultat):
    return hashlib.sha256(json.dumps([plan, resultat], sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def evaluer(par):
    """Ni les anciens tags, ni une médiane descriptive ne prouvent un effet."""
    e = _lire(); change = []
    for cid, c in e.items():
        ec = c.get("en_cours") or {}
        var = ec.get("variable")
        plan = ec.get("preuve_plan")
        if (not isinstance(plan, dict) or var not in VARIABLES or plan.get("essai") != ec.get("id")
                or plan.get("variantes") != list(VARIABLES[var])):
            continue
        r = preuves_performance.mesurer(plan, [x for x in par.get(cid, []) if _de_l_essai(x, ec)])
        if r["etat"] not in {"candidat", "gain_non_etabli"}:
            continue
        preuve = empreinte_resultat(plan, r)
        valide = ec.get("preuve_validee") == preuve
        if r == ec.get("preuve_resultat") and not valide:
            continue
        ec["preuve_resultat"] = r
        ec["preuve_empreinte"] = preuve
        change.append(f"{cid} : {var} → {r['etat']} (p={r['p']:.4g})")
        if not valide:
            continue
        aujourd = datetime.date.today().isoformat()
        gagne = r["gagnant"]
        if gagne:
            rapport = r["rapport_B_sur_A"]
            c.setdefault("regles", {})[var] = {"valeur": gagne, "consigne": VARIABLES[var][gagne],
                                                "ecart": round(max(rapport, 1 / rapport), 2), "n": r["n"],
                                                "le": aujourd, "preuve_schema": 1, "p": r["p"], "essai": ec["id"]}
        c.setdefault("historique", []).append({**r, "variable": var, "fini_le": aujourd})
        c["en_cours"] = None
    if change: _ecrire(e)
    return change
