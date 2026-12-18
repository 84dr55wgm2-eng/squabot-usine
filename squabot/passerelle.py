"""Passerelle Gemini (08/12, créateur) : le bot écrit et lit un Google Doc « Passerelle » partagé avec le robot
`pont` (compte de service Google Cloud, clé dans le secret GOOGLE_PONT_JSON). Le robot ne voit QUE ce que le créateur
lui partage (le dossier Passerelle) ; jamais le compte Google du créateur. Gemini (chat du téléphone) lit le Doc,
répond dedans, et le bot relit ses réponses."""
import datetime, json, os, re, time
from pathlib import Path
from zoneinfo import ZoneInfo

PORTEES = ["https://www.googleapis.com/auth/drive", "https://www.googleapis.com/auth/documents"]


def _court(x, n=150):
    """Message d'erreur pour un journal d'atelier PUBLIC : sans adresse (13/12 : une erreur de requête affichait l'adresse
    du Doc, donc son identifiant ; un lien de Doc ou de fichier Drive n'y figure jamais)."""
    if isinstance(x, BaseException): return type(x).__name__[:n]
    return re.sub(r"https?://\S+", "[adresse]", str(x))[:n]


def _session():
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession
    info = json.loads(os.environ["GOOGLE_PONT_JSON"])
    return AuthorizedSession(service_account.Credentials.from_service_account_info(info, scopes=PORTEES))


def doc_id(s=None):
    s = s or _session()
    r = s.get("https://www.googleapis.com/drive/v3/files", params={
        "q": "name = 'Passerelle' and mimeType = 'application/vnd.google-apps.document' and trashed = false",
        "fields": "files(id,name)", "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"})
    r.raise_for_status(); f = r.json().get("files") or []
    if not f: raise SystemExit("Doc « Passerelle » introuvable : le dossier est-il partagé avec le robot pont ?")
    return f[0]["id"]


def lire(s=None):
    """Texte du Doc « Passerelle », suivi du Doc privé « Réponses Gemini » où écrit le flux Studio (voir doc_reponses) :
    pour le reste du bot rien ne change, les réponses du flux arrivaient déjà en bas du Doc."""
    s = s or _session(); d = s.get(f"https://docs.googleapis.com/v1/documents/{doc_id(s)}").json()
    t = "".join(e["textRun"]["content"] for b in d.get("body", {}).get("content", [])
                for e in (b.get("paragraph") or {}).get("elements", []) if "textRun" in e)
    st = attribuer(reponses_studio())
    return t + ("\n" + st if st.strip() else "")


# 13/12 (premier lot du flux Studio : 4 demandes de script, 4 réponses en une minute, dont 2 SANS la clé « id » — un
# script et un refus — que personne ne savait ranger : leurs créneaux restaient « en attente » jusqu'à expirer). Une
# réponse du flux sans identifiant est rattachée à SA demande : d'abord par les liens de clips qu'elle cite (ceux de la
# matière envoyée), puis, pour un refus sans lien, par élimination parmi les demandes parties au formulaire juste avant.
# Une réponse qu'on ne peut pas encore rattacher est gardée de côté (6 h) et réessayée quand les autres réponses arrivent.
SANS_ID = lambda: ATTENTE() / "_sans_id.json"
_ATTRIB = {}
# 13/12 (8 scripts de Gemini perdus entre 02 h 20 et 03 h 20 UTC) : une demande retirée (créneau passé, pourvu entre-temps,
# délai dépassé) était effacée ; la réponse de Gemini arrivait ensuite pour une demande disparue et partait à la poubelle.
# Elle est désormais rangée 24 h dans _orphelines ; son script est alors rangé au prochain créneau libre de la chaîne.
ORPHELINES = lambda: ATTENTE() / "_orphelines"


def retirer(f, raison):
    """Retire une demande en attente sans la perdre (voir ORPHELINES)."""
    try:
        a = json.loads(f.read_text())
        a["retiree"] = {"le": datetime.datetime.now(datetime.timezone.utc).isoformat(), "raison": raison}
        o = ORPHELINES(); o.mkdir(parents=True, exist_ok=True)
        (o / f.name).write_text(json.dumps(a, ensure_ascii=False, default=str))
    except Exception: pass
    try: f.unlink()
    except FileNotFoundError: pass


def demande(rid):
    """→ (fichier, orpheline) de la demande `rid` : en attente, sinon retirée depuis moins de 24 h, sinon (None, False)."""
    if not rid: return None, False
    f = ATTENTE() / f"{rid}.json"
    if f.exists(): return f, False
    o = ORPHELINES() / f"{rid}.json"
    return (o, True) if o.exists() else (None, False)


def garder_de_cote(lignes, maintenant=None):
    """13/12 : Gemini répond par le formulaire en 1 à 2 min, souvent AVANT que le rédacteur ait poussé sa demande dans le
    dépôt ; la passerelle ne trouvait pas la demande, sautait le script, puis l'effaçait du Doc au ménage. Toute réponse
    nommée de script qui quitte un Doc sans avoir été rangée est gardée 6 h de côté (_sans_id.json), relue à chaque passage
    (attribuer) jusqu'à ce que sa demande arrive. → nombre de lignes mises de côté."""
    try: garde = json.loads(SANS_ID().read_text())
    except Exception: garde = {}
    deja, n = consommes(), 0
    q = (maintenant or datetime.datetime.now(datetime.timezone.utc)).isoformat()
    for l in lignes:
        l = (l or "").strip(); x = normaliser(l)
        m = re.search(r'"id"\s*:\s*"([\w.-]+)"', x)
        if not (x.startswith("[GEMINI-SCRIPT]") and m) or empreinte(x) in deja or l in garde: continue
        garde[l] = q; n += 1
    if n:
        SANS_ID().parent.mkdir(parents=True, exist_ok=True)
        SANS_ID().write_text(json.dumps(garde, ensure_ascii=False, indent=0) + "\n")
        print(f"  {n} script(s) nommé(s) pas encore rangé(s) : gardé(s) de côté avant le ménage du Doc", flush=True)
    return n
URL_REP = re.compile(r"https?://[^\s\"'<>)\]]+")


def _cles_urls(texte):
    from .redacteur import _cle
    return {_cle(u) for u in URL_REP.findall(texte or "")}


def _json_rep(l):
    """→ (préfixe, dict) pour une ligne « [GEMINI…] {json} » de script ou de refus, sinon None."""
    m = re.match(r"^(\[GEMINI(?:-SCRIPT)?\])\s*(\{.*\})\s*$", l.strip())
    if not m: return None
    try: v = json.loads(m.group(2))
    except Exception:
        try:
            from .redacteur import extraire_json
            v = extraire_json(m.group(2))
        except Exception: return None
    if not isinstance(v, dict) or not (v.get("refus") or v.get("script") or v.get("plans")): return None
    return m.group(1), v


def _ligne_avec_id(v, rid):
    if v.get("refus") and not (v.get("script") or v.get("plans")):
        return f"[GEMINI] REFUS id={rid} : {' '.join(str(v['refus']).split())[:200]}"
    return "[GEMINI-SCRIPT] " + json.dumps({"id": rid, **{k: x for k, x in v.items() if k != "id"}}, ensure_ascii=False)


# 13/12 (flux Studio : Gemini a écrit « [GEMINI-SCRIPT] id=wtfclub-2026-12-14-1000 {json} », l'identifiant AVANT le JSON
# et pas dedans : le lecteur n'y voyait aucun id, sautait la ligne, puis le ménage du Doc privé l'effaçait ; 4 scripts prêts
# (Perrot, Cubarsí, Genesio, Justice) ne sont jamais arrivés au stock). Toute ligne « [GEMINI…] id=X {json} » (aussi
# « id: X : », « (id=X) », « pour X », ou l'identifiant seul) est remise dans la forme connue avant tout le reste.
ID_AVANT = re.compile(r"^(\[GEMINI(?:-SCRIPT)?\])\s*[(\[]?\s*(?:(?:id|pour|cr[ée]neau)\s*[=:]?\s*([\w.-]+)"
                      r"|([a-z0-9]+-\d{4}-\d{2}-\d{2}-\d{4}))\s*[)\]]?\s*[:\-–—]?\s*(\{.*\})\s*$", re.I)


def normaliser(l):
    """→ la ligne « [GEMINI-SCRIPT] {"id": X, …} » (ou « [GEMINI] REFUS id=X : … ») si l'identifiant était écrit avant le
    JSON, sans les clôtures ``` éventuelles ; toute autre ligne revient telle quelle (deux identifiants différents : on ne
    devine pas)."""
    t = re.sub(r"`{3}(?:json)?", " ", (l or "").strip()).strip()
    m = ID_AVANT.match(t)
    if not m: return l
    rid = m.group(2) or m.group(3)
    j = _json_rep(m.group(1) + " " + m.group(4))
    if not j or (j[1].get("id") and str(j[1]["id"]) != rid): return l
    return _ligne_avec_id(j[1], rid)


def _quand(x):
    try: return datetime.datetime.fromisoformat(str(x))
    except Exception: return None


def attribuer(texte, maintenant=None):
    """Texte du Doc privé du flux Studio, avec chaque réponse sans identifiant rattachée à sa demande (voir plus haut),
    et chaque refus en JSON (« {"id": X, "refus": …} ») réécrit « [GEMINI] REFUS id=X : … » pour refus()."""
    maint = maintenant or datetime.datetime.now(datetime.timezone.utc)
    try: garde = json.loads(SANS_ID().read_text())
    except Exception: garde = {}
    garde = {l: q for l, q in garde.items() if (_quand(q) or maint) > maint - datetime.timedelta(hours=6)}
    lignes = [l.strip() for l in (texte or "").splitlines()]
    a_voir = list(dict.fromkeys([l for l in lignes if l] + list(garde)))
    dem = {}
    for f in ((list(ATTENTE().glob("*.json")) if ATTENTE().is_dir() else [])          # 13/12 : puis les demandes retirées
              + (list(ORPHELINES().glob("*.json")) if ORPHELINES().is_dir() else [])):  # (leur réponse est relogée)
        if f.name.startswith("_") or f.stem in dem: continue
        try: dem[f.stem] = json.loads(f.read_text())
        except Exception: pass
    pris = set(re.findall(r'"id"\s*:\s*"([\w.-]+)"', "\n".join(a_voir))) | set(re.findall(r"\bid=([\w.-]+)", "\n".join(a_voir)))
    for x in _ATTRIB.values():                 # déjà rattachées dans ce passage
        m = re.search(r'id=([\w.-]+)|"id": "([\w.-]+)"', x)
        if m: pris.add(m.group(1) or m.group(2))
    reste = []
    for l in a_voir:
        if l in _ATTRIB: continue
        n = normaliser(l)
        if n != l:
            _ATTRIB[l] = n; print("  réponse du flux avec l'identifiant avant le JSON : remise en forme", flush=True); continue
        j = _json_rep(l)
        if not j: continue
        pre, v = j
        if v.get("id"):
            if v.get("refus") and not (v.get("script") or v.get("plans")): _ATTRIB[l] = _ligne_avec_id(v, v["id"])
            continue
        cles = _cles_urls(json.dumps(v, ensure_ascii=False))
        trouve = None
        for groupe in ([k for k, a in dem.items() if a.get("formulaire")], list(dem)):     # parties au formulaire d'abord
            sc = {k: len(cles & _cles_urls(json.dumps(dem[k].get("matiere"), ensure_ascii=False)))
                  for k in groupe if k not in pris} if cles else {}
            sc = {k: n for k, n in sc.items() if n}
            if sc:
                m = max(sc.values()); ks = [k for k, n in sc.items() if n == m]
                if len(ks) == 1: trouve = ks[0]
                break
        if trouve:
            _ATTRIB[l] = _ligne_avec_id(v, trouve); pris.add(trouve)
            print(f"  réponse du flux sans identifiant rattachée à {trouve} (liens des clips)", flush=True)
        else: reste.append((l, v))
    for l, v in reste:                         # refus sans lien : une seule demande du même envoi reste sans réponse
        vu = _quand(garde.get(l)) or maint
        libres = [k for k, a in dem.items() if k not in pris and _quand(a.get("formulaire"))
                  and vu - datetime.timedelta(minutes=15) <= _quand(a["formulaire"]) <= vu]
        if len(libres) == 1 and not _cles_urls(json.dumps(v, ensure_ascii=False)):
            _ATTRIB[l] = _ligne_avec_id(v, libres[0]); pris.add(libres[0])
            print(f"  réponse du flux sans identifiant rattachée à {libres[0]} (seule demande du même envoi sans réponse)", flush=True)
        elif l not in garde:
            garde[l] = maint.isoformat()
            print(f"  réponse du flux sans identifiant, pas encore rattachable ({len(libres)} demande(s) possible(s)) : gardée", flush=True)
    # 13/12 : une réponse gardée de côté puis rattachée n'est plus dans aucun Doc ; si son rangement échouait dans ce passage,
    # elle était perdue. Un script rattaché reste gardé tant que sa demande attend et qu'il n'a pas été rangé.
    # (garder_de_cote) une réponse nommée qui attend sa demande y reste aussi : gardée jusqu'à son rangement (6 h au plus).
    deja = consommes()
    def encore(l):
        x = _ATTRIB.get(l) or normaliser(l)
        m = re.search(r'"id"\s*:\s*"([\w.-]+)"', x)
        if l not in _ATTRIB and not m: return True                    # pas encore rattachable
        return bool(m) and x.startswith("[GEMINI-SCRIPT]") and empreinte(x) not in deja
    garde = {l: q for l, q in garde.items() if encore(l)}
    try:
        if garde or SANS_ID().exists(): SANS_ID().write_text(json.dumps(garde, ensure_ascii=False, indent=0) + "\n")
    except Exception: pass
    sortie = [_ATTRIB.get(l.strip(), l) for l in (texte or "").splitlines()]
    sortie += [_ATTRIB.get(l) or normaliser(l) for l in a_voir if l not in lignes       # gardées de côté : rattachées
               and (l in _ATTRIB or re.search(r'"id"\s*:\s*"', normaliser(l)))]            # maintenant, ou déjà nommées
    return "\n".join(sortie)


def cles_en_attente():
    """13/12 : clés des clips des demandes d'écriture parties chez Gemini et pas encore rendues (le même clip GTA avait été
    demandé pour 07:00 puis 15:00) : le rédacteur les compte comme déjà pris."""
    from .redacteur import _cle
    out = set()
    for f in (ATTENTE().glob("*.json") if ATTENTE().is_dir() else []):
        if f.name.startswith("_"): continue
        try: a = json.loads(f.read_text())
        except Exception: continue
        m = a.get("matiere") if isinstance(a.get("matiere"), dict) else {}
        out |= {_cle(c["url"]) for c in m.get("clips") or [] if isinstance(c, dict) and c.get("url")}
    return out


# 13/12 (créateur : « Studio me demande mon approbation à chaque fois, alors que l'interrupteur est éteint ») : le Doc
# « Passerelle » est partagé avec le robot pont, un compte extérieur ; Studio exige alors l'accord du créateur à chaque
# ajout, quel que soit le réglage de l'étape. Le flux écrit donc dans un Doc PRIVÉ, « Réponses Gemini », créé par le bot
# dans le Drive du créateur (accès drive.file : le bot ne voit que ses propres fichiers) et partagé avec personne.
STUDIO_NOM = "Réponses Gemini"
_STUDIO = {}


def _jeton_createur():
    import time
    if time.time() < _STUDIO.get("jeton_fin", 0): return _STUDIO["jeton"]
    _STUDIO["jeton"] = _jeton_drive(); _STUDIO["jeton_fin"] = time.time() + 40 * 60
    return _STUDIO["jeton"]


def doc_reponses(creer=True):
    """→ identifiant du Doc privé « Réponses Gemini » (créé s'il manque, quand `creer` et le Drive du créateur est branché),
    ou None. L'identifiant vit dans l'état privé de la passerelle, jamais dans un journal."""
    i = _etat().get("reponses_id")
    if i or not creer or not os.environ.get("GOOGLE_CLIENT_ID"): return i
    import requests
    r = requests.post("https://www.googleapis.com/drive/v3/files?fields=id",
                      headers={"Authorization": f"Bearer {_jeton_createur()}"},
                      json={"name": STUDIO_NOM, "mimeType": "application/vnd.google-apps.document"}, timeout=30)
    r.raise_for_status()
    e = _etat(); e["reponses_id"] = r.json()["id"]; e.pop("studio_absent", None); _sauver_etat(e)
    print("Doc privé des réponses Studio créé dans le Drive du créateur (à choisir à l'étape 3 du flux)", flush=True)
    return e["reponses_id"]


def _lire_studio(i):
    """Le Doc privé → {"txt", "paras": [(début, fin, texte)], "rev"} par l'API Docs ; si elle est fermée pour la connexion
    du créateur, {"txt", "version"} par un export Drive. {"absent": True} s'il a été supprimé."""
    import requests
    a = {"Authorization": f"Bearer {_jeton_createur()}"}
    r = requests.get(f"https://docs.googleapis.com/v1/documents/{i}", headers=a, timeout=30)
    if r.status_code == 200:
        paras = []
        for b in r.json().get("body", {}).get("content", []):
            if "paragraph" in b:
                t = "".join(x["textRun"]["content"] for x in b["paragraph"].get("elements", []) if "textRun" in x)
                paras.append((b["startIndex"], b["endIndex"], t))
        return {"txt": "".join(t for _, _, t in paras), "paras": paras, "rev": r.json().get("revisionId")}
    v = requests.get(f"https://www.googleapis.com/drive/v3/files/{i}", params={"fields": "version,trashed"}, headers=a,
                     timeout=30)
    if v.status_code == 404 or (v.ok and v.json().get("trashed")): return {"absent": True, "txt": ""}
    v.raise_for_status()
    x = requests.get(f"https://www.googleapis.com/drive/v3/files/{i}/export", params={"mimeType": "text/plain"},
                     headers=a, timeout=30)
    x.raise_for_status()
    return {"txt": x.content.decode("utf-8-sig"), "version": v.json().get("version")}


def lire_studio_frais():
    """Relit le Doc privé maintenant → sa lecture, ou None (pas encore créé, Drive pas branché, illisible)."""
    import time
    i = doc_reponses(creer=False)
    if not i or not os.environ.get("GOOGLE_CLIENT_ID"): return None
    try: lu = _lire_studio(i)
    except Exception as ex:
        print("  réponses Studio illisibles :", _court(ex, 120), flush=True); return None
    if lu.get("absent"):          # le créateur l'a supprimé : recréé au prochain passage, à rechoisir à l'étape 3
        e = _etat(); e.pop("reponses_id", None); e["studio_absent"] = True; _sauver_etat(e)
        print("  Doc privé des réponses Studio supprimé : recréé au prochain passage (à rechoisir à l'étape 3)", flush=True)
        return None
    _STUDIO.update(t=time.time(), lu=lu)
    return lu


def reponses_studio():
    """Texte du Doc privé (vide s'il n'existe pas), relu au plus toutes les 50 s (la veille relit chaque minute)."""
    import time
    if time.time() - _STUDIO.get("t", 0) < 50: return (_STUDIO.get("lu") or {}).get("txt", "") + _STUDIO.get("suite", "")
    lu = lire_studio_frais()
    _STUDIO["suite"] = "".join("\n" + l for l in scripts_suite())        # 18/12 : Doc « Suite », lecture seule
    return (lu or {}).get("txt", "") + _STUDIO["suite"]


