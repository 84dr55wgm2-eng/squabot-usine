"""Passerelle Chat par Google Doc (créateur, 12/12 : « Chat est meilleur avec Drive et Docs, comme on a fait avec la
passerelle Gemini »). Le dépôt privé reste la mémoire : chaque demande (passerelle-chat/NN-nom/question.md, puis les tours
claude*.md) est recopiée en bas du Doc « Passerelle Chat » (dossier Passerelle, partagé avec le robot pont) ; Chat répond
en bas du Doc entre deux lignes « [CHAT] RÉPONSE NN-nom » et « [CHAT] FIN NN-nom » (ou dans un Doc à part du même dossier
dont le nom contient « RÉPONSE NN-nom ») ; le bot recopie la réponse en reponse*.md, où route.file_chat, route.relancer et
les contrôles la traitent comme avant ; les blocs recopiés ou périmés sortent du Doc. Journal public : seulement des
numéros et des nombres, jamais le texte du Doc ni le nom d'un fichier du Drive (leçon chat-par-doc)."""
import datetime, hashlib, json, os, re
from pathlib import Path
from zoneinfo import ZoneInfo

NOM_DOC = "Passerelle Chat"
DOC_MIME = "application/vnd.google-apps.document"
TETE = "═══ [CLAUDE → CHAT] DEMANDE "
PIED = "═══ [CLAUDE] FIN DE LA DEMANDE "
JETON = r"(\d{2}(?:-[a-z0-9-]+)?)"
RE_DEBUT = re.compile(r"^[ \t]*\[CHAT\][ \t]*R[ÉE]PONSE[ \t]*(?:N°[ \t]*)?" + JETON, re.I)
RE_FIN = re.compile(r"^[ \t]*\[CHAT\][ \t]*FIN[ \t]*(?:DE LA R[ÉE]PONSE[ \t]*)?" + JETON, re.I)
RE_NOM = re.compile(r"R[ÉE]PONSE[ \t]*(?:N°[ \t]*)?" + JETON, re.I)        # nom d'un Doc de réponse à part
RE_TOUR = re.compile(r"·\s*(?:première demande|tour\s+(\d))", re.I)
REPONSES = ("reponse.md",) + tuple(f"reponse-{i}.md" for i in range(2, 10))
A_POSTER = {"OUVERTE": "question.md", "TOUR 2": "claude.md", "TOUR 3": "claude-2.md", "TOUR 4": "claude-3.md"}
ATTENDUE = {"OUVERTE": "reponse.md", "TOUR 2": "reponse-2.md", "TOUR 3": "reponse-3.md", "TOUR 4": "reponse-4.md"}
LIMITE = 20_000          # caractères au plus par texte posté (le reste est dans le dépôt, que Chat peut lire)
MAX_EN_COURS = 6         # demandes présentes à la fois dans le Doc : Chat en traite quelques-unes par passage, pas 16
REPOSTER_APRES = datetime.timedelta(hours=6)   # un bloc disparu du Doc sans réponse revient, au plus toutes les 6 h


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

    def _chercher(self, q, champs):
        r = self.s.get("https://www.googleapis.com/drive/v3/files", params={
            "q": q, "fields": champs, "orderBy": "createdTime", "pageSize": 100,
            "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"})
        r.raise_for_status()
        return r.json().get("files") or []

    def _maj(self, reqs):
        r = self.s.post(f"https://docs.googleapis.com/v1/documents/{self.id}:batchUpdate", json={"requests": reqs})
        r.raise_for_status()

    def paragraphes(self):
        r = self.s.get(f"https://docs.googleapis.com/v1/documents/{self.id}")
        r.raise_for_status()
        return paragraphes(r.json())

    def ajouter(self, texte):
        self._maj([{"insertText": {"endOfSegmentLocation": {}, "text": texte}}])

    def retirer(self, plages):
        if not plages: return 0
        fin_doc = max(b for _, b, _ in self.paragraphes())      # le dernier saut de ligne du Doc ne s'efface jamais
        reqs = [{"deleteContentRange": {"range": {"startIndex": a, "endIndex": min(b, fin_doc - 1)}}}
                for a, b in sorted(set(plages), reverse=True) if min(b, fin_doc - 1) > a]
        if reqs: self._maj(reqs)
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


def _neutre(texte):
    """Une ligne d'un texte posté qui commence comme une marque (« [CHAT] … », « ═══ … ») ne doit jamais être lue comme
    une réponse ou une demande : on la décale."""
    return re.sub(r"(?m)^([ \t]*)(\[CHAT\]|═══)", r"\1› \2", texte)


