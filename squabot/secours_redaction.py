"""Secours d'écriture sans clé ni appel réseau (REDACTEUR-MUET-1812@1, contrat de Chat, PR 4 du 18/12 09:39 UTC).

Quand toutes les IA d'écriture sont en panne technique ou rendent une réponse vide (jamais sur un refus réel), le
script est construit à partir des FAITS CONFIRMÉS de la matière : au moins 2 origines distinctes (deux reprises de la
même dépêche comptent pour une), droits prouvés pour chaque clip monté (auteurs.preuve_manquante), patrons originaux par
événement (et par chaîne s'il y en a) lus dans la recette privée `recettes/secours.yaml`, bornes réelles de
qualite.fourchette_mots. Le candidat repasse ensuite completer, preuves, controler et le jury comme tout script : il
n'est jamais rangé directement. Une réservation par créneau écarte la réponse tardive d'une IA (un seul enregistrement).

Recette privée attendue (rien en dur ici, aucun nom de chaîne) :
  patrons: {evenement: [[ligne, ...], ...]}         # repères {n1} {n2} {c} {s1} {s2} {f1} {f2} {f3}
  chaines: {id_chaine: {evenement: [[ligne, ...]]}}  # facultatif, prioritaire
  evenements: {evenement: [mot, ...]}               # mots qui désignent l'événement (titres et faits)
"""
import datetime, json, re, urllib.parse

from . import config

_NOM = re.compile(r"\b[A-ZÉÈÀÂÎÔÛÇ][\w'’-]+(?:\s+[A-ZÉÈÀÂÎÔÛÇ][\w'’-]+)*")
_MOTS_VIDES = {"Le", "La", "Les", "Un", "Une", "Des", "Ce", "Cette", "Ces", "Il", "Elle", "Ils", "Elles", "Et", "Mais",
               "Pour", "Dans", "Sur", "Avec", "Après", "Avant", "Selon", "Quand", "Comment", "Pourquoi", "Qui", "Que",
               "En", "Au", "Aux", "Du", "De", "On", "Son", "Sa", "Ses", "Leur", "Leurs", "À", "Si", "Tout", "The", "A"}
_COURT = (4, 12)                       # mots par ligne dite
# Motifs d'abstention séparés (BILAN de Chat, CLIPS-GOULOT-1812@1) : le dernier est lu par le rédacteur et journalisé.
FAIT, CLIP, PATRON, AVAL, SAUVEGARDE = ("fait non corroboré", "clip non admissible", "patron hors limites",
                                        "refus en aval", "pas de sauvegarde")
MOTIF = [""]


def _origine(lien):
    """Le site (domaine enregistré) : fr.news.yahoo.com et sports.yahoo.com sont UNE seule origine."""
    h = urllib.parse.urlparse(str(lien or "")).netloc.lower().split(":")[0]
    p = [x for x in h.split(".") if x]
    if len(p) >= 3 and p[-2] in ("co", "com", "org", "gouv") and len(p[-1]) == 2: return ".".join(p[-3:])
    return ".".join(p[-2:])


def _mots(t):
    return re.findall(r"[\wÀ-ÿ'’-]+", str(t or "").lower())


def _meme_depeche(a, b):
    x, y = set(_mots(str(a.get("texte"))[:400])), set(_mots(str(b.get("texte"))[:400]))
    return bool(x and y) and len(x & y) / max(1, min(len(x), len(y))) > 0.7


def origines(articles):
    """Articles d'origines distinctes, reprises d'une même dépêche fusionnées → [(origine, article)]."""
    vus = []
    for a in articles or []:
        o = _origine(a.get("lien"))
        if not o or any(o == p for p, _ in vus) or any(_meme_depeche(a, b) for _, b in vus): continue
        vus.append((o, a))
    return vus


def _confirmes(motifs, textes):
    """Les éléments présents dans au moins deux textes d'origines distinctes."""
    return [m for m in motifs if sum(1 for t in textes if m.lower() in t.lower()) >= 2]


_ANGLAIS = re.compile(r"\b(the|has|have|and|of|to|with|after|for|is|was|his|her|new|vs|ahead|fears)\b", re.I)
_FRANCAIS = re.compile(r"\b(le|la|les|de|des|du|un|une|est|a|et|pour|en|au|aux|sur|son|sa|ses|avec|par|qui|ont)\b", re.I)
_SUSPENDU = re.compile(r"^(alors|malgré|avec|pour|après|avant|dans|sur|si|quand|lorsque|selon|depuis|tandis)\b", re.I)


def _source(origine):
    """« fr.news.yahoo.com » → « Yahoo », « lequipe.fr » → « Lequipe » : le nom du site, jamais un sous-domaine."""
    p = [x for x in origine.split(".") if x]
    return (p[-2] if len(p) >= 2 else p[0]).capitalize()