def alleger_studio(lu):
    """Après la récolte : retire du Doc privé ce qui était lu au début du passage. Reste seulement un script dont la demande
    attend encore (comme dans le Doc « Passerelle »). Studio n'écrit qu'à la fin : le début du Doc relu maintenant est le
    même. L'effacement est gardé par la révision (API Docs) ou par la version (repli Drive) : si Studio écrit pendant ce
    temps, rien n'est touché et le passage suivant recommence. → nombre de morceaux retirés."""
    if not lu or not lu.get("txt", "").strip(): return 0
    i = doc_reponses(creer=False)
    if not i: return 0
    att, deja = ATTENTE(), consommes()
    def garder(t):
        for l in t.splitlines():
            l = normaliser(_ATTRIB.get(l.strip(), l.strip())); sid = re.search(r'"id"\s*:\s*"([\w.-]+)"', l)
            if (l.startswith("[GEMINI-SCRIPT]") and sid and empreinte(l) not in deja and att.is_dir()
                    and (att / f"{sid.group(1)}.json").exists()): return True
        return False
    import requests
    a = {"Authorization": f"Bearer {_jeton_createur()}"}
    frais = _lire_studio(i)
    if frais.get("absent"): return 0
    if lu.get("paras") is not None and frais.get("paras") is not None:
        vieux, n = [t for _, _, t in lu["paras"]], 0
        while n < len(vieux) and n < len(frais["paras"]) and frais["paras"][n][2] == vieux[n]: n += 1
        fin = frais["paras"][-1][1] if frais["paras"] else 0
        reqs, partis = [], []
        for d, f, t in reversed(frais["paras"][:n]):
            if garder(t): continue
            partis.append(t)
            f = f - 1 if f >= fin else f                          # la dernière fin de paragraphe ne se supprime pas
            if f > d: reqs.append({"deleteContentRange": {"range": {"startIndex": d, "endIndex": f}}})
        if not reqs: return 0
        garder_de_cote(partis)
        r = requests.post(f"https://docs.googleapis.com/v1/documents/{i}:batchUpdate", headers=a, timeout=30,
                          json={"requests": reqs, "writeControl": {"requiredRevisionId": frais["rev"]}})
        if r.status_code == 400:
            print("  Doc privé des réponses Studio : effacement remis au passage suivant (il a bougé)", flush=True); return 0
        r.raise_for_status(); _STUDIO.pop("t", None); return len(reqs)
    if not frais.get("txt", "").startswith(lu["txt"]): return 0      # repli Drive : réécrit sans ce qui a été lu
    suite = frais["txt"][len(lu["txt"]):].strip("\n")
    reste = "\n".join([l for l in lu["txt"].splitlines() if garder(l)] + ([suite] if suite.strip() else []))
    if reste.strip() == lu["txt"].strip(): return 0
    garder_de_cote([l for l in lu["txt"].splitlines() if not garder(l)])
    v = requests.get(f"https://www.googleapis.com/drive/v3/files/{i}", params={"fields": "version"}, headers=a, timeout=30)
    if not v.ok or v.json().get("version") != frais.get("version"): return 0
    r = requests.patch(f"https://www.googleapis.com/upload/drive/v3/files/{i}?uploadType=media", timeout=60,
                       headers={**a, "Content-Type": "text/plain; charset=utf-8"}, data=reste.encode())
    r.raise_for_status(); _STUDIO.pop("t", None); return 1


def _gros(texte):
    """09/12 (créateur) : les gros travaux (écrire un script, critiquer une vidéo) sont étiquetés [GROS] : seule la
    tâche Néon du créateur y répond ; les tâches Hydrogène les laissent."""
    return "[GROS] " + texte if texte.startswith(("SCRIPT À ÉCRIRE", "MONTAGE AVANT PUBLICATION")) else texte


def deja_posee(texte, heures=72, maintenant=None):
    """09/12 (créateur : « le bot stocke les messages résolus et apprend : une question similaire n'est pas reposée »).
    Clé = texte sans chiffres ni ponctuation ; une question équivalente posée il y a moins de `heures` h n'est pas reposée
    (la réponse de Gemini est déjà rangée dans gemini_passerelle.md, lue par le rédacteur). Mémoire gardée 7 jours."""
    import hashlib, time
    t = re.sub(r"\W+", " ", re.sub(r"\d+", "#", texte.lower()))[:400]
    cle = hashlib.sha1(t.encode()).hexdigest()[:16]
    f = ATTENTE() / "_memoire.json"
    try: d = json.loads(f.read_text())
    except Exception: d = {}
    now = maintenant if maintenant is not None else time.time()
    if now - d.get(cle, 0) < heures * 3600: return True
    d = {k: v for k, v in d.items() if now - v < 7 * 86400}; d[cle] = now
    f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps(d))
    return False


# 10/12 (créateur : « la clé est saturée, prends le relais de Gemini jusqu'au 10 janvier, en économisant ») : le RELAIS.
# Chaque message du bot est aussi rangé ENTIER dans un fichier du dépôt privé (la boîte) ; un conseiller (Claude, en tâche
# programmée) y répond par fichier, avec les mêmes lignes [GEMINI…] que le chat : tout le reste du bot marche sans changement.
# Pas de Doc à relire (cher), pas de coupe à 7 000 caractères, pas de quota de chat.
BOITE = lambda: __import__("squabot.config", fromlist=["RACINE"]).RACINE / "data" / "analyse" / "passerelle_boite"
REPONSES = lambda: __import__("squabot.config", fromlist=["RACINE"]).RACINE / "data" / "analyse" / "passerelle_reponses.md"


RELAIS_VIVANT_MIN = 180   # un relais qui n'est pas passé depuis 3 h n'existe plus (leçon relais-fantome)


def relais_actif():
    """Un conseiller remplace Gemini dans la boucle (fichier data/analyse/relais.json du dépôt privé : {"qui", "jusqu_au", "vu"}).
    Passé la date, tout redevient comme avant, sans rien toucher. Il faut aussi que le relais soit VIVANT : « vu » (heure UTC
    de son dernier passage, écrite par `python -m squabot relais-vu`) date de moins de 3 h. Sans ça, une tâche de relais
    arrêtée laissait le bot ranger ses demandes dans une boîte que personne ne lisait et attendre 100 min pour rien."""
    try:
        from . import config
        r = json.loads((config.RACINE / "data" / "analyse" / "relais.json").read_text())
        if datetime.date.today().isoformat() > str(r.get("jusqu_au", ""))[:10]: return False
        vu = datetime.datetime.fromisoformat(str(r.get("vu", "")).replace("Z", "+00:00"))
        if vu.tzinfo is None: vu = vu.replace(tzinfo=datetime.timezone.utc)
        return (datetime.datetime.now(datetime.timezone.utc) - vu).total_seconds() / 60 <= RELAIS_VIVANT_MIN
    except Exception: return False


def relais_vu():
    """Le relais signale son passage (à lancer à chaque passage du relais, s'il y en a un)."""
    from . import config
    f = config.RACINE / "data" / "analyse" / "relais.json"
    try: r = json.loads(f.read_text())
    except Exception: r = {}
    r["vu"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="minutes")
    f.write_text(json.dumps(r, ensure_ascii=False) + "\n")
    return r