def _corps(texte):
    """Le corps d'une réponse écrite dans un Doc à part : sans ses lignes de marque."""
    return "\n".join(l for l in texte.splitlines() if not (RE_DEBUT.match(l) or RE_FIN.match(l))).strip()


def _resoudre(jeton, dossiers):
    """« 25-nom » ou « 25 » → le dossier de la demande ; à numéro partagé, celle qui attend une réponse."""
    from . import route
    if jeton in dossiers: return dossiers[jeton]
    cands = [d for n, d in sorted(dossiers.items()) if n[:2] == jeton[:2]]
    if len(cands) > 1:
        cands = [d for d in cands if route.statut_demande(d) in A_POSTER] or cands
        cands.sort(key=lambda d: max((p.stat().st_mtime for p in d.iterdir()), default=0))
    return cands[-1] if cands else None


def blocs(paras, dossiers):
    """Les demandes postées et les réponses de Chat présentes dans le Doc.
    → (demandes [(nom, tour, début, fin)], réponses [(dossier, début, fin, texte)]). Une réponse sans ligne de fin n'est
    lue que si une autre réponse ou une nouvelle demande la suit (sinon Chat est peut-être encore en train d'écrire)."""
    demandes, reponses, ouv_d, ouv_r = [], [], {}, None

    def fermer(ouverte, fin):
        jeton, debut, morceaux = ouverte
        d = _resoudre(jeton.lower(), dossiers)
        if d: reponses.append((d, debut, fin, "".join(morceaux).strip()))

    for a, b, t in paras:
        s = t.strip()
        if s.startswith(TETE):
            if ouv_r: fermer(ouv_r, a); ouv_r = None
            m = RE_TOUR.search(s)
            tour = (f"TOUR {m.group(1)}" if m.group(1) else "OUVERTE") if m else "?"
            ouv_d[(s[len(TETE):].split() or [""])[0]] = (a, tour)
        elif s.startswith(PIED):
            nom = (s[len(PIED):].split() or [""])[0]
            if nom in ouv_d:
                debut, tour = ouv_d.pop(nom)
                demandes.append((nom, tour, debut, b))
        elif RE_DEBUT.match(s):
            if ouv_r: fermer(ouv_r, a)
            ouv_r = (RE_DEBUT.match(s).group(1), a, [])
        elif RE_FIN.match(s):
            if ouv_r: fermer(ouv_r, b); ouv_r = None
        elif ouv_r:
            ouv_r[2].append(t)
    return demandes, reponses


