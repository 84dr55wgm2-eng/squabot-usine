"""Salle commune sans IA (GUICHET-ALGO-1912@1, proposition de Gemini validée par Chef ; MEMOIRE-UNIQUE-1912@1).
Appelée par le coordinateur (coord.un_passage) sur les commentaires déjà lus des guichets. Le dépôt est public : ce module
ne recopie le texte d'un commentaire que dans la FILE ATELIER d'ETAT.md (dépôt privé) ; ailleurs il n'en garde que
l'en-tête (auteur, destinataire, ID, statut, clé) et l'identifiant. Les fichiers produits vont dans le dépôt privé ; le journal de l'atelier n'imprime que des nombres."""
import hashlib, re

TETES = ("CHAT", "CLAUDE", "DOT", "GEMINI")
ROTATION = 150
_ID = re.compile(r"\b[A-Z][A-Z0-9-]*-\d{4}@\d+\b")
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
        # 19/12 (Gemini, 14 faux doublons sur 15) : une clé réelle a des minuscules (« relais-a-1 ») ; un mot de statut en
        # majuscules (DEMANDE, CONTRE-AVIS, AVIS…) n'en est jamais une
        elif e["id"] and not e["cle"] and re.fullmatch(r"[\w:@.-]{3,80}", c) and not _ID.fullmatch(c) and re.search(r"[a-zà-ÿ]", c): e["cle"] = c
        elif not e["id"] and not e["pour"] and not e["role"] and re.fullmatch(r"[A-ZÀ-Ü0-9 -]{2,30}", c): e["role"] = c
    if not e["id"]:
        m = _ID.search(t); e["id"] = m.group(0) if m else ""
    m = _IDEM.search(t)
    if m: e["cle"] = m.group(1)
    return e


def reveiller(e):
    """Routage sur POUR: ; TOUS = les 3 têtes et Dot, jamais les sous-fils."""
    p = str(e.get("pour") or "").upper()
    return list(TETES) if p == "TOUS" else [x for x in TETES if x == p]


def versionner(texte, heure):
    """Ligne 1 de memoire/commun/ETAT.md : « VERSION n · hash h · heure UTC ». La version n'avance que si le corps change."""
    lignes = str(texte).split("\n")
    prec = re.match(r"VERSION (\d+) · hash ([0-9a-f]+) · ", lignes[0]) if lignes else None
    corps = "\n".join(lignes[2:] if prec else lignes)
    h = hashlib.sha256(corps.encode()).hexdigest()[:12]
    if prec and prec.group(2) == h:
        le = re.search(r"· hash [0-9a-f]+ · (.+?) UTC", lignes[0])
        return texte, {"version": int(prec.group(1)), "hash": h, "le": le.group(1) if le else None}
    n = int(prec.group(1)) + 1 if prec else 1
    return f"VERSION {n} · hash {h} · {heure} UTC\n\n" + corps, {"version": n, "hash": h, "le": heure}


def gemini_etat(lignes, depot):
    """Tableau des « GEMINI | … » des PR 1 et 4 : heure, PR, rôle, ID, statut, lien. Aucun texte recopié."""
    out = ["# GEMINI — état des réponses (PR 1 et 4)", "", "Produit par le coordinateur (salle.py), sans IA ; en-têtes seulement.", "",
           "| Heure (UTC) | PR | Rôle ou destinataire | ID | Statut | Lien |", "|---|---|---|---|---|---|"]
    for n, quand, corps, cid in sorted(lignes, key=lambda x: x[1], reverse=True):
        if n not in (1, 4) or not str(corps).lstrip().upper().startswith("GEMINI"): continue
        e = entete(corps)
        lien = f"https://github.com/{depot}/pull/{n}#issuecomment-{cid}"
        out.append(f"| {str(quand)[:16].replace('T', ' ')} | PR {n} | {e['role'] or ('POUR: ' + e['pour'] if e['pour'] else '—')} "
                   f"| {e['id'] or '—'} | {e['statut'] or '—'} | [#{cid}]({lien}) |")
    return "\n".join(out) + "\n"


def alertes(lignes, totaux):
    """Doublons (même clé ou même corps), commentaires qui contiennent un secret (identifiants seulement), rotation due."""
    groupes = {}
    for n, quand, corps, cid in lignes:
        e = entete(corps)
        k = (n, e["id"], e["cle"]) if e["cle"] else (n, hashlib.sha256(str(corps).encode()).hexdigest())
        groupes.setdefault(k, []).append(cid)
    return {"doublons": sorted(sorted(v) for v in groupes.values() if len(v) > 1),
            "secrets": sorted(cid for n, q, corps, cid in lignes if _SECRET.search(str(corps))),
            "rotation": [f"{k} : {v} commentaires (> {ROTATION})" for k, v in sorted(totaux.items()) if (v or 0) > ROTATION]}


MAX_HOPS = 3
_HASH = re.compile(r"\bhash[ :]+([0-9a-f]{8,16})\b", re.I)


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
    """STALE-HASH : commentaires postés après la version courante qui citent un autre hash (à ne jamais appliquer)."""
    if not version or not version.get("hash") or not version.get("le"): return []
    depuis = str(version["le"]).replace(" ", "T")
    return sorted(cid for n, quand, corps, cid in lignes
                  if str(quand)[:16] >= depuis[:16] and (m := _HASH.search(str(corps))) and m.group(1).lower() != version["hash"])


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


_RELAIS = re.compile(r"- [A-Z0-9][A-Z0-9._:\-]{0,78}@\d+ · relais #[0-9]+")


def inserer_file(texte, bloc):
    """Remplace la FILE ATELIER ; les lignes de relais écrites dans le même bloc (salle.inserer_bloc, branche de Duet)
    sont gardées, sans doublon (Chat, PR 4 #7862407726)."""
    t = str(texte)
    if _DEBUT in t and _FIN in t:
        a, reste = t.split(_DEBUT, 1)
        ancien, fin = reste.split(_FIN, 1)
        for ligne in dict.fromkeys(ancien.splitlines()):
            if _RELAIS.fullmatch(ligne) and ligne not in bloc.splitlines():
                bloc = bloc.replace("- (aucun ordre)\n", "").replace(_FIN, ligne + "\n" + _FIN)
        return a + bloc + fin
    return t.rstrip("\n") + "\n\n" + bloc + "\n"
