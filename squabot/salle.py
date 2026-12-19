"""Salle commune sans IA (GUICHET-ALGO-1912@1, proposition de Gemini validée par Chef ; MEMOIRE-UNIQUE-1912@1).
Appelée par le coordinateur (coord.un_passage) sur les commentaires déjà lus des guichets. Le dépôt est public : ce module
ne recopie le texte d'un commentaire que dans la FILE ATELIER d'ETAT.md (dépôt privé) ; ailleurs il n'en garde que
l'en-tête (auteur, destinataire, ID, statut, clé) et l'identifiant. Les fichiers produits vont dans le dépôt privé ; le journal de l'atelier n'imprime que des nombres."""
import hashlib, re

TETES = ("CHAT", "CLAUDE", "DOT", "GEMINI")
ROTATION = 150
_ID = re.compile(r"\b[A-Z0-9][A-Z0-9._:\-]{0,78}@\d+\b")   # même grammaire que ID_MISSION (contrat unique)
_IDEM = re.compile(r"<!-- idem:([^ >]+) -->")
_SECRET = re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|AIza[0-9A-Za-z_-]{30,}|\bsk-[A-Za-z0-9_-]{30,}"
                     r"|xox[abprs]-[A-Za-z0-9-]{20,}")
_STATUTS = re.compile(r"^(PROPOSÉ|PROPOSE|PRIS|EN COURS|LIVRÉ|LIVRE|FAIT|BLOQUÉ|BLOQUE|REÇU|RECU|VALIDÉ|VALIDE|REFUSÉ|STALE)$", re.I)


def entete(corps):
    """Première ligne « AUTEUR | POUR: X | ID | STATUT | CLÉ » ; l'ancien format « GEMINI | RÔLE | ID | … » reste lu."""
    t = str(corps or "")
    champs = [c.strip() for c in t.split("\n", 1)[0].split("|")]
    e = {"auteur": champs[0].upper() if champs and champs[0] else "", "pour": "", "role": "", "id": "", "statut": "", "cle": ""}
    for c in champs[1:]:
        if c.upper().startswith("POUR:"): e["pour"] = c.split(":", 1)[1].strip().upper()
        elif not e["id"] and _ID.fullmatch(c): e["id"] = c
        elif _STATUTS.match(c): e["statut"] = c.upper()
        elif e["id"] and not e["cle"] and re.fullmatch(r"[\w:@.-]{3,80}", c) and not _ID.fullmatch(c): e["cle"] = c
        elif not e["id"] and not e["pour"] and not e["role"] and re.fullmatch(r"[A-ZÀ-Ü0-9 -]{2,30}", c): e["role"] = c
    if not e["id"]:
        m = _ID.search(t); e["id"] = m.group(0) if m else ""
    m = _IDEM.search(t)
    if m: e["cle"] = m.group(1)
    return e


def reveiller(e, reg=None):
    """Ancienne entrée gardée pour les lecteurs : identités à réveiller selon le CONTRAT UNIQUE (decider). Sans registre,
    personne (POUR: TOUS = information, jamais de réveil ; consigne de Squa du 19/12)."""
    if not reg or not isinstance(e, dict) or "body" not in e: return []
    return decider(e, etat_initial(), reg)["reveils"]


_BLOC_FILE = re.compile(r"\n*<!-- FILE ([A-Z0-9-]+) -->.*?<!-- /FILE \1 -->\n?", re.S)


def empreinte(corps):
    """Empreinte canonique d'ETAT.md : 16 caractères hexadécimaux du sha256 du corps (sans la ligne VERSION), blocs
    <!-- FILE X --> exclus : une boîte aux lettres n'est pas l'état, une ligne déposée ne périme donc aucune citation
    (TRANSPORT-REEL-1912@1). Sans bloc, l'empreinte est inchangée."""
    return hashlib.sha256(_BLOC_FILE.sub("\n", str(corps)).encode() if _BLOC_FILE.search(str(corps))
                          else str(corps).encode()).hexdigest()[:16]