def _morceaux(phrase):
    """Une phrase de fait en 1 à 3 morceaux disables de 4 à 12 mots, coupés aux virgules et deux-points seulement ;
    None si un morceau ne tient pas (jamais de phrase coupée au milieu)."""
    p = re.sub(r"[«»\"“”]", "", str(phrase or "")).strip().rstrip(".!?")
    if not p or _ANGLAIS.search(p): return None
    out = [x.strip() for x in re.split(r"\s*[,;:]\s+", p) if x.strip()]
    if not 1 <= len(out) <= 3 or not all(_COURT[0] <= len(x.split()) <= _COURT[1] for x in out): return None
    if not all(_FRANCAIS.search(x) for x in out): return None          # chaque morceau dit en français
    if _SUSPENDU.match(out[-1]): return None                           # jamais un fragment suspendu en fin de fait
    return [x[0].upper() + x[1:] + "." for x in out]


def _phrases(texte, n=3):
    return [x for x in re.split(r"(?<=[.!?])\s+", str(texte or "").strip()) if x][:n]


def faits(matiere):
    """→ faits confirmés {n1, n2, c, s1, s2, f1.., texte} ou None (moins de 2 origines, aucun nom confirmé, aucun fait
    disable sans être coupé)."""
    orig = origines((matiere or {}).get("articles"))
    if len(orig) < 2: return None
    textes = [f"{a.get('titre', '')}\n{a.get('texte', '')}" for _, a in orig]
    fiche = (matiere or {}).get("dossier") or {}
    candidats = [p.get("nom") for p in fiche.get("personnes") or [] if p.get("nom")]
    candidats += [n for n in _NOM.findall(" ".join([str(matiere.get("sujet") or "")] + [a.get("titre", "") for _, a in orig]))
                  if n.split()[0] not in _MOTS_VIDES and len(n) > 2]
    noms = list(dict.fromkeys(_confirmes(candidats, textes)))
    if not noms: return None
    tout = " ".join(textes).lower()
    personnes = {p.get("nom") for p in fiche.get("personnes") or []}
    # une personne d'abord (fiche, puis « Prénom Nom »), jamais un sigle ; puis la plus citée
    noms.sort(key=lambda x: (x not in personnes, len(x.split()) < 2 or x.isupper(), -tout.count(x.lower())))
    choix = [fiche.get("fait")] + [a.get("titre") for _, a in orig] + [p for _, a in orig for p in _phrases(a.get("texte"))]
    options = []
    for c in choix:                    # les faits vérifiables : un nom confirmé dedans, disables sans coupe, en français
        c = str(c or "")
        bouts = re.split(r"\s+[-|–—]\s+", c)
        if len(bouts) > 1 and len(bouts[-1].split()) <= 4: c = " - ".join(bouts[:-1])      # « … - Nom du site »
        m = _morceaux(c)
        if m and any(x.lower() in " ".join(m).lower() for x in noms) and m not in options: options.append(m)
    if not options: return None
    fait = options[0]
    dans = [x for x in noms if x.lower() in " ".join(fait).lower()]
    n1 = dans[0]
    n2 = next((x for x in noms if x.lower() not in n1.lower() and n1.lower() not in x.lower()), None)
    f = {"n1": n1, "s1": _source(orig[0][0]), "s2": _source(orig[1][0]), "origines": [o for o, _ in orig], "texte": tout}
    if n2: f["n2"] = n2
    ch = [c for c in re.findall(r"\b\d{1,3}\b", " ".join(fait)) if int(c) >= 2]
    if ch and _confirmes(ch[:1], textes): f["c"] = ch[0]
    for i, morceau in enumerate(fait): f[f"f{i + 1}"] = morceau
    f["options"] = options
    return f


def avec_fait(f, morceaux):
    """Les mêmes faits confirmés, dits avec un autre fait vérifié (le premier n'entre pas dans la règle de la chaîne)."""
    g = {k: v for k, v in f.items() if k not in ("f1", "f2", "f3")}
    dans = [n for n in (f["n1"], f.get("n2")) if n and n.lower() in " ".join(morceaux).lower()]
    if dans and dans[0] != f["n1"]: g["n1"], g["n2"] = dans[0], f["n1"]
    for i, m in enumerate(morceaux): g[f"f{i + 1}"] = m
    return g


def evenement(f, recette):
    """L'événement dit par le FAIT vérifié (mots entiers), pas par tout le texte des articles."""
    dit = " ".join(f.get(k, "") for k in ("f1", "f2", "f3")).lower()
    for nom, mots in (recette.get("evenements") or {}).items():
        if any(re.search(r"(?<![\w])" + re.escape(str(m).lower()) + r"(?![\w])", dit) for m in mots or []): return nom
    return "defaut"


