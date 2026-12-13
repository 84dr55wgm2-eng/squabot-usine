"""Passerelle Chat par Google Doc (créateur, 12/12 : « Chat est meilleur avec Drive et Docs, comme on a fait avec la
passerelle Gemini »). Le dépôt privé reste la mémoire : chaque demande (passerelle-chat/NN-nom/question.md, puis les tours
claude*.md) est recopiée en bas du Doc « Passerelle Chat » (dossier Passerelle, partagé avec le robot pont) ; Chat répond
en bas du Doc entre deux lignes « [CHAT] RÉPONSE NN-nom » et « [CHAT] FIN NN-nom » (ou dans un Doc à part du même dossier
dont le nom contient « RÉPONSE NN-nom ») ; le bot recopie la réponse en reponse*.md, où route.file_chat, route.relancer et
les contrôles la traitent comme avant. Journal public : seulement des numéros et des nombres, jamais le texte du Doc ni
le nom d'un fichier du Drive (leçon chat-par-doc).

Doc toujours léger (créateur, 12/12 : « alléger le doc en permanence pour gagner en performance et éviter les relectures
qui feront doublon ») : n'y restent que les demandes en attente (6 au plus, 60 000 caractères au plus) et les réponses en
cours d'écriture. Une réponse recopiée, une demande qui n'attend plus, une ligne vide laissée par un retrait sortent au tour
suivant ; un texte écrit hors des repères est recopié dans passerelle-chat/hors-blocs.md puis retiré 2 h après (le temps
que Chat le lise). Tout effacement est refusé si le Doc a bougé depuis la lecture (requiredRevisionId) : jamais au mauvais
endroit. Les demandes partent en un seul envoi par tour. Rien n'est perdu : le dépôt garde tout."""
import datetime, hashlib, json, os, re
from pathlib import Path
from zoneinfo import ZoneInfo

NOM_DOC = "Passerelle Chat"
DOC_MIME = "application/vnd.google-apps.document"
ZONE = "Les demandes arrivent sous cette ligne"       # au-dessus : règles et notes du créateur, jamais touchées
TETE = "═══ [CLAUDE → CHAT] DEMANDE "
PIED = "═══ [CLAUDE] FIN DE LA DEMANDE "
JETON = r"(\d{2,3}(?:-[a-z0-9-]+)?)"      # 12/12 : 100 et plus (leçon recidive-vers-chat)
# 12/12 (Chat) : « [CHAT] RÉPONSE 25-nom T2 » : le tour auquel Chat répond, facultatif ; une réponse tardive à un tour
# déjà passé est rangée à part et ne fait jamais avancer la demande (leçon doc-chat-boucle-sure)
TOUR_OPT = r"(?:[ \t]*[·,:–—-]?[ \t]*(?:T|TOUR[ \t]*)(\d)\b)?"
RE_DEBUT = re.compile(r"^[ \t]*\[CHAT\][ \t]*R[ÉE]PONSE[ \t]*(?:N°[ \t]*)?" + JETON + TOUR_OPT, re.I)
RE_FIN = re.compile(r"^[ \t]*\[CHAT\][ \t]*FIN[ \t]*(?:DE LA R[ÉE]PONSE[ \t]*)?" + JETON, re.I)
RE_NOM = re.compile(r"R[ÉE]PONSE[ \t]*(?:N°[ \t]*)?" + JETON, re.I)        # nom d'un Doc de réponse à part
RE_TOUR = re.compile(r"·\s*(?:première demande|tour\s+(\d))", re.I)
# signe de vie : à chaque réveil, Chat écrit « [CHAT] PASSAGE JJ/MM HH:MM — vu : 25, 26 » ; le bot le note puis l'efface
RE_PASSAGE = re.compile(r"^[ \t]*\[CHAT\][ \t]*PASSAGE\b[ \t]*[:—–-]?[ \t]*(.*)$", re.I)
SANS_PASSAGE = datetime.timedelta(hours=2)     # demandes en attente et aucun signe de vie depuis 2 h : Chat ne passe pas
ATTENTE_NORMALE = datetime.timedelta(minutes=75)   # sa tâche passe toutes les heures : avant 75 min, rien d'anormal
REPONSES = ("reponse.md",) + tuple(f"reponse-{i}.md" for i in range(2, 10))
A_POSTER = {"OUVERTE": "question.md", "TOUR 2": "claude.md", "TOUR 3": "claude-2.md", "TOUR 4": "claude-3.md"}
ATTENDUE = {"OUVERTE": "reponse.md", "TOUR 2": "reponse-2.md", "TOUR 3": "reponse-3.md", "TOUR 4": "reponse-4.md"}
LIMITE = 20_000          # caractères au plus par texte posté (le reste est dans le dépôt, que Chat peut lire)
RAPPEL = 1_500           # rappel de la demande d'origine dans un tour : l'essentiel, la suite est dans le dépôt
# 12/12 (leçon doc-chat-peu-a-la-fois) : avec 9 longues demandes dans le Doc, Chat passait toutes les heures (« vu : 25,
# 26, 27, 18, 19, 20, 29, 30, 31 ») sans jamais répondre. Le Doc n'en garde que les plus prioritaires ; les autres en
# sortent et reviennent dès qu'une place se libère.
MAX_EN_COURS = 2         # demandes présentes à la fois dans le Doc (avant : 6)
RECIDIVES_EN_PLUS = 1    # 12/12 (leçon recidive-vers-chat) : une erreur qui revient passe même quand le Doc est plein
MAX_TEXTE_DOC = 60_000   # caractères de demandes dans le Doc au plus (une seule demande passe toujours, même longue)
REPOSTER_APRES = datetime.timedelta(hours=6)   # un bloc disparu du Doc sans réponse revient, au plus toutes les 6 h
GRACE_HORS = datetime.timedelta(hours=2)       # texte hors repères : recopié dans le dépôt puis retiré après 2 h