def versionner(texte, heure, connues=()):
    """Ligne 1 de memoire/commun/ETAT.md : « VERSION n · hash h · heure UTC » (seule autorité de version, écrite par le
    coordinateur). La version n'avance que si le corps change, et ne recule jamais : n = plus haute connue (ligne
    actuelle, VERSION.json, historique git passé dans `connues` = [(version, hash), …]) + 1. Une ligne à 12 caractères
    (ancien format) dont le hash est le préfixe du nouveau = même corps : migrée sans changer de version."""
    lignes = str(texte).split("\n")
    prec = re.match(r"VERSION (\d+) · hash ([0-9a-f]+) · ", lignes[0]) if lignes else None
    corps = "\n".join(lignes[2:] if prec else lignes)
    h = empreinte(corps)
    vus = [(int(v), str(x)) for v, x in connues] + ([(int(prec.group(1)), prec.group(2))] if prec else [])
    haut = max((v for v, _ in vus), default=0)
    hist = sorted({x for _, x in vus} | {h})
    meme = [v for v, x in vus if x == h or (len(x) == 12 and h.startswith(x))]
    if not prec and meme and max(meme) == haut:                 # en-tête effacé par une régénération, corps identique
        n = haut
        return f"VERSION {n} · hash {h} · {heure} UTC\n\n" + corps, {"version": n, "hash": h, "le": heure, "connues": hist}
    if prec and h.startswith(prec.group(2)) and int(prec.group(1)) >= haut:
        le = re.search(r"· hash [0-9a-f]+ · (.+?) UTC", lignes[0]); le = le.group(1) if le else heure
        n = int(prec.group(1))
        return f"VERSION {n} · hash {h} · {le} UTC\n\n" + corps, {"version": n, "hash": h, "le": le, "connues": hist}
    n = haut + 1
    return f"VERSION {n} · hash {h} · {heure} UTC\n\n" + corps, {"version": n, "hash": h, "le": heure, "connues": hist}


def gemini_reponses(lignes, depot):
    """GEMINI-REPONSES.md (historique, à ne pas confondre avec GEMINI-ETAT.md, mémoire opérationnelle de la boucle) :
    tableau des « GEMINI | … » des PR 1 et 4 : heure, PR, rôle, ID, statut, lien. Aucun texte recopié."""
    out = ["# GEMINI — historique des réponses (PR 1 et 4)", "", "Produit par le coordinateur (salle.py), sans IA ; en-têtes seulement.", "",
           "| Heure (UTC) | PR | Rôle ou destinataire | ID | Statut | Lien |", "|---|---|---|---|---|---|"]
    for n, quand, corps, cid in sorted(lignes, key=lambda x: x[1], reverse=True):
        if n not in (1, 4) or not str(corps).lstrip().upper().startswith("GEMINI"): continue
        e = entete(corps)
        lien = f"https://github.com/{depot}/pull/{n}#issuecomment-{cid}"
        out.append(f"| {str(quand)[:16].replace('T', ' ')} | PR {n} | {e['role'] or ('POUR: ' + e['pour'] if e['pour'] else '—')} "
                   f"| {e['id'] or '—'} | {e['statut'] or '—'} | [#{cid}]({lien}) |")
    return "\n".join(out) + "\n"


gemini_etat = gemini_reponses          # ancien nom, gardé pour les lecteurs existants


def alertes(lignes, totaux):
    """Doublons (même clé ou même corps), commentaires qui contiennent un secret (identifiants seulement), rotation due."""
    groupes = {}
    for n, quand, corps, cid in lignes:
        e = entete(corps)
        k = (n, e["cle"]) if e["cle"] else (n, hashlib.sha256(str(corps).encode()).hexdigest())
        groupes.setdefault(k, []).append(cid)
    return {"doublons": sorted(sorted(v) for v in groupes.values() if len(v) > 1),
            "secrets": sorted(cid for n, q, corps, cid in lignes if _SECRET.search(str(corps))),
            "rotation": [f"{k} : {v} commentaires (> {ROTATION})" for k, v in sorted(totaux.items()) if (v or 0) > ROTATION]}


MAX_HOPS = 3