def minutes_avant(creneau):
    """Minutes restantes avant un créneau « AAAA-MM-JJ HH:MM » (heure de Paris). Illisible → très grand."""
    try:
        c = datetime.datetime.strptime(str(creneau)[:16].replace("T", " "), "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo("Europe/Paris"))
        return (c - datetime.datetime.now(datetime.timezone.utc)).total_seconds() / 60
    except Exception: return 1e9


def _pousser_boite(d):
    """10/12 : la demande ne partait qu'à la FIN du passage du rédacteur (jusqu'à 80 min plus tard) : le relais ne voyait
    rien et le créneau passait. Dans un atelier, la boîte est poussée tout de suite, elle seule. Jamais bloquant."""
    if os.environ.get("GITHUB_ACTIONS") != "true": return False
    import subprocess
    racine = d.parents[2]
    g = lambda *a: subprocess.run(["git", "-C", str(racine), "-c", "user.name=squabot", "-c", "user.email=squabot@users.noreply.github.com",
                                   *a], capture_output=True, text=True, timeout=90)
    try:
        g("add", "-A", "data/analyse/passerelle_boite")
        if g("commit", "-q", "-m", "boîte du relais", "--", "data/analyse/passerelle_boite").returncode: return False
        for _ in range(3):
            if g("push", "-q").returncode == 0: return True
            if g("pull", "-q", "--no-rebase", "--no-edit", "-X", "ours").returncode:
                # 12/12 (leçon enregistrement-sans-conflit) : une fusion ratée laissée en plan bloquait tout le passage
                # (34 min de travail perdues) ; on l'annule : la boîte partira avec l'enregistrement de fin (pousser.sh)
                g("merge", "--abort"); return False
    except Exception as e:
        print("  boîte du relais non poussée :", _court(e, 80), flush=True)
    return False


ID_DEMANDE = re.compile(r"^\d{4}-\d{6}-(.+)$")                      # « 1210-143000-<id> » : horodatage (Ottawa) puis l'identifiant
CRENEAU_ID = re.compile(r"^([a-z0-9]+)-(\d{4}-\d{2}-\d{2})-(\d{2})(\d{2})$")


def _age_h(nom, maintenant=None):
    """Âge en heures d'un fichier de la boîte d'après l'horodatage de son NOM (après un clone, toutes les dates de fichier
    sont celles du clone : le tri « plus de 24 h » sur la date du fichier ne retirait jamais rien)."""
    try:
        maintenant = maintenant or datetime.datetime.now(ZoneInfo("America/Toronto"))
        t = datetime.datetime.strptime(f"{maintenant.year}{nom[:11]}", "%Y%m%d-%H%M%S").replace(tzinfo=ZoneInfo("America/Toronto"))
        if t > maintenant + datetime.timedelta(days=1): t = t.replace(year=t.year - 1)
        return (maintenant - t).total_seconds() / 3600
    except Exception: return 0.0


def purger_boite(vids=None, garder=None):
    """10/12 (relais : 30 demandes dans la boîte pour une douzaine de créneaux, dont des créneaux passés ou déjà pourvus ; le
    relais lit 8 demandes par passage et perdait son temps sur des doublons). Ne restent que les demandes utiles : la plus
    récente par identifiant ; un script dont le créneau n'est pas passé, pas pourvu, et toujours demandé ; un autre message
    de moins de 24 h ; les planches des demandes gardées. Les demandes en attente d'un créneau passé sont retirées aussi.
    → nombre de fichiers retirés."""
    d, n = BOITE(), 0
    if not d.exists(): return 0
    att = ATTENTE()
    def pourvu(cid, creneau):
        nonlocal vids
        if vids is None:
            from . import redacteur
            vids = redacteur.videos()
        from .redacteur import creneau_pris                               # 13/12 : la règle du rédacteur, partout
        return creneau_pris(cid, creneau, vids)
    for f in (att.glob("*.json") if att.exists() else []):                 # demande en attente d'un créneau passé ou déjà pourvu
        c = CRENEAU_ID.match(f.stem)
        if not c: continue
        creneau = f"{c.group(2)} {c.group(3)}:{c.group(4)}"
        if minutes_avant(creneau) < 0: retirer(f, "créneau passé"); n += 1
        elif pourvu(c.group(1), creneau):
            try: partie = json.loads(f.read_text()).get("formulaire")
            except Exception: partie = None
            if not partie: retirer(f, "créneau pourvu"); n += 1           # partie chez Gemini : sa réponse sera relogée
    maint = datetime.datetime.now(datetime.timezone.utc)
    for o in (ORPHELINES().glob("*.json") if ORPHELINES().exists() else []):
        try: q = _quand((json.loads(o.read_text()).get("retiree") or {}).get("le"))
        except Exception: q = None
        if not q or maint - q > datetime.timedelta(hours=24): o.unlink(); n += 1
    par = {}
    for f in sorted(d.glob("*.md")):
        m = ID_DEMANDE.match(f.stem)
        par.setdefault(m.group(1) if m else f.stem, []).append(f)
    gardes = set()
    for rid, l in par.items():
        for f in l[:-1]: f.unlink(); n += 1                                # doublons : seule la plus récente compte
        f, c = l[-1], CRENEAU_ID.match(rid)
        if c:
            creneau = f"{c.group(2)} {c.group(3)}:{c.group(4)}"
            perime = minutes_avant(creneau) < 0 or not (att / f"{rid}.json").exists() or pourvu(c.group(1), creneau)
        else: perime = _age_h(f.name) > 24
        if perime: f.unlink(); n += 1
        else: gardes.add(rid)
    # 12/12 (leçon planche-du-relais-gardee) : la purge passe juste AVANT l'écriture de la nouvelle demande ; ses planches,
    # rangées une seconde plus tôt, étaient prises pour celles d'une demande disparue et effacées : le relais n'en a reçu aucune.
    if garder: gardes.add(garder)
    for j in d.glob("*.jpg"):                                              # planche d'une demande qui n'existe plus
        if re.sub(r"-clip\d+$", "", j.stem) not in gardes: j.unlink(); n += 1
    return n


def en_boite(texte, complet=None):
    """Range le message entier dans la boîte du relais. → nom du fichier. Jamais bloquant."""
    try:
        d = BOITE(); d.mkdir(parents=True, exist_ok=True)
        m0 = re.search(r"id=([\w.-]+)", texte)
        if m0:                                                             # la nouvelle demande remplace l'ancienne du même identifiant
            for vieux in d.glob(f"*-{m0.group(1)}.md"): vieux.unlink()
        try: purger_boite(garder=m0.group(1) if m0 else None)
        except Exception as e: print("  boîte du relais : purge impossible,", _court(e, 80), flush=True)
        h = datetime.datetime.now(ZoneInfo("America/Toronto"))
        m = re.search(r"id=([\w.-]+)", texte)
        nom = h.strftime("%m%d-%H%M%S-") + (m.group(1) if m else re.sub(r"[^a-z0-9]+", "-", texte[:30].lower()).strip("-")) + ".md"
        (d / nom).write_text(f"[BOT {h:%d/%m %H:%M}] {_gros(complet or texte)}\n")
        _pousser_boite(d)
        return nom
    except Exception as e:
        print("  boîte du relais :", _court(e, 100), flush=True); return None


def reponses_relais():
    """Les lignes de réponse écrites par le relais dans le dépôt privé (mêmes formats que le chat Gemini)."""
    try: return REPONSES().read_text()
    except Exception: return ""


_FORMULAIRE = {}


def _formulaire():
    """12/12 (créateur, Workspace Studio) : le formulaire Google « Squabot » du créateur réveille Gemini tout de suite
    (flux Studio : réponse au formulaire → « Demander à Gemini » → texte ajouté au Doc « Passerelle »). Son lien est un
    secret (FORMULAIRE_GEMINI) : il n'est JAMAIS écrit dans les journaux (dépôt public). → (adresse d'envoi, champ) ou None."""
    if "f" in _FORMULAIRE: return _FORMULAIRE["f"]
    _FORMULAIRE["f"] = None
    lien = os.environ.get("FORMULAIRE_GEMINI", "").strip()
    if not lien: return None
    import requests
    if "forms.gle/" in lien:                 # lien court (bouton « Envoyer » du téléphone) : on suit la redirection
        try: lien = requests.get(lien, timeout=30).url
        except Exception as e:
            print("  formulaire Gemini injoignable :", type(e).__name__, flush=True); return None
    # 13/12 : le lien d'édition « /forms/d/<id>/edit » (celui du Drive) redirige les visiteurs vers le lien public « /e/ »
    if "/forms/d/e/" not in lien and re.search(r"/forms/d/[\w-]{20,}", lien):
        try:
            r0 = requests.get("https://docs.google.com/forms/d/" + re.search(r"/forms/d/([\w-]{20,})", lien).group(1)
                              + "/viewform", timeout=30)
            lien = r0.url
            m0 = re.search(r"/forms/d/e/([\w-]+)/formResponse", r0.text or "")     # page servie sans redirection
            if "/forms/d/e/" not in lien and m0: lien = f"https://docs.google.com/forms/d/e/{m0.group(1)}/viewform"
        except Exception as e:
            print("  formulaire Gemini injoignable :", type(e).__name__, flush=True); return None
    m = re.search(r"/forms/d/e/([\w-]+)", lien)
    if not m:
        print("  formulaire Gemini : le secret n'est pas un lien de formulaire « /forms/d/e/… » (à revoir)", flush=True); return None
    base = f"https://docs.google.com/forms/d/e/{m.group(1)}"
    try: r = requests.get(base + "/viewform", timeout=30)
    except Exception as e:
        print("  formulaire Gemini injoignable :", type(e).__name__, flush=True); return None
    if r.status_code != 200 or "accounts.google.com" in r.url:
        print(f"  formulaire Gemini : refusé ({r.status_code}) ; s'il exige une connexion, désactiver « Limiter à 1 réponse »", flush=True)
        return None
    champ = champ_formulaire(r.text)
    if not champ: print("  formulaire Gemini : question introuvable dans la page", flush=True); return None
    _FORMULAIRE["f"] = (base + "/formResponse", champ)
    return _FORMULAIRE["f"]


def champ_formulaire(page):
    """Nom du champ (« entry.N ») de la première question d'une page de formulaire Google, ou None."""
    d = re.search(r"FB_PUBLIC_LOAD_DATA_\s*=\s*(.*?);\s*</script>", page, re.S)
    if d:
        try:
            for q in json.loads(d.group(1))[1][1] or []:
                if q and len(q) > 4 and q[4]: return f"entry.{q[4][0][0]}"
        except Exception: pass
    m = re.search(r'name="(entry\.\d+)"', page)
    return m.group(1) if m else None


def reveiller_gemini(texte):
    """Envoie la demande ENTIÈRE au formulaire : Studio lance Gemini aussitôt (plus d'attente du prochain passage
    programmé). Jamais bloquant ; aucun lien imprimé. → True si le formulaire a pris la demande."""
    f = _formulaire()
    if not f: return False
    import requests
    try:
        envoye = texte
        r = requests.post(f[0], data={f[1]: texte, "fvv": "1", "pageHistory": "0"}, timeout=60)
        ok = r.status_code == 200 and "accounts.google.com" not in r.url
        # 13/12 : une demande de script fait 60 000 à 90 000 caractères (articles et clips en entier) ; le formulaire
        # répond 413 (trop long), même à 40 000. Elle repart compactée, de plus en plus courte : chaque article et chaque
        # clip raccourcis à parts égales, la tête et la consigne gardées entières (compacter).
        for n in FORMULAIRE_TAILLES:
            if ok or r.status_code not in (400, 413) or len(texte) <= n: continue
            envoye = compacter(texte, n)
            r = requests.post(f[0], data={f[1]: envoye, "fvv": "1", "pageHistory": "0"}, timeout=60)
            ok = r.status_code == 200 and "accounts.google.com" not in r.url
            if ok: print(f"  formulaire : demande compactée à {n} caractères", flush=True)
        print(f"  Gemini réveillé par le formulaire : {'oui' if ok else f'non ({r.status_code})'}", flush=True)
        if ok: _noter_formulaire(envoye)
        return ok
    except Exception as e:
        print("  formulaire Gemini :", type(e).__name__, flush=True); return False


FORMULAIRE_TAILLES = (32000, 24000, 16000, 10000)


def compacter(texte, n):
    """Demande raccourcie à n caractères au plus SANS perdre de partie : la tête (jusqu'à la matière) et la consigne
    générale restent entières ; chaque paragraphe de la matière (sujet, chaque article, chaque clip) est coupé à la même
    longueur, la plus grande qui tienne. Sans repère de matière : chaque paragraphe du texte entier."""
    i, j = texte.find("SUJET ET MATIÈRE DU CRÉNEAU"), texte.find("CONSIGNE GÉNÉRALE")
    if i < 0 or j < i: i, j = 0, len(texte)
    tete, matiere, fin = texte[:i], texte[i:j], texte[j:]
    note = "\n(matière raccourcie par le bot : chaque article et chaque clip coupés au même nombre de caractères)\n\n"
    place = n - len(tete) - len(fin) - len(note)
    if place < 2000:                                      # consigne trop longue pour la place : elle est coupée aussi
        fin = fin[:max(0, n - len(tete) - len(note) - 2000)]; place = 2000
    blocs = matiere.split("\n\n")
    if len(matiere) <= place: return tete + matiere + fin
    bas, haut = 0, max(len(b) for b in blocs)
    while bas < haut:                                     # la plus grande coupe c telle que tout tienne
        c = (bas + haut + 1) // 2
        if sum(min(len(b), c + 1) for b in blocs) + 2 * len(blocs) <= place: bas = c
        else: haut = c - 1
    court = "\n\n".join(b if len(b) <= bas else b[:bas].rstrip() + "…" for b in blocs)
    return (tete + court + note + fin)[:n]


def _noter_formulaire(texte):
    """13/12 : une demande de script partie au formulaire le note dans sa demande en attente (« formulaire ») : elle ne
    repart pas au passage suivant (relancer_formulaire). Jamais bloquant."""
    m = re.search(r"\A(?:Étiquette : [^\n]*\n\n)?SCRIPT À (?:ÉCRIRE|CORRIGER) id=([\w.-]+)", texte or "")
    if not m: return
    f = ATTENTE() / f"{m.group(1)}.json"
    try:
        d = json.loads(f.read_text())
        d["texte_formulaire"] = texte
        d["formulaire"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        f.write_text(json.dumps(d, ensure_ascii=False, default=str))
    except Exception: pass


def relancer_formulaire(n_max=4):
    """13/12 : 12 demandes de script parties avant le formulaire (le rédacteur n'avait pas encore son secret à 00 h 02
    UTC) attendaient le relais des heures, alors que Gemini répond en 1 min 30 par le formulaire. Chaque demande de
    script encore en attente et jamais partie au formulaire y part UNE fois, son texte entier tiré de la boîte ; au plus
    n_max par passage, de la plus ancienne à la plus récente. → nombre envoyé."""
    if not BOITE().exists() or not _formulaire(): return 0
    n = essais = 0
    for f in sorted(BOITE().glob("*.md")):
        m = ID_DEMANDE.match(f.stem)
        a = ATTENTE() / f"{m.group(1)}.json" if m else None
        if not a or not a.exists(): continue
        try:
            d = json.loads(a.read_text())
            if d.get("formulaire"): continue
            if time.time() - float(d.get("formulaire_refus") or 0) < 7200: continue    # refusée il y a moins de 2 h
        except Exception: continue
        texte = re.sub(r"\A\[BOT [^\]]*\] (\[GROS\] )?", "", f.read_text())
        if not texte.startswith("SCRIPT À ÉCRIRE"): continue
        if n >= n_max or essais >= n_max: break
        essais += 1
        if reveiller_gemini(signer(texte, "")): n += 1
        elif _formulaire() is None: break                            # plus de formulaire : au passage suivant
        else:                                                        # refusée (trop longue, filtre) : elle attend 2 h
            try: d["formulaire_refus"] = time.time(); a.write_text(json.dumps(d, ensure_ascii=False, default=str))
            except Exception: pass
    if n: print(f"  formulaire : {n} demande(s) de script en attente envoyée(s) à Gemini", flush=True)
    return n


def signer(texte, h):
    """13/12 (flux Studio) : la réponse du flux arrive TOUJOURS en bas du Doc, loin de sa question. Elle doit donc nommer sa
    demande : un script ou un contrôle de montage porte déjà son id (JSON, ligne VERDICT) ; les autres messages finissent
    par une ligne « TRAITÉ » à recopier, avec la minute et le premier mot de l'en-tête que le bot écrit dans le Doc."""
    # 13/12 : le Gemini du formulaire ne voit ni la vidéo ni la planche (liens Drive dans le texte) : il jugerait un
    # montage à l'aveugle. Contrôles de montage et audits restent aux tâches Gemini du chat (qui ouvrent le Drive) et au
    # relais. → None : rien ne part au formulaire.
    if texte.startswith(("MONTAGE AVANT PUBLICATION", "AUDIT À VÉRIFIER")): return None
    # script : l'ordre « Réponds sur UNE SEULE ligne… » est déjà dans l'étape 2 (filtre de Studio contre les ordres)
    if texte.startswith("SCRIPT À ÉCRIRE"):
        return re.sub(r"\A(SCRIPT À ÉCRIRE id=[^\n]*)\nRéponds sur UNE SEULE ligne[^\n]*\n", r"\1\n", texte, count=1)
    # 13/12 (test officiel de 20 h 03 bloqué à l'étape 2 : « Un risque de sécurité a été identifié et bloqué. Une variable
    # ou un contenu source comportait du contenu dangereux ») : Studio filtre un texte de formulaire qui donne des ordres à
    # Gemini (« réponds seulement… », « Dernière ligne de ta réponse, exactement… »). Les ordres fixes vivent dans le texte
    # de l'étape 2, écrit par le créateur ; le bot n'envoie que sa demande, précédée d'une étiquette à recopier.
    quand, mot = _cle_message(f"[BOT {h}] {texte}")
    return f"Étiquette : BOT {quand} {mot}\n\n{texte}"


def ecrire(texte, s=None, complet=None, doc=True):
    if texte.startswith("QUESTION") and deja_posee(texte):
        print("  question déjà posée (réponse en mémoire), pas renvoyée", flush=True); return
    # 13/12 : relais éteint → plus de copie dans la boîte (elle s'emplissait de demandes déjà parties à Gemini)
    dans_boite = en_boite(texte, complet) if relais_actif() else None
    if os.environ.get("SQUABOT_SANS_DOC") == "1": return    # relais seul : rien n'est écrit dans le Doc
    h = datetime.datetime.now(ZoneInfo("America/Toronto")).strftime("%d/%m %H:%M")
    pour_formulaire = signer(complet or texte, h)
    if pour_formulaire: reveiller_gemini(pour_formulaire)   # 12/12 : Gemini réveillé tout de suite par le formulaire (flux Studio)
    if not doc: return
    # 12/12 (leçon gemini-chat-ecrit-aussi, créateur : « si t'as besoin de Gemini parle avec lui via sa passerelle ») :
    # pendant le relais, les demandes de script n'allaient plus du tout au chat Gemini (quota gardé « pour regarder les
    # vidéos ») alors que son forfait était à 0 %. Elles vont désormais aux DEUX : le premier qui répond écrit le créneau,
    # l'autre réponse est refusée au rangement (« créneau déjà rempli »).
    try:
        s = s or _session(); i = doc_id(s)
        if len(texte) > 7000: texte = texte[:7000] + "\n(coupé par le bot : 7 000 caractères au maximum par message)"
        fin = s.get(f"https://docs.googleapis.com/v1/documents/{i}").json()["body"]["content"][-1]["endIndex"] - 1
        r = s.post(f"https://docs.googleapis.com/v1/documents/{i}:batchUpdate", json={"requests": [
            {"insertText": {"location": {"index": max(1, fin)}, "text": f"\n[BOT {h}] {_gros(texte)}\n"}}]})
        r.raise_for_status()
    except Exception as e:
        if dans_boite and relais_actif():   # le relais a la demande : un Doc injoignable ne bloque jamais l'écriture
            print(f"  Doc Passerelle injoignable ({type(e).__name__}) : la demande reste au relais", flush=True); return
        raise


def consignes(s=None):
    """Consignes COURTES (v4, ~1 400 car.) tout en haut du Doc, relues à chaque passage de Gemini ; les anciennes
    (v3, longues) sont retirées. Le détail vit dans le Doc « Règles complètes » (regles_completes), lu seulement quand
    un [GROS] attend (créateur, 09/12 : forfait du chat épuisé par des consignes relues pour rien). 12/12 : Gemini n'a
    droit qu'à 10 tâches programmées par compte ; chaque passage traite donc aussi les [GROS] (au plus 3)."""
    import hashlib
    from . import config, niche
    f = config.RACINE / "recettes" / "passerelle.CONSIGNES.txt"
    if not f.exists(): return
    texte = niche.remplir(f.read_text()); h = hashlib.sha1(texte.encode()).hexdigest()
    e = _etat()
    if e.get("consignes_hash") == h: return
    s = s or _session(); i = doc_id(s)
    paras = []
    for b in s.get(f"https://docs.googleapis.com/v1/documents/{i}").json().get("body", {}).get("content", []):
        if "paragraph" in b:
            t = "".join(e["textRun"]["content"] for e in b["paragraph"].get("elements", []) if "textRun" in e)
            paras.append((b["startIndex"], b["endIndex"], t))
    reqs = []
    debut = next((d for d, _, t in paras if "=== CONSIGNES PERMANENTES" in t), None)
    fin = next((e for _, e, t in paras if "FIN DES CONSIGNES" in t), None)
    if debut is not None and fin is not None and fin > debut:
        reqs.append({"deleteContentRange": {"range": {"startIndex": debut, "endIndex": fin}}})
    reqs.append({"insertText": {"location": {"index": 1}, "text": texte}})
    r = s.post(f"https://docs.googleapis.com/v1/documents/{i}:batchUpdate", json={"requests": reqs})
    r.raise_for_status(); print("consignes courtes placées en haut du Doc (remplies depuis les thèmes)", flush=True)
    e = _etat(); e["consignes_hash"] = h; _sauver_etat(e)


def regles_completes():
    """Doc « Règles complètes » (Drive du créateur, créé par le bot via la connexion drive.file) : créé s'il manque,
    mis à jour si la recette change. Hors du dossier nettoyé par nettoyer_drive."""
    import hashlib, requests
    from . import config
    from . import niche
    f = config.RACINE / "recettes" / "passerelle.REGLES.txt"
    if not f.exists(): return
    texte = niche.remplir(f.read_text()); h = hashlib.sha1(texte.encode()).hexdigest()   # 12/12 : chaînes lues dans les thèmes
    e = _etat()
    if e.get("regles_hash") == h: return
    jeton = _jeton_drive(); a = {"Authorization": f"Bearer {jeton}"}
    if e.get("regles_id"):
        r = requests.patch(f"https://www.googleapis.com/upload/drive/v3/files/{e['regles_id']}?uploadType=media",
                           headers={**a, "Content-Type": "text/plain; charset=utf-8"}, data=texte.encode(), timeout=60)
        if r.status_code == 404: e.pop("regles_id", None)
        else: r.raise_for_status()
    if not e.get("regles_id"):
        limite = "squabot-regles"
        corps = (f"--{limite}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
                 + json.dumps({"name": "Règles complètes", "mimeType": "application/vnd.google-apps.document"}, ensure_ascii=False)
                 + f"\r\n--{limite}\r\nContent-Type: text/plain; charset=UTF-8\r\n\r\n{texte}\r\n--{limite}--").encode()
        r = requests.post("https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id",
                          headers={**a, "Content-Type": f"multipart/related; boundary={limite}"}, data=corps, timeout=60)
        r.raise_for_status(); e["regles_id"] = r.json()["id"]
    e["regles_hash"] = h; _sauver_etat(e); print("Doc « Règles complètes » à jour", flush=True)


def perime(entete, heures=12, maintenant=None):
    """09/12 (créateur : « la passerelle est énorme ») : un message [BOT jj/mm hh:mm] (heure d'Ottawa) resté sans réponse
    depuis plus de `heures` h est périmé (les questions de ce matin ne servent plus ce soir) : il sort du Doc."""
    m = re.match(r"\[BOT (\d\d)/(\d\d) (\d\d):(\d\d)\]", entete or "")
    if not m: return False
    now = maintenant or datetime.datetime.now(ZoneInfo("America/Toronto"))
    j, mo, h, mi = (int(x) for x in m.groups())
    try: d = datetime.datetime(now.year, mo, j, h, mi, tzinfo=now.tzinfo)
    except ValueError: return False
    if d > now + datetime.timedelta(days=1): d = d.replace(year=now.year - 1)
    return now - d > datetime.timedelta(hours=heures)


GROS_HEURES = 10      # durée de vie d'un [GROS] sans réponse dans le Doc (voir elaguer)
NON_MOTS = {"BOT", "CLAUDE", "CRÉATEUR", "GROS", "ID", "GEMINI"}


def _cle_message(t):
    """« [BOT 12/12 13:09] [BOT] CURIOSITÉ DU JOUR : … », « BOT 12/12 13:09 CURIOSITÉ DU JOUR » ou « RELANCE 12/12 13:09 »
    → ("12/12 13:09", "CURIOSITÉ") : la minute du message et son premier vrai mot."""
    m = re.search(r"\d\d/\d\d \d\d:\d\d", t or "")
    if not m: return None, ""
    reste = re.sub(r"\[[^\]]*\]", " ", t[:m.start()] + " " + t[m.end():])
    mots = [w.upper() for w in re.findall(r"\w+", reste) if w.upper() not in NON_MOTS]
    return m.group(0), (mots[0] if mots else "")


def traites(lignes):
    """Messages que Gemini déclare finis (« [GEMINI] TRAITÉ id=… »), où que soit la ligne dans le Doc : clés
    (minute, premier mot) et identifiants de script (chaine-aaaa-mm-jj-hhmm)."""
    cles, ids = set(), set()
    for l in lignes:
        m = re.match(r"\[GEMINI\]\s*TRAITÉ\s*id\s*=\s*(.+)", (l or "").strip())
        if not m: continue
        quand, mot = _cle_message(m.group(1))
        if quand: cles.add((quand, mot))
        ids.update(re.findall(r"[a-z0-9]+-\d{4}-\d\d-\d\d-\d{4}", m.group(1)))
    return cles, ids


REP_NOMMEE = re.compile(r"\[GEMINI[^\]]*\]\s*(?:TRAITÉ|VERDICT)\s*id\s*=|\[GEMINI-SCRIPT\]")


def ids_juges(lignes):
    """Vidéos qui ont reçu un verdict (« [GEMINI] VERDICT id=<vidéo> : … »), où que soit la ligne."""
    out = set()
    for l in lignes:
        m = re.match(r"\[GEMINI\]\s*VERDICT\s*id\s*=\s*([\w.-]+)", (l or "").strip())
        if m: out.add(m.group(1))
    return out


def elaguer(s=None):
    """09/12 (créateur : « le bot supprime tout ce qu'il a déjà lu ») : après la récolte, chaque échange terminé — un
    message [BOT]/[CLAUDE]/[CRÉATEUR] suivi d'au moins une ligne [GEMINI…] — est retiré du Doc (déjà rangé dans
    gemini_passerelle.md). Restent : les consignes en haut et les messages qui attendent encore Gemini."""
    s = s or _session(); i = doc_id(s)
    paras = []
    for b in s.get(f"https://docs.googleapis.com/v1/documents/{i}").json().get("body", {}).get("content", []):
        if "paragraph" in b:
            t = "".join(e["textRun"]["content"] for e in b["paragraph"].get("elements", []) if "textRun" in e)
            paras.append([b["startIndex"], b["endIndex"], t.strip()])
    k = next((n + 1 for n, p in enumerate(paras) if "FIN DES CONSIGNES" in p[2]), 0)
    blocs, cour = [], None
    for d, f, t in paras[k:]:
        if t.startswith(("[BOT", "[CLAUDE", "[CRÉATEUR")):
            cour = {"d": d, "f": f, "rep": False, "t": t, "tout": t, "gem": []}; blocs.append(cour)
        elif cour is None:
            cour = {"d": d, "f": f, "rep": t.startswith("[GEMINI") or not t, "tout": "", "gem": []}; blocs.append(cour)
        else:
            cour["f"] = f
            if t.startswith("[GEMINI"): cour["gem"].append((d, f, t))
            elif not cour["gem"]: cour["tout"] += "\n" + t
    # 13/12 (flux Studio du créateur : formulaire → Gemini → « Ajouter à un document ») : la réponse arrive TOUJOURS en bas
    # du Doc, sous la DERNIÈRE demande, pas sous la sienne. Des réponses qui se nomment (TRAITÉ id=, VERDICT id=, script
    # JSON) sont donc rangées par leur nom, jamais par leur place : sinon la dernière demande serait retirée sans réponse.
    # Seules des lignes sans nom, collées sous un message, le ferment (ancienne façon du chat Gemini).
    for b in blocs:
        if b["gem"] and not any(REP_NOMMEE.match(t) for _, _, t in b["gem"]): b["rep"] = True
    # 13/12 (créateur : « pourquoi le Doc est encore long ? ») : ce que le relais a déjà réglé (passerelle_reponses.md)
    # restait dans le Doc jusqu'à sa péremption (10 à 12 h), et Gemini l'aurait refait. Ses lignes comptent comme celles
    # du Doc : TRAITÉ avec la minute de l'en-tête, ou VERDICT pour un contrôle de montage (demandé une seule fois par vidéo).
    relais = reponses_relais().splitlines()
    du_doc = [p[2] for p in paras[k:]] + [l.strip() for l in reponses_studio().splitlines() if l.strip()]   # 13/12 : Doc privé du flux
    att = ATTENTE()
    # 12/12 (passage Gemini de 17 h 51) : son outil n'écrit qu'à la FIN du Doc. Il a répondu aux 4 messages d'un coup,
    # tout en bas, avec une ligne « [GEMINI] TRAITÉ id=BOT 12/12 13:09 CURIOSITÉ… » par message : sans ligne [GEMINI]
    # collée dessous, 3 messages restaient « ouverts » et le passage suivant y aurait répondu une 2e fois. Un message
    # nommé par une ligne TRAITÉ, où qu'elle soit, est fini. Une demande de script ne sort que sur son identifiant, et
    # une clé partagée par deux messages (même minute, même mot) n'en retire aucun : rien d'ouvert ne se perd.
    cles, ids = traites(du_doc + relais)
    verdicts_doc, verdicts_tous = ids_juges(du_doc), ids_juges(du_doc + relais)
    for b in blocs:
        if b["rep"] or not b.get("t"): continue
        nommes = set(re.findall(r"(?<![\w-])id=([\w.-]+)", b["tout"]))
        if not nommes: continue
        if "MONTAGE AVANT PUBLICATION" in b["t"]: b["rep"] = nommes <= verdicts_tous
        elif "SCRIPT À ÉCRIRE" not in b["t"]: b["rep"] = nommes <= verdicts_doc
    if cles or ids:
        vus = [(b, _cle_message(b["t"])) for b in blocs if not b["rep"] and b.get("t")]
        n_cle = {}; n_min = {}
        for _, (q, mot) in vus:
            n_cle[(q, mot)] = n_cle.get((q, mot), 0) + 1; n_min[q] = n_min.get(q, 0) + 1
        for b, (q, mot) in vus:
            sid = re.search(r"SCRIPT À ÉCRIRE id=([\w.-]+)", b["t"])
            if sid: b["rep"] = sid.group(1) in ids
            elif q and (((q, mot) in cles and n_cle[(q, mot)] == 1) or ((q, "") in cles and n_min[q] == 1)):
                b["rep"] = True
    # 12/12 (créateur : tâches « Gros travaux » du chat Gemini à 9 h 45, 14 h 30, 19 h et 23 h 45, heure d'Ottawa) : un
    # [GROS] périmé après 3 h partait avant le passage suivant (jusqu'à 10 h d'écart la nuit) et n'était jamais traité.
    # Il reste GROS_HEURES h ; une demande de script déjà traitée ailleurs (relais, refus : plus de fichier d'attente)
    # sort tout de suite, pour que Gemini ne réécrive pas un créneau déjà rempli.
    for b in blocs:
        if b["rep"]: continue
        t = b.get("t", "")
        m = re.search(r"SCRIPT À ÉCRIRE id=([\w.-]+)", t)
        if m and att.is_dir() and not (att / f"{m.group(1)}.json").exists(): b["rep"] = True
        elif perime(t, GROS_HEURES if "[GROS]" in t else 12): b["rep"] = True
    # 10/12 (créateur : « la passerelle est pleine » : 467 554 car., Gemini n'en lit que 24 000) : le Doc ne dépasse
    # jamais ~16 000 car. de messages en attente ; les plus anciens partent d'abord.
    reste = [b for b in blocs if not b["rep"]]
    taille = sum(b["f"] - b["d"] for b in reste)
    for b in reste:
        if taille <= 16000: break
        b["rep"] = True; taille -= b["f"] - b["d"]
    plages = [(b["d"], b["f"]) for b in blocs if b["rep"]]
    for b in blocs:                 # 13/12 : réponses nommées restées sous une demande encore ouverte (déjà récoltées)
        if b["rep"]: continue
        for d, f, t in b["gem"]:
            t = normaliser(t); sid = re.search(r'"id"\s*:\s*"([\w.-]+)"', t)
            if t.startswith("[GEMINI-SCRIPT]") and sid and att.is_dir() and (att / f"{sid.group(1)}.json").exists(): continue
            plages.append((d, f))
    if not plages: return 0
    try: garder_de_cote([t for b in blocs for d, f, t in b["gem"] if b["rep"] or (d, f) in plages])
    except Exception as ex: print("  réponses à garder de côté :", _court(ex, 100), flush=True)
    fin_doc = paras[-1][1] if paras else 0
    reqs = []
    for d, f in sorted(plages, reverse=True):
        if f >= fin_doc: f -= 1                                  # la dernière fin de paragraphe du Doc ne se supprime pas
        if f > d: reqs.append({"deleteContentRange": {"range": {"startIndex": d, "endIndex": f}}})
    if not reqs: return 0
    r = s.post(f"https://docs.googleapis.com/v1/documents/{i}:batchUpdate", json={"requests": reqs})
    r.raise_for_status(); print(f"  Doc allégé : {len(reqs)} échange(s) terminé(s) retiré(s)", flush=True)
    return len(reqs)


def _historique():
    from . import config
    f = config.RACINE / "data" / "analyse" / "gemini_passerelle.md"
    deja = f.read_text() if f.exists() else "# Réponses de Gemini (chat du créateur) via le Doc Passerelle\n"
    return f, deja


def _archiver(f, deja, lignes):
    if not lignes: return
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(deja.rstrip("\n") + "\n" + "\n".join(lignes) + "\n")


def _tardive(ligne, deja):
    ligne = normaliser(ligne.strip())
    refus = LIGNE_REFUS.match(ligne)
    script = _json_rep(ligne) if ligne.startswith("[GEMINI-SCRIPT]") else None
    rid = refus.group(1) if refus else (script and script[1].get("id"))
    return bool(rid and f"secours-api:{rid}" in deja and not demande(rid)[0])


def recolter():
    """Range les nouvelles lignes [GEMINI…] du Doc dans data/analyse/gemini_passerelle.md (lu par le rédacteur)."""
    try: consignes()
    except Exception as ex: print("  consignes indisponibles", _court(ex), flush=True)
    try: regles_completes()
    except Exception as ex: print("  règles complètes :", _court(ex, 150), flush=True)
    try: doc_reponses()
    except Exception as ex: print("  Doc privé des réponses Studio :", _court(ex, 120), flush=True)
    lu_studio = lire_studio_frais()            # 13/12 : ce qui est lu ici est retiré du Doc privé en fin de récolte
    # 13/12 (leçon refus-avant-script : refus du relais pour la chaîne foot 10 h poussé à 05:52, script de Gemini pour le même
    # créneau rangé à 05:55 ; les scripts étaient lus AVANT les refus, la demande était close et le refus ignoré → fan edit
    # sans fait rangé). Un refus motivé ferme la demande avant qu'un script de la même demande soit rangé.
    try: refus()
    except Exception as e: print("  refus des conseillers :", _court(e, 200), flush=True)
    try: scripts()
    except Exception as e: print("  scripts Gemini :", _court(e, 200), flush=True)
    f, deja = _historique()  # scripts() a pu archiver un secours
    traites = consommes()
    try: doc = lire()
    except Exception as ex: print("  Doc illisible, réponses du relais seules :", _court(ex, 100), flush=True); doc = ""
    du_doc = [l.strip() for l in doc.splitlines() if l.strip().startswith("[GEMINI") and l.strip() not in deja
              and not _tardive(l, traites)]
    nouv = list(dict.fromkeys(du_doc + [l.strip() for l in reponses_relais().splitlines()
                                        if l.strip().startswith("[GEMINI") and l.strip() not in deja]))
    try: gemini_muet(doc, bool(du_doc))
    except Exception as ex: print("  surveillance de Gemini :", _court(ex, 120), flush=True)
    if nouv:
        try:                                        # 09/12 : « Gemini a répondu » est mémorisé (voir chat_disponible)
            e = _etat(); quand = datetime.datetime.now(datetime.timezone.utc).isoformat()
            # 12/12 : seules les lignes du Doc prouvent que GEMINI répond ; celles du relais faisaient croire qu'il était là
            if du_doc: e["gemini_vu"] = quand
            else: e["relais_vu"] = quand
            _sauver_etat(e)
        except Exception: pass
        if du_doc: noter_retour("chat")
        # 12/12 (leçon relance-seulement-montage) : la relance renvoyait à Gemini les réponses du RELAIS (refus de dépôts,
        # « rien à chiffrer »), puis la réponse à la relance, en boucle. Seules ses critiques de montage du Doc comptent.
        try: relancer_si_flou([l for l in du_doc if l in critiques_montage(doc)])
        except Exception as e: print("  relance précision :", _court(e, 150), flush=True)
        _archiver(f, deja, nouv)
    elague = False
    try: elaguer(); elague = True
    except Exception as e: print("  élagage du Doc :", _court(e, 150), flush=True)
    print(f"{len(nouv)} nouvelle(s) réponse(s) de Gemini", flush=True)
    try: verdicts(nouv)
    except Exception as e: print("  verdicts :", _court(e, 200), flush=True)
    try:
        r = repecher_verdicts()
        if r: print(f"  repêchée(s) (jetée(s) à tort par la lecture « grave » de Gemini) : {', '.join(r)}", flush=True)
    except Exception as e: print("  repêchage des verdicts :", _court(e, 200), flush=True)
    try: print(f"  {ranger_releves(nouv)} relevé(s) de montage rangé(s)", flush=True)
    except Exception as e: print("  relevés :", _court(e, 200), flush=True)
    try: ranger_idees(nouv)
    except Exception as e: print("  idées :", _court(e, 200), flush=True)
    if lu_studio and elague:                   # élagage raté : ses lignes TRAITÉ servent encore au passage suivant
        try:
            n = alleger_studio(lu_studio)
            if n: print(f"  Doc privé des réponses Studio : {n} morceau(x) lu(s) retiré(s)", flush=True)
        except Exception as e: print("  Doc privé des réponses Studio :", _court(e, 150), flush=True)
    return nouv


def gemini_muet(doc, a_repondu, heures=12, maintenant=None):
    """12/12 : les 6 tâches Gemini du créateur n'ont rien écrit pendant 24 h sans que personne ne le voie. Une demande
    [BOT] attend dans le Doc depuis plus de 6 h et Gemini n'a rien écrit depuis `heures` h → « gemini_muet » dans l'état
    de la passerelle (lu par le relais et l'appli : le créateur doit vérifier ses tâches). → nombre d'heures de silence ou 0."""
    maintenant = maintenant or datetime.datetime.now(datetime.timezone.utc)
    e = _etat()
    if a_repondu:
        if e.pop("gemini_muet", None): _sauver_etat(e)
        return 0
    try: vu = datetime.datetime.fromisoformat(e.get("gemini_vu") or "2000-01-01T00:00:00+00:00")
    except Exception: vu = datetime.datetime(2000, 1, 1, tzinfo=datetime.timezone.utc)
    silence = (maintenant - vu).total_seconds() / 3600
    attente, bloc_sans_reponse = 0.0, None
    for l in doc.splitlines():
        t = l.strip()
        m = re.match(r"\[BOT (\d\d)/(\d\d) (\d\d):(\d\d)\]", t)
        if m:
            if bloc_sans_reponse: attente = max(attente, bloc_sans_reponse)
            try:
                h = datetime.datetime(maintenant.year, int(m.group(2)), int(m.group(1)), int(m.group(3)), int(m.group(4)),
                                      tzinfo=ZoneInfo("America/Toronto"))
                bloc_sans_reponse = (maintenant - h).total_seconds() / 3600
            except Exception: bloc_sans_reponse = None
        elif t.startswith("[GEMINI") and bloc_sans_reponse is not None: bloc_sans_reponse = None
    if bloc_sans_reponse: attente = max(attente, bloc_sans_reponse)
    if silence >= heures and attente >= 6:
        e["gemini_muet"] = {"depuis_h": round(silence, 1), "demande_la_plus_vieille_h": round(attente, 1),
                            "note": "les tâches programmées Gemini du créateur ne répondent plus : à vérifier dans l'appli Gemini"}
        _sauver_etat(e)
        print(f"  ⚠ Gemini muet depuis {silence:.0f} h (demande en attente depuis {attente:.0f} h) : tâches Gemini à vérifier", flush=True)
        return silence
    if e.pop("gemini_muet", None): _sauver_etat(e)
    return 0


def ranger_releves(nouv):
    """11/12 (créateur : « on prend de l'avance, j'envoie les liens à Gemini et je colle les réponses ») : le chat Gemini
    regarde un Short viral et écrit « [GEMINI-RELEVÉ] identifiant | chaîne | {relevé de montage en JSON sur une ligne} ».
    Chaque relevé rejoint ceux de la bible de montage (data/analyse/montage_viral/<id>.json) → nombre rangé."""
    from . import config
    d = config.RACINE / "data" / "analyse" / "montage_viral"; n = 0
    for l in nouv:
        if not l.startswith("[GEMINI-RELEV"): continue
        try:
            yid, compte, brut = [x.strip() for x in l.split("]", 1)[1].split("|", 2)]
            yid = re.sub(r"[^A-Za-z0-9_-]", "", yid.split("/")[-1].split("?")[0])[:20]
            r = json.loads(brut[brut.find("{"): brut.rfind("}") + 1])
            if not yid or not isinstance(r.get("coupes"), list): continue
            r.update(compte=compte.lower(), modele="chat-gemini"); r.setdefault("transitions", [])
            # un relevé presque sans coupe sur une longue vidéo n'a pas été vraiment regardé : gardé, mais hors mesures
            if (r.get("duree") or 0) >= 30 and len(r["coupes"]) * 60 / r["duree"] < 2: r["douteux"] = True
            # 11/12 : le chat Gemini a écrit 39 relevés puis reconnu n'avoir pu OUVRIR aucun Short. Sans preuve de visionnage
            # (3 textes ou paroles exacts, minutés), un relevé du chat est gardé mais ne compte dans aucune mesure.
            pr = r.get("preuve")
            if not (isinstance(pr, list) and len([x for x in pr if isinstance(x, dict) and str(x.get("texte") or "").strip()]) >= 3): r["douteux"] = True
            d.mkdir(parents=True, exist_ok=True); (d / f"{yid}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1)); n += 1
        except Exception as e: print("  relevé illisible :", _court(e, 100), flush=True)
    return n


# 13/12 (référentiel § 7, mission M1-14) : une technique étudiée par Gemini devient une fiche de savoir-faire, lue par le
# réalisateur. Ligne « [GEMINI-FICHE] effet visé | contexte | à éviter si | comment | combinaisons | exemple ».
DOMAINES_FICHE = (("son", r"\bson\b|bruitage|musique|whoosh|impact sonore|mixage|j-cut|l-cut"),
                  ("voix", r"\bvoix\b|diction|intonation|débit"),
                  ("typographie", r"typo|police|lettrage|sous-titre|texte à l'écran"),
                  ("motion", r"motion|animation|gsap|cinétique|compteur|flèche"),
                  ("cadrage", r"cadr|recadr|zoom|plan serré|gros plan|plan large"),
                  ("montage", r"coupe|montage|rythme|transition|raccord|ellipse"),
                  ("ecriture", r"accroche|script|narration|récit|chute|question"),
                  ("direction-artistique", r"couleur|étalonnage|direction artistique|ambiance|lumière"))


def ranger_fiche(ligne, racine=None, quand=None):
    """[GEMINI-FICHE] → savoir-faire/<domaine>/<id>.yaml (confiance « hypothese » : rien n'est prouvé avant un essai).
    Renvoie le chemin écrit, ou None si la ligne est incomplète (moins de 4 champs)."""
    import datetime as dt
    from . import config
    champs = [x.strip() for x in ligne.split("]", 1)[1].split("|")]
    if len(champs) < 4 or not champs[0]: return None
    champs += [""] * (6 - len(champs))
    effet, contexte, eviter, comment, combis, exemple = champs[:6]
    # le domaine se lit sur la technique (effet, contexte, comment), pas sur ses combinaisons (un whoosh n'en fait pas du son)
    # d'abord le nom de la technique, puis son contexte et son mode d'emploi, enfin toute la ligne
    domaine = next((d for t in (effet, " ".join((effet, contexte, comment)), " ".join(champs))
                    for d, m in DOMAINES_FICHE if re.search(m, t.lower())), "a-classer")
    ident = re.sub(r"[^a-z0-9]+", "-", _norm(effet))[:60].strip("-") or "fiche"
    quand = quand or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M")
    d = Path(racine or config.RACINE) / "savoir-faire" / domaine; d.mkdir(parents=True, exist_ok=True)
    f, k = d / f"{ident}.yaml", 2
    while f.exists(): f, k = d / f"{ident}-{k}.yaml", k + 1
    fiche = {"id": f.stem, "domaine": domaine, "nom": effet[:120], "effet_recherche": effet, "contexte": contexte,
             "eviter_si": eviter, "outils_techniques": [x.strip() for x in comment.split(";") if x.strip()],
             "combinaisons": [x.strip() for x in combis.split(";") if x.strip()],
             "exemples_reels": [{"ce_quon_voit": exemple, "liens": re.findall(r"https?://\S+", exemple)}] if exemple else [],
             "essais": [], "limites_exceptions": "", "confiance": "hypothese", "par": "gemini", "maj": quand}
    import yaml
    f.write_text(yaml.safe_dump(fiche, allow_unicode=True, sort_keys=False, width=200))
    return f


def ranger_idees(nouv):
    """09/12 : les veilles de Gemini (sport, insolite, streamers, bouffe) écrivent « [GEMINI-IDÉE] chaîne | moment |
    date | sources | lien ». Rangées avec l'heure de récolte dans gemini_idees.jsonl, lues par l'actu express."""
    import datetime as dt
    from . import config
    f = config.RACINE / "data" / "analyse" / "gemini_idees.jsonl"
    with f.open("a") as o:
        for l in nouv:
            if l.startswith("[GEMINI-EFFET]"):           # 09/12 : effet codé par Gemini (HTML/GSAP sur une ligne)
                nom, _, code = l.split("]", 1)[1].partition("|")
                (config.RACINE / "data" / "analyse" / "gemini_effets.jsonl").open("a").write(json.dumps(
                    {"le": dt.datetime.now(dt.timezone.utc).isoformat(), "nom": nom.strip()[:80], "html": code.strip()},
                    ensure_ascii=False) + "\n")
                continue
            if l.startswith("[GEMINI-FICHE]"):
                try: print("  fiche de savoir-faire rangée :", ranger_fiche(l), flush=True)
                except Exception as e: print("  fiche illisible :", _court(e, 100), flush=True)
                continue
            if not l.startswith("[GEMINI-ID"): continue
            parts = [x.strip() for x in l.split("]", 1)[1].split("|")]
            if len(parts) < 2: continue
            liens = re.findall(r"https?://\S+", l)
            o.write(json.dumps({"le": dt.datetime.now(dt.timezone.utc).isoformat(), "chaine": parts[0], "moment": parts[1],
                                "liens": liens, "ligne": l[:1000]}, ensure_ascii=False) + "\n")


def idees(nom_chaine, heures=2):
    """Idées de Gemini récoltées depuis moins de `heures` pour une chaîne (nom affiché, ex. « Story2fou »)."""
    import datetime as dt
    from . import config
    f = config.RACINE / "data" / "analyse" / "gemini_idees.jsonl"
    if not f.exists(): return []
    # 11/12 (Story2fou devient Le Onze) : une chaîne renommée garde les idées écrites sous son ancien nom
    noms = {_norm(nom_chaine)}
    for c in config.comptes().values():
        if _norm(c.get("nom", "")) == _norm(nom_chaine): noms |= {_norm(x) for x in c.get("anciens_noms") or []}
    noms.discard("")
    from . import niche                  # 12/12 (leçon niche-change-tout) : pas d'idée donnée pour l'ancienne niche
    cid = next((k for k, c in config.comptes().items() if _norm(c.get("nom", "")) == _norm(nom_chaine)), None)
    lim = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=heures); r = []
    for l in f.read_text().splitlines():
        try: d = json.loads(l)
        except Exception: continue
        if (dt.datetime.fromisoformat(d["le"]) >= lim and any(n in _norm(d["chaine"]) for n in noms)
                and (not cid or niche.valide(cid, d["le"]))): r.append(d)
    return r[::-1]


def _norm(t):
    return re.sub(r"[^a-z0-9]", "", str(t).lower())


def rapport():
    """Message quotidien au conseiller Gemini : nos vidéos des dernières 36 h (lien YouTube à regarder, vues, rétention)."""
    from . import config
    e = _etat(); jour = datetime.date.today().isoformat()
    if e.get("rapport_le") == jour and not os.environ.get("SQUABOT_RAPPORT_FORCE"): return   # une seule fois par jour
    e["rapport_le"] = jour; ETAT().parent.mkdir(parents=True, exist_ok=True); ETAT().write_text(json.dumps(e, ensure_ascii=False))
    try: par = json.loads((config.RACINE / "data" / "analyse" / "palmares.json").read_text())
    except Exception: return
    lignes = []
    for cid, l in par.items():
        for x in sorted(l, key=lambda x: x.get("age_h") or 999):
            if (x.get("age_h") or 999) > 36 or not x.get("youtube_id"): continue
            if len(lignes) >= 6: continue                         # 6 vidéos par jour : chacune est regardée en entier
            lien = ""
            try:
                v = json.loads((config.RACINE / "data" / "videos" / str(x.get("id")) / "video.json").read_text())
                l2 = copie_legere(v, e)
                if l2: lien = f" | À REGARDER ICI (fichier Drive, image + son) : {l2[0]} | planche : {l2[1]}"
            except Exception as ex: print("  rapport, copie Drive :", _court(ex, 100), flush=True)
            if not lien: continue                                 # sans fichier à ouvrir, Gemini répond « non ouverte » : inutile
            lignes.append(f"- {cid} | « {x.get('titre')} »{lien} | YouTube : https://youtube.com/shorts/{x['youtube_id']} | {x.get('vues')} vues en "
                          f"{x.get('age_h')} h ({x.get('verdict')}, ×{x.get('indice')} la médiane de la chaîne)"
                          + (f" | regardée à {round(x['regarde_pct'])} %" if x.get("regarde_pct") else ""))
    if not lignes: return
    ecrire("STATS + MONTAGE : ouvre le FICHIER DRIVE de chacune de ces vidéos (pas le lien YouTube), regarde-la en entier avec le son, "
           "puis réponds selon les consignes [BOT] STATS et [BOT] MONTAGE (critique seconde par seconde, effets précis, 2 règles "
           "par vidéo, lignes [GEMINI-RÈGLE] pour ce qui vaut pour toujours). Ajoute pour chacune une ligne [GEMINI-VOIX] : "
           "note de naturel sur 10, la seconde et le mot où la voix sonne robot, et comment la phrase aurait dû être dite.\n"
           + "\n".join(lignes))
    print(f"rapport envoyé : {len(lignes)} vidéo(s)", flush=True)


def decisions_createur():
    """Décisions du créateur qu'aucune IA extérieure ne renverse (recettes/decisions_createur.yaml, dépôt privé)."""
    from . import config
    import yaml
    try: return (yaml.safe_load((config.RACINE / "recettes" / "decisions_createur.yaml").read_text()) or {}).get("decisions") or []
    except Exception: return []


def contredit_createur(texte, decisions=None):
    """12/12 (leçon decision-createur-prime) : l'identifiant de la décision du créateur que cette règle proposée par une IA
    contredit (ex. « supprimer tout abonne-toi » contre l'appel à l'action voulu sur toutes les chaînes), sinon None."""
    for d in (decisions if decisions is not None else decisions_createur()):
        try:
            if d.get("contredit") and re.search(d["contredit"], texte or "", re.I): return d.get("id") or "?"
        except re.error: continue
    return None


def regles(n=15):
    """Les dernières règles durables données par Gemini (lignes [GEMINI-RÈGLE] seulement : les relevés [GEMINI-RELEVÉ] n'en
    sont pas), pour le rédacteur. Une règle qui contredit une décision du créateur n'arrive jamais (contredit_createur)."""
    from . import config
    f = config.RACINE / "data" / "analyse" / "gemini_passerelle.md"
    if not f.exists(): return []
    ds = decisions_createur()
    rs = [l.split("]", 1)[1].strip() for l in f.read_text().splitlines() if re.match(r"\[GEMINI-R[ÈE]GLE\]", l)]
    return [r for r in rs if not contredit_createur(r, ds)][-n:]


ATTENTE = lambda: __import__("squabot.config", fromlist=["RACINE"]).RACINE / "data" / "analyse" / "passerelle_attente"


def _texte(m):
    c = m.get("content")
    return c if isinstance(c, str) else " ".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")


PASSERELLE_DELAI = 10          # minutes : au-delà, la clé API reprend la main (le chat répond en 1 à 5 min en général)


def attente_ecriture(cid, creneau):
    """None = rien demandé ; « attend » = demande récente sans réponse ; « expiree » = trop vieille (supprimée)."""
    rid = f"{cid}-{creneau.replace(' ', '-').replace(':', '')}"
    f = ATTENTE() / f"{rid}.json"
    if not f.exists(): return None
    a = {}
    try:
        a = json.loads(f.read_text())
        le = datetime.datetime.fromisoformat(a.get("le"))
    except Exception: le = datetime.datetime.fromtimestamp(f.stat().st_mtime, datetime.timezone.utc)
    relais = relais_actif()                       # le relais passe une fois par heure : on lui laisse 100 min, sauf créneau tout proche
    delai = min(100, max(PASSERELLE_DELAI, minutes_avant(creneau) - 45)) if relais else PASSERELLE_DELAI
    depart = _quand(a.get("formulaire"))
    maintenant = datetime.datetime.now(datetime.timezone.utc)
    # Laisser deux passages de récolte après le seuil, même sans relais.
    if depart and maintenant - depart < _delai_secours() + datetime.timedelta(minutes=10): return "attend"
    if maintenant - le < datetime.timedelta(minutes=delai): return "attend"
    retirer(f, "délai dépassé")
    if relais: return "expiree"
    # 09/12 (créateur : « il peut se donner à fond sur l'API et revenir par la passerelle plus tard ») : une demande sans
    # réponse = le chat Gemini est sans doute au bout de son forfait ; on le note pour passer par la clé API 3 h.
    # 13/12 : avec le formulaire, Gemini est relancé à chaque demande ; une absence ne vaut plus 3 à 4 h de coupure mais
    # 30 min, puis une nouvelle demande sert de sonde (s'il répond, il reprend la main).
    if _formulaire():
        noter_sature("chat", (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=30)).isoformat())
    else: noter_sature("chat")
    return "expiree"


QUOTAS = lambda: __import__("squabot.config", fromlist=["RACINE"]).RACINE / "data" / "analyse" / "passerelle_attente" / "_quotas.json"


def _quotas():
    try: return json.loads(QUOTAS().read_text())
    except Exception: return {}


def noter_sature(acces, jusqu_a=None):
    """09/12 (créateur : « prends en note la durée des quotas pour chaque accès, qu'il switch automatiquement ») :
    acces = « chat » (Gemini du créateur via le Doc) ou « api » (clé). Sans heure connue, on prend la durée moyenne
    apprise des saturations passées (3 h au départ)."""
    q = _quotas(); a = q.setdefault(acces, {"durees_min": []})
    maint = datetime.datetime.now(datetime.timezone.utc)
    if a.get("sature_depuis") and not jusqu_a: return
    # Une rafale de demandes expirées ne doit pas repousser la prochaine sonde Studio.
    # Après la fin de cette fenêtre, un nouvel échec peut ouvrir une nouvelle fenêtre.
    if acces == "chat" and jusqu_a and a.get("jusqu_a"):
        try:
            if maint < datetime.datetime.fromisoformat(a["jusqu_a"]): return
        except (TypeError, ValueError): pass
    d = a["durees_min"][-5:]; moy = sum(d) / len(d) if d else 180
    a["sature_depuis"] = maint.isoformat()
    a["jusqu_a"] = jusqu_a or (maint + datetime.timedelta(minutes=moy)).isoformat()
    QUOTAS().parent.mkdir(parents=True, exist_ok=True); QUOTAS().write_text(json.dumps(q, indent=1))
    print(f"  quota {acces} épuisé → autre accès jusqu'à {a['jusqu_a'][:16]} UTC", flush=True)


def noter_retour(acces):
    """L'accès répond de nouveau : on apprend combien de temps il a été bloqué."""
    q = _quotas(); a = q.get(acces) or {}
    if not a.get("sature_depuis"): return
    duree = (datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat(a["sature_depuis"])).total_seconds() / 60
    a.setdefault("durees_min", []).append(round(duree)); a.pop("sature_depuis", None); a.pop("jusqu_a", None)
    QUOTAS().write_text(json.dumps(q, indent=1)); print(f"  quota {acces} revenu après {round(duree)} min", flush=True)


def sature(acces):
    a = _quotas().get(acces) or {}
    if not a.get("jusqu_a"): return False
    return datetime.datetime.now(datetime.timezone.utc) < datetime.datetime.fromisoformat(a["jusqu_a"])


def gemini_recent(heures=3):
    """Le chat Gemini lui-même (pas le relais) a écrit dans le Doc depuis moins de `heures` heures."""
    try: vu = datetime.datetime.fromisoformat(_etat().get("gemini_vu") or "2000-01-01T00:00:00+00:00")
    except Exception: return False
    return datetime.datetime.now(datetime.timezone.utc) - vu <= datetime.timedelta(hours=heures)


DOC_SCRIPTS_MAX = 3     # demandes de script présentes à la fois dans le Doc (Gemini ne lit que ~24 000 caractères)


def chat_disponible(cid="", creneau=""):
    """False = passer par la clé API : chat saturé il y a moins de 3 h, ou 1 script sur 3 (répartir les deux quotas)."""
    import zlib
    if sature("chat"): return False
    # 09/12 (créateur : les tâches Gemini ne peuvent ni tourner plus d'une fois par jour ni écrire dans le Doc) : le chat ne
    # répond plus tout seul. Il n'est consulté que si Gemini a répondu dans le Doc depuis moins de 3 h (le créateur est
    # en train de lui parler) ; sinon les IA gratuites et la clé API écrivent tout de suite, sans attendre 10 minutes pour rien.
    # 13/12 : avec le formulaire, Gemini est réveillé par chaque demande ; attendre qu'il ait écrit récemment bloquait tout
    # (pas de demande → pas de réponse → jamais « récent »).
    if not gemini_recent(3) and not _formulaire(): return False
    if sature("api"): return True          # clé saturée : tout passe par le chat
    # 09/12 (créateur : « 40 min c'est trop long ») : une autre demande sans réponse depuis plus de 8 min = le chat ne
    # suit pas en ce moment → clé API tout de suite, sans attendre l'expiration de cette demande-ci.
    maintenant = datetime.datetime.now(datetime.timezone.utc)
    for a in ATTENTE().glob("*.json") if ATTENTE().exists() else []:
        if a.name.startswith("_"): continue
        try: le = datetime.datetime.fromisoformat(json.loads(a.read_text()).get("le"))
        except Exception: continue
        # 13/12 (leçon gemini-coupe-par-une-vieille-demande) : une demande de 3 h 55 restée sans réponse a coupé Gemini pour
        # TOUS les créneaux pendant 6 h (formulaire muet de 6 h 34 à 10 h 05, scripts écrits par les IA de secours). Une
        # demande plus vieille que 30 min n'est plus « le chat ne suit pas en ce moment » : elle est retirée (gardée en orpheline).
        if maintenant - le > datetime.timedelta(minutes=30): retirer(a, "trop vieille (30 min)"); continue
        if maintenant - le > datetime.timedelta(minutes=8): return False
    return zlib.crc32(f"{cid}{creneau}".encode()) % 3 != 0


def planches_boite(rid, matiere):
    """10/12 : Gemini saturé, les clips partaient au relais « non compris » (description vide) : il aurait écrit à
    l'aveugle. La planche d'images minutées de chaque clip part avec la demande (<rid>-clipN.jpg) : le relais REGARDE
    le clip avant d'écrire. → nombre d'images rangées. Jamais bloquant."""
    n = 0
    try:
        from PIL import Image
        d = BOITE(); d.mkdir(parents=True, exist_ok=True)
        for i, c in enumerate((matiere or {}).get("clips") or [], 1):
            f = Path(str(c.get("dossier") or "")) / "planche_1.jpg"
            if not c.get("dossier") or not f.exists(): continue
            im = Image.open(f).convert("RGB"); im.thumbnail((1536, 1536))
            im.save(d / f"{rid}-clip{i}.jpg", "JPEG", quality=70); n += 1
    except Exception as e: print("  planches du relais :", _court(e, 100), flush=True)
    return n


def demander_script(cid, theme_id, mode, matiere, creneau, messages):
    """Clé API saturée : la demande d'écriture part dans le Doc ; une tâche Gemini du chat répond [GEMINI-SCRIPT]."""
    rid = f"{cid}-{creneau.replace(' ', '-').replace(':', '')}"
    d = ATTENTE(); d.mkdir(parents=True, exist_ok=True)
    if (d / f"{rid}.json").exists():
        try:                                 # 18/12 (règle 9) : une demande partie avant la voie Atelier v2 la reçoit, une fois
            from . import qualite
            dem = json.loads((d / f"{rid}.json").read_text())
            demander_atelier(rid, cid, dem.get("matiere") or matiere, qualite.fourchette_mots({"compte": cid}), creer=False)
        except Exception as ex: print("  Atelier Gemini v2 :", _court(ex, 120), flush=True)
        return
    # 10/12 : Gemini ne lit que les ~24 000 derniers caractères du Doc ; 13 demandes de 10 000 car. empilées => ses
    # réponses « prompt tronqué par le bot » (refus). Au plus 3 demandes en attente à la fois, 6 000 car. chacune.
    en_attente = [f for f in d.glob("*.json") if not f.name.startswith("_")]
    # 13/12 (leçon relais-fantome) : le plafond de 3 protège le Doc du chat Gemini. Le formulaire répond en 1 à 2 min dans un
    # Doc à part : avec lui (ou un relais vivant), 12 demandes peuvent attendre, les 4 chaînes écrivent en parallèle.
    if len(en_attente) >= (12 if (relais_actif() or _formulaire()) else DOC_SCRIPTS_MAX):
        print("  demandes d'écriture déjà nombreuses chez Gemini : celle-ci attend", flush=True); return
    def _dans_doc(f):
        try: return json.loads(f.read_text()).get("doc", True)
        except Exception: return True
    vers_doc = sum(1 for f in en_attente if _dans_doc(f)) < DOC_SCRIPTS_MAX     # Doc léger ; le reste va au relais seul
    (d / f"{rid}.json").write_text(json.dumps({"cid": cid, "theme": theme_id, "mode": mode, "matiere": matiere, "doc": vers_doc,
                                                "creneau": creneau, "le": datetime.datetime.now(datetime.timezone.utc).isoformat()}, ensure_ascii=False, default=str))
    # 09/12 (bilan Gemini : 39/39 demandes coupées au début, sujet et clips perdus) : la demande du créneau (sujet,
    # articles, clips) passe EN PREMIER et entière ; la consigne générale suit, coupée par la fin s'il faut.
    parts = [_texte(m) for m in messages]
    consigne = ("SUJET ET MATIÈRE DU CRÉNEAU :\n" + (parts[-1] if parts else "") + "\n\nCONSIGNE GÉNÉRALE :\n"
                + "\n\n".join(parts[:-1]))[:6000]   # 09/12 : Doc léger (Gemini : « gros blocs = quota »)
    tete = (f"SCRIPT À ÉCRIRE id={rid}\nRéponds sur UNE SEULE ligne : [GEMINI-SCRIPT] puis le JSON demandé ci-dessous, "
            f"avec en plus la clé \"id\": \"{rid}\". Pas de retour à la ligne dans le JSON.\n\n")
    entier = "SUJET ET MATIÈRE DU CRÉNEAU :\n" + (parts[-1] if parts else "") + "\n\nCONSIGNE GÉNÉRALE :\n" + "\n\n".join(parts[:-1])
    try:                                     # 18/12 : la voie qui répond (Atelier v2 → Boucle → SCENARISTE)
        from . import qualite
        demander_atelier(rid, cid, matiere, qualite.fourchette_mots({"compte": cid}), creer=False)
    except Exception as ex: print("  Atelier Gemini v2 :", _court(ex, 120), flush=True)
    if relais_actif(): planches_boite(rid, matiere)                     # avant la demande : poussées avec elle
    ecrire(tete + consigne, complet=tete + entier, doc=vers_doc)
    autre = "relais" if relais_actif() else ("formulaire" if _formulaire() else "")
    print(f"  demande d'écriture envoyée aux conseillers ({rid}, " + ("chat Gemini" + (f" + {autre}" if autre else "") if vers_doc
          else (f"{autre} seul : Doc plein" if autre else "Doc plein, personne d'autre : elle attend")) + ")", flush=True)


def script_direct(cid, mode, creneau, messages, minutes=35):
    """Demande un script au Gemini du chat et ATTEND la réponse (vidéo d'essai) : rien n'est rangé en attente, donc
    scripts() ne peut jamais en faire une vidéo à publier. → dict du script, ou None au bout de `minutes`."""
    import time
    from .llm import extraire_json
    if sature("chat"): print("  chat Gemini saturé (quota) : clé API directement", flush=True); return None
    if relais_actif() and not gemini_recent(3): return None    # ni Gemini en ce moment ni relais en direct : l'essai n'attend pas pour rien
    rid = f"essai-{cid}-{datetime.datetime.now().strftime('%d%H%M%S')}"
    parts = [_texte(m) for m in messages]
    consigne = ("SUJET ET MATIÈRE DU CRÉNEAU :\n" + (parts[-1] if parts else "") + "\n\nCONSIGNE GÉNÉRALE :\n"
                + "\n\n".join(parts[:-1]))[:10000]   # 09/12 : Doc léger (Gemini : « gros blocs = quota »)
    ecrire(f"SCRIPT À ÉCRIRE id={rid} (VIDÉO D'ESSAI, mode vitrine : montre tout ce que le moteur sait faire)\n"
           f"Réponds sur UNE SEULE ligne : [GEMINI-SCRIPT] puis le JSON demandé ci-dessous, avec en plus la clé "
           f"\"id\": \"{rid}\". Pas de retour à la ligne dans le JSON.\n\n{consigne}")
    print(f"  vidéo d'essai : script demandé au conseiller Gemini ({rid}), attente {minutes} min max", flush=True)
    fin = time.time() + minutes * 60
    while time.time() < fin:
        time.sleep(45)
        for l in lire().splitlines():
            l = l.strip()
            if l.startswith("[GEMINI-SCRIPT]") and rid in l:
                try:
                    v = extraire_json(l.split("]", 1)[1]); v.pop("id", None)
                    print("  script reçu du conseiller Gemini", flush=True); return v
                except Exception as e: print("  script du chat illisible :", _court(e, 120), flush=True)
    print("  pas de réponse du chat à temps : clé API", flush=True); return None


REFUSEE = lambda: __import__("squabot.config", fromlist=["RACINE"]).RACINE / "data" / "analyse" / "matiere_refusee.json"
LIGNE_REFUS = re.compile(r"^\[GEMINI\] REFUS id=([\w.-]+)\s*:?\s*(.*)$")


def matiere_refusee(jours=7):
    """Ce qu'un conseiller a refusé d'écrire ces derniers jours → {"clips": {clé du post}, "sujets": {titre en minuscules}}.
    Le rédacteur ne les repropose pas (sinon la même demande revenait à chaque passage)."""
    try: m = json.loads(REFUSEE().read_text())
    except Exception: m = {}
    lim = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=jours)).isoformat()
    return {k: {x for x, v in (m.get(k) or {}).items() if str(v.get("le", "")) >= lim} for k in ("clips", "sujets")}


