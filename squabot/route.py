"""Feuille de route commune (12/12, créateur : « un dossier à part que toi et Chat vous allez mettre à jour de façon
commune, où vous stockez les idées et pistes d'amélioration… comme ça on sait toujours quoi faire, ce qu'on a déjà fait,
où on en est, ce qu'on va faire, avec moi comme chef »).

Source : feuille-de-route/taches/<id>.yaml, un fichier par tâche (dépôt privé). Claude et ChatGPT y écrivent ; le
créateur tranche.
Ce module la lit, la vérifie, rend le tableau lisible (feuille-de-route/TABLEAU.md), donne la prochaine tâche au relais
horaire et un résumé à l'appli. Une feuille mal écrite ne bloque jamais l'usine : les erreurs sont listées, pas levées."""
import datetime as dt, re
from . import config

PRIORITES = ("P0", "P1", "P2", "P3")       # P0 : bloque l'argent ou la production ; P1 : qualité qui garde les gens ;
                                           # P2 : confort, outils ; P3 : plus tard (formats longs, nouvelles chaînes)
ETATS = ("en-cours", "a-faire", "attente-createur", "idee", "fait", "abandonnee")
QUI = ("claude", "chat", "createur", "bot", "gemini")
CHAMPS = ("id", "titre", "priorite", "etat", "qui", "source", "depuis")



SIGNATURE = re.compile(r"^\s*_[^_].*_\s*$")      # ligne de signature d'un fichier de la passerelle

def dossier():
    return config.RACINE / "feuille-de-route"


# 12/12 (créateur : « Chat a écrit dans la feuille de route en même temps que moi… trouve une solution pour que quand
# ça arrive ça casse rien ») : Claude et deux tâches ChatGPT écrivent en même temps. Chacun son fichier (une tâche par
# fichier, une réponse par fichier), les vues (TABLEAU.md, passerelle-chat/file.md) sont refaites depuis les fichiers
# et personne ne les écrit à la main, les journaux en ajout seul sont fusionnés par union : plus rien à fusionner à la main.
ATTRIBUTS = ("passerelle-chat/APPRIS.md merge=union", "passerelle-chat/demandes-de-chat.md merge=union",
             "data/analyse/passerelle_reponses.md merge=union", "data/analyse/lancements.jsonl merge=union",
             "feuille-de-route/journal-chat-feuille.md merge=union")


def _brut(f):
    import yaml
    try: b = yaml.safe_load(f.read_text()) or []
    except Exception as e: return None, f"YAML illisible ({f.name}) : {str(e)[:160]}"
    if isinstance(b, dict): b = (b.get("taches") or []) if "taches" in b else [b]
    return (b if isinstance(b, list) else [b]), None


def lire(chemin=None):
    """→ (tâches, erreurs). Source : un fichier par tâche, feuille-de-route/taches/<id>.yaml ; l'ancien taches.yaml (une
    liste) est encore lu et une tâche du dossier le remplace. `chemin` : le dossier de la feuille ou un seul fichier.
    Une tâche fautive est gardée (pour qu'on la voie) avec ses erreurs."""
    from pathlib import Path
    base = Path(chemin) if chemin else dossier()
    if chemin and not base.exists(): return [], [f"{base.name} absent"]
    if base.is_file(): fichiers = [base]
    else: fichiers = [f for f in [base / "taches.yaml"] if f.exists()] + sorted((base / "taches").glob("*.yaml"))
    if not fichiers: return [], [f"aucune tâche dans {base.name}"]
    erreurs, lues, du_dossier = [], [], {}
    for f in fichiers:
        brut, err = _brut(f)
        if err: erreurs.append(err); continue
        seul = f.parent.name == "taches"
        if seul and len(brut) != 1: erreurs.append(f"{f.name} : un fichier = une seule tâche")
        for t in brut:
            if seul and isinstance(t, dict):
                if str(t.get("id")) != f.stem: erreurs.append(f"{f.name} : le nom du fichier doit être l'id ({t.get('id')})")
                du_dossier[t.get("id")] = t
            lues.append((t, seul))
    brut = [t for t, seul in lues if seul or not (isinstance(t, dict) and t.get("id") in du_dossier)]
    taches, vus = [], set()
    for i, t in enumerate(brut, 1):
        if not isinstance(t, dict): erreurs.append(f"entrée {i} : pas une tâche"); continue
        nom = t.get("id") or f"entrée {i}"
        for c in CHAMPS:
            if not t.get(c): erreurs.append(f"{nom} : champ « {c} » manquant")
        if t.get("id") in vus: erreurs.append(f"{nom} : id en double")
        vus.add(t.get("id"))
        if t.get("priorite") and t["priorite"] not in PRIORITES: erreurs.append(f"{nom} : priorité « {t['priorite']} » inconnue")
        if t.get("etat") and t["etat"] not in ETATS: erreurs.append(f"{nom} : état « {t['etat']} » inconnu")
        if t.get("qui") and str(t["qui"]).split("+")[0].strip() not in QUI: erreurs.append(f"{nom} : « qui » inconnu ({t['qui']})")
        if t.get("etat") == "fait" and not t.get("preuve"): erreurs.append(f"{nom} : « fait » sans preuve (commit, fichier, run)")
        if t.get("id") and not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,60}", str(t["id"])): erreurs.append(f"{nom} : id en minuscules-avec-tirets")
        taches.append(t)
    return taches, erreurs