def boucles(lignes):
    """ID dont les commentaires alternent entre auteurs plus de MAX_HOPS fois sans que le STATUT change (anti-boucle)."""
    par_id = {}
    for n, quand, corps, cid in sorted(lignes, key=lambda x: x[1]):
        e = entete(corps)
        if e["id"]: par_id.setdefault((n, e["id"]), []).append(e)
    out = set()
    for (n, i), es in par_id.items():
        hops, prec = 0, None
        for e in es:
            if prec and e["statut"] != prec["statut"]: hops = 0
            elif prec and e["auteur"] != prec["auteur"]: hops += 1
            prec = e
            if hops > MAX_HOPS: out.add(i)
    return sorted(out)


def perimes(lignes, version):
    """Commentaires dont la citation « etat:<empreinte> » est périmée, inconnue, invalide ou invérifiable (même règle que
    decider : citation()). L'ancien repérage « hash <hex> » est abandonné : il prenait des SHA de commit pour des
    versions d'ETAT.md (contre-exemple dans tests/test_salle.py). Seuls les commentaires postés depuis la version
    courante sont listés : avant, l'empreinte citée était peut-être la bonne."""
    if not version or not version.get("le"): return []
    depuis = str(version["le"]).replace(" ", "T")[:16]
    return sorted(cid for n, quand, corps, cid in lignes if str(quand)[:16] >= depuis and not citation(corps, version)[0])


def _alerter(titre, message):
    from . import notif
    return notif.envoyer(titre, message, priorite=4, tags="warning")


def dead_man(etat, lu):
    """3 passages de suite sans lecture des guichets (403, délai) = UNE alerte au créateur ; remis à zéro au retour."""
    e = dict(etat or {})
    if lu: return {"echecs": 0, "alerte": False}
    e["echecs"] = int(e.get("echecs") or 0) + 1
    if e["echecs"] >= 3 and not e.get("alerte"):
        _alerter("Squabot : guichets illisibles", f"{e['echecs']} passages de suite sans lecture des PR (403 ou délai). "
                 "Le coordinateur travaille à l'aveugle : vérifier la clé SQUABOT_TOKEN.")
        e["alerte"] = True
    return e


# ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
# CONTRAT DE ROUTAGE UNIQUE (ROUTEUR-UNIQUE-1912@1, Claude Duet, sur le moteur d'Atelier ; consignes de Squa du 19/12
# 05:13Z et 05:24Z, contre-expertise de Chat). Moteur GÉNÉRIQUE et pur : le registre des membres (identités, alias,
# familles, transports) vit dans le dépôt privé et arrive en argument ; ce module ne contient aucune donnée réelle.
#
#   POUR: …        information seulement, jamais de réveil (TOUS compris)
#   RÉVEIL: …      réveil ciblé des identités nommées, en parallèle (une famille ambiguë est refusée)
#   URGENCE: TOUS  mobilisation exceptionnelle de toutes les identités
#
# Décision par identité : réveillée seulement si son transport est prouvé ET actif (adaptateur), si sa ligne de signal
# porte EXACTEMENT l'ID de la mission (« 🔔 X — ID »), si elle n'a pas déjà été réveillée avec succès pour cette mission
# et si l'auteur n'est pas elle. Profondeur de cascade (commentaires réveilleurs successifs d'une mission) ≠ largeur
# (destinataires d'un même commentaire) : trois réveils en parallèle consomment UN niveau.
# Une erreur corrigible par l'auteur (signal absent ou faux, nom inconnu ou ambigu, empreinte fausse) ne consomme pas la
# CLÉ-IDEMP : le message corrigé repasse, sans redoubler les réveils déjà réussis.
# Empreinte d'ETAT.md : 16 caractères hexadécimaux (sha256 du corps), citée « etat:<empreinte> » ; 12 caractères =
# ancien format, accepté seulement s'il est le préfixe de l'empreinte courante. Inconnue, ambiguë, invalide, périmée ou
# version illisible = aucune action dépendante (ni réveil, ni consommation de clé, ni changement d'état).
# ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
import unicodedata
from collections import Counter