EVENEMENT = re.compile(r"\b(ufc|bellator|pfl|wwe|aew|ksw|cage warriors)\s*(?:fight night\s*)?(\d{2,4})\b", re.I)
PERIME = re.compile(r"périm|a eu lieu|déjà passé|plus une actu|dépassé|trop ancien", re.I)
MOTS_VIDES = set("les des une pour avec dans sur est pas plus que qui son ses aux par the and for with from more vs contre "
                 "cette ces tout tous date heure heures direct live".split())


def raisons_refus(jours=7):
    """{sujet refusé en minuscules: raison} de ces derniers jours (même mémoire que matiere_refusee)."""
    try: m = json.loads(REFUSEE().read_text())
    except Exception: m = {}
    lim = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=jours)).isoformat()
    return {x: str(v.get("raison", "")) for x, v in (m.get("sujets") or {}).items() if str(v.get("le", "")) >= lim}


def _mots_sujet(t):
    return {m for m in re.findall(r"[a-zà-ÿ0-9]{3,}", str(t).lower()) if m not in MOTS_VIDES}


def sujet_deja_refuse(t, raisons):
    """13/12 (leçon refus-meme-evenement : « UFC 335 » refusé deux fois comme périmé, puis repris par Gemini sous le titre
    « Oliveira vs Holloway 2 : combat gratuit | UFC 335 » et écrit en vidéo trompeuse pour le 14/12) : le filtre ne comparait
    que le titre exact. Un sujet est déjà refusé s'il a le même titre, s'il reprend un gala numéroté refusé comme périmé
    (un gala passé le reste), ou s'il redit le même sujet autrement (≥ 3 mots forts et 60 % en commun).
    Un autre angle du même gala refusé pour une autre raison (clips sans rapport…) reste libre. → (sujet, raison) ou None."""
    t = str(t).strip().lower()
    if t in raisons: return t, raisons[t]
    ev = {(a.lower(), n) for a, n in EVENEMENT.findall(t)}
    mt = _mots_sujet(t)
    for s, r in raisons.items():
        if ev and PERIME.search(r) and ev & {(a.lower(), n) for a, n in EVENEMENT.findall(s)}: return s, r
        ms = _mots_sujet(s); com = mt & ms
        if len(com) >= 3 and len(com) / max(1, len(mt | ms)) >= 0.6: return s, r
    return None