def _bloc(d, fichier, statut, texte):
    q = d / "question.md"
    titre = next((l.strip("# ").strip() for l in (q.read_text().splitlines() if q.exists() else []) if l.startswith("#")), d.name)
    if len(texte) > LIMITE: texte = texte[:LIMITE] + f"\n(coupé : la suite est dans le dépôt, passerelle-chat/{d.name}/{fichier})"
    tour = "première demande" if statut == "OUVERTE" else f"{statut.lower()} (Claude a jugé ta réponse précédente)"
    rappel = ""
    if statut != "OUVERTE" and q.exists():
        rq = q.read_text()
        rappel = "\n--- Rappel de la demande d'origine ---\n" + (rq[:LIMITE // 2] + ("\n(coupé)" if len(rq) > LIMITE // 2 else ""))
    return (f"\n{TETE}{d.name} · {tour} · {_ottawa()} (Ottawa) ═══\n"
            f"Sujet : {_neutre(titre)}\n"
            f"Ta réponse : tout en bas du document, entre une ligne « [CHAT] RÉPONSE {d.name} » et une ligne "
            f"« [CHAT] FIN {d.name} » (chacune seule sur sa ligne). Le dossier complet : dépôt squabot, "
            f"passerelle-chat/{d.name}/.\n\n"
            f"{_neutre(texte.strip())}\n{_neutre(rappel)}\n{PIED}{d.name} ═══\n")


def _fusion(plages):
    out = []
    for a, b in sorted(set(plages)):
        if out and a <= out[-1][1]: out[-1] = (out[-1][0], max(b, out[-1][1]))
        else: out.append((a, b))
    return out


def synchroniser(base=None, doc=None, maintenant=None):
    """Un tour de la passerelle Chat par le Doc : 1. recopie les réponses de Chat (dans le Doc ou dans un Doc à part),
    2. retire du Doc les réponses recopiées et les demandes qui n'attendent plus (répondues, traitées, tour dépassé),
    3. poste les demandes qui attendent Chat et ne sont pas dans le Doc (PRIORITAIRES d'abord, 6 à la fois au plus).
    → (postées [nom], recopiées [(nom, fichier)], blocs retirés). Sans accès au Doc (essais, poste local) : rien."""
    from . import config, route
    base = Path(base or config.RACINE / "passerelle-chat")
    if not base.exists(): return [], [], 0
    if doc is None:
        if not os.environ.get("GOOGLE_PONT_JSON"): return [], [], 0
        doc = DocGoogle()
    maintenant = maintenant or datetime.datetime.now(datetime.timezone.utc)
    postes = _charger(base / ".doc-postes", {})
    if not isinstance(postes, dict): postes = {}
    importes = set(_charger(base / ".doc-importes", []))
    dossiers = {d.name: d for d in base.iterdir() if d.is_dir() and re.match(r"\d{2}-", d.name)}
    demandes, reponses = blocs(doc.paragraphes(), dossiers)
    recopiees, plages = [], []

    def recopier(d, texte):
        """→ True si la réponse est dans le dépôt (recopiée maintenant ou déjà), False s'il n'y a pas de quoi la garder."""
        if len(texte) < 20: return False
        cle = hashlib.sha1(re.sub(r"\s+", " ", texte).encode()).hexdigest()[:16]
        if cle in importes: return True
        voulu = ATTENDUE.get(route.statut_demande(d))
        nom = voulu if voulu and not (d / voulu).exists() else next((n for n in REPONSES if not (d / n).exists()), None)
        if not nom: return False
        (d / nom).write_text(f"_Chat-Passerelle (par le Doc), {_ottawa()} (Ottawa)_\n\n{texte}\n")
        importes.add(cle); recopiees.append((d.name, nom))
        return True

    for d, debut, fin, texte in reponses:
        if recopier(d, texte): plages.append((debut, fin))
    if hasattr(doc, "fichiers_reponse"):
        try:
            for cle_f, jeton, texte in doc.fichiers_reponse(importes):
                d = _resoudre(jeton, dossiers)
                if d and recopier(d, _corps(texte)): importes.add(cle_f)
        except Exception as e: print(f"  passerelle Chat : Docs de réponse à part illisibles ({type(e).__name__})", flush=True)
    (base / ".doc-importes").write_text(json.dumps(sorted(importes)))   # avant tout retrait : jamais recopiée deux fois
    for nom, tour, a, b in demandes:                 # la demande n'attend plus ce tour-là : son bloc sort du Doc
        d = dossiers.get(nom)
        if not d or route.statut_demande(d) != tour: plages.append((a, b))
    plages = _fusion(plages)
    retires = 0
    try: retires = doc.retirer(plages) if plages else 0
    except Exception as e: print(f"  passerelle Chat : retrait des blocs impossible ({type(e).__name__})", flush=True)
    en_cours = {n for n, t, a, b in demandes if not any(x <= a and b <= y for x, y in plages)}

    def rang(d):                       # les PRIORITAIRES d'abord, puis les nouvelles demandes, puis les tours
        q = d / "question.md"
        prio = "PRIORITAIRE" in (q.read_text()[:400] if q.exists() else "")
        return (not prio, route.statut_demande(d) != "OUVERTE", d.name)

    postees = []
    for d in sorted(dossiers.values(), key=rang):
        nom, st = d.name, route.statut_demande(d)
        f = A_POSTER.get(st)
        if not f or not (d / f).exists() or nom in en_cours: continue
        texte = (d / f).read_text()
        cle = f"{f}@{hashlib.sha1(texte.encode()).hexdigest()[:12]}"
        quand = (postes.get(nom) or {}).get(cle) if isinstance(postes.get(nom), dict) else None
        try: recent = quand and maintenant - datetime.datetime.fromisoformat(quand) < REPOSTER_APRES
        except (TypeError, ValueError): recent = False
        if recent: continue                          # posté il y a peu et retiré par quelqu'un : on n'insiste pas tout de suite
        if len(en_cours) >= MAX_EN_COURS: break
        doc.ajouter(_bloc(d, f, st, texte))
        if not isinstance(postes.get(nom), dict): postes[nom] = {}
        postes[nom][cle] = maintenant.isoformat(timespec="seconds")
        postees.append(nom); en_cours.add(nom)
    (base / ".doc-postes").write_text(json.dumps(postes, ensure_ascii=False, indent=0, sort_keys=True))
    return postees, recopiees, retires