ID_MISSION = re.compile(r"^[A-Z0-9][A-Z0-9._:\-]{0,78}@\d+$")
_CITE = re.compile(r"\betat:([0-9A-Za-z]+)")
_CLEF = re.compile(r"^(POUR|REVEIL|URGENCE)\s*:\s*(.*)$")
_META = re.compile(r"^(ORIGINE|ROLE|CANAL)\s*:")
CORRIGIBLES = ("REVEIL-MANQUANT", "SIGNAL-ID-DIFFERENT", "DESTINATAIRE-INCONNU", "DESTINATAIRE-AMBIGU", "MISSION-INVALIDE",
               "EMPREINTE-INVALIDE", "EMPREINTE-INCONNUE", "STALE-HASH", "VERSION-ILLISIBLE", "REVEIL-TOUS-INTERDIT")


def norm(x):
    return "".join(c for c in unicodedata.normalize("NFD", str(x)) if unicodedata.category(c) != "Mn").upper().strip(" *`")


def champs_entete(corps):
    """En-tête = ligne 1 « AUTEUR | … » + les lignes CLÉS qui la suivent immédiatement (« RÉVEIL: CHAT,GEMINI » seule sur la
    ligne 2, usage réel du 19/12, #7861812858) → (champs libres de la ligne 1, {POUR|REVEIL|URGENCE: valeur}, nb de
    lignes d'en-tête). Clés reconnues sans accents, à toute place ; une clé répétée s'ajoute (valeurs jointes)."""
    lignes = str(corps or "").lstrip("\ufeff").strip().split("\n")
    libres, cles = [], {}
    def ajouter(cle, val):
        cles[cle] = (cles[cle] + "," + val) if cle in cles else val
    for k, c in enumerate(x.strip() for x in lignes[0].split("|")):
        m = _CLEF.match(norm(c)) if k else None
        if m: ajouter(m.group(1), c.split(":", 1)[1])
        else: libres.append(c)
    n = 1
    while n < len(lignes):
        x = lignes[n].strip()
        if _CLEF.match(norm(x)) and "|" not in x:
            ajouter(_CLEF.match(norm(x)).group(1), x.split(":", 1)[1]); n += 1
        elif _META.match(norm(x)): n += 1      # « ORIGINE: … | RÔLE: … » (#7862727309) : déclaratif, ne coupe pas l'en-tête
        else: break
    return libres, cles, n


def identite(nom, reg):
    """Nom → (identité, None) | (None, 'famille') | (None, None). Identité = une IA précise ; famille = plusieurs."""
    n = norm(nom)
    for k, v in reg["identites"].items():
        if n == norm(k) or n in [norm(a) for a in v.get("alias", [])]: return k, None
    if any(n == norm(f) for f in reg.get("familles", {})): return None, "famille"
    return None, None


def famille_de(nom, reg):
    n = norm(nom)
    return next((list(v) for f, v in reg.get("familles", {}).items() if n == norm(f)), [])


def origine(commentaire, reg):
    """Identité VÉRIFIÉE (mission SSE-ET-ROUTAGE-1912@1) : l'application GitHub qui a posté (performed_via_github_app,
    fournie par GitHub, non falsifiable par le texte) croisée avec l'auteur déclaré en ligne 1. Toutes les IA postent
    sous le même compte : seule l'application distingue les familles, jamais le fil (une application sert plusieurs
    têtes). → (verdict, famille_auteur, famille_application), verdict :
      « compatible »      application connue de la famille déclarée ;
      « relais-declare »  application d'une autre famille, mais le texte (3 premières lignes) dit « relayé par » elle ;
      « contradictoire »  application d'une autre famille, sans relais déclaré : anomalie à signaler ;
      « indeterminee »    application absente ou nulle (contre-test de Chat #7862951260 : nulle ne prouve ni Squa ni
                          Gemini), inconnue, ou auteur non reconnu.
    Indicatif : jamais un réveil, jamais un blocage. Registre : {"applications": {"<id>": "FAMILLE"}}."""
    apps = {k: v for k, v in (reg.get("applications") or {}).items() if str(k).isdigit()}
    corps = commentaire.get("body") if isinstance(commentaire, dict) else commentaire
    app = (commentaire.get("performed_via_github_app") or {}) if isinstance(commentaire, dict) else {}
    libres = champs_entete(corps)[0]
    auteur, _ = identite(libres[0] if libres else "", reg)
    fam_auteur = reg["identites"][auteur].get("famille") if auteur else (norm(libres[0]) if libres and
                                                                          famille_de(libres[0], reg) else None)
    fam_app = apps.get(str(app.get("id"))) if app.get("id") is not None else None
    if not fam_auteur or not fam_app: return "indeterminee", fam_auteur, fam_app
    if fam_auteur == fam_app: return "compatible", fam_auteur, fam_app
    tete = norm(" ".join(str(corps or "").split("\n")[:3]))
    noms = [norm(fam_app)] + [norm(n) for k in reg.get("familles", {}).get(fam_app, [])
                              for n in [k] + reg["identites"].get(k, {}).get("alias", [])]
    if re.search(r"RELAY|RELAIS", tete) and any(re.search(r"\b" + re.escape(n) + r"\b", tete) for n in noms if n):
        return "relais-declare", fam_auteur, fam_app
    return "contradictoire", fam_auteur, fam_app


