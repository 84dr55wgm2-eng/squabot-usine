"""Décideur unique : le seul endroit du moteur qui peut jeter une vidéo (13/12, demande 43 de Chat ; règle 2 du créateur).

Le créateur (09/12 : « on gaspille plus qu'on produit ») : seul un défaut GRAVE jette une vidéo — droits d'auteur, nudité,
haine, fait inventé, hors sujet, écran ou son cassé, risque de démonétisation. Un défaut non grave est réparé une fois ou
gardé, jamais jeté. Pourtant onze endroits du moteur écrivaient « rejete » chacun à sa façon (script trop long, carte sans
clip, un seul clip… jetés au recontrôle). Désormais :

- `decider(v, raison, etape)` rend « rejete », « a_fabriquer » (réparer une fois en refabriquant) ou « garde » ;
- `jeter(...)` applique la décision ; c'est le SEUL code qui écrit « rejete » (test_decideur_unique lit tout le moteur) ;
- chaque décision, même « garde », est ajoutée à `v["decisions"]` (règle, action, étape, motif, heure) : la fiche de la vidéo
  garde son histoire, et la fiabilité de chaque règle se mesure en relisant le stock (faux rejets / rejets confirmés).
Un motif vide est refusé : aucun rejet sans raison écrite."""
import datetime, re

# Ce qui jette en plus de la liste du créateur lue par passerelle.est_grave : une décision du créateur, une vidéo qu'on ne
# peut pas fabriquer, et des formes de la liste grave que est_grave ne lit pas (écran cassé, fait faux, hors niche).
IMPOSSIBLE = re.compile(r"brouillon cass|int[ée]l[ée]chargeable|vid[ée]o introuvable|aucun plan\b|script coup[ée]", re.I)
EXTRAS = [
    # 19/12 (Chef, cas Zidane) : une actu sans source datée qui confirme le fait (qui, quoi, quand) est réécrite
    ("fait-invente", re.compile(r"nombre non dit|pr[ée]misse fausse|fait faux|fait non prouv[ée]", re.I)),
    ("hors-niche", re.compile(r"hors sujet pour cette cha[iî]ne|interdit sur|sujet_interdit|politique", re.I)),
    ("ecran-casse", re.compile(r"grandes bandes noires|[ée]cran noir|passages? (?:noir|blanc|uni)s?|noir uni|fond noir|"
                               r"image fig[ée]e|images? fig[ée]es? \d|son coup[ée]|son absent|vid[ée]o tronqu[ée]e", re.I)),
    ("droits", re.compile(r"contenu r[ée]utilis[ée]|fan ?edit", re.I)),
    # 13/12 (rejeu des 68 jetées) : des images ENTIÈREMENT étrangères au script (MMA dans une vidéo cuisine, paysages au lieu
    # du match) sont une vidéo hors sujet, même sans les mots « hors sujet ». Un seul plan mal choisi reste réparable.
    ("visuel-hors-sujet", re.compile(r"int[ée]gralit[ée] des images|(?:toute|l.ensemble de) la vid[ée]o montre|"
                                     r"(?:massive|majorit[ée]) d.images? (?:sans rapport|hors|[ée]trang)|"
                                     r"aucune image d[ue]s? (?:match|sujet|joueurs?|combat|course|plat|recette|personne)|"
                                     r"ne montre jamais (?:le|la|les|l.)|au lieu de montrer (?:le|la|les) (?:vrai|match|sujet)|"
                                     # 13/12 (Caitlin Clark : « elle n'apparaît jamais à l'écran », gardée puis prête) : la
                                     # personne du sujet absente de TOUTE la vidéo, dite autrement
                                     r"n.appara[iî]t jamais (?:à|a) l.[ée]cran|n.appara[iî]t nulle part|le spectateur ne voit que|"
                                     r"aucune image (?:de|d.) (?-i:[A-ZÉÈ])[\w'-]+ (?-i:[A-ZÉÈ])|"
                                     # 13/12 (Kane illustré par Bellingham, gardé puis programmé)
                                     r"images? ne correspond(?:ent)? pas au sujet|"
                                     r"\[nature : hors-sujet\]", re.I)),
]
# Un défaut grave qu'une nouvelle fabrication peut faire disparaître : réparé UNE fois avant d'être jeté (réponse 29 de Chat :
# « tout passage uni confirmé déclenche une réparation du plan puis un recontrôle, jamais une suppression automatique »).
# Seulement ce qu'une nouvelle fabrication peut changer (effet animé tiré au sort, voix retirée) ; le flou, les bandes ou
# une image figée viennent de la source : refabriquer ne ferait que gâcher une fabrication.
REPARABLE = re.compile(r"[ée]cran noir|passages? (?:noir|blanc|uni)s?|noir uni|fond noir|voix de secours|voix mal prononc[ée]e|"
                       r"son coup[ée]|vid[ée]o tronqu[ée]e", re.I)