def refus(lignes=None):
    """10/12 (relais) : un refus motivé du conseiller (« [GEMINI] REFUS id=X : clip politique », « clips sans rapport avec
    le sujet ») n'était lu par personne : la demande expirait, puis repartait avec la MÊME matière, en boucle. Désormais la
    demande est close et la matière retenue 7 jours : le clip seul d'une vidéo virale (jamais reproposé), ou le sujet d'une
    actu (ses clips restent libres pour un autre sujet). → identifiants clos."""
    from .redacteur import _cle
    if lignes is None:
        try: doc = lire()
        except Exception: doc = ""
        lignes = (doc + "\n" + reponses_relais()).splitlines()
    clos = []
    try: m = json.loads(REFUSEE().read_text())
    except Exception: m = {}
    # 11/12 : les identifiants de créneau resservent ; un refus déjà rangé (donc ancien) fermait une demande NEUVE du même
    # créneau sans qu'elle soit lue, et sa matière était écartée 7 jours avec un motif qui n'était pas le sien.
    try: anciens = set(x.strip() for x in (REFUSEE().parent / "gemini_passerelle.md").read_text().splitlines())
    except Exception: anciens = set()
    for l in lignes:
        if l.strip() in anciens: continue
        l = normaliser(l.strip())
        r = LIGNE_REFUS.match(l)
        if not r or l in anciens: continue
        rid, raison = r.group(1), r.group(2).strip()[:200]
        f = ATTENTE() / f"{rid}.json"
        if not f.exists(): continue
        try: a = json.loads(f.read_text())
        except Exception: a = {}
        if a.get("secours-api") and a["secours-api"] != l: continue
        mat = a.get("matiere") if isinstance(a.get("matiere"), dict) else {}
        quand = {"le": datetime.datetime.now(datetime.timezone.utc).isoformat(), "raison": raison, "id": rid}
        if mat.get("sujet"): m.setdefault("sujets", {})[str(mat["sujet"]).strip().lower()] = quand
        else:
            for c in mat.get("clips") or []:
                if isinstance(c, dict) and c.get("url"): m.setdefault("clips", {})[_cle(c["url"])] = quand
        f.unlink(); clos.append(rid)
        for b in list(BOITE().glob(f"*-{rid}.md")) + list(BOITE().glob(f"{rid}-clip*.jpg")): b.unlink()
        print(f"  refus du conseiller pour {rid} (matière écartée 7 jours)", flush=True)
    if clos:
        REFUSEE().parent.mkdir(parents=True, exist_ok=True)
        REFUSEE().write_text(json.dumps(m, ensure_ascii=False, indent=1) + "\n")
    return clos