def _ottawa():
    return datetime.datetime.now(ZoneInfo("America/Toronto")).strftime("%d/%m %H:%M")


def paragraphes(doc):
    """[(début, fin, texte)] du corps d'un Doc (JSON de l'API Docs) : liens écrits en clair après leur texte, tableaux
    rendus ligne à ligne en « | case | case | » (un tableau = une seule entrée, retirée d'un bloc)."""
    def runs(p):
        t = ""
        for e in p.get("elements", []):
            r = e.get("textRun")
            if not r: continue
            c = r.get("content", "")
            url = ((r.get("textStyle") or {}).get("link") or {}).get("url") or ""
            if url.startswith("http") and url not in c:
                fin = "\n" if c.endswith("\n") else ""
                c = c.rstrip("\n") + f" ({url})" + fin
            t += c
        return t
    out = []
    corps = doc.get("body") or next((t.get("documentTab", {}).get("body") for t in doc.get("tabs") or []
                                     if t.get("documentTab", {}).get("body")), {})      # Doc lu par onglets
    for b in corps.get("content", []):
        if "paragraph" in b:
            out.append((b["startIndex"], b["endIndex"], runs(b["paragraph"])))
        elif "table" in b:
            lignes = []
            for rang in b["table"].get("tableRows", []):
                cases = [" ".join(runs(c["paragraph"]).strip() for c in cell.get("content", []) if "paragraph" in c)
                         for cell in rang.get("tableCells", [])]
                lignes.append("| " + " | ".join(cases) + " |\n")
            out.append((b["startIndex"], b["endIndex"], "".join(lignes)))
    return out


class DocGoogle:
    """Le Doc « Passerelle Chat », lu et écrit par le robot pont (même accès que la passerelle Gemini)."""
    def __init__(self):
        from .passerelle import _session
        self.s = _session()
        f = self._chercher(f"name = '{NOM_DOC}' and mimeType = '{DOC_MIME}' and trashed = false", "files(id,parents)")
        if not f: raise RuntimeError("Doc de la passerelle Chat introuvable (dossier Passerelle partagé avec le robot pont ?)")
        self.id, self.parents = f[0]["id"], f[0].get("parents") or []
        self.revision, self._paras = None, []

    def _chercher(self, q, champs):
        r = self.s.get("https://www.googleapis.com/drive/v3/files", params={
            "q": q, "fields": champs, "orderBy": "createdTime", "pageSize": 100,
            "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"})
        r.raise_for_status()
        return r.json().get("files") or []

    def _maj(self, reqs, garde=False):
        corps = {"requests": reqs}
        if garde and self.revision: corps["writeControl"] = {"requiredRevisionId": self.revision}
        r = self.s.post(f"https://docs.googleapis.com/v1/documents/{self.id}:batchUpdate", json=corps)
        r.raise_for_status()

    def paragraphes(self):
        r = self.s.get(f"https://docs.googleapis.com/v1/documents/{self.id}")
        r.raise_for_status()
        j = r.json()
        self.revision, self._paras = j.get("revisionId"), paragraphes(j)
        return self._paras

    def ajouter(self, texte):
        self._maj([{"insertText": {"endOfSegmentLocation": {}, "text": texte}}])     # en fin de Doc : jamais décalé

    def retirer(self, plages):
        """Retire des plages de la dernière lecture, en un envoi, refusé tel quel si le Doc a changé depuis : jamais
        d'effacement au mauvais endroit (on réessaie au tour suivant)."""
        if not plages or not self._paras: return 0
        fin_doc = max(b for _, b, _ in self._paras)      # le dernier saut de ligne du Doc ne s'efface jamais
        reqs = [{"deleteContentRange": {"range": {"startIndex": a, "endIndex": min(b, fin_doc - 1)}}}
                for a, b in sorted(set(plages), reverse=True) if min(b, fin_doc - 1) > a]
        if reqs: self._maj(reqs, garde=True)
        return len(reqs)

    def fichiers_reponse(self, deja):
        """Réponses que Chat a écrites dans un Doc à part, dans le même dossier → [(clé, jeton, texte)] ; un fichier déjà
        lu dans la même version (clé « f:id@modifié » dans `deja`) n'est pas relu."""
        out = []
        for p in self.parents[:1]:
            for f in self._chercher(f"'{p}' in parents and mimeType = '{DOC_MIME}' and trashed = false",
                                    "files(id,name,modifiedTime)"):
                m = RE_NOM.search(f.get("name", ""))
                cle = f"f:{f['id']}@{f.get('modifiedTime', '')}"
                if not m or f["id"] == self.id or cle in deja: continue
                r = self.s.get(f"https://www.googleapis.com/drive/v3/files/{f['id']}/export", params={"mimeType": "text/plain"})
                if r.ok: out.append((cle, m.group(1).lower(), r.content.decode("utf-8", "replace").lstrip("﻿")))
        return out