def destinataires(valeur, reg, pour_lecture=False):
    """« GEMINI, gemini-boucle / DOT » → (identités dédupliquées dans l'ordre, tous?, erreurs). En lecture, une famille
    s'étend à ses identités ; en réveil, elle est ambiguë (refusée)."""
    out, err, tous = [], [], False
    for brut in re.split(r"[,/+;]", str(valeur or "")):
        n = norm(brut)
        if not n: continue
        if n == "TOUS": tous = True; continue
        k, f = identite(n, reg)
        if k: ks = [k]
        elif f and pour_lecture: ks = famille_de(n, reg)
        elif f: err.append(f"DESTINATAIRE-AMBIGU:{n}"); continue
        else: err.append(f"DESTINATAIRE-INCONNU:{n}"); continue
        out += [x for x in ks if x not in out]
    return out, tous, err


ETATS_ACTIFS = ("reel",)          # « cable » = branché et testé, pas encore activé (seul Squa passe un transport à « reel »)


def transport_actif(t, etats=ETATS_ACTIFS):
    return bool(t) and t.get("etat") in etats and bool(t.get("adaptateur"))


def signaux(corps, reg, lignes=None):
    """{identité: [ID, …]} du BLOC de signaux : les lignes « 🔔 … » consécutives en tête (ligne 1, ou juste après
    l'en-tête). Un réveil parallèle a autant de lignes que de destinataires ; une ligne 🔔 citée plus bas dans le texte
    n'est jamais un signal. Les lignes « ORIGINE: » de l'en-tête sont sautées. Une ligne 1 « GEMINI | » ne porte de
    signal qu'avec un RÉVEIL: ou URGENCE: explicite."""
    brut = str(corps or "").lstrip("\ufeff").lstrip()
    # 19/12 : l'outil de Gemini impose le préfixe « GEMINI | ». Ses réponses (ancien format, transition) ne portent
    # jamais de signal (un écho de 🔔 ne réveille personne) ; seul un RÉVEIL:/URGENCE: explicite rend ses 🔔 valides,
    # et l'exclusion de l'auteur dans decider garantit qu'un commentaire de Gemini ne réveille jamais Gemini.
    if brut.startswith("GEMINI |") and not ({"REVEIL", "URGENCE"} & set(champs_entete(brut)[1])): return {}
    tout = [x.lstrip() for x in re.split(r"\r?\n", brut)]
    i = 0 if tout and tout[0].startswith("🔔") else champs_entete(brut)[2]
    bloc = []
    while i < len(tout) and tout[i].startswith("🔔"): bloc.append(tout[i]); i += 1
    out = {}
    for l in bloc:
        for k, v in reg["identites"].items():
            for t in v.get("transports", []):
                g = t.get("gabarit") or ""
                if t.get("type") == "ligne" and g and l.startswith(g):
                    x = (l[len(g):].split("|")[0].strip().split() or [""])[0]
                    if ID_MISSION.match(x): out.setdefault(k, []).append(x)
    return out