def maintenant():
    """Heure d'Ottawa, à la minute (champ « maj » des tâches)."""
    from zoneinfo import ZoneInfo
    return dt.datetime.now(ZoneInfo("America/Toronto")).strftime("%Y-%m-%dT%H:%M")


def ecrire_tache(t, base=None, par=None):
    """Écrit UNE tâche dans son propre fichier (taches/<id>.yaml), sans toucher aux autres. `par` (claude, chat-feuille,
    chat-passerelle, createur, bot) et l'heure (maj) disent qui l'a fait évoluer et quand : l'appli montre ces évolutions."""
    import yaml
    from pathlib import Path
    t = dict(t)
    if par: t["par"], t["maj"] = par, maintenant()
    d = Path(base or dossier()) / "taches"
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{t['id']}.yaml"
    f.write_text(yaml.safe_dump(t, allow_unicode=True, sort_keys=False, width=1000))
    return f


def decouper(base=None):
    """Passe l'ancien taches.yaml (une liste) à un fichier par tâche, puis le retire. Rien n'est perdu : une tâche déjà
    dans le dossier garde sa version du dossier. → nombre de fichiers écrits."""
    from pathlib import Path
    base = Path(base or dossier())
    vieux = base / "taches.yaml"
    if not vieux.exists(): return 0
    brut, err = _brut(vieux)
    if err: raise ValueError(err)
    n = 0
    for t in brut:
        if not (isinstance(t, dict) and t.get("id")): continue
        f = base / "taches" / f"{t['id']}.yaml"
        if not f.exists(): ecrire_tache(t, base); n += 1; continue
        # Un ancien écrivain (tâche ChatGPT pas encore à jour) a recréé taches.yaml : on garde la version du dossier,
        # mais ses notes nouvelles ne sont pas perdues.
        actuel, _ = _brut(f)
        actuel = actuel[0] if actuel and isinstance(actuel[0], dict) else {}
        neuf = str(t.get("notes") or "").strip()
        if neuf and neuf not in str(actuel.get("notes") or ""):
            actuel["notes"] = (str(actuel.get("notes") or "") + " | " + neuf).strip(" |")
            ecrire_tache(actuel, base); n += 1
    restes = [t for t in brut if not (isinstance(t, dict) and t.get("id"))]
    if restes: raise ValueError(f"{len(restes)} entrée(s) sans id : taches.yaml gardé")
    vieux.unlink()
    return n


def numero(nom):
    """« 28-petits-problemes » → « 28 », « 100-x » → « 100 », « 25 » → « 25 » (12/12 : les demandes automatiques des
    erreurs qui reviennent dépasseront 99 ; leçon recidive-vers-chat). Rien si ce n'est pas un nom de demande."""
    m = re.match(r"(\d{2,3})(?=-|$)", str(nom))
    return m.group(1) if m else ""


def demandes(base):
    """Les dossiers NN-nom/ (ou NNN-nom/) de passerelle-chat, dans l'ordre des numéros (100 après 99)."""
    return sorted((d for d in base.iterdir() if d.is_dir() and numero(d.name) and d.name[len(numero(d.name)):][:1] == "-"),
                  key=lambda d: (int(numero(d.name)), d.name))