def _charger(f, defaut):
    try: return json.loads(f.read_text())
    except Exception: return defaut


def _empreinte(texte):
    return hashlib.sha1(re.sub(r"\s+", " ", texte).strip().encode()).hexdigest()[:16]


def _neutre(texte):
    """Une ligne d'un texte posté qui commence comme une marque (« [CHAT] … », « ═══ … ») ne doit jamais être lue comme
    une réponse ou une demande : on la décale."""
    return re.sub(r"(?m)^([ \t]*)(\[CHAT\]|═══)", r"\1› \2", texte)


def _corps(texte):
    """Le corps d'une réponse écrite dans un Doc à part : sans ses lignes de marque."""
    return "\n".join(l for l in texte.splitlines() if not (RE_DEBUT.match(l) or RE_FIN.match(l))).strip()


def _tour_de(texte):
    """Le tour annoncé par la première ligne « [CHAT] RÉPONSE NN-nom T2 » d'un texte, ou None."""
    m = re.compile(RE_DEBUT.pattern, re.I | re.M).search(texte or "")
    return int(m.group(2)) if m and m.group(2) else None


def _fichier_reponse(d, tour=None):
    """Où ranger une réponse de Chat. Le tour attendu vient du statut de la demande ; une réponse tardive (tour annoncé
    déjà passé) ou en plus (demande déjà répondue ou traitée) va dans « reponse-N-suite.md » : elle est gardée et lue,
    mais ne fait jamais avancer la demande au tour suivant (12/12, Chat : « une réponse tardive ne doit jamais être
    attribuée automatiquement au tour suivant » ; leçon doc-chat-boucle-sure). → nom du fichier, ou None."""
    from . import route
    st = route.statut_demande(d)
    nom = lambda n: "reponse.md" if n == 1 else f"reponse-{n}.md"
    courant = 1 if st == "OUVERTE" else int(st.split()[1]) if st.startswith("TOUR ") else None
    if courant and tour and tour > courant: tour = None            # tour impossible (pas encore posé) : le statut fait foi
    if courant and tour in (None, courant) and not (d / nom(courant)).exists():
        return nom(courant)
    n = tour or courant or max([i for i in range(1, 10) if (d / nom(i)).exists()] or [1])
    for k in range(1, 30):
        f = f"reponse-{n}-suite{'' if k == 1 else f'-{k}'}.md"
        if not (d / f).exists(): return f
    return None


def _resoudre(jeton, dossiers):
    """« 25-nom » ou « 25 » → le dossier de la demande ; à numéro partagé, celle qui attend une réponse."""
    from . import route
    if jeton in dossiers: return dossiers[jeton]
    num = route.numero(jeton)
    cands = [d for n, d in sorted(dossiers.items()) if num and route.numero(n) == num]
    if len(cands) > 1:
        cands = [d for d in cands if route.statut_demande(d) in A_POSTER] or cands
        cands.sort(key=lambda d: max((p.stat().st_mtime for p in d.iterdir()), default=0))
    return cands[-1] if cands else None


