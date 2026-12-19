"""Coordinateur en OMBRE (COORD-OMBRE-1812@1, Chef 18/12 ; créateur : « que chacun connaisse son rôle… une planète qui
s'auto-régule »). LECTURE SEULE du registre canonique (organisation/FILE-TRAVAIL.md, tenu par Dot) et des guichets
(commentaires des PR 1, 2 et 4) : il calcule les six décisions de Chat (ALGO-PILOTE-1812@1, PR 4 #7830276122 : priorité,
attribution, relance, alimentation, métronome, retour au cap) et écrit à côté l'ANNUAIRE vivant (organisation/ANNUAIRE.md
+ annuaire.json) et ses PROPOSITIONS, chacune avec une clé unique. Il n'écrit jamais dans le registre et n'envoie rien :
un seul écrivain appliquera les transitions après validation (Chat). Une donnée absente reste inconnue.

    python -m squabot coord                 # un passage (registre + guichets si un jeton est là)
    python -m squabot coord --veiller 21000 # veille : un passage dès qu'un guichet ou le registre change
"""
import datetime as dt, hashlib, json, math, os, re, subprocess, time
from collections import Counter
from pathlib import Path

SCHEMA = "annuaire/2"
REGISTRE = ("organisation", "FILE-TRAVAIL.md")
CANAUX = ("organisation", "annuaire-canaux.json")
ETAT = ("organisation", "coord-etat.json")
GARANTIE = ("data", "analyse", "garantie.json")
FILS = ("organisation", "fils-cible.json")     # FILS-CIBLE-1812@1 : fils permanents et « à la demande »
SILENCE = dt.timedelta(hours=24)
GUICHETS = (1, 2, 4)
CIBLES_CHAT = {"rapide": 3, "profond": 2}               # Chat : 3 rapides + 2 profondes prenables
SANS_HISTOIRE = dt.timedelta(minutes=5)
_ETAT = re.compile(r"^\s*(PRÊT|PRIS|FAIT|BLOQUÉ|INTERROMPU|RÉSERVE|EN FILE)\b", re.I)
_CLASSE = re.compile(r"\bP([012])\b")
PARIS = dt.timezone(dt.timedelta(hours=1))
# préfixes des guichets → (membre, sorte) ; sorte = signal | prise | livre | bloque | progres
_MOTIFS = [
    (re.compile(r"^🔔 Dot — ([^\s|]+)"), "Dot", "signal"),
    (re.compile(r"^\**\s*Dot \| ([^\s|*]+) \| ([^|*\n]+)"), "Dot", None),
    (re.compile(r"^⚠️ Dot → ([^\s|:]+)"), "Dot", "progres"),
    (re.compile(r"^CLAUDE \| ([^\s|]+)"), "Chat", "signal"),
    (re.compile(r"^ACK-CLAUDE \| ([^\s|]+) \| pris"), "Chat", "prise"),
    (re.compile(r"^CHAT \| ([^\s|]+) \| ([^|\n]+)"), "Chat", None),
    (re.compile(r"^RELAIS-GEMINI \| ([^\s|]+) \| ([^\s|]+)"), "Gemini", "progres"),
    (re.compile(r"^\**\s*ATELIER \| ([^\s|*]+) \| ([^|*\n]+)"), "Claude Atelier", None),
    (re.compile(r"^\**\s*CHEF \| ([^\s|*]+) \| ([^|*\n]+)"), "Claude Chef", None),
]
# PREUVE-TRAVAIL-1812@1 : un lien vérifiable (adresse, commit, numéro de lancement, ligne de JOURNAL)
_PREUVE = re.compile(r"https?://[^\s|)>\]]+|\bJOURNAL(?:\.md)?[ :#]+(?:l\.?\s*)?\d+"
                     r"|\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b|\b\d{9,12}\b")
PREUVE_DELAI = dt.timedelta(minutes=20)


def _cellules(ligne):
    return [c.strip() for c in ligne.strip().strip("|").split("|")]


def cartes(texte):
    """Lignes des tables « | ID | Catégorie | État | … » → [{id, membre, role, etat, detail}] dans l'ordre du registre."""
    out, dans = [], False
    for l in texte.splitlines():
        if not l.strip().startswith("|"):
            dans = False; continue
        c = _cellules(l)
        if len(c) >= 3 and c[0] == "ID" and c[1].startswith("Cat"):
            dans = True; continue
        if not dans or set(c[0]) <= set("-: ") or len(c) < 3: continue
        cat = c[1]; membre, _, role = cat.partition("·")
        m = _ETAT.match(c[2])
        out.append({"id": c[0], "membre": re.sub(r"\s*\(.*\)\s*$", "", membre).strip(), "role": role.strip(),
                    "etat": m.group(1).upper() if m else "?", "detail": (c[3] if len(c) > 3 else "")[:200]})
    return out


def _t(x):
    if isinstance(x, dt.datetime): return x
    return dt.datetime.fromisoformat(str(x).replace("Z", "+00:00"))


def _iso(t):
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ") if t else None