def statut_demande(d):
    """Le statut d'une demande à Chat, lu dans les fichiers de son dossier (personne ne l'écrit à la main)."""
    noms = {p.name for p in d.iterdir()}
    if "traitee.md" in noms: return "TRAITÉE"
    for fichier, statut in (("reponse-4.md", "RÉPONDUE"), ("claude-3.md", "TOUR 4"), ("reponse-3.md", "RÉPONDUE"),
                            ("claude-2.md", "TOUR 3"), ("reponse-2.md", "RÉPONDUE"),
                            ("claude.md", "TOUR 2"), ("reponse.md", "RÉPONDUE")):
        if fichier in noms: return statut
    return "OUVERTE"


# 12/12 (créateur : « Si tu vois qu'il te répond avec que des explications, demande-lui des repos clairement ») :
# chaque réponse de Chat est comptée ; sans solution concrète, la relance part toute seule et la demande revient dans
# sa file (leçon chat-reponse-sans-depot). Le gabarit de la relance vit dans le dépôt privé (passerelle-chat/RELANCE.md).
HOTES_SOLUTION = ("github.com", "gitlab.com", "gitee.com", "codeberg.org", "huggingface.co", "hf.co", "pypi.org",
                  "npmjs.com", "crates.io", "arxiv.org", "paperswithcode.com", "modelscope.cn", "sourceforge.net")
MIN_SOLUTIONS = 3
TOURS = (("reponse.md", "claude.md"), ("reponse-2.md", "claude-2.md"), ("reponse-3.md", "claude-3.md"))
SUIVANTE = {"claude.md": "reponse-2.md", "claude-2.md": "reponse-3.md", "claude-3.md": "reponse-4.md"}
RELANCE_COURTE = ("_Claude (relance automatique), {date} (Ottawa)_\n\n# Relance : `{reponse}` ne compte pas ({raison})\n\n"
                  "Des solutions, pas des explications. Réponds dans `{suivant}` : d'abord le tableau | dépôt ou outil | "
                  "lien | licence | dernière version | où ça se branche chez nous | gain attendu | test en une commande |, "
                  "3 lignes au moins ; ensuite 5 lignes d'explication au plus. Pas de mesure n'est pas une excuse : "
                  "donne le gain attendu et le test, Claude mesure.\n")


def exigence(d):
    """Ce qu'une réponse doit contenir pour compter : ligne `exige: depots|liens|patch|aucune` dans la question ;
    par défaut « depots » dès la demande 18 (les demandes plus anciennes ne sont pas relancées)."""
    q = d / "question.md"
    m = re.search(r"(?im)^[\s*_]*exige[\s*_]*:\s*`?(depots|liens|patch|aucune)\b", q.read_text() if q.exists() else "")
    if m: return m.group(1).lower()
    return "depots" if numero(d.name) and int(numero(d.name)) >= 18 else "aucune"


def solutions(texte, hotes=HOTES_SOLUTION):
    """Les liens distincts d'une réponse vers un dépôt, un modèle, un paquet ou un papier (nos dépôts, Google et Claude
    exclus) ; hotes=None : tout lien externe compte."""
    vus = set()
    for u in re.findall(r"https?://[^\s)>\]\"'`|<]+", texte):
        u = u.rstrip(".,;:!?*_").lower()
        hote = re.sub(r"^https?://(www\.)?", "", u).split("/")[0].split(":")[0]
        if "84dr55wgm2" in u or hote == "google.com" or hote.endswith(".google.com") or hote.endswith("claude.ai"): continue
        if hotes is None or any(hote == h or hote.endswith("." + h) for h in hotes): vus.add(u)
    return vus


def defaut_reponse(d, nom):
    """Pourquoi la réponse `nom` du dossier `d` ne compte pas ; None si elle compte."""
    ex = exigence(d)
    if ex == "aucune" or not (d / nom).exists(): return None
    texte = (d / nom).read_text()
    if ex == "patch": return None if "```" in texte else "aucun patch (bloc de code) dans la réponse"
    n = len(solutions(texte, None if ex == "liens" else HOTES_SOLUTION))
    if n >= MIN_SOLUTIONS: return None
    quoi = "lien(s) vers des sources" if ex == "liens" else "dépôt(s), modèle(s) ou outil(s) avec leur lien"
    return f"{n} {quoi}, il en faut {MIN_SOLUTIONS} au moins"