def blocs(paras, dossiers):
    """Ce que contient le Doc sous la ligne « Les demandes arrivent sous cette ligne ».
    → (demandes [(nom, tour, début, fin)], réponses [(dossier, début, fin, texte, tour annoncé ou None)],
       hors [(début, fin, texte)], passages [(début, fin, texte)] : les signes de vie « [CHAT] PASSAGE … »).
    Une réponse sans ligne de fin n'est lue que si une autre réponse ou une nouvelle demande la suit (sinon Chat est
    peut-être encore en train d'écrire). « hors » : le texte de la zone des demandes qui n'est ni une demande ni une
    réponse (lignes vides comprises), par morceaux contigus ; sans la ligne de zone, rien n'est jamais « hors »."""
    demandes, reponses, hors, passages, ouv_d, ouv_r, zone, morceau = [], [], [], [], {}, None, False, None

    def fermer(ouverte, fin):
        jeton, debut, morceaux, tour = ouverte
        d = _resoudre(jeton.lower(), dossiers)
        if d: reponses.append((d, debut, fin, "".join(morceaux).strip(), tour))

    def couper():
        nonlocal morceau
        if morceau: hors.append(morceau)
        morceau = None

    def hors_bloc(a, b, t):                              # morceaux contigus regroupés
        nonlocal morceau
        if morceau and morceau[1] == a:
            morceau = (morceau[0], b, morceau[2] + t)
        else:
            couper()
            morceau = (a, b, t)

    def nom_apres(s, marque):
        return (s[len(marque):].split() or [""])[0]

    for a, b, t in paras:
        s = t.strip()
        if zone and not ouv_d and RE_PASSAGE.match(s):   # signe de vie : jamais une réponse ; il clôt une réponse sans fin
            couper()
            if ouv_r: fermer(ouv_r, a); ouv_r = None
            passages.append((a, b, RE_PASSAGE.match(s).group(1).strip()))
            continue
        if s.startswith(TETE):
            couper()
            if ouv_r: fermer(ouv_r, a); ouv_r = None
            m = RE_TOUR.search(s)
            tour = (f"TOUR {m.group(1)}" if m.group(1) else "OUVERTE") if m else "?"
            ouv_d[nom_apres(s, TETE)] = (a, tour)
        elif s.startswith(PIED) and nom_apres(s, PIED) in ouv_d:
            debut, tour = ouv_d.pop(nom_apres(s, PIED))
            demandes.append((nom_apres(s, PIED), tour, debut, b))
        elif RE_DEBUT.match(s):
            couper()
            if ouv_r: fermer(ouv_r, a)
            m = RE_DEBUT.match(s)
            ouv_r = (m.group(1), a, [], int(m.group(2)) if m.group(2) else None)
        elif RE_FIN.match(s) and ouv_r:
            fermer(ouv_r, b); ouv_r = None
        elif ouv_r:
            ouv_r[2].append(t)
        elif ouv_d:
            pass                                          # dans une demande
        elif zone:
            hors_bloc(a, b, t)
        # la zone ne commence qu'à la ligne de repère SEULE : la même phrase citée dans une consigne de l'en-tête ne compte pas
        if not zone and s.rstrip(" .:").strip() == ZONE and not ouv_d and not ouv_r: zone = True
    couper()
    return demandes, reponses, hors, passages


def _bloc(d, fichier, statut, texte):
    q = d / "question.md"
    titre = next((l.strip("# ").strip() for l in (q.read_text().splitlines() if q.exists() else []) if l.startswith("#")), d.name)
    if len(texte) > LIMITE: texte = texte[:LIMITE] + f"\n(coupé : la suite est dans le dépôt, passerelle-chat/{d.name}/{fichier})"
    tour = "première demande" if statut == "OUVERTE" else f"{statut.lower()} (Claude a jugé ta réponse précédente)"
    rappel = ""
    if statut != "OUVERTE" and q.exists():
        rq = q.read_text()
        rappel = (f"\n--- Rappel de la demande d'origine (entière dans le dépôt : passerelle-chat/{d.name}/question.md ; "
                  f"ta réponse précédente : passerelle-chat/{d.name}/reponse*.md) ---\n"
                  + (rq[:RAPPEL] + ("\n(…)" if len(rq) > RAPPEL else "")))
    n = 1 if statut == "OUVERTE" else int(statut.split()[1]) if statut.startswith("TOUR ") else 1
    return (f"\n{TETE}{d.name} · {tour} · {_ottawa()} (Ottawa) ═══\n"
            f"Sujet : {_neutre(titre)}\n"
            f"Ta réponse : tout en bas du document, entre une ligne « [CHAT] RÉPONSE {d.name} T{n} » et une ligne "
            f"« [CHAT] FIN {d.name} » (chacune seule sur sa ligne). Le dossier complet : dépôt squabot, "
            f"passerelle-chat/{d.name}/.\n\n"
            f"{_neutre(texte.strip())}\n{_neutre(rappel)}\n{PIED}{d.name} ═══\n")