def _lignes(patron, f):
    try: lignes = [str(l).format_map(f) for l in patron]
    except (KeyError, IndexError, ValueError): return None           # repère sans fait confirmé : patron suivant
    lignes = [" ".join(l.split()) for l in lignes if l.strip()]
    return lignes if all(_COURT[0] <= len(l.split()) <= _COURT[1] for l in lignes) else None


def _clips_prouves(matiere, auteurs):
    out = []
    for o in (matiere or {}).get("clips") or []:
        url = o.get("url")
        meds = [m for m in ((o.get("vu") or {}).get("medias") or []) if m.get("type") == "video" and not m.get("ecarte")]
        if not url or not meds: continue
        if auteurs.preuve_manquante({"plans": [{"visuels": [{"x": url}]}]}): continue      # droits par piste, échec fermé
        out.append((o, max(float(m.get("duree") or 0) for m in meds)))
    return out


def secours(cid, matiere, bornes, recette=None):
    """→ premier candidat dont le titre et le début respectent la règle de sujet de la chaîne (qualite.hors_theme), en
    essayant chaque fait vérifié ; None sinon."""
    from . import auteurs, qualite
    MOTIF[0] = ""
    f = faits(matiere)
    if not f: MOTIF[0] = FAIT; return None
    if not _clips_prouves(matiere, auteurs): MOTIF[0] = CLIP; return None
    for morceaux in f["options"]:
        v = _secours(cid, matiere, bornes, recette, avec_fait(f, morceaux))
        if v and not qualite.hors_theme(dict(v, compte=cid)): return v
    MOTIF[0] = PATRON
    return None


def _secours(cid, matiere, bornes, recette, f):
    """→ candidat {titre, script, plans, secours} ou None (faits insuffisants, droits non prouvés, aucun patron qui tient
    dans les bornes). Aucun appel réseau, aucune IA."""
    from . import auteurs, recette as _r
    recette = recette if recette is not None else (_r.yaml("secours") or {})
    clips = _clips_prouves(matiere, auteurs)
    if not clips: return None
    ev = evenement(f, recette)
    personne = len(f["n1"].split()) >= 2 and not f["n1"].isupper()
    if ev in (recette.get("montre") or []) and not (personne and any(f["n1"].lower() in str(o.get("texte", "")).lower() for o, _ in clips)):
        ev = "defaut"                                  # « regarde ce que fait X » seulement si X est dans un clip
    patrons = list(((recette.get("chaines") or {}).get(cid) or {}).get(ev) or []) + list((recette.get("patrons") or {}).get(ev) or [])
    patrons += [] if ev == "defaut" else list((recette.get("patrons") or {}).get("defaut") or [])
    for patron in patrons:
        lignes = _lignes(patron, f)
        if not lignes or not bornes[0] <= sum(len(l.split()) for l in lignes) <= bornes[1]: continue
        plans, pos = [], {}
        for i, l in enumerate(lignes):                 # chaque ligne sur le clip qui porte le plus de ses noms
            def score(k):
                noms = [n for n in {f["n1"], f.get("n2", f["n1"])} if n in l]
                return (sum(n.lower() in str(clips[k][0].get("texte", "")).lower() for n in noms), -((k - i) % len(clips)))
            o, d = clips[max(range(len(clips)), key=score)]
            t = pos.get(o["url"], 0.0)
            pos[o["url"]] = t + 2.5 if t + 5 < d else 0.0
            plans.append({"a": " ".join(l.split()[:3]), "type": "illustration", "visuels": [{"x": o["url"], "debut": round(t, 1)}]})
        titre = (f.get("f1") or f["n1"]).rstrip(".")
        return {"titre": titre[:90], "script": "\n".join(lignes), "plans": plans,
                "secours": {"evenement": ev, "origines": f["origines"], "faits": {k: f[k] for k in ("n1", "n2", "c", "f1", "f2", "f3") if k in f}}}
    return None


# --- réservation du créneau : un seul enregistrement, la réponse tardive d'une IA est écartée -------------------------

def _reservation(rid):
    return config.RACINE / "data" / "analyse" / "secours_reserves" / f"{rid}.json"


def reserver(rid, sujet):
    f = _reservation(rid)
    try: f.parent.mkdir(parents=True, exist_ok=True)
    except OSError: MOTIF[0] = SAUVEGARDE; raise
    f.write_text(json.dumps({"sujet": str(sujet)[:200], "le": datetime.datetime.now(datetime.timezone.utc).isoformat()},
                            ensure_ascii=False))


def reserve(rid):
    """Vrai si le secours a déjà écrit ce créneau : une réponse arrivée ensuite n'est pas rangée une seconde fois."""
    return _reservation(rid).exists()