def relancer(base=None):
    """Écrit la relance de chaque réponse qui ne compte pas (claude.md, puis claude-2.md, puis claude-3.md), si Claude
    n'a pas déjà écrit ce tour : la demande repasse en TOUR et Chat la reprend à son passage suivant.
    → [(dossier, fichier écrit, raison)]."""
    from pathlib import Path
    base = Path(base or config.RACINE / "passerelle-chat")
    if not base.exists(): return []
    modele = base / "RELANCE.md"
    faits = []
    for d in demandes(base):
        if (d / "traitee.md").exists(): continue
        dernier = next(((r, c) for r, c in reversed(TOURS) if (d / r).exists()), None)
        if not dernier or (d / dernier[1]).exists(): continue
        raison = defaut_reponse(d, dernier[0])
        if not raison: continue
        m = maintenant()
        texte = (modele.read_text() if modele.exists() else RELANCE_COURTE)
        for cle, val in (("{date}", f"{m[8:10]}/{m[5:7]} {m[11:16]}"), ("{reponse}", dernier[0]), ("{raison}", raison),
                         ("{suivant}", SUIVANTE[dernier[1]])):
            texte = texte.replace(cle, val)
        (d / dernier[1]).write_text(texte)
        faits.append((d.name, dernier[1], raison))
    return faits


BRANCHE_SONNETTE = "passerelle-chat-signal"
REPONSE_CHAT = re.compile(r"passerelle-chat/(\d{2,3}-[^/]+)/reponse(?:-\d+)?\.md$")