def _delai_secours():
    try: minutes = int(os.environ.get("SQUABOT_SECOURS_MINUTES", "25"))
    except ValueError: minutes = 25
    return datetime.timedelta(minutes=max(0, minutes))


def _secours_formulaire(recus, archive):
    """Après lecture du Doc et du relais, rejouer seulement les demandes encore ouvertes."""
    from . import llm
    maintenant = datetime.datetime.now(datetime.timezone.utc)
    for f in sorted(ATTENTE().glob("*.json")):
        if f.name.startswith("_") or f.stem in recus: continue
        try:
            a = json.loads(f.read_text())
            depart = _quand(a.get("formulaire"))
            if not depart or maintenant - depart < _delai_secours(): continue
            ligne = a.get("secours-api")
            if not ligne:
                texte = a.get("texte_formulaire")
                if not texte:  # demandes antérieures encore présentes dans la boîte
                    copies = sorted(BOITE().glob(f"*-{f.stem}.md"))
                    if not copies: continue
                    texte = signer(re.sub(r"^\[BOT [^\]]*\] (\[GROS\] )?", "", copies[-1].read_text()), "")
                v = llm.secours_gemini(texte)
                if not v or v.get("id", f.stem) != f.stem: continue
                if not (v.get("script") or v.get("plans") or v.get("refus")): continue
                ligne = _ligne_avec_id(v, f.stem)
                if json.loads(f.read_text()) != a: continue
                a["secours-api"] = ligne  # réutilisable si le rangement échoue
                f.write_text(json.dumps(a, ensure_ascii=False))
            archive[f.stem] = ligne
            if LIGNE_REFUS.match(ligne): refus([ligne])
            else: yield ligne
        except Exception as exc:
            print("  secours Gemini indisponible", type(exc).__name__, flush=True)


def scripts():
    """Récupère les [GEMINI-SCRIPT] du Doc, les complète et contrôle comme une écriture normale, et les range."""
    try: atelier_en_retard()                  # 18/12 : demandes en attente sans ligne Atelier v2
    except Exception as ex: print("  Atelier Gemini v2 (balayage) :", _court(ex, 120), flush=True)
    from . import config, qualite, redacteur as r
    vids = r.videos(); faits = []
    try: doc = lire()
    except Exception: doc = ""
    relais = reponses_relais()
    # 12/12 (leçon passerelle-installe-le-controle) : les identifiants sont ceux des créneaux ; une réponse déjà rangée
    # (ou refusée par le contrôle) pour une ANCIENNE demande ne doit jamais servir à la demande suivante du même créneau.
    # Chaque ligne traitée est mémorisée par son empreinte, et un titre déjà présent dans le stock n'est pas rangé deux fois.
    deja, nouv = consommes(), False
    from itertools import chain
    recus, archive = set(), {}
    for l in chain((doc + "\n" + relais).splitlines(), _secours_formulaire(recus, archive)):
        l = l.strip()
        du_relais = bool(l) and l in relais
        l = normaliser(l)
        if not l.startswith("[GEMINI-SCRIPT]"): continue
        if empreinte(l) in deja: continue
        try: v = r.extraire_json(l.split("]", 1)[1])
        except Exception as e: print("  script Gemini illisible :", _court(e, 100), flush=True); continue
        f, _orph = demande(v.get("id", ""))
        if not f: continue
        from . import secours_redaction                 # REDACTEUR-MUET-1812@1 : le secours sans clé a déjà écrit ce créneau
        if secours_redaction.reserve(f.stem):
            print(f"  réponse tardive écartée : {f.stem} déjà écrit par le secours sans clé", flush=True)
            deja.add(empreinte(l)); nouv = True; retirer(f, "créneau écrit par le secours sans clé"); continue
        a = json.loads(f.read_text())
        if a.get("secours-api") and a["secours-api"] != l: continue
        recus.add(f.stem)
        if v.get("titre") and any(w.get("titre") == v.get("titre") and w.get("statut") not in ("rejete", "perimee") for w in vids):
            print(f"  script déjà rangé une première fois : ignoré pour {v.get('id')}", flush=True)
            deja.add(empreinte(l)); nouv = True; continue
        # 10/12 : la demande était effacée AVANT d'être traitée ; l'atelier plantait ensuite (module manquant) et le script
        # du relais était perdu sans trace. Elle n'est retirée qu'une fois la vidéo rangée ou le script vraiment refusé.
        brut, refus = dict(v), []
        try: v = _ranger(v, a, vids, du_relais, r, config, qualite, refus, rid=f.stem)
        except Exception as e:
            print(f"  script reçu pour {a.get('cid')} {a.get('creneau')} non rangé (demande gardée) : {_court(e, 150)}", flush=True); continue
        deja.add(empreinte(l)); nouv = True
        if not v and refus and not _orph and corriger_script(f.stem, a, brut, refus):
            continue                                 # demande gardée : Gemini corrige ses défauts (une fois)
        f.unlink()
        if v:                                       # 13/12 : comptée tout de suite (deux scripts relogés au même créneau)
            vids.append(v); faits.append(v["id"])
            print(f"  écrite par le conseiller Gemini : {v['id']} pour {v.get('date_prevue') or a['creneau']}", flush=True)
    if archive:
        journal, ancien = _historique()
        _archiver(journal, ancien, [ligne for ligne in archive.values() if ligne not in ancien])
        deja.update(f"secours-api:{rid}" for rid in archive)
    if nouv or archive: sauver_consommes(deja)
    return faits


CONSOMMES = lambda: __import__("squabot.config", fromlist=["RACINE"]).RACINE / "data" / "analyse" / "passerelle_consommes.json"


def empreinte(ligne):
    """Empreinte courte d'une ligne de réponse (mémoire des scripts déjà traités)."""
    import hashlib
    return hashlib.sha1(ligne.strip().encode()).hexdigest()[:16]


def consommes():
    try: return set(json.loads(CONSOMMES().read_text()))
    except Exception: return set()


def sauver_consommes(deja):
    CONSOMMES().parent.mkdir(parents=True, exist_ok=True)
    CONSOMMES().write_text(json.dumps(sorted(deja), indent=0) + "\n")


REPARATIONS_MAX = 1     # un script Gemini refusé repart une fois avec ses reproches ; au second refus le rédacteur reprend


def corriger_script(rid, a, brut, bloq):
    """13/12 : un script Gemini refusé pour un seul défaut (chiffre absent des sources, même plateau répété…) était perdu :
    demande effacée, créneau rendu au rédacteur (20 min de recherche refaites, une demande Gemini gâchée). Il repart
    UNE fois chez Gemini (et au relais) avec les reproches exacts, demande gardée et délai d'attente remis à zéro.
    → True si la correction est partie ; False = jeter comme avant (déjà corrigé une fois, créneau trop proche, panne)."""
    try:
        if int(a.get("reparations") or 0) >= REPARATIONS_MAX or minutes_avant(a["creneau"]) < 150: return False
        a = dict(a, reparations=int(a.get("reparations") or 0) + 1,
                 le=datetime.datetime.now(datetime.timezone.utc).isoformat(), reproches=[str(b)[:300] for b in bloq][:8])   # privés : demande et Doc, jamais le journal
        for champ in ("formulaire", "texte_formulaire", "secours-api"): a.pop(champ, None)
        (ATTENTE() / f"{rid}.json").write_text(json.dumps(a, ensure_ascii=False, default=str))
        js = json.dumps({k: x for k, x in brut.items() if k not in ("id", "auteur")}, ensure_ascii=False, default=str)
        tete = (f"SCRIPT À CORRIGER id={rid}\nTon script pour ce créneau a été refusé par le contrôle. Reproches exacts :\n"
                + "\n".join(f"- {x}" for x in a["reproches"])
                + "\nCorrige seulement ces points et garde tout le reste. Un chiffre, un nom ou un lieu absent des sources se "
                "retire ou se remplace par ce que disent les sources : ne l'invente jamais.\nRéponds sur UNE SEULE ligne : "
                f"[GEMINI-SCRIPT] puis le JSON complet corrigé, avec la clé \"id\": \"{rid}\". Pas de retour à la ligne dans le JSON."
                "\n\nTON SCRIPT REFUSÉ :\n")
        ecrire(tete + js[:max(1000, 6000 - len(tete))], complet=tete + js, doc=a.get("doc", True))
        print(f"  script Gemini refusé pour {rid} : renvoyé à corriger ({len(a['reproches'])} reproche(s))", flush=True)
        return True
    except Exception as e:
        print(f"  correction du script {rid} impossible ({_court(e, 100)}) : créneau rendu au rédacteur", flush=True)
        return False


REFUS_F = lambda: __import__("squabot.config", fromlist=["RACINE"]).RACINE / "data" / "analyse" / "passerelle_refus.jsonl"