def _fusion(plages):
    out = []
    for a, b in sorted(set(plages)):
        if out and a <= out[-1][1]: out[-1] = (out[-1][0], max(b, out[-1][1]))
        else: out.append((a, b))
    return out


def _archiver_hors(base, hors, maintenant):
    """Texte hors des repères : recopié dans passerelle-chat/hors-blocs.md (une seule fois) puis retiré du Doc, 2 h après
    l'avoir vu pour la première fois ; lignes vides retirées tout de suite. → plages à retirer."""
    f = base / ".doc-hors-blocs"
    etat = _charger(f, {})
    vus, archives = dict(etat.get("vus") or {}), list(etat.get("archives") or [])
    sur_main = set(archives)              # chaque tour part d'un clone neuf du dépôt : ce qui est lu ici est sur main
    garder, plages, n = {}, [], 0
    for a, b, t in hors:
        if not t.strip():
            plages.append((a, b)); continue
        cle = _empreinte(t)
        if cle in sur_main:                              # déjà enregistré sur main : il ne reste qu'à l'ôter du Doc
            plages.append((a, b)); continue
        if cle in archives: continue                     # recopié à ce tour-ci : retiré au suivant, une fois enregistré
        premier = vus.get(cle) or maintenant.isoformat(timespec="seconds")
        try: mur = maintenant - datetime.datetime.fromisoformat(premier) >= GRACE_HORS
        except (TypeError, ValueError): mur = False
        if not mur:
            garder[cle] = premier; continue
        arch = base / "hors-blocs.md"
        tete = "" if arch.exists() else ("# Textes trouvés hors des repères du Doc « Passerelle Chat »\n\nLe bot les recopie "
                                         "ici puis les retire du Doc (2 h après les avoir vus). Claude les lit au relais.\n")
        with open(arch, "a") as fh:
            fh.write(f"{tete}\n## {_ottawa()} (Ottawa)\n\n{t.strip()}\n")
        archives.append(cle); n += 1                   # 12/12 : retiré au tour suivant seulement (leçon doc-chat-boucle-sure)
    f.write_text(json.dumps({"vus": garder, "archives": archives[-300:]}, indent=0))
    if n: print(f"  passerelle Chat : {n} texte(s) hors des repères recopié(s) dans hors-blocs.md", flush=True)
    return plages


SONNETTE = "https://api.github.com/repos/84dr55wgm2-eng/squabot/issues/1/comments"


def sonner(noms):
    """Réveille Chat-Passerelle : sa tâche ChatGPT déclenchée par GitHub ne se lève que sur un commentaire « 🔔 Claude » de
    la PR n° 1 du dépôt privé (12/12 : les demandes posées dans le Doc à 12 h 15 n'avaient réveillé personne, aucune
    sonnette depuis 11 h 21 ; leçon doc-chat-sonnette). Une sonnette par envoi, jamais le texte des demandes.
    → True si le commentaire est posé."""
    jeton = os.environ.get("SQUABOT_TOKEN")
    if not jeton or not noms: return False
    import requests
    from . import route
    corps = (f"🔔 Claude → demandes {', '.join(route.numero(n) for n in noms)} : elles t'attendent dans le Google Doc « {NOM_DOC} » "
             "(dossier Passerelle de ton Drive), les URGENTES puis les PRIORITAIRES d'abord. Réponds tout en bas du Doc, entre une ligne "
             "« [CHAT] RÉPONSE NN-nom T1 » (T2, T3 : le tour indiqué dans la demande) et une ligne « [CHAT] FIN NN-nom » "
             "(ou, si tu n'as pas le Doc, dans passerelle-chat/NN-nom/reponse.md sur main). À chaque réveil, écris d'abord "
             "une ligne seule « [CHAT] PASSAGE JJ/MM HH:MM — vu : NN, NN » : c'est ton signe de vie, le bot l'efface.\n\n---\n_Generated by [Claude Code](https://claude.ai/code)_")
    try:
        r = requests.post(SONNETTE, json={"body": corps}, timeout=20,
                          headers={"Authorization": f"Bearer {jeton}", "Accept": "application/vnd.github+json"})
        if r.status_code != 201:          # 12/12 : la cause dans le journal (code seulement, jamais le texte)
            print(f"  passerelle Chat : sonnette refusée par GitHub (code {r.status_code})", flush=True)
        return r.status_code == 201
    except Exception as e:
        print(f"  passerelle Chat : sonnette impossible ({type(e).__name__})", flush=True)
        return False