def _cite(corps):
    """Empreinte citée : « etat:<hex> » n'importe où, ou un champ d'en-tête « hash <hex> » (format d'Atelier). Un SHA de
    commit dans le texte libre n'est jamais pris pour une version d'ETAT.md."""
    m = _CITE.search(str(corps or ""))
    if m: return m.group(1)
    for c in champs_entete(corps)[0][1:]:
        m = re.fullmatch(r"hash[ :]+([0-9A-Za-z]+)", c.strip(), re.I)
        if m: return m.group(1)
    return None


def citation(corps, version):
    """(ok, erreur) pour l'empreinte citée. Pas de citation = (True, None). version = {'hash': 16 hex, 'connues': […]}."""
    h = _cite(corps)
    if h is None: return True, None
    h = h.lower()
    if not re.fullmatch(r"[0-9a-f]{12}|[0-9a-f]{16}", h): return False, "EMPREINTE-INVALIDE"
    courante = (version or {}).get("hash") or ""
    if not re.fullmatch(r"[0-9a-f]{16}", courante): return False, "VERSION-ILLISIBLE"
    if courante.startswith(h): return True, None
    connues = [str(x) for x in (version or {}).get("connues", [])]
    if any(c.startswith(h) for c in connues): return False, "STALE-HASH"
    return False, "EMPREINTE-INCONNUE"


def etat_initial():
    return {"reussis": set(), "cles": set(), "profondeur": Counter()}


def decider(commentaire, etat, reg, version=None, etats=ETATS_ACTIFS):
    """UNE décision (pure) pour un commentaire, l'état des précédents étant donné. → dict : lecture, réveils (identités
    à réveiller maintenant), refus, erreurs, consomme_cle, profondeur. Aucun texte du commentaire n'est renvoyé."""
    corps = commentaire.get("body") if isinstance(commentaire, dict) else commentaire
    libres, cles, _ = champs_entete(corps)
    sig = signaux(corps, reg)
    err, infos = [], []
    toutes = list(reg["identites"])
    if not cles:                                               # ancien format : la ligne de signal seule
        auteur, fam = identite(libres[0] if libres else "", reg)
        exclus = [auteur] if auteur else famille_de(libres[0] if libres else "", reg)
        mission = next((ids[0] for ids in sig.values()), "")
        voulus = [k for k in sig if k not in exclus]
        lecture, pour_tous, mode = list(voulus), False, "ancien"
        infos.append("ANCIEN-FORMAT")
    else:
        auteur, fam = identite(libres[0], reg)
        exclus = [auteur] if auteur else famille_de(libres[0], reg)
        if fam: infos.append("AUTEUR-FAMILLE")                 # auteur ambigu : toute sa famille est exclue (anti-boucle)
        ids = [c for c in libres[1:] if ID_MISSION.match(c)]
        mission = ids[0] if ids else ""
        pour, pour_tous, e1 = destinataires(cles.get("POUR"), reg, pour_lecture=True)
        rev, rev_tous, e2 = destinataires(cles.get("REVEIL"), reg)
        urg, urg_tous, e3 = destinataires(cles.get("URGENCE"), reg)
        err += e1 + e2 + e3 + (["REVEIL-TOUS-INTERDIT"] if rev_tous else [])
        mode = "transition" if "REVEIL" not in cles and "URGENCE" not in cles else "contrat"
        herites = [p for p in pour if mode == "transition" and mission in sig.get(p, [])]   # « POUR: X » + « 🔔 X — ID »
        if herites: infos.append("FORMAT-TRANSITION")
        voulus = []
        for p in (toutes if urg_tous else []) + urg + rev + herites:
            if p not in voulus and p not in exclus: voulus.append(p)
        lecture = []
        for p in (toutes if pour_tous or urg_tous else []) + pour + rev + urg:
            if p not in lecture: lecture.append(p)
        err += [f"REVEIL-NON-DEMANDE:{k}" for k in sig if k not in voulus and k not in exclus]
        err += [f"REVEIL-AUTEUR:{k}" for k in sig if k in exclus]
    if (voulus or mode == "ancien" and sig) and not ID_MISSION.match(mission or ""): err.append("MISSION-INVALIDE")
    ok_cite, e_cite = citation(corps, version)
    if not ok_cite: err.append(e_cite)
    cle = (libres[-1] if cles and len(libres) > 3 else "")
    m_idem = _IDEM.search(str(corps or ""))
    if m_idem: cle = m_idem.group(1)
    bloque = (not ok_cite) or "MISSION-INVALIDE" in err
    if cle and cle in etat["cles"]: err.append(f"DOUBLON-CLE"); bloque = True
    reveils, refus = [], []
    for p in voulus:
        ts = reg["identites"][p].get("transports", [])
        t = next((x for x in ts if transport_actif(x, etats)), None)
        if (p, mission) in etat["reussis"]: refus.append(f"DEJA-REVEILLE:{p}"); continue
        if not t:
            refus.append(f"SANS-TRANSPORT-ACTIF:{p}"); continue
        if t.get("type") == "ligne":
            if not sig.get(p): refus.append(f"REVEIL-MANQUANT:{p}"); continue
            if mission not in sig[p]: refus.append(f"SIGNAL-ID-DIFFERENT:{p}"); continue
        reveils.append(p)
    prof_max = reg.get("regles", {}).get("max_profondeur", 3)
    if reveils and not bloque and etat["profondeur"][mission] >= prof_max: err.append("MAX-PROFONDEUR"); bloque = True
    if bloque: reveils = []
    corrigible = any(x.split(":")[0] in CORRIGIBLES for x in err + refus)
    return {"id": commentaire.get("id") if isinstance(commentaire, dict) else None, "mode": mode, "auteur": auteur,
            "mission": mission, "lecture": lecture, "reveils": reveils, "refus": refus, "erreurs": err, "infos": infos,
            "cle": cle, "consomme_cle": bool(cle) and not bloque and not corrigible,
            "profondeur": etat["profondeur"][mission] + (1 if reveils else 0)}