def evenements(lignes):
    """[(pr, créé_le, texte)] des guichets → [{t, pr, membre, id, sorte}] (texte libre ignoré), triés par heure."""
    out = []
    for ligne in lignes:
        pr, quand, texte = ligne[:3]
        cid = ligne[3] if len(ligne) > 3 else None                      # ID du commentaire (continuité par fil)
        corps = str(texte or "").lstrip()
        for rx, membre, sorte in _MOTIFS:
            g = rx.match(corps)
            if not g: continue
            s = sorte
            if s is None:
                e = g.group(2).strip().upper()
                s = ("livre" if e.startswith("LIVR") else "bloque" if e.startswith("BLOQU")
                     else "prise" if e.startswith(("PRIS", "ACK")) else "progres")
            qui = f"Gemini {g.group(2)}" if membre == "Gemini" else membre
            p = _PREUVE.search(corps[g.end(1):])
            out.append({"t": _t(quand), "pr": pr, "membre": qui, "id": g.group(1), "sorte": s, "preuve": p.group(0) if p else None,
                        "commentaire": cid})
            break
    return sorted(out, key=lambda e: e["t"])


def score(echeance_h, valeur, attente_h, cout_min):
    """Score de Chat = (3U + 2V + A) / C. U : échéance dépassée mais utile 5, ≤ 2 h 4, ≤ 6 h 3, ≤ 24 h 2, sinon 0 ;
    A = min(4, attente // 6 h) ; C = max(1, ⌈coût / 15 min⌉), 30 min par défaut."""
    if echeance_h is None: u = 0
    elif echeance_h < 0: u = 5
    elif echeance_h <= 2: u = 4
    elif echeance_h <= 6: u = 3
    elif echeance_h <= 24: u = 2
    else: u = 0
    a = min(4, int((attente_h or 0) // 6))
    c = max(1, math.ceil((cout_min or 30) / 15))
    return (3 * u + 2 * valeur + a) / c


def _reponses(ev, membre):
    """Délais signal → première réponse (prise, livraison, blocage, progrès) de ce membre, par carte."""
    sig, d = {}, []
    for e in ev:
        if e["membre"] != membre: continue
        if e["sorte"] == "signal": sig[e["id"]] = e["t"]
        elif e["id"] in sig: d.append(e["t"] - sig.pop(e["id"]))
    return d


def seuil_relance(ev, membre):
    """max(2 min, 2 × p95 des délais signal → prise de la voie) ; sans historique : 5 min."""
    d = sorted(_reponses(ev, membre))
    if not d: return SANS_HISTOIRE
    p95 = d[max(0, math.ceil(0.95 * len(d)) - 1)]
    return max(dt.timedelta(minutes=2), 2 * p95)


def _cite(cid, texte):
    return re.search(r"(?<![\w-])" + re.escape(cid) + r"(?![\w@])", texte or "") is not None


def _classe(c):
    m = _CLASSE.search(f"{c['role']} {c['detail']}")
    return int(m.group(1)) if m else None


def calculer(cs, ev, maintenant, etat, canaux=None, garantie=None, fils_cible=None):
    """Les six décisions sur l'état courant. `etat` (mémoire entre passages) est mis à jour en place."""
    canaux = canaux or {}; fils_cible = fils_cible or {}
    demande = {f.get("membre") or f.get("fil") for f in fils_cible.get("a_la_demande") or []}
    maintenant = _t(maintenant)
    vu = etat.setdefault("vu", {}); prises = etat.setdefault("prises", []); durees = etat.setdefault("durees", {})
    for c in cs:
        a = vu.get(c["id"])
        if a and a["etat"] == c["etat"]: continue
        if a and c["etat"] == "PRIS":                    # une prise observée (pas une carte vue pour la 1re fois)
            prises.append({"id": c["id"], "p0": _classe(c) == 0, "t": maintenant.isoformat()})
        if a and a["etat"] == "PRIS" and c["etat"] == "FAIT":
            k = c["role"] or "?"
            durees[k] = (durees.get(k, []) + [round((maintenant - _t(a["depuis"])).total_seconds() / 60)])[-30:]
        vu[c["id"]] = {"etat": c["etat"], "depuis": maintenant.isoformat()}
    del prises[:-20]
    ids = {c["id"] for c in cs}
    for k in [k for k in vu if k not in ids]: vu.pop(k)

    # lecture des guichets par carte : dernier signal, puis ce qui a suivi
    par = {}
    for e in ev: par.setdefault(e["id"], []).append(e)

    def suite(cid):
        l = par.get(cid, []); sig = [e for e in l if e["sorte"] == "signal"]
        dernier_sig = sig[-1]["t"] if sig else None
        apres = [e for e in l if e["sorte"] != "signal" and (dernier_sig is None or e["t"] >= dernier_sig)]
        return dernier_sig, (apres[-1]["sorte"] if apres else None)

    eff = {}
    for c in cs:
        s, der = suite(c["id"])
        e = c["etat"]
        if e == "PRÊT" and der in ("prise", "progres"): e = "PRIS"
        elif e == "PRÊT" and der == "bloque": e = "BLOQUÉ"
        elif e == "PRÊT" and der == "livre": e = "LIVRÉ"
        eff[c["id"]] = (e, s)

    # priorité (Chat) : classe P0/P1/P2, puis score décroissant, puis ID
    vivantes = [c for c in cs if c["etat"] != "FAIT"]

    def valeur(c):
        cit = [o for o in vivantes if o["id"] != c["id"] and _cite(c["id"], o["detail"])]
        return 5 if any(_classe(o) == 0 for o in cit) else 3 if cit else 1

    def mediane(role):
        l = sorted(durees.get(role or "?") or []); return l[len(l) // 2] if l else 30

    prio = {}
    for c in cs:
        if eff[c["id"]][0] != "PRÊT": continue
        att = (maintenant - _t(vu[c["id"]]["depuis"])).total_seconds() / 3600
        prio[c["id"]] = score(None, valeur(c), att, mediane(c["role"]))
    rang = lambda c: (_classe(c) if _classe(c) is not None else 3, -prio[c["id"]], c["id"])

    props, actives = [], set()

    def proposer(cle, sorte, **k):
        nouvelle = cle not in etat.setdefault("propositions", {})
        etat["propositions"].setdefault(cle, maintenant.isoformat()); actives.add(cle)
        props.append({"cle": cle, "sorte": sorte, "nouvelle": nouvelle, "depuis": etat["propositions"][cle][:16], **k})

    par_membre = {}
    for c in cs: par_membre.setdefault(c["membre"], []).append(c)
    membres = []
    for nom, l in par_membre.items():
        seuil = seuil_relance(ev, nom)
        encours = [c for c in l if eff[c["id"]][0] == "PRIS"]
        pretes = sorted([c for c in l if eff[c["id"]][0] == "PRÊT"], key=rang)
        bloq = [c for c in l if eff[c["id"]][0] == "BLOQUÉ"]
        en_retard = []
        if not encours and nom not in demande:           # une carte active par IA ; un fil à la demande n'est jamais relancé
            for c in pretes:
                ref = eff[c["id"]][1] or _t(vu[c["id"]]["depuis"])
                if maintenant - ref >= seuil:
                    en_retard.append(c)
                    proposer(f"relance|{c['id']}|{_iso(ref)}", "relance", carte=c["id"], membre=nom,
                             motif=f"prête depuis {_iso(ref)}, aucune prise après {int(seuil.total_seconds() // 60)} min")
                    break                                   # un seul signal à la fois par membre
        if encours: e, motif = "TRAVAIL", ""
        elif en_retard: e, motif = "INACTIF_ANORMAL", f"{en_retard[0]['id']} prête, aucune prise"
        elif nom in demande: e, motif = "À LA DEMANDE", ""
        elif pretes: e, motif = "INCONNU", f"prise attendue sous {int(seuil.total_seconds() // 60)} min"
        elif bloq: e, motif = "BLOQUE", bloq[0]["detail"][:80]
        else: e, motif = "REPOS_SAIN", ""
        roles = Counter(c["role"] for c in l if c["role"])
        livres = [x for x in ev if x["membre"] == nom and x["sorte"] == "livre"]
        faits = [c["id"] for c in l if c["etat"] == "FAIT"]
        der = ({"id": livres[-1]["id"], "lien": f"PR {livres[-1]['pr']}", "date": _iso(livres[-1]["t"])} if livres
               else {"id": faits[-1], "lien": None, "date": None} if faits else None)
        prog = [x["t"] for x in ev if x["membre"] == nom and x["sorte"] != "signal"]
        canal = canaux.get(nom)
        membres.append({
            "id": nom, "role": roles.most_common(1)[0][0] if roles else "",
            "entree": dict(canal) if isinstance(canal, dict) else {"canal": canal or "inconnu", "destination": None, "filtre": None},
            "capacites": [], "carte": ({"id": encours[0]["id"], "prise": vu[encours[0]["id"]]["depuis"][:16]} if encours else None),
            "derniere_livraison": der, "dernier_progres_utc": _iso(max(prog)) if prog else None,
            "etat": e, "motif": motif, "prochaine_carte": pretes[0]["id"] if pretes else None,
            "pretes": [c["id"] for c in pretes]})

    # alimentation (Chat : 3 rapides + 2 profondes prenables) : la réserve d'abord, sinon le manque reste affiché
    chat = par_membre.get("Chat", [])
    for role, cible in CIBLES_CHAT.items():
        n = cible - sum(1 for c in chat if c["role"] == role and eff[c["id"]][0] == "PRÊT")
        for c in [c for c in chat if c["role"] == role and c["etat"] == "RÉSERVE"]:
            if n <= 0: break
            proposer(f"promouvoir|{c['id']}", "promouvoir", carte=c["id"], membre="Chat", motif=f"manque de cartes {role}s")
            n -= 1
        if n > 0: proposer(f"manque|Chat|{role}", "manque", membre="Chat", nombre=n, motif=f"{n} carte(s) {role}(s) à créer")

    # métronome : créneaux découverts (data/analyse/garantie.json, écrit par Publier) et masters en attente du jury
    jour = maintenant.astimezone(PARIS).strftime("%Y-%m-%d")
    jury = sum(1 for c in cs if (c["id"].upper().startswith("JURY") or "jury" in c["role"].lower())
               and c["etat"] in ("PRÊT", "EN FILE", "PRIS"))
    trous, frais = [], False
    if garantie:
        try:
            quand = dt.datetime.strptime(garantie["date"], "%Y-%m-%d %H:%M").replace(tzinfo=PARIS)
            frais = maintenant - quand <= dt.timedelta(hours=6)
        except (KeyError, ValueError): frais = False
        trous = sorted(f"{a} {b}" for a, b in garantie.get("trous") or [])
        for a, b in garantie.get("trous") or []:
            proposer(f"creer|creneau|{a}|{b}", "creer", motif=f"créneau découvert : {a} le {b}")
    aujourdhui = any(t.endswith(jour) for t in trous)
    if not frais: gel, motif = True, "stock inconnu ou périmé : cadence prudente"
    elif aujourdhui or jury >= 2:
        gel, motif = True, ("créneau découvert aujourd'hui" if aujourdhui else f"{jury} masters attendent le jury")
    else:
        ok = etat.get("metro_ok", 0) + 1
        gel = bool(etat.get("metro_gel")) and ok < 2           # reprise après 2 relevés sains consécutifs
        motif = "reprise après 2 relevés sains" if gel else ""
    etat["metro_ok"] = 0 if (not frais or aujourdhui or jury >= 2) else etat.get("metro_ok", 0) + 1
    etat["metro_gel"] = gel

    # retour au cap : P0 actifs ; rappel si un P0 prêt attend ≥ 10 min pendant 2 prises facultatives consécutives
    p0 = [c for c in cs if _classe(c) == 0 and c["etat"] != "FAIT"]
    cap_motif = ""
    if p0 and all(eff[c["id"]][0] == "BLOQUÉ" for c in p0):
        cap_motif = "tous les P0 bloqués : " + " ; ".join(f"{c['id']} : {c['detail'][:80]}" for c in p0)
    for c in p0:
        if eff[c["id"]][0] != "PRÊT": continue
        depuis = _t(vu[c["id"]]["depuis"])
        if maintenant - depuis < dt.timedelta(minutes=10): continue
        recentes = [p for p in prises if _t(p["t"]) >= depuis][-2:]
        if len(recentes) == 2 and not any(p["p0"] for p in recentes):
            proposer(f"cap|{c['id']}|{_iso(depuis)}", "cap", carte=c["id"], membre=c["membre"],
                     motif="P0 en attente pendant 2 prises facultatives : orienter la prochaine prise compatible")

    missions = preuves_de_travail(ev, maintenant, proposer)
    # NUIT-AIDE-1812-CONTINUITE-CLAUDE@1 : par fil (membre · guichet), dernière lecture réussie et destinataire réel de la
    # dernière livraison, deux colonnes distinctes
    fils = {}
    for e in ev:
        fils.setdefault(f"{e['membre']} · PR {e.get('pr', '?')}", []).append(e)
    fils = [{"fil": k, "membre": l[-1]["membre"],
             # lecture réussie = ce passage (rendre ne garde un calcul que si tous les guichets sont lus) ; ID = dernier lu
             "derniere_lecture": {"utc": _iso(maintenant), "id": l[-1]["id"], "commentaire": l[-1].get("commentaire")},
             "dernier_evenement_utc": _iso(l[-1]["t"]),
             "destinataire_livraison": next(({"fil": f"PR {e.get('pr', '?')}", "commentaire": e.get("commentaire"), "id": e["id"]}
                                             for e in reversed(l) if e["sorte"] == "livre"), None)}
            for k, l in sorted(fils.items())]
    for k in [k for k in etat.get("propositions", {}) if k not in actives]: etat["propositions"].pop(k)
    equipe = []
    for mode, cle in (("permanent", "permanents"), ("à la demande", "a_la_demande")):
        for f in fils_cible.get(cle) or []:
            qui = f.get("membre") or f.get("fil")
            t = [e["t"] for e in ev if e["membre"] == qui]
            der = max(t) if t else None
            et = ("À LA DEMANDE" if mode != "permanent" else
                  "ACTIF" if der and maintenant - der <= SILENCE else "SANS NOUVELLES")
            equipe.append({"fil": f.get("fil") or qui, "ia": f.get("ia", ""), "role": f.get("role", ""), "mode": mode,
                           "reveil": f.get("reveil", ""), "livraison": f.get("livraison", ""), "etat": et,
                           "dernier_evenement_utc": _iso(der) if der else None})
    return {"calcule_a_utc": _iso(maintenant), "membres": membres, "propositions": props, "missions": missions, "fils": fils, "equipe": equipe,
            "metronome": {"gel": gel, "motif": motif, "masters_jury": jury},
            "prochain_creneau_a_risque": trous[0] if trous else None,
            "cap_p0": [c["id"] for c in p0], "cap_motif": cap_motif}


def preuves_de_travail(ev, maintenant, proposer):
    """PREUVE-TRAVAIL-1812@1 (Chef, 18/12) : par mission annoncée sur un guichet, PRIS (qui, quand) / EN COURS (preuve
    vérifiable) / LIVRÉ (lien ouvrable) / BLOQUÉ. PRIS ou EN COURS sans aucune preuve depuis 20 min → une alerte
    « SANS PREUVE » par ID@version ; « LIVRÉ » sans lien ouvrable reste EN COURS ; un acteur avec deux missions ouvertes
    sans preuve récente → « DISPERSION ». Aucune IA ; l'ombre propose, rien n'est envoyé."""
    par = {}
    for e in ev:
        if e["sorte"] != "signal": par.setdefault(e["id"], []).append(e)
    out, ouvertes = [], {}
    for mid in sorted(par):
        l = par[mid]; der = l[-1]
        pris = next((e for e in l if e["sorte"] == "prise"), l[0])["t"]
        avec = [e for e in l if e.get("preuve")]
        dp = avec[-1]["t"] if avec else None
        motif = ""
        if der["sorte"] == "bloque": em = "BLOQUÉ"
        elif der["sorte"] == "livre" and der.get("preuve"): em = "LIVRÉ"     # adresse, commit, n° de commentaire ou de lancement
        elif der["sorte"] == "livre": em, motif = "EN COURS", "LIVRÉ sans lien ouvrable"
        elif avec or der["sorte"] == "progres": em = "EN COURS"
        else: em = "PRIS"
        alerte = ""
        if em in ("PRIS", "EN COURS") and not avec and maintenant - pris >= PREUVE_DELAI:
            alerte = "SANS PREUVE"
            proposer(f"sans-preuve|{mid}", "sans-preuve", carte=mid, membre=der["membre"],
                     motif=f"{mid} pris le {_iso(pris)}, aucune preuve après {int(PREUVE_DELAI.total_seconds() // 60)} min")
        if em in ("PRIS", "EN COURS") and maintenant - pris >= PREUVE_DELAI and (dp is None or maintenant - dp >= PREUVE_DELAI):
            ouvertes.setdefault(der["membre"], []).append(mid)
        out.append({"id": mid, "membre": der["membre"], "etat": em, "motif": motif, "pris_utc": _iso(pris),
                    "preuve": (avec[-1]["preuve"] if avec else None), "derniere_preuve_utc": _iso(dp) if dp else None,
                    "alerte": alerte})
    for qui, ids in sorted(ouvertes.items()):
        if len(ids) >= 2:
            proposer(f"dispersion|{qui}|{'+'.join(ids)}", "dispersion", membre=qui, cartes=ids,
                     motif=f"DISPERSION : {len(ids)} missions ouvertes sans preuve récente ({', '.join(ids)})")
    return out


def markdown(r):
    c = lambda x: str(x).replace("|", "\\|")
    mt = r["metronome"]
    g = r.get("guichets") or {}
    nl = [f"{k} {v}" for k, v in g.items() if v != "lu"]
    l = [f"# Annuaire (OMBRE, calculé le {r['calcule_a_utc']} par le coordinateur ; ne pas éditer, le registre fait foi)", ""]
    if g: l += ["Guichets : " + " ; ".join(f"{k} {v}" for k, v in g.items()), ""]
    if nl: l += [f"⚠ {', '.join(nl)} : dernier état fiable du {r.get('fiable_a_utc') or '— (aucun)'} gardé, "
                 "aucune proposition tirée d'une file non lue.", ""]
    l += [
         f"Cap P0 : {', '.join(r['cap_p0']) or '—'}" + (f" — {r['cap_motif']}" if r.get("cap_motif") else ""), "",
         f"Métronome : {'GEL' if mt['gel'] else 'normal'}" + (f" ({mt['motif']})" if mt["motif"] else "")
         + f" ; prochain créneau à risque : {r.get('prochain_creneau_a_risque') or '—'}", "",
         "| Membre | Rôle | Canal | État | En cours | Prochaine | Dernière livraison |", "|---|---|---|---|---|---|---|"]
    for m in r["membres"]:
        e = m["etat"] + (f" — {m['motif']}" if m.get("motif") else "")
        der = (m["derniere_livraison"] or {}).get("id") or "—"
        l.append(f"| {c(m['id'])} | {c(m['role'])} | {c(m['entree'].get('canal'))} | {c(e)} | "
                 f"{c((m['carte'] or {}).get('id') or '—')} | {c(m['prochaine_carte'] or '—')} | {c(der)} |")
    if r.get("equipe"):
        l += ["", "## Équipe cible (fils permanents et à la demande)", "",
              "| Fil | IA | Rôle | Mode | Réveil | Livraison | État |", "|---|---|---|---|---|---|---|"]
        for x in r["equipe"]:
            l.append(f"| {c(x['fil'])} | {c(x['ia'])} | {c(x['role'])} | {c(x['mode'])} | {c(x['reveil'])} | "
                     f"{c(x['livraison'])} | {c(x['etat'])} |")
    if r.get("fils"):
        l += ["", "## Continuité par fil", "",
              "| Fil | Dernière lecture réussie (heure · ID · commentaire) | Destinataire réel de la dernière livraison (fil · commentaire · ID) |",
              "|---|---|---|"]
        for x in r["fils"]:
            d, v = x["derniere_lecture"], x.get("destinataire_livraison")
            l.append(f"| {c(x['fil'])} | {c(d['utc'])} · {c(d['id'])} · {c(d.get('commentaire') or '—')} | "
                     + (f"{c(v['fil'])} · {c(v.get('commentaire') or '—')} · {c(v['id'])} |" if v else "— |"))
    if r.get("missions"):
        l += ["", "## Preuves de travail (PRIS / EN COURS / LIVRÉ)", "",
              "| Mission | Acteur | État | Pris | Preuve | Alerte |", "|---|---|---|---|---|---|"]
        for x in r["missions"]:
            e = x["etat"] + (f" — {x['motif']}" if x.get("motif") else "")
            l.append(f"| {c(x['id'])} | {c(x['membre'])} | {c(e)} | {c(x['pris_utc'])} | {c(x['preuve'] or '—')} | "
                     f"{c(x['alerte'] or '—')} |")
    if r["propositions"]:
        l += ["", "## Propositions (ombre : rien n'est envoyé ni appliqué)", ""]
        l += [f"- `{p['cle']}` — {p.get('motif') or p['sorte']}" for p in r["propositions"]]
    return "\n".join(l) + "\n"


def _lire_json(p, defaut):
    try: return json.loads(Path(p).read_text())
    except (OSError, ValueError): return defaut


def rendre(racine=None, maintenant=None, evenements=None, guichets=None):
    """Un passage : calcule et écrit l'annuaire seulement si son contenu utile change. → {ecrit, resultat}.
    `guichets` : {« PR n » : « lu » | « NON LU (code) »}. COORD-NONLU-1812@1 : un guichet non lu n'est jamais pris pour
    une file vide ; l'annuaire garde alors le dernier état fiable (membres, propositions), seul l'état des guichets change,
    et la mémoire entre passages (repères, épisodes de relance) n'avance pas."""
    if racine is None:
        from . import config; racine = config.RACINE
    racine = Path(racine)
    reg = racine.joinpath(*REGISTRE)
    if not reg.exists(): return None
    maintenant = _t(maintenant) if maintenant else dt.datetime.now(dt.timezone.utc)
    etat = _lire_json(racine.joinpath(*ETAT), {})
    avant_etat = json.dumps(etat, sort_keys=True)
    brut = reg.read_bytes()
    r = calculer(cartes(brut.decode()), evenements or [], maintenant, etat, _lire_json(racine.joinpath(*CANAUX), {}),
                 _lire_json(racine.joinpath(*GARANTIE), None), _lire_json(racine.joinpath(*FILS), None))
    doc = {"schema": SCHEMA, "revision_registre": hashlib.sha1(brut).hexdigest()[:12], **r}
    org = reg.parent
    non_lus = {k: v for k, v in (guichets or {}).items() if v != "lu"}
    if non_lus:
        prec = _lire_json(org / "annuaire.json", {})
        if prec.get("membres") is not None and prec.get("fiable_a_utc"):     # seul un état certifié fiable est gardé
            doc = {**prec, "calcule_a_utc": r["calcule_a_utc"]}
        else:                                                          # aucun état fiable : rien à proposer
            doc = {**doc, "membres": [], "propositions": [], "fiable_a_utc": None}
        doc["fiable_a_utc"] = prec.get("fiable_a_utc") if prec.get("membres") is not None else None
        if not doc["fiable_a_utc"]: doc.update(membres=[], propositions=[], missions=[], fils=[])
    else:
        doc["fiable_a_utc"] = r["calcule_a_utc"]
    if guichets is not None: doc["guichets"] = dict(guichets)

    def utile(d):
        d = {k: v for k, v in d.items() if k not in ("calcule_a_utc", "fiable_a_utc")}
        d["propositions"] = [{k: v for k, v in p.items() if k != "nouvelle"} for p in d.get("propositions") or []]
        d["fils"] = [{**f, "derniere_lecture": {k: v for k, v in (f.get("derniere_lecture") or {}).items() if k != "utc"}}
                     for f in d.get("fils") or []]
        return json.dumps(d, sort_keys=True, ensure_ascii=False)

    ecrit = utile(_lire_json(org / "annuaire.json", {})) != utile(doc)
    if ecrit:
        (org / "ANNUAIRE.md").write_text(markdown(doc))
        (org / "annuaire.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    if not non_lus and (ecrit or json.dumps(etat, sort_keys=True) != avant_etat):
        racine.joinpath(*ETAT).write_text(json.dumps(etat, ensure_ascii=False, indent=1) + "\n")
    return {"ecrit": ecrit, "resultat": doc}


# --- veille (atelier coord.yml) : un passage dès qu'un guichet ou le registre change -------------------------------

def veiller(lire, passage, duree, pas=15, horloge=time.monotonic, dormir=time.sleep, secours=300):
    """Boucle unique (donc un seul passage à la fois) : passage au départ, puis dès que la signature des guichets change
    (vue au tick suivant, `pas` secondes), et de secours toutes les `secours` secondes. `lire()` → (signature, heure de
    l'événement le plus récent ou None) ; `passage(heure)` reçoit cette heure pour mesurer le délai."""
    debut = horloge()
    sig, _ = lire(); passage(None); dernier = horloge()
    while horloge() + pas - debut <= duree:
        dormir(pas)
        try: s, t_ev = lire()
        except Exception as e:
            print(f"guichets illisibles ({type(e).__name__} {getattr(e, 'code', '')})", flush=True); continue
        if s != sig:
            sig = s; passage(t_ev); dernier = horloge()
        elif horloge() - dernier >= secours:
            passage(None); dernier = horloge()


class Github:
    """Lecture des guichets avec ETag (une réponse 304 ne compte pas dans le quota)."""

    def __init__(self, depot, jeton):
        self.depot, self.jeton, self.etags, self.cache, self.refuses = depot, jeton, {}, {}, set()

    def get(self, chemin):
        import urllib.request, urllib.error
        url = f"https://api.github.com/repos/{self.depot}/{chemin}"
        h = {"Authorization": f"Bearer {self.jeton}", "Accept": "application/vnd.github+json", "User-Agent": "squabot-coord",
             "X-GitHub-Api-Version": "2022-11-28"}
        if url in self.etags: h["If-None-Match"] = self.etags[url]
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=20) as r:
                self.etags[url] = r.headers.get("ETag") or ""; self.cache[url] = json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code != 304: raise
        return self.cache[url]

    def signature(self):
        """({prN: nb de commentaires, registre: dernier commit}, heure epoch de l'événement le plus récent)."""
        sig, heures = {}, []
        import urllib.error
        for n in GUICHETS:
            if n in self.refuses: continue
            try: i = self.get(f"issues/{n}")
            except urllib.error.HTTPError as e:
                if e.code not in (403, 404): raise
                self.refuses.add(n)               # le jeton ne lit pas ce guichet : la veille garde le registre
                print(f"guichet PR {n} refusé au jeton ({e.code}) : veille sur le registre seul", flush=True); continue
            sig[f"pr{n}"] = i.get("comments"); heures.append(_t(i["updated_at"]).timestamp())
        # ROUTEUR-UNIQUE-1912@1 (contre-test de Chat #7861846709) : une ÉDITION ne change pas le nombre de commentaires ;
        # le dernier commentaire modifié du dépôt (un appel, ETag) entre dans la signature, sinon l'édition attend 300 s.
        if self.refuses != set(GUICHETS):
            try:
                e = self.get("issues/comments?sort=updated&direction=desc&per_page=1") or []
                if e and int(str(e[0].get("issue_url", "")).rsplit("/", 1)[-1] or 0) in GUICHETS:
                    sig["edition"] = f"{e[0]['id']}@{e[0]['updated_at']}"; heures.append(_t(e[0]["updated_at"]).timestamp())
            except (urllib.error.HTTPError, ValueError, KeyError, TypeError): pass
        c = self.get("commits?path=" + "/".join(REGISTRE) + "&per_page=1")
        if c:
            sig["registre"] = c[0]["sha"]; heures.append(_t(c[0]["commit"]["committer"]["date"]).timestamp())
        return sig, max(heures) if heures else None

    def lignes(self, heures=48):
        depuis = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=heures)).strftime("%Y-%m-%dT%H:%M:%SZ")
        import urllib.error
        out, self.lus = [], {}
        for n in GUICHETS:                     # retenté à chaque passage : un accès rendu est vu tout de suite
            lu = []
            try:
                for p in range(1, 20):
                    l = self.get(f"issues/{n}/comments?since={depuis}&per_page=100&page={p}")
                    lu += [(n, x["created_at"], x["body"], x.get("id")) for x in l]
                    if len(l) < 100: break
            except urllib.error.HTTPError as e:
                if e.code not in (401, 403, 404): raise
                self.lus[f"PR {n}"] = f"NON LU ({e.code})"; continue      # jamais « vide » (COORD-NONLU-1812@1)
            out += lu; self.lus[f"PR {n}"] = "lu"
        return out


def _git(racine, *a):
    return subprocess.run(["git", "-C", str(racine), *a], capture_output=True, text=True)


def versions_connues(racine):
    """[(version, hash)] : VERSION.json + ses états passés dans l'historique git du dépôt privé (au plus 50). La version
    ne recule donc jamais, même si ETAT.md ou VERSION.json sont effacés ou régénérés (point 3 de Chat)."""
    out, rel = [], "memoire/commun/VERSION.json"
    textes = [(Path(racine) / rel).read_text()] if (Path(racine) / rel).exists() else []
    r = _git(racine, "log", "-n", "50", "--format=%H", "--", rel)
    for sha in (r.stdout.split() if r.returncode == 0 else []):
        x = _git(racine, "show", f"{sha}:{rel}")
        if x.returncode == 0: textes.append(x.stdout)
    for t in textes:
        try: d = json.loads(t); out.append((int(d["version"]), str(d["hash"])))
        except Exception: pass
    return out


def salle_commune(racine, gh, brut, guichets=None):
    """GUICHET-ALGO-1912@1 : GEMINI-REPONSES.md, salle.json (alertes, réveils), ligne de version de memoire/commun/ETAT.md.
    → chemins écrits (relatifs). Journal : des nombres seulement (dépôt public)."""
    from . import salle
    racine = Path(racine); ecrits = []
    f = racine / "organisation" / "salle.json"
    prec = _lire_json(f, {})
    lu = brut is not None and all(v == "lu" for v in (guichets or {}).values())
    mort = salle.dead_man(prec.get("dead_man"), lu)
    if brut is None:                                   # rien de lu : seul le compteur du dead-man avance
        if mort != prec.get("dead_man"):
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps({**prec, "dead_man": mort}, ensure_ascii=False, indent=1) + "\n"); ecrits.append("organisation/salle.json")
        return ecrits
    lignes = [(x[0], x[1], x[2], x[3] if len(x) > 3 else None) for x in brut]
    depot = os.environ.get("SQUABOT_DEPOT", "84dr55wgm2-eng/squabot")
    totaux = {}
    for n in GUICHETS:
        try: totaux[f"PR {n}"] = int((gh.get(f"issues/{n}") or {}).get("comments") or 0)
        except Exception: pass
    def ecrire(rel, texte):
        f = racine / rel; f.parent.mkdir(parents=True, exist_ok=True)
        if not f.exists() or f.read_text() != texte: f.write_text(texte); ecrits.append(rel)
    # ROUTEUR-UNIQUE-1912@1 : GEMINI-REPONSES.md = historique ; GEMINI-ETAT.md (mémoire opérationnelle) n'est plus écrit ici
    ecrire("organisation/memoires/GEMINI-REPONSES.md", salle.gemini_reponses(lignes, depot))
    version = None
    etat_md = racine / "memoire" / "commun" / "ETAT.md"
    if etat_md.exists():
        # 19/12 (CHEF-A-JOUR-1912@1) : FILE ATELIER (ordres de Chef de la PR 4) ; les lignes de relais du transport y
        # restent (inserer_file) et le bloc est hors empreinte : une ligne de file ne périme aucune citation etat:
        texte = salle.inserer_file(etat_md.read_text(), salle.file_atelier(lignes, depot))
        texte, version = salle.versionner(texte, dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M"),
                                          versions_connues(racine))
        ecrire("memoire/commun/ETAT.md", texte)
        ecrire("memoire/commun/VERSION.json", json.dumps({k: version[k] for k in ("version", "hash", "le")}, ensure_ascii=False) + "\n")
    a = salle.alertes(lignes, totaux)
    a["boucles"] = salle.boucles(lignes); a["perimes"] = salle.perimes(lignes, version)
    reg = _lire_json(racine / "organisation" / "guichet" / "registre.json", None)     # registre PRIVÉ, jamais dans ce dépôt
    if reg and reg.get("identites"):
        decisions = salle.rejouer([{"id": x[3], "body": x[2]} for x in lignes if x[0] == 4], reg, version)
        reveils = sorted({p for d in decisions for p in d["reveils"]})
        a["refus"] = sorted({r.split(":")[0] for d in decisions for r in d["refus"] + d["erreurs"]})
    else:
        reveils = []; a["refus"] = ["REGISTRE-ABSENT"]
    doc = {"alertes": a, "version": version, "totaux": totaux, "a_reveiller": reveils, "dead_man": mort}
    if {k: v for k, v in prec.items() if k != "le"} != doc:
        ecrire("organisation/salle.json", json.dumps({**doc, "le": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")},
                                                     ensure_ascii=False, indent=1) + "\n")
    print(f"salle : {len(a['doublons'])} doublon(s), {len(a['secrets'])} secret(s), {len(a['rotation'])} rotation(s), "
          f"{len(a['boucles'])} boucle(s), {len(a['perimes'])} périmé(s), {mort['echecs']} échec(s) de lecture, "
          f"version {version and version['version']}", flush=True)
    return ecrits


def un_passage(racine, gh=None, t_ev=None, pousser=None):
    """Relit le registre (origin/main), les guichets, calcule, enregistre l'annuaire (jamais le registre). La remise
    à niveau (reset sur origin/main) et la poussée ne se font que dans l'atelier GitHub, jamais sur une copie de travail."""
    if pousser is None: pousser = os.environ.get("GITHUB_ACTIONS") == "true"
    if pousser:
        _git(racine, "fetch", "-q", "origin", "main"); _git(racine, "reset", "-q", "--hard", "origin/main")
    ev, guichets, brut = [], None, None
    if gh:
        try:
            brut = gh.lignes(); ev = evenements(brut); guichets = dict(getattr(gh, "lus", None) or {}) or None
        except Exception as e:
            code = getattr(e, "code", "") or type(e).__name__
            print(f"guichets non lus ({type(e).__name__} {getattr(e, 'code', '')})", flush=True)
            guichets = {f"PR {n}": f"NON LU ({code})" for n in GUICHETS}
    r = rendre(racine, evenements=ev, guichets=guichets)
    ecrits_salle = salle_commune(racine, gh, brut, guichets) if gh else []
    if t_ev is not None: print(f"passage {time.time() - t_ev:.0f} s après l'événement", flush=True)
    if not pousser or r is None: return r
    if _git(racine, "diff", "--quiet", "--", "/".join(REGISTRE)).returncode:
        print("le registre a changé localement : refus", flush=True); return r
    _git(racine, "add", "organisation/ANNUAIRE.md", "organisation/annuaire.json", "/".join(ETAT), *ecrits_salle)
    if _git(racine, "diff", "--cached", "--quiet").returncode == 0: return r
    _git(racine, "-c", "user.name=squabot", "-c", "user.email=squabot@users.noreply.github.com", "commit", "-qm",
         "Annuaire (ombre) [skip ci]")
    s = subprocess.run(["bash", str(Path(__file__).resolve().parents[1] / "outils" / "pousser.sh")], cwd=racine,
                       capture_output=True, text=True)
    print("annuaire enregistré" if s.returncode == 0 else f"poussée ratée ({s.returncode})", flush=True)
    return r


def veille_github(duree, pas=15):
    from . import config
    jeton = os.environ.get("SQUABOT_TOKEN") or os.environ.get("GH_TOKEN")
    gh = Github(os.environ.get("SQUABOT_DEPOT", "84dr55wgm2-eng/squabot"), jeton) if jeton else None
    if not gh or duree <= 0: return un_passage(config.RACINE, gh)
    veiller(gh.signature, lambda t: un_passage(config.RACINE, gh, t), duree, pas)