def _place(nom, presentes):
    """Reste-t-il une place dans le Doc pour cette demande ? Deux réserves à part : MAX_EN_COURS demandes normales,
    RECIDIVES_EN_PLUS erreurs qui reviennent (leçons doc-chat-peu-a-la-fois, recidive-vers-chat)."""
    rec = "-recidive-" in nom
    return sum(("-recidive-" in n) == rec for n in presentes) < (RECIDIVES_EN_PLUS if rec else MAX_EN_COURS)


def _deja_postee(postes, nom, f, texte, maintenant):
    """→ (clé de ce texte, True si ce même texte a été posté il y a moins de REPOSTER_APRES : retiré du Doc par quelqu'un,
    on n'insiste pas tout de suite)."""
    cle = f"{f}@{hashlib.sha1(texte.encode()).hexdigest()[:12]}"
    # 12/12 : « deja », pas « quand » : ce nom écrasait l'heure du tour, et l'état gardait « synchro: null » (le
    # diagnostic se taisait : quatre heures sans réponse de Chat sans alerte ; leçon doc-chat-heure-du-tour)
    deja = (postes.get(nom) or {}).get(cle) if isinstance(postes.get(nom), dict) else None
    try: recent = bool(deja) and maintenant - datetime.datetime.fromisoformat(deja) < REPOSTER_APRES
    except (TypeError, ValueError): recent = False
    return cle, recent