def appliquer(etat, d, reussis=None):
    """Seuls les réveils RÉUSSIS (transport confirmé) entrent dans l'état ; par défaut tous ceux décidés. La clé n'est
    consommée que si TOUS les réveils décidés ont réussi : après un échec de transport (total ou partiel), le même
    message ou sa copie avec la même clé reprend les seules cibles en échec (les réussies sont DEJA-REVEILLE, contre-test
    de Chat #7861846709). Une décision bloquée ou corrigible ne consomme pas sa clé ; sans réveil, la profondeur reste."""
    ok = list(d["reveils"] if reussis is None else [p for p in d["reveils"] if p in reussis])
    for p in ok: etat["reussis"].add((p, d["mission"]))
    if ok: etat["profondeur"][d["mission"]] += 1
    if d["consomme_cle"] and len(ok) == len(d["reveils"]): etat["cles"].add(d["cle"])
    return etat


def rejouer(commentaires, reg, version=None, etats=ETATS_ACTIFS):
    """Rejoue un guichet hors production, dans l'ordre de création (même si les événements arrivent en désordre)."""
    etat, out = etat_initial(), []
    for c in sorted(commentaires, key=lambda c: (c.get("id") or 0)):
        d = decider(c, etat, reg, version, etats); appliquer(etat, d); out.append(d)
    return out


# ── TRANSPORTS (TRANSPORT-REEL-1912@1) ─ une décision devient des envois concrets, un par transport actif de chaque
# identité réveillée. Pur : aucun réseau ici. L'exécutant (dépôt privé) poste, écrit le bloc ou laisse la file à
# l'abonné de la salle ; le texte envoyé ne contient que le gabarit, l'ID de la mission et le numéro du commentaire.
ADAPTATEURS = {"commentaire-pr": "commentaire", "bloc-etat": "bloc", "session": "session",
               "relais-apps-script-pr4": "externe", "lecture-native-pr4": "externe", "abonnement-pr4": "externe"}


def envois(d, reg, etats=ETATS_ACTIFS):
    """→ [{identite, mission, sorte, pr?, texte?, bloc?, ligne?, cible?, marque}] pour les réveils de la décision."""
    out = []
    for p in d["reveils"]:
        for t in reg["identites"][p].get("transports", []):
            if not transport_actif(t, etats): continue
            sorte = ADAPTATEURS.get(t["adaptateur"], "inconnu")
            e = {"identite": p, "mission": d["mission"], "sorte": sorte, "adaptateur": t["adaptateur"],
                 "marque": f"relais #{d['id']}"}
            if sorte == "commentaire":
                e.update(pr=t["pr"], texte=f"{t['gabarit']}{d['mission']}\n({e['marque']})")
            elif sorte == "bloc":
                e.update(bloc=t["bloc"], ligne=f"- {d['mission']} · {e['marque']}")
            elif sorte == "session":
                e.update(cible=t.get("cible"))
            out.append(e)
    return out