def _noter_refus(rid, bloq):
    """18/12 : un refus nomme toujours sa fiche (journal public : identifiant et nombre) ; les défauts, qui citent le texte,
    vont au journal privé des refus."""
    print(f"  script Gemini refusé par le contrôle pour {rid or 'fiche inconnue'} ({len(bloq)} défauts)", flush=True)
    try:
        REFUS_F().parent.mkdir(parents=True, exist_ok=True)
        with REFUS_F().open("a") as fh:
            fh.write(json.dumps({"utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                                 "rid": rid, "defauts": [str(b)[:300] for b in bloq]}, ensure_ascii=False) + "\n")
    except OSError: pass


def _ranger(v, a, vids, du_relais, r, config, qualite, refus=None, rid=None):
    """Complète, contrôle et range un script reçu. → la vidéo, ou None s'il est refusé (créneau déjà pris, reproche bloquant).
    `refus` reçoit les reproches bloquants (la passerelle renvoie alors le script à corriger)."""
    if True:
        # 13/12 : même règle que le rédacteur (redacteur.creneau_pris). Un créneau pris, passé ou trop proche ne jette plus
        # un script reçu : il va au prochain créneau libre de la chaîne (2 jours au plus), jamais à celui d'une autre
        # demande en attente.
        a = dict(a)
        if minutes_avant(a["creneau"]) < 90 or r.creneau_pris(a["cid"], a["creneau"], vids):
            en_att = {x.stem for x in ATTENTE().glob("*.json")}
            libres = [k for k in r.creneaux_libres(a["cid"], config.comptes().get(a["cid"]) or {}, vids, jours=2)
                      if f"{a['cid']}-{k.replace(' ', '-').replace(':', '')}" not in en_att]
            if not libres:
                print(f"  {a['cid']} {a['creneau']} : créneau déjà rempli entre-temps, aucun autre libre sous 2 jours", flush=True)
                return None
            print(f"  {a['cid']} {a['creneau']} : créneau pris ou trop proche, script rangé au créneau libre {libres[0]}", flush=True)
            a["creneau"] = libres[0]
        theme = config.themes().get(a["theme"], {})
        v.pop("id", None); auteur = v.pop("auteur", None)
        livre = json.loads(json.dumps(v, ensure_ascii=False))
        v = r.completer(v, a["cid"], theme, a["mode"], a["matiere"], a["creneau"])
        from . import preuves, variete_image
        for f_ in preuves.reparer_ecran(v, a["matiere"]): print("  écran réparé", flush=True)
        bloq, _ = qualite.controler(v, vids)
        from .redacteur import mots_perdus
        bloq = mots_perdus(livre, v) + list(bloq) + variete_image.a_l_ecriture(v) + preuves.a_l_ecriture(v, a["matiere"])
        if bloq:
            _noter_refus(rid, bloq)
            if refus is not None: refus.extend(bloq)
            return None
        v["redige_par"] = "claude (relais)" if du_relais and auteur != "gemini" else "gemini-chat (passerelle)"
        if a.get("secours-api"): v["redige_par"] = "secours-api"
        v["ecrite_le"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="minutes")
        v["passages_exacts"] = True       # 10/12 : écrit seconde par seconde sur le découpage : le monteur ne déplace pas ces passages
        d = config.RACINE / "data" / "videos" / v["id"]
        d.mkdir(parents=True, exist_ok=True); (d / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1))
        preuves.garder(v, a["matiere"], d)
        return v


# 09/12 (créateur : « le bot doit toujours être en train d'écrire à Gemini, jamais de stop ; une tâche bloquée attend sa
# solution, de nous ou de Gemini, et le bot passe à autre chose en attendant ») : à chaque passage (5 min),
# 1) tout atelier GitHub en échec depuis le dernier passage devient une QUESTION à Gemini (cause + journal) ;
# 2) au moins un message utile par quart d'heure, à tour de rôle (sujets, critique, script à relire, effets, chaîne).
ETAT = lambda: __import__("squabot.config", fromlist=["RACINE"]).RACINE / "data" / "analyse" / "passerelle_etat.json"
ORDRE = ("sujets", "script", "effets", "question_chaine")


# --- 18/12 (Chef) : chat Gemini muet depuis le 16/12, l'ancien Doc des réponses est plein. Nouvelle voie : une ligne
# « 🔔 Gemini — SCRIPT-<id>@1 | … » en tête du Doc « Atelier Gemini v2 » (Gemini Boucle la route vers SCENARISTE, le
# script e-mail le réveille en ~1 min), livraison [GEMINI-SCRIPT <id>] … [/GEMINI-SCRIPT] dans le Doc « Suite », lu en
# LECTURE SEULE (ce Doc sert à d'autres échanges : jamais d'effacement). Identifiants des deux Docs : réglage privé
# (atelier_id, suite_id), jamais ici ni dans un journal.
ATELIER_LIGNE_MAX = 2500
BLOC_SUITE = re.compile(r"\[GEMINI-SCRIPT\s+([^\]\s]+)\s*\](.*?)\[/GEMINI-SCRIPT\]", re.S)


def _reglage():
    """sources/passerelle.yaml (privé, stable) : atelier_id, suite_id. Pas l'état de la passerelle, réécrit en entier à
    chaque passage (les deux clés y ont été effacées une heure après avoir été posées)."""
    import yaml
    f = __import__("squabot.config", fromlist=["RACINE"]).RACINE / "sources" / "passerelle.yaml"
    try: return yaml.safe_load(f.read_text()) or {} if f.exists() else {}
    except Exception: return {}


ENVOYES = lambda: __import__("squabot.config", fromlist=["RACINE"]).RACINE / "data" / "analyse" / "atelier_envoyes.json"


def _envoyes():
    try: return json.loads(ENVOYES().read_text())
    except Exception: return {}


DOC_DEMANDES = "Demandes scripts Squabot"
DOC_DEMANDES_F = lambda: __import__("squabot.config", fromlist=["RACINE"]).RACINE / "data" / "analyse" / "atelier_doc.json"


def _chercher_doc(nom):
    """Un Doc du bot portant ce nom (drive.file : le bot ne voit que les siens), ou None : jamais deux Docs de demandes."""
    import requests
    r = requests.get("https://www.googleapis.com/drive/v3/files", headers={"Authorization": f"Bearer {_jeton_createur()}"},
                     params={"q": f"name = '{nom}' and mimeType = 'application/vnd.google-apps.document' and trashed = false",
                             "fields": "files(id)", "orderBy": "createdTime"}, timeout=30)
    r.raise_for_status()
    f = r.json().get("files") or []
    return f[0]["id"] if f else None


def _creer_doc(nom):
    import requests
    r = requests.post("https://www.googleapis.com/drive/v3/files?fields=id",
                      headers={"Authorization": f"Bearer {_jeton_createur()}"}, timeout=30,
                      json={"name": nom, "mimeType": "application/vnd.google-apps.document"})
    r.raise_for_status()
    return r.json()["id"]


def doc_demandes(creer=True):
    """18/12 (Chef, option B) : l'Atelier v2 n'appartient qu'au créateur et la connexion du bot (drive.file) ne voit que
    ses propres fichiers. Le bot écrit donc dans SON Doc « Demandes scripts Squabot » (Drive du créateur, lisible par
    Gemini), créé une seule fois ; identifiant dans un fichier privé à lui seul (jamais réécrit par un autre passage).
    Un `atelier_id` du réglage privé passe avant (Doc partagé plus tard, par exemple)."""
    i = _reglage().get("atelier_id")
    if i: return i
    try: i = json.loads(DOC_DEMANDES_F().read_text()).get("id")
    except Exception: i = None
    if i or not creer: return i
    i = _chercher_doc(DOC_DEMANDES) or _creer_doc(DOC_DEMANDES)
    DOC_DEMANDES_F().parent.mkdir(parents=True, exist_ok=True)
    DOC_DEMANDES_F().write_text(json.dumps({"id": i, "nom": DOC_DEMANDES, "cree_le":
                                            datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}) + "\n")
    print(f"Doc « {DOC_DEMANDES} » créé dans le Drive du créateur", flush=True)
    return i


def _inserer_en_tete(doc, texte):
    import requests
    r = requests.post(f"https://docs.googleapis.com/v1/documents/{doc}:batchUpdate",
                      headers={"Authorization": f"Bearer {_jeton_createur()}"}, timeout=30,
                      json={"requests": [{"insertText": {"location": {"index": 1}, "text": texte}}]})
    r.raise_for_status()


def ligne_atelier(rid, cid, matiere, bornes):
    """La demande en une seule ligne : sujet, faits sourcés (titre + lien), clips (lien + durée), format de livraison."""
    m = matiere or {}
    un = lambda t, n: " ".join(str(t or "").split())[:n]
    faits = " ; ".join(f"{un(a.get('titre'), 140)} ({a.get('lien')})" for a in (m.get("articles") or [])[:4] if a.get("lien"))
    def duree(c):
        d = [x.get("duree") for x in ((c.get("vu") or {}).get("medias") or []) if x.get("type") == "video" and x.get("duree")]
        return f" {float(d[0]):.0f} s" if d else ""
    clips = " ; ".join(f"{c.get('url')}{duree(c)}" for c in (m.get("clips") or [])[:4] if c.get("url"))
    lo, hi = bornes or (45, 95)
    corps = (f"SCENARISTE · chaîne {cid} · Short en français oral, {lo} à {hi} mots, UNIQUEMENT ces faits (rien d'inventé). "
             f"SUJET : {un(m.get('sujet'), 200)}. FAITS : {faits or 'aucun'}. CLIPS (images à monter, lien exact) : {clips or 'aucun'}. "
             f"Livre à la fin de CE Doc (« {DOC_DEMANDES} ») : [GEMINI-SCRIPT {rid}] puis un JSON "
             '{"titre": …, "script": …, "plans": [{"texte": …, "visuels": [{"x": "<lien du clip>"}]}], "sources": [liens]} '
             f"puis [/GEMINI-SCRIPT], et une ligne au JOURNAL. Un seul script pour cet id.")
    corps = un(corps, ATELIER_LIGNE_MAX - 60)
    return f"🔔 Gemini — SCRIPT-{rid}@1 | {corps}\n"


def demander_atelier(rid, cid, matiere, bornes=None, creer=True):
    """Au plus une ligne par créneau. Jamais bloquant : une panne laisse la demande aux autres voies. `creer=False` (les
    tâches parallèles du rédacteur) : n'écrit que si le Doc existe déjà ; sinon le balayage de la récolte (un seul passage
    à la fois) le crée et pose la ligne dans les 5 min — jamais deux Docs créés en même temps."""
    if rid in _envoyes() or not os.environ.get("GOOGLE_CLIENT_ID"): return False
    m = matiere or {}
    if not str(m.get("sujet") or "").strip() or not any(a.get("lien") for a in (m.get("articles") or [])):
        # 18/12 (mémoire GEMINI-BOUCLE) : « SUJET : . FAITS : aucun » est bloqué par Gemini ; le créneau reste au secours
        print(f"  demande {rid} sans sujet ou sans faits sourcés : pas envoyée à Gemini, laissée au secours", flush=True)
        return False
    try:
        doc = doc_demandes(creer=creer)
        if not doc: return False
        _inserer_en_tete(doc, ligne_atelier(rid, cid, matiere, bornes))
    except (Exception, SystemExit) as ex:
        print("  Doc des demandes Gemini injoignable :", _court(ex, 120), getattr(getattr(ex, "response", None), "status_code", ""), flush=True)
        return False
    env = _envoyes(); env[rid] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    ENVOYES().parent.mkdir(parents=True, exist_ok=True)
    ENVOYES().write_text(json.dumps(dict(list(env.items())[-300:]), ensure_ascii=False, indent=1))
    print(f"  demande d'écriture posée en tête du Doc des demandes Gemini ({rid})", flush=True)
    return True


def atelier_en_retard():
    """Balayage (à chaque récolte) : une demande en attente à créneau futur, partie sans ligne Atelier v2, la reçoit."""
    if not os.environ.get("GOOGLE_CLIENT_ID") or not ATTENTE().is_dir(): return 0
    from . import qualite
    n, maint = 0, datetime.datetime.now(ZoneInfo("Europe/Paris")).replace(tzinfo=None)   # créneaux en heure de Paris
    for f in sorted(ATTENTE().glob("*.json")):
        if f.name.startswith("_") or f.stem in _envoyes(): continue
        try:
            dem = json.loads(f.read_text())
            if datetime.datetime.strptime(str(dem.get("creneau")), "%Y-%m-%d %H:%M") <= maint: continue
            n += demander_atelier(f.stem, dem.get("cid") or f.stem.split("-")[0], dem.get("matiere") or {},
                                  qualite.fourchette_mots({"compte": dem.get("cid") or f.stem.split("-")[0]}))
        except Exception as ex: print("  Atelier Gemini v2 (balayage) :", _court(ex, 120), flush=True)
    return n


def scripts_suite():
    """Les livraisons [GEMINI-SCRIPT id] … [/GEMINI-SCRIPT] du Doc « Suite » → lignes « [GEMINI-SCRIPT] {json avec id} ».
    Lecture seule. Un script en texte libre devient {"id", "script"} (le rédacteur le complète et le contrôle)."""
    from .llm import extraire_json
    if not os.environ.get("GOOGLE_CLIENT_ID"): return []
    txt = ""
    for i in dict.fromkeys(x for x in (doc_demandes(creer=False), _reglage().get("suite_id")) if x):
        try: txt += "\n" + _lire_studio(i).get("txt", "")
        except (Exception, SystemExit) as ex: print("  Doc des livraisons Gemini illisible :", _court(ex, 120), flush=True)
    # 18/12 (passage 50367553913) : nos lignes de demande citent le gabarit [GEMINI-SCRIPT id] … [/GEMINI-SCRIPT] ; relues
    # dans le même Doc, elles passaient pour des livraisons. Elles sont retirées avant la lecture des blocs.
    txt = "\n".join(x for x in (txt or "").splitlines() if not re.match(r"\s*🔔\s*Gemini\s*[—-]\s*SCRIPT-", x))
    out = []
    for m in BLOC_SUITE.finditer(txt or ""):
        rid = re.sub(r"@\d+$", "", re.sub(r"^SCRIPT-", "", m.group(1).strip(), flags=re.I))
        corps = re.sub(r"`{3}(?:json)?", " ", m.group(2)).strip()
        try: v = extraire_json(corps) if "{" in corps else None
        except Exception: v = None
        if not isinstance(v, dict) or not (v.get("script") or v.get("plans") or v.get("refus")):
            v = {"script": " ".join(corps.split())} if corps else None
        if v: out.append(_ligne_avec_id(v, rid))
    return out


def _etat():
    try: return json.loads(ETAT().read_text())
    except Exception: return {}


def _sauver_etat(e):
    ETAT().parent.mkdir(parents=True, exist_ok=True); ETAT().write_text(json.dumps(e, ensure_ascii=False))


API_GITHUB = "https://api.github.com/repos/"


def _gh(chemin):
    import urllib.error
    import urllib.request
    req = urllib.request.Request(API_GITHUB + chemin, headers={
        "Authorization": "Bearer " + os.environ.get("GITHUB_TOKEN", ""), "Accept": "application/vnd.github+json"})
    # 12/12 (« journal illisible : HTTP Error 401: Server failed to authenticate the request ») : les journaux sont une
    # redirection vers un stockage signé ; urllib y renvoyait notre clé GitHub et le stockage refusait. On suit la
    # redirection nous-mêmes, sans la clé.
    class _Arret(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k): return None
    try:
        with urllib.request.build_opener(_Arret).open(req, timeout=30) as r: return r.read()
    except urllib.error.HTTPError as x:
        if x.code not in (301, 302, 303, 307, 308) or not x.headers.get("Location"): raise
        with urllib.request.urlopen(x.headers["Location"], timeout=60) as r: return r.read()


def blocages(e):
    """Ateliers en échec depuis le dernier passage → une question à Gemini par atelier (pas deux fois le même lancement)."""
    if not os.environ.get("GITHUB_TOKEN"): return 0
    vus = set(e.get("echecs_vus", [])); n = 0
    runs = json.loads(_gh("84dr55wgm2-eng/squabot-usine/actions/runs?status=failure&per_page=10"))["workflow_runs"]
    if "echecs_vus" not in e:                     # premier passage : les vieux échecs ne sont pas renvoyés
        e["echecs_vus"] = [str(r["id"]) for r in runs]; return 0
    for run in runs:
        if str(run["id"]) in vus: continue
        vus.add(str(run["id"]))
        if run["name"] in ("Passerelle Gemini",): continue
        journal = ""
        try:
            jobs = json.loads(_gh(f"84dr55wgm2-eng/squabot-usine/actions/runs/{run['id']}/jobs"))["jobs"]
            j = next((j for j in jobs if j.get("conclusion") == "failure"), None)
            if j:
                brut = _gh(f"84dr55wgm2-eng/squabot-usine/actions/jobs/{j['id']}/logs").decode(errors="replace")
                lignes = [l[29:] for l in brut.splitlines() if any(m in l for m in ("rror", "impossible", "refus", "Traceback", "429", "échec"))]
                journal = " | ".join(lignes[-6:])[:1500]
        except Exception as x: journal = f"(journal illisible : {x})"
        if not autorise(e, "blocages", 3): break                  # 3 questions de blocage par jour au plus
        ecrire(f"QUESTION — BLOCAGE de l'atelier « {run['name']} » ({run['created_at']}). Ce que dit le journal : {journal or '?'}\n"
               "Dis-moi la cause la plus probable et ce que je dois faire (réglage, contournement, ou attendre). Le travail "
               "continue ailleurs en attendant ta réponse.")
        n += 1
    e["echecs_vus"] = sorted(vus)[-200:]
    return n


def autorise(e, cle, maxi):
    """09/12 (créateur : Gemini ne passe plus qu'une fois par jour, le Doc doit rester léger) : au plus `maxi` messages de
    ce type par jour (heure de Paris). Compte et renvoie True si on peut écrire."""
    jour = datetime.datetime.now(ZoneInfo("Europe/Paris")).strftime("%Y-%m-%d")
    c = e.setdefault("compteurs", {})
    if c.get("jour") != jour: c.clear(); c["jour"] = jour
    if c.get(cle, 0) >= maxi: return False
    c[cle] = c.get(cle, 0) + 1
    return True


def reste(e, cle, maxi):
    """Combien de messages de ce type on peut encore écrire aujourd'hui (heure de Paris), sans rien compter : à regarder
    AVANT un travail coûteux (dépôt Drive), `autorise` ne comptant qu'une fois le travail fait."""
    jour = datetime.datetime.now(ZoneInfo("Europe/Paris")).strftime("%Y-%m-%d")
    c = e.get("compteurs") or {}
    return maxi if c.get("jour") != jour else max(0, maxi - c.get(cle, 0))


def agenda(e):
    """Un message utile à tour de rôle, au plus un par quart d'heure."""
    import time
    if time.time() - e.get("dernier_message", 0) < 14 * 60: return False
    if not 7 <= datetime.datetime.now(ZoneInfo("Europe/Paris")).hour < 23: return False        # la nuit (Paris) : calme
    if not autorise(e, "agenda", 6): return False                                              # 6 messages par jour, pas 96
    from . import config
    tour = ORDRE[e.get("tour", 0) % len(ORDRE)]; e["tour"] = e.get("tour", 0) + 1
    comptes = [c for c, v in config.comptes().items() if v.get("actif", True)]
    if not comptes: return False
    cid = comptes[e["tour"] % len(comptes)]
    nom = (config.comptes().get(cid) or {}).get("nom", cid)
    if tour == "sujets":
        ecrire(f"SUJETS — chaîne {nom} : donne les 5 meilleurs sujets des dernières 12 h (moment visible à l'image, source + lien).")
    elif tour == "script":
        vids = []
        for f in (config.RACINE / "data" / "videos").glob("*/video.json"):
            try: v = json.loads(f.read_text())
            except Exception: continue
            if v.get("statut") in ("a_fabriquer", "prete") and v.get("compte") == cid: vids.append(v)
        if not vids: return False
        v = sorted(vids, key=lambda v: str(v.get("date_prevue")))[0]
        ecrire(f"SCRIPT — relis avant fabrication ({nom}, prévue {v.get('date_prevue')}) : titre « {v.get('titre')} »\n"
               f"Texte dit : {v.get('script', '')[:1500]}\nPlans : {json.dumps(v.get('plans', []), ensure_ascii=False)[:2500]}")
    elif tour == "effets":
        ecrire("MONTAGE — invente 3 effets de motion design verticaux (1080×1920) qu'on n'a pas encore, utiles pour nos Shorts "
               "d'actu : nom, à quoi il sert, description animation seconde par seconde. Une ligne [GEMINI-RÈGLE] si c'est durable.")
    else:
        ecrire(f"QUESTION — chaîne {nom} : qu'est-ce qui manque le plus à nos Shorts pour doubler les vues cette semaine ? "
               "Une décision concrète, une seule, et comment on mesure si ça marche.")
    e["dernier_message"] = time.time()
    return True


def tour():
    """Appelé toutes les 5 min : récolte, blocages → questions, agenda. Jamais d'arrêt : chaque étape est isolée."""
    e = _etat(); debut = json.loads(json.dumps(e))
    for etape in (recolter, lambda: blocages(e), lambda: avant_publication(e), lambda: agenda(e), relancer_formulaire):
        try: etape()
        except Exception as x: print("  passerelle :", _court(x, 200), flush=True)
    # 13/12 : récolte, règles complètes, Doc privé… relisent et sauvent l'état elles-mêmes ; le réécrire tel qu'il était au
    # début du tour effaçait leurs notes (gemini_vu resté au 11/12 alors que Gemini répondait le 13/12). Seul ce que le tour
    # a changé lui-même est appliqué sur l'état du moment.
    frais = _etat()
    for k in set(debut) | set(e):
        if k not in e: frais.pop(k, None)
        elif e[k] != debut.get(k): frais[k] = e[k]
    _sauver_etat(frais)


# 09/12 (créateur : Drive branché) : chaque vidéo fabriquée et pas encore publique est déposée dans le Drive du créateur
# (dossier « Passerelle vidéos », créé par le bot ; permission drive.file = le bot ne voit que ses propres fichiers),
# et Gemini la regarde AVANT publication.
def _jeton_drive():
    import urllib.parse, urllib.request
    from . import coffre
    r = coffre.lire("drive", "createur")
    if not r: raise RuntimeError("Drive pas branché")
    corps = urllib.parse.urlencode({"client_id": os.environ["GOOGLE_CLIENT_ID"], "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
                                    "refresh_token": r["refresh_token"], "grant_type": "refresh_token"}).encode()
    with urllib.request.urlopen("https://oauth2.googleapis.com/token", corps, timeout=30) as rep:
        return json.load(rep)["access_token"]


def _dossier_drive(e, jeton):
    import requests
    if e.get("dossier_drive"): return e["dossier_drive"]
    r = requests.post("https://www.googleapis.com/drive/v3/files", headers={"Authorization": f"Bearer {jeton}"},
                      json={"name": "Passerelle vidéos", "mimeType": "application/vnd.google-apps.folder"}, timeout=30)
    r.raise_for_status(); e["dossier_drive"] = r.json()["id"]; return e["dossier_drive"]


def deposer(mp4, nom, e, mime="video/mp4"):
    """Dépose un mp4 dans le Drive du créateur → lien à donner à Gemini."""
    import requests
    jeton = _jeton_drive(); dossier = _dossier_drive(e, jeton)
    h = {"Authorization": f"Bearer {jeton}"}
    r = requests.post("https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&fields=id,webViewLink",
                      headers={**h, "Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Type": mime},
                      json={"name": nom, "parents": [dossier]}, timeout=30)
    r.raise_for_status()
    with open(mp4, "rb") as f:
        r2 = requests.put(r.headers["Location"], data=f, headers={"Content-Type": mime}, timeout=600)
    r2.raise_for_status(); return r2.json().get("webViewLink") or f"https://drive.google.com/file/d/{r2.json()['id']}/view"


def copie_legere(v, e):
    """Copie allégée (540×960, < 9 Mo : limite de lecture de Gemini dans Drive) + planche d'une vidéo fabriquée, déposées
    dans le dossier Drive du bot. → (lien vidéo, lien planche) ou None. Gemini n'ouvre PAS les liens YouTube (11/12 : douze
    Shorts « non ouverte ») : tout ce qu'il doit regarder passe par ici."""
    import subprocess, tempfile
    from pathlib import Path
    if not v.get("video_url"): return None
    try:
        with tempfile.TemporaryDirectory() as tmp:
            depot = v["video_url"].split("github.com/")[-1].split("/releases")[0]
            r = subprocess.run(["gh", "release", "download", v["id"], "-R", depot, "-p", "video.mp4", "-D", tmp],
                               capture_output=True, text=True, env={**os.environ, "GH_TOKEN": os.environ.get("SQUABOT_TOKEN", "")})
            mp4 = Path(tmp) / "video.mp4"
            if r.returncode != 0 or not mp4.exists(): print("  vidéo introuvable :", v["id"], r.stderr[-120:], flush=True); return None
            # 09/12 (Gemini : « limite de 10 Mo par fichier Drive ») : copie allégée 540×960 24 i/s sous 9 Mo + planche
            dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4)],
                                       capture_output=True, text=True).stdout.strip() or 30)
            kbps = max(300, int(9 * 8192 / dur) - 80)
            leger = Path(tmp) / "leger.mp4"; planche = Path(tmp) / "planche.jpg"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(mp4), "-vf", "scale=540:-2,fps=24", "-c:v", "libx264",
                            "-b:v", f"{kbps}k", "-maxrate", f"{kbps}k", "-bufsize", f"{2 * kbps}k", "-c:a", "aac", "-b:a", "64k",
                            str(leger)], check=True)
            lignes_p = max(1, int(dur + 5) // 6)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(mp4), "-vf",
                            f"fps=1,scale=180:-1,tile=6x{lignes_p}", "-frames:v", "1", "-q:v", "4", str(planche)], check=True)
            lien = deposer(leger, f"{v['id']}.mp4", e)
            lien_p = deposer(planche, f"{v['id']}-planche.jpg", e, "image/jpeg")
        return lien, lien_p
    except Exception as x:
        print("  copie allégée :", v.get("id"), _court(x, 150), flush=True); return None


def nettoyer_drive(e, heures=36):
    """09/12 (créateur : « mettre à jour le cloud où il y a les vidéos pour ménager le stockage ») : les copies allégées
    et planches déposées pour Gemini sont supprimées 36 h après dépôt (le verdict est rendu en quelques minutes).
    Le bot ne voit que ses propres fichiers (accès drive.file) : rien d'autre du Drive ne peut être touché.
    12/12 : un même nom déposé plusieurs fois (boucle du quota, leçon drive-quota-avant-depot) : seule la copie la plus
    récente est gardée. → nombre de fichiers supprimés."""
    import requests
    jeton = _jeton_drive(); dossier = _dossier_drive(e, jeton); h = {"Authorization": f"Bearer {jeton}"}
    limite = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=heures)).strftime("%Y-%m-%dT%H:%M:%S")
    fichiers, page = [], None
    for _ in range(20):                                   # 20 pages de 200 au plus
        p = {"q": f"'{dossier}' in parents and trashed = false", "fields": "nextPageToken,files(id,name,createdTime)",
             "pageSize": 200, "orderBy": "createdTime desc"}
        if page: p["pageToken"] = page
        r = requests.get("https://www.googleapis.com/drive/v3/files", headers=h, timeout=30, params=p)
        r.raise_for_status(); j = r.json(); fichiers += j.get("files", [])
        page = j.get("nextPageToken")
        if not page: break
    jeter, vus = [], set()
    for f in sorted(fichiers, key=lambda f: str(f.get("createdTime", "")), reverse=True):     # le plus récent d'abord
        if f.get("name") in vus or str(f.get("createdTime", "")) < limite: jeter.append(f)
        vus.add(f.get("name"))
    n = sum(1 for f in jeter if requests.delete(f"https://www.googleapis.com/drive/v3/files/{f['id']}", headers=h, timeout=30).ok)
    if n: print(f"  Drive : {n} fichier(s) supprimé(s) (anciens ou en double)", flush=True)
    return n


def avant_publication(e, n=2):
    """Jusqu'à n vidéos prêtes (pas encore publiques) par passage : Drive + demande de verdict à Gemini."""
    import subprocess, tempfile, datetime as dt
    from pathlib import Path
    from . import config
    vues = set(e.get("drive_vues2", [])); faites = 0
    maintenant = dt.datetime.now(ZoneInfo("Europe/Paris")).strftime("%Y-%m-%d %H:%M")
    for f in sorted((config.RACINE / "data" / "videos").glob("*/video.json")):
        if faites >= n: break
        try: v = json.loads(f.read_text())
        except Exception: continue
        if v["id"] in vues or not v.get("video_url") or str(v.get("date_prevue", "")) < maintenant: continue
        if v.get("statut") not in ("prete", "envoyee"): continue
        # 12/12 (leçon drive-quota-avant-depot) : le quota était regardé APRÈS le dépôt ; une fois les 4 du jour atteints,
        # la même vidéo partait dans le Drive à chaque passage (toutes les 6 min), puis était abandonnée sans être notée.
        if not reste(e, "avant_publication", 4): break
        liens = copie_legere(v, e)
        if not liens: continue
        lien, lien_p = liens
        if not autorise(e, "avant_publication", 4): break          # 4 vidéos par jour envoyées à Gemini (l'audit GitHub fait le reste)
        vues.add(v["id"]); faites += 1
        ecrire(f"MONTAGE AVANT PUBLICATION id={v['id']} — chaîne {v.get('compte')}, prévue {v.get('date_prevue')} (heure de Paris). "
               f"Regarde la vidéo (copie allégée < 10 Mo) : {lien}\nPlanche-contact (1 image par seconde) : {lien_p}\nTitre : {v.get('titre')}\nTexte dit : {v.get('script', '')[:1200]}\n"
               f"PLAN DE MONTAGE DU BOT (numéro | phrase dite | type | texte à l'écran | source) :\n{_plans(v)}\n"
               f"Réponds d'abord une ligne : « [GEMINI] VERDICT id={v['id']} : PUBLIER », ou « … : CORRIGEABLE : <résumé> » (défauts non graves : le bot "
               "corrige seul avec tes instructions, sans te redemander de regarder), ou « … : À CORRIGER : GRAVE <défaut> » (droits d'auteur, nudité, "
               "haine, fait inventé, hors sujet, écran ou son cassé : la vidéo est jetée). Puis UNE LIGNE [GEMINI] PAR DÉFAUT, instruction exacte "
               "au pixel près : plan n°, seconde (m:ss–m:ss), élément, zone de l'image, action ET valeur chiffrée (position en %, taille, durée, volume). "
               "Le bot NE VOIT PAS la vidéo : n'écris jamais « améliorer », ne suppose rien.")
        print(f"  envoyée à Gemini avant publication : {v['id']}", flush=True)
    e["drive_vues2"] = sorted(vues)[-500:]
    try: nettoyer_drive(e)
    except Exception as x: print("  nettoyage Drive :", _court(x, 150), flush=True)


def _plans(v):
    out = []
    for i, p in enumerate(v.get("plans") or [], 1):
        src = ", ".join(str(x.get("x") or x.get("image") or x.get("url") or "")[:70] + (f" @{x['debut']}s" if x.get("debut") is not None else "")
                        for x in (p.get("visuels") or [])[:2])
        out.append(f"{i} | {str(p.get('a', ''))[:90]} | {p.get('type', '')} | {p.get('texte', '')} | {src}")
    return "\n".join(out)[:3500] or "(aucun plan détaillé)"