def synchroniser(base=None, doc=None, maintenant=None, sonnette=None):
    """Un tour de la passerelle Chat par le Doc : 1. recopie les réponses de Chat (dans le Doc ou dans un Doc à part),
    2. allège le Doc en un seul envoi gardé : réponses recopiées, demandes qui n'attendent plus (répondues, traitées, tour
    dépassé), lignes vides, texte hors repères déjà recopié dans le dépôt, 3. poste en un seul envoi les demandes qui
    attendent Chat et ne sont pas dans le Doc (PRIORITAIRES d'abord, 6 et 60 000 caractères au plus), 4. tire la sonnette
    de Chat pour cet envoi (`sonnette` : à remplacer dans les essais ; par défaut seulement avec le vrai Doc).
    → (postées [nom], recopiées [(nom, fichier)], blocs retirés). Sans accès au Doc (essais, poste local) : rien."""
    from . import config, route
    base = Path(base or config.RACINE / "passerelle-chat")
    if not base.exists(): return [], [], 0
    sonnette = sonnette or (sonner if doc is None else None)
    if doc is None:
        if not os.environ.get("GOOGLE_PONT_JSON"): return [], [], 0
        doc = DocGoogle()
    maintenant = maintenant or datetime.datetime.now(datetime.timezone.utc)
    postes = _charger(base / ".doc-postes", {})
    if not isinstance(postes, dict): postes = {}
    importes = set(_charger(base / ".doc-importes", []))
    from . import route
    dossiers = {d.name: d for d in route.demandes(base)}
    demandes, reponses, hors, passages = blocs(doc.paragraphes(), dossiers)
    recopiees, plages = [], []
    # 12/12 (Chat : « ne supprimer aucune réponse du Doc avant confirmation de sa sauvegarde sur GitHub ») : chaque tour part
    # d'un clone neuf du dépôt, donc une empreinte lue ici est déjà sur main ; une réponse recopiée à ce tour-ci reste dans
    # le Doc jusqu'au tour suivant. Un envoi raté sur GitHub ne perd plus rien (leçon doc-chat-boucle-sure).
    sur_main = set(importes)
    etat = _charger(base / ".doc-etat.json", {})
    if not isinstance(etat, dict): etat = {}
    quand = maintenant.isoformat(timespec="seconds")

    def recopier(d, texte, tour=None):
        """→ True si la réponse est dans le dépôt (recopiée maintenant ou déjà), False s'il n'y a pas de quoi la garder."""
        if len(texte) < 20: return False
        cle = _empreinte(f"{d.name}|{texte}")          # par demande : un même texte pour deux demandes n'est pas un doublon
        if cle in importes: return True
        nom = _fichier_reponse(d, tour)
        if not nom: return False
        (d / nom).write_text(f"_Chat-Passerelle (par le Doc), {_ottawa()} (Ottawa)_\n\n{texte}\n")
        importes.add(cle); recopiees.append((d.name, nom))
        return True

    for d, debut, fin, texte, tour in reponses:
        if recopier(d, texte, tour) and _empreinte(f"{d.name}|{texte}") in sur_main: plages.append((debut, fin))
    if hasattr(doc, "fichiers_reponse"):
        try:
            for cle_f, jeton, texte in doc.fichiers_reponse(importes):
                d = _resoudre(jeton, dossiers)
                if d and recopier(d, _corps(texte), _tour_de(texte)): importes.add(cle_f)
        except Exception as e: print(f"  passerelle Chat : Docs de réponse à part illisibles ({type(e).__name__})", flush=True)
    (base / ".doc-importes").write_text(json.dumps(sorted(importes)))   # avant tout retrait : jamais recopiée deux fois
    def rang(d):                       # URGENT, puis PRIORITAIRES, puis les nouvelles demandes, puis les tours
        # 12/12 (leçon chat-urgent-d-abord) : une demande que le créateur attend en direct (« demande à Chat ») passait
        # derrière 8 demandes PRIORITAIRES automatiques ; « URGENT » dans l'en-tête la fait entrer dans le Doc tout de suite.
        q = d / "question.md"
        tete = q.read_text()[:400] if q.exists() else ""
        prio = 0 if "URGENT" in tete else 1 if "PRIORITAIRE" in tete else 2
        return (prio, route.statut_demande(d) != "OUVERTE", int(route.numero(d.name) or 0), d.name)

    attendent = []
    for nom, tour, a, b in demandes:                 # la demande n'attend plus ce tour-là : son bloc sort du Doc
        d = dossiers.get(nom)
        if not d or route.statut_demande(d) != tour: plages.append((a, b))
        else: attendent.append((nom, a, b))
    # 13/12 (leçon chat-urgent-prend-la-place) : les places se choisissent parmi TOUTES les demandes qui attendent Chat,
    # qu'elles soient dans le Doc ou non. Avant, seules celles déjà dans le Doc se départageaient : 26 et 27 (PRIORITAIRES,
    # « vu » sans réponse depuis 12 h) gardaient leurs places et les URGENTES du créateur (37, 42, 43, 44) n'entraient jamais.
    dans_doc, voulues = {n for n, _, _ in attendent}, set()
    for d in sorted(dossiers.values(), key=rang):
        f = A_POSTER.get(route.statut_demande(d))
        if not f or not (d / f).exists(): continue
        if d.name not in dans_doc and _deja_postee(postes, d.name, f, (d / f).read_text(), maintenant)[1]: continue
        if _place(d.name, voulues): voulues.add(d.name)
    gardees = set()                                  # trop de demandes à la fois : les moins prioritaires sortent du Doc
    for nom, a, b in sorted(attendent, key=lambda x: rang(dossiers[x[0]])):
        if nom not in gardees and nom in voulues and _place(nom, gardees): gardees.add(nom); continue
        plages.append((a, b))
        if nom not in gardees: postes.pop(nom, None)  # elle revient dès qu'une place se libère (pas d'attente de 6 h)
    if passages:                                     # signe de vie : noté (heure où le bot l'a vu) puis effacé du Doc
        etat["passage_chat"] = {"quand": quand, "texte": _neutre(passages[-1][2])[:200]}
        plages += [(a, b) for a, b, _ in passages]
        print(f"  passerelle Chat : signe de vie de Chat noté ({len(passages)} ligne(s))", flush=True)
    plages = _fusion(plages + _archiver_hors(base, hors, maintenant))
    retires = 0
    try: retires = doc.retirer(plages) if plages else 0
    except Exception as e: print(f"  passerelle Chat : retrait reporté au tour suivant ({type(e).__name__})", flush=True)
    restent = [(n, a, b) for n, t, a, b in demandes if not any(x <= a and b <= y for x, y in plages)]
    en_cours, taille = {n for n, a, b in restent}, sum(b - a for n, a, b in restent)

    a_poster = []
    for d in sorted(dossiers.values(), key=rang):
        nom, st = d.name, route.statut_demande(d)
        f = A_POSTER.get(st)
        if not f or not (d / f).exists() or nom in en_cours: continue
        texte = (d / f).read_text()
        cle, recent = _deja_postee(postes, nom, f, texte, maintenant)
        if recent: continue                          # posté il y a peu et retiré par quelqu'un : on n'insiste pas tout de suite
        if not _place(nom, en_cours): continue        # places à part : une récidive ne bloque jamais une demande normale
        bloc = _bloc(d, f, st, texte)
        if en_cours and taille + len(bloc) > MAX_TEXTE_DOC: continue    # trop lourd pour ce tour ; une plus courte passe
        a_poster.append((nom, cle, bloc)); en_cours.add(nom); taille += len(bloc)
    postees = []
    if a_poster:
        try:
            doc.ajouter("".join(b for _, _, b in a_poster))                 # un seul envoi pour toutes les demandes
            for nom, cle, _ in a_poster:
                if not isinstance(postes.get(nom), dict): postes[nom] = {}
                postes[nom][cle] = maintenant.isoformat(timespec="seconds")
                postees.append(nom)
        except Exception as e: print(f"  passerelle Chat : dépôt des demandes reporté ({type(e).__name__})", flush=True)
    (base / ".doc-postes").write_text(json.dumps(postes, ensure_ascii=False, indent=0, sort_keys=True))
    if postees and sonnette:                         # sans sonnette, Chat ne voit les demandes qu'à son prochain passage horaire
        ok = sonnette(postees)
        etat["sonnette"] = {"quand": quand, "ok": bool(ok)}
        print(f"  passerelle Chat : sonnette {'tirée' if ok else 'impossible (jeton absent ou refus)'} pour {len(postees)} demande(s)", flush=True)
    # tableau de bord de la boucle (12/12, Chat : distinguer « pas réveillé », « réveillé sans répondre », « réponse pas
    # récupérée ») : lu par diagnostic(), affiché en tête de file.md
    if postees: etat["envoi"] = {"quand": quand, "demandes": postees}
    if recopiees: etat["reponse"] = {"quand": quand, "demandes": [n for n, _ in recopiees]}
    depuis = [max(v.values()) for n, v in postes.items() if n in en_cours and isinstance(v, dict) and v]
    etat.update({"synchro": quand, "en_attente": sorted(en_cours), "attente_depuis": min(depuis) if depuis else None})
    (base / ".doc-etat.json").write_text(json.dumps(etat, ensure_ascii=False, indent=0, sort_keys=True))
    return postees, recopiees, retires