def importer_sonnette(racine=None):
    """12/12 (leçon chat-ecrit-sur-main) : Chat-Passerelle a répondu dix heures durant sur la branche de la sonnette, dont
    la copie de la file était périmée (la 06, déjà traitée, deux fois ; rien sur les demandes 18 à 28). Toute réponse de
    Chat posée sur cette branche est recopiée sur main, au premier nom libre (reponse.md, reponse-2.md…), une seule fois
    (empreintes gardées dans passerelle-chat/.sonnette-importes). → [(dossier, fichier écrit)]."""
    import subprocess
    from pathlib import Path
    racine = Path(racine or config.RACINE)
    base = racine / "passerelle-chat"
    if not (racine / ".git").exists() or not base.exists(): return []
    def git(*a):
        try: return subprocess.run(["git", "-C", str(racine), *a], capture_output=True, text=True, timeout=90)
        except (OSError, subprocess.TimeoutExpired): return subprocess.CompletedProcess(a, 1, "", "")
    ref = f"refs/remotes/origin/{BRANCHE_SONNETTE}"
    if git("fetch", "-q", "origin", f"+refs/heads/{BRANCHE_SONNETTE}:{ref}").returncode != 0: return []
    registre = base / ".sonnette-importes"
    deja = set(registre.read_text().split()) if registre.exists() else set()
    faits, vus = [], set()
    for ligne in git("ls-tree", "-r", ref, "--", "passerelle-chat").stdout.splitlines():
        try:
            meta, chemin = ligne.split("\t", 1); blob = meta.split()[2]
        except (ValueError, IndexError): continue
        m = REPONSE_CHAT.match(chemin)
        if not m or blob in deja: continue
        d = base / m.group(1)
        if not d.is_dir(): continue
        vus.add(blob)
        if blob in {git("hash-object", str(x)).stdout.strip() for x in d.glob("reponse*.md")}: continue
        texte = git("cat-file", "-p", blob).stdout
        nom = next((n for n in ("reponse.md", *(f"reponse-{k}.md" for k in range(2, 10))) if not (d / n).exists()), None)
        if not texte.strip() or not nom: continue
        (d / nom).write_text(texte)
        faits.append((d.name, nom))
    if vus: registre.write_text("\n".join(sorted(deja | vus)) + "\n")
    if faits:
        (base / ".sonnette-alerte").write_text(dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M+00:00") + " " + " ".join(f"{n}/{f}" for n, f in faits) + "\n")
    return faits


def file_chat(base=None):
    """Refait passerelle-chat/file.md depuis les dossiers NN-nom/ ; garde les sujets déjà écrits. → le texte."""
    from pathlib import Path
    base = Path(base or config.RACINE / "passerelle-chat")
    f = base / "file.md"
    anciens, par_num = {}, {}
    for l in (f.read_text() if f.exists() else "").splitlines():
        m = re.match(r"\|\s*(\d{2,3})\s*\|\s*(.+?)\s*\|[^|]*\|\s*$", l)
        if not m: continue
        lien = re.match(r"\[(.+?)\]\(([^/)]+)/", m.group(2))
        if lien: anciens[lien.group(2)] = lien.group(1)
        else: par_num.setdefault(m.group(1), []).append(m.group(2))
    dossiers = demandes(base)
    lignes = []
    for d in dossiers:
        num = numero(d.name)
        # 12/12 : une signature (« _Claude, 12/12 05:15 (Ottawa)_ ») n'est jamais un sujet, même gardée de l'ancienne file
        sujet = anciens.get(d.name)
        if sujet and SIGNATURE.match(sujet): sujet = None
        if not sujet and len(par_num.get(num, [])) == 1 and sum(numero(x.name) == num for x in dossiers) == 1:
            sujet = par_num[num][0]
            if SIGNATURE.match(sujet): sujet = None
        if not sujet:
            q = d / "question.md"
            tete = next((x for x in (q.read_text().splitlines() if q.exists() else []) if x.strip() and not SIGNATURE.match(x)), "")
            sujet = re.sub(r"^#+\s*(?:(?:Demande\s+)?\d{2,3}\s*[—–-]\s*)?", "", tete).strip() or d.name[3:].replace("-", " ")
        sujet = re.sub(r"^#+\s*", "", sujet).strip() or d.name[3:].replace("-", " ")   # 12/12 : jamais de « # » en tête
        statut = statut_demande(d)
        cible = {"OUVERTE": "question.md", "TOUR 2": "claude.md", "TOUR 3": "claude-2.md", "TOUR 4": "claude-3.md"}.get(statut)
        cible = cible if cible and (d / cible).exists() else next(
            (x for x in ("traitee.md", "reponse-4.md", "reponse-3.md", "reponse-2.md", "reponse.md", "claude.md", "question.md")
             if (d / x).exists()), "")
        if statut == "RÉPONDUE":                   # la dernière réponse ne compte pas et les relances sont épuisées
            r = next((x for x in ("reponse-4.md", "reponse-3.md", "reponse-2.md", "reponse.md") if (d / x).exists()), None)
            raison = r and defaut_reponse(d, r)
            if raison: statut += f" · sans solution ({raison}) : Claude reformule"
        if (d / "codex.md").exists() and statut != "TRAITÉE": statut += " · lourde : Codex d'abord"
        lignes.append(f"| {num} | [{sujet.replace('|', '/')}]({d.name}/{cible}) | {statut} |")
    texte = "\n".join([
        "# File des demandes à Chat — refaite automatiquement, ne pas l'écrire à la main", "",
        "**Tout se passe sur la branche `main`** : lis et écris uniquement là (la branche `passerelle-chat-signal` ne sert "
        "qu'à la sonnette, sa copie est périmée).", "",
        "Le statut se lit dans les fichiers du dossier : OUVERTE (question seule) → réponds dans `reponse.md` · "
        "TOUR 2 (`claude.md`) → `reponse-2.md` · TOUR 3 (`claude-2.md`) → `reponse-3.md` · TOUR 4 (`claude-3.md`) → "
        "`reponse-4.md` · RÉPONDUE : Claude vérifie · une réponse sans 3 dépôts ou outils avec leur lien est relancée "
        "automatiquement (`claude*.md`) · "
        "TRAITÉE (`traitee.md`) : vérifié et branché. « lourde » (`codex.md`) : Codex d'abord ; sans réponse 6 h après "
        "l'heure de la question, Chat-Passerelle la prend.", "",
        "| N° | Sujet | Statut |", "|----|-------|--------|", *lignes, ""])
    try:                                   # 12/12 : où en est la boucle avec Chat, en tête de file (leçon doc-chat-boucle-sure)
        from . import doc_chat
        diag = doc_chat.diagnostic(base)
    except Exception: diag = ""
    if diag: texte = texte.replace("| N° | Sujet | Statut |", f"**Boucle avec Chat** : {diag}\n\n| N° | Sujet | Statut |", 1)
    alerte = base / ".sonnette-alerte"
    if alerte.exists():
        quand, *quoi = alerte.read_text().split()
        try: recent = dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(quand) < dt.timedelta(hours=24)
        except (ValueError, TypeError): recent = False
        if recent:
            texte = texte.replace("| N° | Sujet | Statut |", f"**⚠ Tu as écrit sur la branche de la sonnette (le {quand[8:10]}/{quand[5:7]} à {quand[11:16]} UTC) : "
                                  f"{', '.join(quoi)} recopié sur main. Écris uniquement sur `main`.**\n\n| N° | Sujet | Statut |", 1)
    if base.exists(): f.write_text(texte)
    return texte


def proteger(racine=None):
    """Ajoute les fusions par union (ATTRIBUTS) au .gitattributes du dépôt privé s'il en manque. → lignes ajoutées."""
    from pathlib import Path
    f = Path(racine or config.RACINE) / ".gitattributes"
    deja = f.read_text().splitlines() if f.exists() else []
    manque = [a for a in ATTRIBUTS if a not in deja]
    if manque: f.write_text("\n".join([*deja, *manque]).strip() + "\n")
    return manque


def _cle(t):
    return (ETATS.index(t.get("etat")) if t.get("etat") in ETATS else 9,
            PRIORITES.index(t.get("priorite")) if t.get("priorite") in PRIORITES else 9, str(t.get("depuis") or ""))


def prochaine(taches, qui="claude"):
    """La tâche à prendre maintenant pour « qui » : d'abord ce qui est en cours, puis la plus haute priorité, la plus ancienne."""
    pour = [t for t in taches if t.get("etat") in ("en-cours", "a-faire") and qui in str(t.get("qui") or "")]
    return min(pour, key=_cle) if pour else None


def tableau(taches, erreurs=(), aujourd_hui=None):
    """Le tableau lisible (Markdown), rangé : en cours, à faire par priorité, attente du créateur, idées, fait (14 j)."""
    j = aujourd_hui or dt.date.today()
    ligne = lambda t: (f"| {t.get('priorite', '?')} | **{t.get('titre', '')}** | {t.get('qui', '')} | {t.get('source', '')} | "
                       f"{str(t.get('notes') or t.get('preuve') or '').replace('|', '/')[:160]} |")
    tete = "| Prio | Tâche | Qui | Source | Notes / preuve |\n|---|---|---|---|---|"
    out = ["# Feuille de route Squabot", "",
           f"Rendu le {j.isoformat()} depuis `taches/` (un fichier par tâche ; ne pas modifier ce tableau à la main : "
           "il est refait). Règles : `LISEZ-MOI.md`.", ""]
    if erreurs: out += ["## ⚠ À corriger dans taches/", ""] + [f"- {e}" for e in erreurs] + [""]
    blocs = [("En cours", lambda t: t.get("etat") == "en-cours"),
             *[(f"À faire — {p}", lambda t, p=p: t.get("etat") == "a-faire" and t.get("priorite") == p) for p in PRIORITES],
             ("En attente du créateur", lambda t: t.get("etat") == "attente-createur"),
             ("Idées (à trier)", lambda t: t.get("etat") == "idee")]
    for titre, garde in blocs:
        ts = sorted((t for t in taches if garde(t)), key=_cle)
        if ts: out += [f"## {titre} ({len(ts)})", "", tete] + [ligne(t) for t in ts] + [""]
    limite = (j - dt.timedelta(days=14)).isoformat()
    faits = sorted((t for t in taches if t.get("etat") == "fait" and str(t.get("fait_le") or t.get("depuis")) >= limite),
                   key=lambda t: str(t.get("fait_le") or ""), reverse=True)
    if faits: out += [f"## Fait ces 14 derniers jours ({len(faits)})", "", "| Le | Tâche | Qui | Preuve |", "|---|---|---|---|"] + \
                     [f"| {t.get('fait_le', '')} | {t.get('titre', '')} | {t.get('qui', '')} | {str(t.get('preuve', '')).replace('|', '/')[:160]} |"
                      for t in faits] + [""]
    return "\n".join(out)


def resume(taches, aujourd_hui=None):
    """Pour l'appli (data/etat.json) : nombres par état, ce qui est en cours, les 5 prochaines, les idées à trier et les
    dernières évolutions (champ maj, sinon fait_le ou depuis), avec qui les a faites (12/12, créateur : « je veux voir
    la feuille de route déjà en évolution »)."""
    n = {e: sum(1 for t in taches if t.get("etat") == e) for e in ETATS}
    court = lambda t: {k: t.get(k) for k in ("id", "titre", "priorite", "etat", "qui")}
    quand = lambda t: str(t.get("maj") or t.get("fait_le") or t.get("depuis") or "")
    suite = sorted((t for t in taches if t.get("etat") in ("en-cours", "a-faire")), key=_cle)[:5]
    j = aujourd_hui or dt.date.today()
    limite = (j - dt.timedelta(days=14)).isoformat()
    return {"nombres": n,
            "fait_14j": sum(1 for t in taches if t.get("etat") == "fait" and str(t.get("fait_le") or "") >= limite),
            "suite": [court(t) for t in suite],
            "en_cours": [court(t) for t in sorted((t for t in taches if t.get("etat") == "en-cours"), key=_cle)][:8],
            "idees": [dict(court(t), source=str(t.get("source") or "")) for t in
                      sorted((t for t in taches if t.get("etat") == "idee"), key=quand, reverse=True)[:4]],
            "evolutions": [dict(court(t), quand=quand(t), par=str(t.get("par") or "")) for t in
                           sorted(taches, key=quand, reverse=True)[:6]]}


def rendre():
    """Refait TABLEAU.md et passerelle-chat/file.md, garde les fusions par union ; rend (tâches, erreurs).
    Appelé par `python -m squabot route` et par le relais."""
    try:                                   # un ancien écrivain a recréé taches.yaml : on le range, tâche par tâche
        if (dossier() / "taches.yaml").exists(): decouper()
    except ValueError as e: print("taches.yaml gardé :", e)
    try:                                   # 12/12 (leçon niche-change-tout) : un changement de niche est noté au tour suivant
        from . import niche
        niche.suivre(); niche.audit()
        for d in niche.vers_chat(): print(f"  niche : réglages à revoir, demande ouverte pour Chat : {d}", flush=True)
    except Exception as e: print("niche :", str(e)[:150])
    taches, erreurs = lire()
    if dossier().exists(): (dossier() / "TABLEAU.md").write_text(tableau(taches, erreurs) + "\n")
    if (config.RACINE / "passerelle-chat").exists():
        for nom, fichier in importer_sonnette(): print(f"Chat a écrit sur la branche de la sonnette : {nom}/{fichier} recopié sur main")
        for nom, fichier, raison in relancer(): print(f"relance automatique de Chat : {nom}/{fichier} ({raison})")
        try:                               # 12/12 (créateur) : une erreur qui revient malgré la correction part chez Chat
            from . import lecons           # avant le Doc, pour qu'elle y soit postée au même tour (leçon recidive-vers-chat)
            for nom in lecons.vers_chat(): print(f"erreur qui revient malgré la correction : demande à Chat {numero(nom)} ouverte")
        except Exception as e:
            print(f"erreurs qui reviennent → Chat : {type(e).__name__}")
        # 12/12 (créateur : « Chat est meilleur avec Drive et Docs ») : les demandes passent par le Doc « Passerelle Chat »,
        # ses réponses reviennent en reponse*.md (leçon chat-par-doc). Journal public : des numéros, jamais de texte.
        try:
            from . import doc_chat
            postees, recopiees, retires = doc_chat.synchroniser()
            if postees or recopiees or retires:
                print(f"passerelle Chat (Doc) : {len(postees)} postée(s) {[numero(n) for n in postees]}, "
                      f"{len(recopiees)} réponse(s) recopiée(s) {[numero(n) for n, _ in recopiees]}, {retires} bloc(s) retiré(s)")
            for nom, fichier, raison in relancer():      # une réponse recopiée du Doc est jugée tout de suite
                print(f"relance automatique de Chat : {nom}/{fichier} ({raison})")
            diag = doc_chat.diagnostic()
            if diag.startswith("⚠"): print("passerelle Chat : alerte — " + diag.split(". ")[0].lstrip("⚠ "))
        except Exception as e:
            print(f"passerelle Chat (Doc) indisponible : {type(e).__name__}")
        file_chat()
    if (config.RACINE / ".git").exists(): proteger()
    return taches, erreurs