def critiques_montage(doc):
    """Lignes [GEMINI…] qui critiquent un montage (réponse à MONTAGE AVANT PUBLICATION ou STATS + MONTAGE), jamais celles
    d'une relance : ce sont les seules qu'une relance de précision peut viser. 13/12 (flux Studio, relance de 19 h 16 qui
    citait « TEST STUDIO OK » comme une critique floue) : les réponses arrivent en bas du Doc, sous la dernière demande ;
    une réponse nommée est rattachée par son nom (VERDICT id= : contrôle de montage ; TRAITÉ id= : la demande de cette
    minute), seule une réponse sans nom l'est par sa place."""
    lignes = [l.strip() for l in (doc or "").splitlines()]
    tetes = {}
    for l in lignes:
        if l.startswith(("[BOT", "[CLAUDE", "[CRÉATEUR")):
            q, mot = _cle_message(l)
            if q: tetes.setdefault((q, mot), l[:200])
    montage = lambda t: "MONTAGE" in t and "RELANCE" not in t
    out, groupe, tete = set(), [], [""]
    def vider():
        if not groupe: return
        if not any(REP_NOMMEE.match(x) for x in groupe):           # ancienne façon : réponse collée sous sa question
            if montage(tete[0]): out.update(groupe)
        else:
            seg, verdict = [], False
            for x in groupe + [None]:
                if x is not None and re.match(r"\[GEMINI\]\s*VERDICT\s*id\s*=", x):
                    if verdict: out.update(seg)
                    seg, verdict = [x], True; continue
                if x is not None: seg.append(x)
                m = re.match(r"\[GEMINI\]\s*TRAITÉ\s*id\s*=\s*(.+)", x) if x is not None else None
                if m or x is None:
                    cible = tetes.get(_cle_message(m.group(1)), "") if m else ""
                    if verdict or montage(cible): out.update(y for y in seg if not re.match(r"\[GEMINI\]\s*TRAITÉ", y))
                    seg, verdict = [], False
        groupe.clear()
    for l in lignes:
        if not l: continue
        if l.startswith("[GEMINI"): groupe.append(l); continue
        vider()
        if l.startswith(("[BOT", "[CLAUDE", "[CRÉATEUR")): tete[0] = l[:200]
    vider()
    return out


FLOU = re.compile(r"\d+[,.]?\d*\s?s\b|\bplan\s?n?°?\s?\d|\d{1,3}\s?%|#[0-9a-f]{6}|\d+\s?(px|dB|ms)", re.I)


def relancer_si_flou(nouv):
    """09/12 (créateur : « réponses paresseuses, pas assez détaillées ; le bot ne voit pas ce qu'il fait ») : une critique
    sans repère précis (seconde, plan, %, px, dB, couleur) est renvoyée à Gemini avec une demande de précision.
    Une seule relance par réponse, au plus 3 par heure."""
    st = _etat(); rel = st.setdefault("relances", {})
    maint = datetime.datetime.now(datetime.timezone.utc)
    recentes = [t for t in rel.values() if maint - datetime.datetime.fromisoformat(t) < datetime.timedelta(hours=1)]
    # 10/12 : un refus de script ou un accusé de traitement n'est pas une critique de montage : rien à préciser
    floues = [l for l in nouv if l.startswith("[GEMINI]") and "VERDICT" not in l and "PUBLIER" not in l
              and not re.match(r"\[GEMINI\]\s*(REFUS|TRAITÉ|CURIOSITÉ)\b", l)   # 11/12 : un avis sur un dépôt non plus
              # 12/12 (relance d'une réponse de panne « Blocage … rien à faire ») : un diagnostic d'atelier non plus
              and not re.search(r"\b(blocage|atelier|panne|journal)\b", l, re.I)
              and not FLOU.search(l) and l[:120] not in rel]
    if not floues or len(recentes) >= 3: return
    for l in floues[:6]: rel[l[:120]] = maint.isoformat()
    _sauver_etat(st)
    # 12/12 : les lignes sont citées SANS leur étiquette [GEMINI] : citées telles quelles, elles faisaient croire au chat
    # que la demande était déjà répondue, et il ne répondait plus à rien.
    cite = lambda l: "« " + re.sub(r"^\[GEMINI[^\]]*\]\s*", "", l)[:300] + " »"
    ecrire("RELANCE PRÉCISION — tes critiques de montage ci-dessous sont trop vagues pour que le bot les applique sans "
           "erreur (il ne voit pas la vidéo). Réécris chacune au format strict d'un défaut (Doc « Règles complètes ») : plan n°, "
           "seconde exacte, zone de l'image, ce qu'on voit, problème, correction chiffrée (durée, %, px, dB, couleur, nom "
           "d'effet), puis pousse plus loin : ce qu'un monteur de Shorts à 10 M de vues ferait en plus.\n- "
           + "\n- ".join(cite(l) for l in floues[:6]))
    print(f"  {len(floues[:6])} réponse(s) floue(s) renvoyée(s) à Gemini pour précision", flush=True)


# 12/12 (leçon gemini-non-grave-lu-grave) : « défaut non grave, remonter une fois » contenait le mot « grave » et jetait la
# vidéo (MrBeast au Colisée, note 9,5, Glitch2fou). On retire d'abord ce qui est nié (« non grave », « aucun défaut grave »,
# « pas de nudité ») ; « mineur » ne compte que s'il désigne une personne (« défaut mineur » n'est pas grave) ; un texte
# « illisible » n'est grave que si c'est tout l'écran.
NIE = re.compile(r"\b(?:non|pas|aucun\w*|sans|ni|rien de|jamais)\b(?:(?!\bmais\b|\bpar contre\b|\bcependant\b)[\s\w'’-]){0,25}?"
                 r"(?:grav\w*|nudit\w*|haine|hors[- ]sujet|droits? d.auteur|content id|invent\w*|[ée]cran noir|son cass\w*)", re.I)
GRAVE = re.compile(r"\bgrave\b|nudit[ée]|sexuel|droits? d.auteur|content id|copyright|fait invent|\binvent[ée]e?s?\b|haine|racis|"
                   r"hors[- ]sujet|[ée]cran noir|son cass|(?:[ée]cran|image|vid[ée]o) (?:enti[èe]re(?:ment)? )?illisible|d[ée]mon[ée]tis|"
                   r"\b(?:un|une|des|d.un|d.une|le|la|les|aux?|enfant|personne|fille|gar[çc]on|ado\w*|jeune)\s+mineur\w*|"
                   r"\bmineur\w*\s+(?:identifiable|visible|reconnaissable|film[ée]|nomm[ée])", re.I)


def est_grave(texte):
    """Le défaut décrit par Gemini est-il dans la liste grave du créateur (règle 2), une fois retiré ce qui est nié ?"""
    t = NIE.sub(" ", str(texte or ""))
    from .controle import COPIE_CREATEUR              # 17/12 : la copie d'un autre créateur jette aussi
    return bool(GRAVE.search(t) or COPIE_CREATEUR.search(t))


def _remonter(f, v, texte, corrections):
    """Défaut non grave : la vidéo est remontée UNE fois avec les instructions exactes de Gemini (règle 2 du 09/12)."""
    import datetime as dt
    from . import config
    # 14/12 (chantier « montage juste ») : la correction n'est plus coupée à 400 caractères (l'action chiffrée est à la fin)
    # et devient des opérations exécutées sur les plans (corrections.py) ; le texte reste pour le réalisateur.
    v["retouches_monteur"] = [{"ou": "", "action": "correction de Gemini", "quoi": c[:1500]} for c in corrections[:12]]
    v["retouchee"] = 1; v["verdict_gemini"] = texte[:400]; v["statut"] = "a_fabriquer"
    try:
        from . import corrections as _c
        _c.corriger(v, [c[:1500] for c in corrections[:12]])
    except Exception as e: print(f"  corrections non exécutées ({type(e).__name__})", flush=True)
    f.write_text(json.dumps(v, ensure_ascii=False, indent=1))
    try:
        with (config.RACINE / "data" / "analyse" / "apprentissages.md").open("a") as fh:
            fh.write(f"\n- {dt.date.today().strftime('%d/%m/%Y')} · correction Gemini ({v.get('compte')}) : « {v.get('titre')} » — "
                     + " | ".join(corrections)[:600] + ". Appliquer aux prochaines vidéos.\n")
    except Exception: pass
    print(f"  remontée avec les instructions de Gemini : {v['id']} ({len(corrections)} correction(s))", flush=True)


def repecher_verdicts(maintenant=None):
    """12/12 (leçon gemini-non-grave-lu-grave, corrige aussi l'existant) : une vidéo jetée par le conseiller Gemini alors que
    son défaut n'est pas grave selon la lecture d'aujourd'hui revient en fabrication avec la correction de Gemini, une seule
    fois, si son créneau laisse le temps de la remonter (2 h) et qu'elle n'est pas déjà sur YouTube. → identifiants repêchés."""
    import datetime as dt
    from . import config
    maintenant = maintenant or dt.datetime.now(ZoneInfo("Europe/Paris"))
    limite = (maintenant + dt.timedelta(hours=2)).strftime("%Y-%m-%d %H:%M")
    faits = []
    for f in sorted((config.RACINE / "data" / "videos").glob("*/video.json")):
        try: v = json.loads(f.read_text())
        except Exception: continue
        r = str(v.get("raison_rejet") or "")
        if v.get("statut") != "rejete" or v.get("repechee") or v.get("youtube_id") or str(v.get("date_prevue", "")) < limite: continue
        if not r.startswith("conseiller Gemini avant publication : "): continue
        texte = r.split(" : ", 1)[1]
        if est_grave(texte): continue
        c = config.compte(v.get("compte")) or {}
        if c.get("actif") is False: continue
        v["repechee"] = maintenant.strftime("%Y-%m-%d %H:%M"); v["raison_rejet_levee"] = r; v.pop("raison_rejet", None)
        _remonter(f, v, texte, [texte])
        faits.append(v["id"])
    return faits


def verdicts(nouv):
    """09/12 (créateur : « Gemini donne les instructions au pixel près, le bot corrige, applique la règle et passe à la
    suite ; on ne jette pas ce qui est utilisable ») — règle fixe du 03/12 ajustée :
    « [GEMINI] VERDICT id=… : PUBLIER » → rien ; « : À CORRIGER : GRAVE … » (droits, nudité, haine, fait inventé, hors sujet,
    écran ou son cassé) → jetée et réécrite comme avant ; « : CORRIGEABLE : … » (défauts non graves) → la vidéo est remontée
    UNE fois avec les instructions exactes de Gemini (lignes qui suivent le verdict), vérifiée par le contrôle automatique,
    puis publiée sans repasser sous les yeux de Gemini ; le défaut devient une règle pour les prochaines vidéos."""
    import datetime as dt
    from . import config
    maintenant = dt.datetime.now(ZoneInfo("Europe/Paris")).strftime("%Y-%m-%d %H:%M")
    for i, l in enumerate(nouv):
        m = re.search(r"VERDICT id=([\w-]+)\s*:\s*(À CORRIGER|CORRIGEABLE)\s*:?\s*(.*)", l, re.I)
        if not m: continue
        f = config.RACINE / "data" / "videos" / m.group(1) / "video.json"
        if not f.exists(): continue
        v = json.loads(f.read_text())
        if str(v.get("date_prevue", "")) < maintenant or v.get("statut") in ("rejete", "publiee"): continue
        texte = m.group(3)
        if est_grave(texte):
            from . import verdict                  # 13/12 : le décideur unique jette et note (leçon decideur-unique)
            verdict.jeter(v, "conseiller Gemini avant publication : " + texte, "conseiller"); v["raison_rejet"] = v.get("rejet", "")
            f.write_text(json.dumps(v, ensure_ascii=False, indent=1))
            print(f"  jetée avant publication (Gemini, défaut grave) : {v['id']}", flush=True)
            continue
        suite = []
        for x in nouv[i + 1:]:
            if "VERDICT id=" in x or "TRAITÉ" in x: break
            if x.startswith("[GEMINI"): suite.append(x)
        _remonter(f, v, texte, suite or [texte])


def veille(minutes=4.0):
    """09/12 (créateur : « le bot aussi toutes les minutes ») : GitHub ne lance l'atelier que toutes les 5 min ;
    entre deux lancements, le bot relit le Doc chaque minute (dépôt public = minutes d'atelier gratuites)."""
    import time
    fin = time.time() + minutes * 60
    while time.time() + 60 < fin:
        time.sleep(60)
        try: recolter()
        except Exception as x: print("  veille :", _court(x, 200), flush=True)


def fichiers(dest="depot_gemini"):
    """09/12 : télécharge les fichiers (zip, images, sons…) que Gemini ou le créateur déposent dans le dossier Drive
    « Passerelle » (seul dossier visible du robot pont). Contenu NON FIABLE : relu par Claude avant tout usage, jamais exécuté."""
    s = _session(); out = Path(dest); out.mkdir(exist_ok=True)
    r = s.get("https://www.googleapis.com/drive/v3/files", params={
        "q": "mimeType != 'application/vnd.google-apps.document' and mimeType != 'application/vnd.google-apps.folder' and trashed = false",
        "fields": "files(id,name,size,mimeType,modifiedTime)", "pageSize": 100})
    r.raise_for_status()
    for f in r.json().get("files", []):
        if int(f.get("size") or 0) > 200_000_000 or f["mimeType"].startswith("application/vnd.google-apps"): continue
        nom = re.sub(r"[^\w.\-]", "_", f["name"])[:120]
        c = s.get(f"https://www.googleapis.com/drive/v3/files/{f['id']}", params={"alt": "media"}); c.raise_for_status()
        (out / nom).write_bytes(c.content); print("  fichier :", len(c.content), "octets", f["modifiedTime"], flush=True)


def diagnostic(s=None):
    """10/12 (créateur : « la passerelle est pleine, rien n'est supprimé ») : état du Doc, en CHIFFRES seulement (le journal
    des ateliers est public : jamais de contenu, jamais d'adresse e-mail)."""
    s = s or _session()
    r = s.get("https://www.googleapis.com/drive/v3/files", params={
        "q": "name contains 'Passerelle' and trashed = false", "fields": "files(id,name,mimeType,modifiedTime,parents)",
        "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"})
    r.raise_for_status()
    for f in r.json().get("files", []):
        print(f"  fichier {f['mimeType'].split('.')[-1]} modifié {f['modifiedTime'][:16]} dossiers {len(f.get('parents') or [])} id {f['id'][:6]}…", flush=True)
    i = doc_id(s)
    print("  Doc utilisé par le bot :", i[:6] + "…", flush=True)
    paras = []
    for b in s.get(f"https://docs.googleapis.com/v1/documents/{i}").json().get("body", {}).get("content", []):
        if "paragraph" in b:
            paras.append((b["startIndex"], b["endIndex"], "".join(e["textRun"]["content"] for e in b["paragraph"].get("elements", []) if "textRun" in e)))
    tot = paras[-1][1] if paras else 0
    k = next((n for n, p in enumerate(paras) if "FIN DES CONSIGNES" in p[2]), None)
    print(f"  taille totale {tot} caractères, {len(paras)} paragraphes", flush=True)
    print("  fin des consignes :", "absente" if k is None else f"au caractère {paras[k][1]} (paragraphe {k})", flush=True)
    import collections, re
    c = collections.Counter(re.match(r"\[[A-ZÉÈ-]+", t).group(0) for _, _, t in paras if re.match(r"\[[A-ZÉÈ-]+", t))
    print("  blocs :", dict(c), flush=True)
    dates = [m.group(1) for _, _, t in paras if (m := re.match(r"\[BOT (\d\d/\d\d \d\d:\d\d)", t))]
    print("  messages [BOT] :", len(dates), "du", dates[0] if dates else "-", "au", dates[-1] if dates else "-", flush=True)
    gros = sorted(((len(t), n) for n, (_, _, t) in enumerate(paras)), reverse=True)[:5]
    print("  5 plus gros paragraphes (longueur, rang) :", gros, flush=True)
    anc = [n for n, (_, _, t) in enumerate(paras) if re.search(r"\b0?5/12\b|5 décembre", t)]
    print("  paragraphes mentionnant le 5 décembre :", len(anc), "dont dans les consignes :", len([n for n in anc if k is not None and n <= k]), flush=True)


def recouvrements(v, debit=2.9, reparer=False):
    """10/12 (vidéo « il marque et s'excuse auprès de Ronaldo », jetée) : deux plans prenaient le même clip à 11 s et
    13,3 s ; le monteur ne remontre jamais un passage, il a donc repoussé le second, puis tous les suivants, et la voix
    ne décrivait plus l'image. → les paires de plans dont les passages du même clip se recouvrent (durée estimée au
    débit de la voix), à corriger AVANT d'envoyer.
    14/12 (relais de Chat) : Chat ne corrige pas ce défaut même avec deux réécritures. reparer=True décale le second
    passage juste après le premier (le contrôle du clip vérifie ensuite qu'il reste dans le clip) → liste des décalages."""
    texte, pos, plans, out = str(v.get("script") or ""), 0, v.get("plans") or [], []
    debuts = []
    for p in plans:
        i = texte.find(str(p.get("a") or "\0"), pos)
        if i >= 0: pos = i
        debuts.append(pos)
    pris = []
    for k, p in enumerate(plans):
        fin = debuts[k + 1] if k + 1 < len(plans) else len(texte)
        duree = max(1.0, len(texte[debuts[k]:fin].split()) / debit) + float(p.get("pause") or 0)
        vs = [w for w in p.get("visuels") or [] if isinstance(w, dict) and w.get("x") and isinstance(w.get("debut"), (int, float)) and not w.get("rappel")]
        for w in vs:
            long = duree / len(vs) * max(1.0, float(w.get("vitesse") or 1))
            d0 = float(w["debut"]); d1 = d0 + long
            for _ in range(len(pris) + 1):
                gene = [(j, a0, a1) for (x, a0, a1, j) in pris if x == w["x"] and d0 < a1 - 0.3 and d1 > a0 + 0.3]
                if not gene: break
                j, a0, a1 = gene[0]
                if not reparer:
                    out.extend(f"plans {j + 1} et {k + 1} : même clip, passages {b0:.1f}-{b1:.1f} s et {d0:.1f}-{d1:.1f} s qui se recouvrent"
                               for (j, b0, b1) in gene)
                    break
                ancien, d0 = d0, round(max(a1 for (_, _, a1) in gene) + 0.1, 1); d1 = d0 + long; w["debut"] = d0
                out.append(f"plan {k + 1} décalé de {ancien:.1f} à {d0:.1f} s (recouvrait le plan {j + 1})")
            pris.append((w["x"], d0, d1, k))
    return out


def verifier_relais(rid, fichier):
    """Pour le relais : complète et contrôle un script COMME le fera le bot, sans rien ranger. Affiche les reproches bloquants
    (à corriger avant d'envoyer) et les conseils. → nombre de reproches bloquants."""
    from . import config, qualite, redacteur as r
    f = ATTENTE() / f"{rid}.json"
    if not f.exists(): print("demande inconnue ou déjà traitée :", rid); return -1
    a = json.loads(f.read_text()); v = json.loads(Path(fichier).read_text()); v.pop("id", None)
    v = r.completer(v, a["cid"], config.themes().get(a["theme"], {}), a["mode"], a["matiere"], a["creneau"])
    from . import preuves, variete_image
    for f_ in preuves.reparer_ecran(v, a["matiere"]): print("  écran réparé :", f_)
    bloq, cons = qualite.controler(v, r.videos())
    print(f"« {v.get('titre')} » {len(str(v.get('script', '')).split())} mots, {len(v.get('plans') or [])} plans")
    bloq = list(bloq) + recouvrements(v) + variete_image.a_l_ecriture(v) + preuves.a_l_ecriture(v, a["matiere"])
    for b in bloq: print("  BLOQUANT :", b)
    for c in cons[:8]: print("  conseil :", c)
    if not bloq: print("  OK : prêt à envoyer")
    return len(bloq)