def diagnostic(base=None, maintenant=None):
    """Où en est la boucle avec Chat, en une phrase (tête de file.md, relais). Commence par « ⚠ » quand la passerelle ne
    synchronise plus, quand Chat ne passe pas (aucun signe de vie depuis 2 h, demandes en attente depuis plus de 75 min)
    ou quand il passe sans répondre (12/12 : quatre heures sans réponse avant de voir que sa tâche lisait encore l'ancienne
    branche ; leçon doc-chat-boucle-sure). Jamais de texte de Chat ni de nom de demande. → "" sans état."""
    from . import config
    base = Path(base or config.RACINE / "passerelle-chat")
    e = _charger(base / ".doc-etat.json", {})
    if not isinstance(e, dict) or not e.get("synchro"): return ""
    maint = maintenant or datetime.datetime.now(datetime.timezone.utc)

    def t(x):
        try: return datetime.datetime.fromisoformat(x) if x else None
        except (TypeError, ValueError): return None

    def il_y_a(x):
        v = t(x)
        if not v: return "jamais"
        m = max(0, int((maint - v).total_seconds() // 60))
        return f"il y a {m} min" if m < 120 else f"il y a {m // 60} h {m % 60:02d}"

    attente = e.get("en_attente") or []
    passage, depuis = (e.get("passage_chat") or {}).get("quand"), e.get("attente_depuis")
    reponse = (e.get("reponse") or {}).get("quand")
    etat_txt = (f"{len(attente)} demande(s) en attente dans le Doc" + (f" (la plus ancienne {il_y_a(depuis)})" if attente and depuis else "")
                + f" · dernier signe de vie de Chat : {il_y_a(passage)} · dernière réponse recopiée : {il_y_a(reponse)}"
                + f" · dernière synchro : {il_y_a(e.get('synchro'))}")
    ts, td, tp, tr = t(e.get("synchro")), t(depuis), t(passage), t(reponse)
    if ts and maint - ts > datetime.timedelta(minutes=30):
        return "⚠ La passerelle ne synchronise plus le Doc (atelier passerelle arrêté ?). " + etat_txt
    if attente and td and maint - td > ATTENTE_NORMALE and (not tp or maint - tp > SANS_PASSAGE):
        return ("⚠ Chat ne passe pas : aucun signe de vie depuis plus de 2 h alors que des demandes attendent. Vérifier sa "
                "tâche ChatGPT (active, consignes du Doc, crédit). " + etat_txt)
    if attente and td and tp and tp > td and maint - td > datetime.timedelta(hours=3) and (not tr or tr < td):
        return "⚠ Chat passe mais ne répond pas aux demandes en attente : les raccourcir ou lui demander ce qui bloque. " + etat_txt
    return etat_txt