# « aucun passage noir », « sans fond noir » : nié, donc ni grave ni à réparer (la liste de passerelle.NIE ne les lit pas)
NIE_EXTRAS = re.compile(r"\b(?:non|pas|aucun\w*|sans|ni|jamais)\b(?:(?!\bmais\b)[\s\w'’-]){0,25}?"
                        r"(?:passages? (?:noir|blanc|uni)s?|fond noir|noir uni|bandes noires|image fig[ée]e|son coup[ée]|son absent|"
                        r"voix de secours)", re.I)


def _lu(raison):
    """Le motif sans ce qu'il nie (« aucun écran noir » ne jette pas et ne se répare pas)."""
    from .passerelle import NIE
    return NIE_EXTRAS.sub(" ", NIE.sub(" ", " ".join(str(raison or "").split())))
REPARATIONS_MAX = 1


def regle(raison):
    """Le nom court de la règle qui parle dans ce motif (pour compter la fiabilité de chaque règle)."""
    r = str(raison or "")
    if re.search(r"depuis l.appli|cr[ée]ateur", r, re.I): return "createur"
    if IMPOSSIBLE.search(r): return "impossible"
    if r == "contrôle auto : incrustation source persistante et corrigible": return "incrustation-source"
    for nom, motif in EXTRAS:
        if motif.search(r): return nom
    for nom, motif in (("nudite", r"nudit|sexuel"), ("haine", r"haine|racis"), ("droits", r"droits? d.auteur|copyright|content id"),
                       ("fait-invente", r"invent"), ("hors-sujet", r"hors[- ]sujet|sans rapport|aucun rapport"),
                       ("demonetisation", r"d[ée]mon[ée]tis|mineur"), ("script-long", r"script trop long"),
                       ("plan-sans-clip", r"image sans clip"), ("un-seul-clip", r"seulement \d+ clip"),
                       ("images-fixes", r"images fixes|diaporama|immobiles"), ("flou", r"flou")):
        if re.search(motif, r, re.I): return nom
    return "autre"


def grave(raison, createur=False):
    """Ce motif jette-t-il la vidéo (liste du créateur, impossibilité, décision du créateur) ? Fonction pure."""
    r = " ".join(str(raison or "").split())
    if createur or IMPOSSIBLE.search(r): return True
    from .passerelle import est_grave
    if est_grave(r): return True
    lu = _lu(r)                              # « aucun écran noir » ne jette pas
    return any(m.search(lu) for _, m in EXTRAS)


def decider(v, raison, etape="", createur=False, script_seul=False):
    """→ « rejete », « a_fabriquer » (réparer une fois) ou « garde ». Ne modifie rien. `script_seul` : rien n'est encore
    fabriqué (épisode à dessiner…), le refus ne gâche qu'un script qui se réécrit aussitôt."""
    r = " ".join(str(raison or "").split())
    if not r: raise ValueError("rejet sans motif refusé (leçon decideur-unique)")
    if createur or script_seul: return "rejete"
    from . import incrustations
    if r == "contrôle auto : " + incrustations.MOTIF:
        if etape == "fabrique" and not v.get("youtube_id") and int(v.get("reparations") or 0) < REPARATIONS_MAX:
            return "a_fabriquer"
        return "garde"
    reparable = bool(REPARABLE.search(_lu(r))) and not IMPOSSIBLE.search(r)
    deja = int(v.get("reparations") or 0)
    if reparable and deja < REPARATIONS_MAX and etape in ("fabrique", "recontrole", "monteur", "programmee"):
        # un défaut réparable ET d'une autre famille grave (droits, nudité, fait inventé…) ne se répare pas : il jette
        from .passerelle import est_grave
        autre = re.sub(REPARABLE, " ", _lu(r))
        if not (est_grave(autre) or IMPOSSIBLE.search(autre) or any(m.search(autre) for n, m in EXTRAS if n != "ecran-casse")):
            return "a_fabriquer"
    return "rejete" if grave(r) else "garde"


def noter(v, action, raison, etape):
    v.setdefault("decisions", []).append({
        "le": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="minutes"), "etape": etape,
        "regle": regle(raison), "action": action, "raison": " ".join(str(raison).split())[:300]})
    del v["decisions"][:-20]


def jeter(v, raison, etape="", cle="statut", createur=False, script_seul=False):
    """Applique la décision sur la fiche `v` (sans l'écrire sur disque) et la note. `cle` = « statut_force » à la fabrique.
    → l'action prise : « rejete », « a_fabriquer » ou « garde »."""
    action = decider(v, raison, etape, createur, script_seul)
    r = " ".join(str(raison).split())
    if action == "garde" and r[:300] in (v.get("corrections") or []): return action      # déjà noté : rien de neuf
    if action == "rejete":
        v[cle] = "rejete"; v["rejet"] = r[:400]
    elif action == "a_fabriquer":
        v[cle] = "a_fabriquer"; v["reparations"] = int(v.get("reparations") or 0) + 1
        v["refaire"] = ("réparation avant rejet : " + r)[:300]; v["rejet_avant_reparation"] = r[:400]
    else:
        corr = v.setdefault("corrections", [])
        if r[:300] not in corr: corr.append(r[:300])
        del corr[:-12]
    noter(v, action, r, etape)
    return action