def inserer_bloc(texte, nom, ligne, garder=20):
    """Ajoute « ligne » au bloc <!-- FILE nom --> … <!-- /FILE nom --> (créé en fin de texte s'il manque). Une ligne
    déjà présente n'est pas redoublée ; seules les « garder » dernières restent. Le reste du texte ne bouge pas."""
    a, b = f"<!-- FILE {nom} -->", f"<!-- /FILE {nom} -->"
    if a in texte and b in texte and texte.index(a) < texte.index(b):
        i, j = texte.index(a) + len(a), texte.index(b)
        lignes = [x for x in texte[i:j].split("\n") if x.strip()]
    else:
        i = j = None; lignes = []
    if ligne in lignes: return texte
    bloc = a + "\n" + "\n".join((lignes + [ligne])[-garder:]) + "\n" + b
    if i is None: return texte.rstrip("\n") + "\n\n" + bloc + "\n"
    return texte[:i - len(a)] + bloc + texte[j + len(b):]


# 19/12 (CHEF-A-JOUR-1912@1) : FILE ATELIER. Les ordres « CLAUDE | POUR: ATELIER » de la PR 4 recopiés dans ETAT.md
# (dépôt PRIVÉ seulement : c'est la seule sortie de ce module qui garde un extrait du texte) ; l'Atelier la relit entre
# deux étapes d'une longue tâche.
_DEBUT, _FIN = "<!-- FILE ATELIER -->", "<!-- /FILE ATELIER -->"


def file_atelier(lignes, depot, n=8):
    import datetime as dt
    out = []
    for g, quand, corps, cid in sorted(lignes, key=lambda x: str(x[1])):
        e = entete(corps)
        if g != 4 or not e["auteur"].startswith("CLAUDE") or "ATELIER" not in re.split(r"[,/+\s]+", e["pour"]): continue
        try: h = dt.datetime.fromisoformat(str(quand).replace("Z", "+00:00")).astimezone(dt.timezone(dt.timedelta(hours=-5)))
        except ValueError: continue
        corps2 = " ".join(str(corps).split("\n", 1)[1].split()) if "\n" in str(corps) else ""
        out.append(f"- {h:%d/%m %H} h {h:%M} · {e['id'] or 'sans ID'} · {e['statut'] or '?'} · "
                   f"https://github.com/{depot}/pull/4#issuecomment-{cid} · {corps2[:240]}")
    return "\n".join([_DEBUT, "## FILE ATELIER (ordres de Chef, PR 4, heure d'Ottawa ; recopiés par le coordinateur)"]
                     + (out[-n:] or ["- (aucun ordre)"]) + [_FIN])


_LIGNE_RELAIS = re.compile(r"- [A-Z0-9][A-Z0-9._:\-]{0,78}@\d+ · relais #[0-9]+")


def inserer_file(texte, bloc):
    """Remplace la FILE ATELIER par le bloc régénéré (ordres de Chef) en GARDANT les lignes de relais
    « - MISSION · relais #id » déposées par le transport (inserer_bloc) : correctif de Chat (#7862407726), sinon la
    régénération suivante effaçait la mission relayée. Les deux modes d'écriture partagent ainsi le même bloc."""
    t = str(texte)
    if _DEBUT in t and _FIN in t:
        a, reste = t.split(_DEBUT, 1)
        ancien, fin = reste.split(_FIN, 1)
        for ligne in dict.fromkeys(ancien.splitlines()):
            if _LIGNE_RELAIS.fullmatch(ligne) and ligne not in bloc.splitlines():
                bloc = bloc.replace("- (aucun ordre)\n", "").replace(_FIN, ligne + "\n" + _FIN)
        return a + bloc + fin
    return t.rstrip("\n") + "\n\n" + bloc + "\n"
