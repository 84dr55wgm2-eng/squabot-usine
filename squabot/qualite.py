"""Contrôle qualité d'une vidéo écrite, avant fabrication : règles de strategie.yaml (durée, accroche, rythme,
titre, sources, variété). Bloquant = la vidéo ne part pas ; conseil = signalé à Claude."""
import json, re
from pathlib import Path
import yaml
from . import config, recette

STRATEGIE = recette.yaml("strategie")  # privé : donnees/recettes/strategie.yaml
MOTS_SECONDE = 2.6
SALUTS = re.compile(r"^(salut|bonjour|hello|hey|coucou|aujourd'hui on|dans cette vid)", re.I)
APPELS = re.compile(r"abonne[- ]toi|abonnez[- ]vous|abonne-vous|mets? un like|laisse un like|like la vid|lâche un like|pouce bleu|commente|partage la vid|envoie (?:ça|la) à|leave a like|subscribe|suscr[ií]bete|dale like", re.I)


def _debut(script, n=3):
    return " ".join(re.findall(r"\w+", script.lower())[:n])


def duree_clip(url):
    """Durée (s) des vidéos d'un post 𝕏 lue par la veille (data/x/vus/<id>/vu.json) ; None si inconnue."""
    import json
    try:
        f = config.RACINE / "data" / "x" / "vus" / str(url).rstrip("/").split("/")[-1].split("?")[0] / "vu.json"
        return sum(float(m.get("duree") or 0) for m in json.loads(f.read_text()).get("medias", []) if m.get("type") != "photo") or None
    except Exception: return None


def voix_refusee(v):
    """06/12 (leçon voix-gemini-seule) : seule la voix Gemini de la chaîne est publiée (secours VoxCPM2, Pocket, Edge,
    Kokoro refusés après écoute du créateur)."""
    u = v.get("voix_utilisee")
    if not u:   # fabriquée sans moteur noté = voix reprise d'un cache inconnu (leçon voix-cache-moteur) ; compilation : pas de voix
        return bool(v.get("video_url")) and v.get("type") != "compilation"
    return u in VOIX_SECOURS or not str(u).startswith("gemini")


# 06/12 (commentaire YouTube sur Mario Dragolos, 2 likes : « on voit que ça a été écrit par chat gpt, applique-toi plus »)
TICS_IA = re.compile(r"\bet là\b|l'a fait exprès|pour te surprendre|et le pire \?|accroche[sz]?-toi|accrochez-vous|plot twist|"
                     r"\bimagine[sz]?\b|tu ne vas pas (le )?croire|personne ne s'attendait|ce qui suit|le résultat est (bluffant|fou)|"
                     r"et ce n'est pas tout|mais attendez|spoiler|véritable (prouesse|exploit)|tout simplement (incroyable|fou)|"
                     r"un (détail|moment) que (personne|peu)|^.{0,60}, pourquoi \?$|ce boss existe vraiment|\bpréparez-vous\b", re.I | re.M)


def sonne_ia(script):
    """Ce script sonne-t-il écrit par une IA ? → liste des raisons (vide = ok). Tics de formule, ou cadence de liste :
    toutes les phrases de la même longueur, sans aucune réaction ni avis."""
    raisons = [m.group(0) for m in TICS_IA.finditer(script or "")]
    ph = [x for x in re.split(r"(?<=[.!?…])\s+|\n+", script or "") if x.strip()]
    longs = [len(x.split()) for x in ph]
    if len(longs) >= 6:
        moy = sum(longs) / len(longs); ec = (sum((l - moy) ** 2 for l in longs) / len(longs)) ** .5
        if ec < 2.0 and max(longs) <= 11: raisons.append(f"cadence de liste ({len(longs)} phrases de {min(longs)} à {max(longs)} mots)")
    return raisons


SEXUEL = re.compile(r"soutien[- ]gorge|\bseins?\b|poitrine|culotte|sous[- ]v[êe]tement|string|nue?s?\b|d[ée]shabill|"
                    r"tripot|attouchement|\bpervers|fan[- ]?service|ecchi|hentai|toucha?(nt|e|er)? (son|sa|ses) (corps|poitrine|seins)")
MINEUR = re.compile(r"[ée]coli[èe]re?s?|coll[ée]gien(ne)?s?|lyc[ée]en(ne)?s?|\blyc[ée]e\b|\bcoll[èe]ge\b|uniforme scolaire|"
                    r"\b[ée]l[èe]ves?\b|\banime\b|\bmanga\b|\bado(lescent)?e?s?\b|\bmineure?s?\b|\benfants?\b|gamine?s?\b|\bfillette")


VOIX_SECOURS = ("pocket", "edge", "kokoro", "edge-multi", "voxcpm-timbre", "voxcpm-autre")   # 06/12 : toute voix ≠ voix de la chaîne


# 09/12 (leçon titre-morceau-de-json : Story2fou a publié « formule_accroche": "question » comme titre) : un titre
# qui contient un morceau de JSON (guillemets droits, clé_avec_tiret_bas, crochets, accolades) est refusé partout.
TITRE_CASSE = re.compile(r'["\[\]{}<>\\]|\b[a-z]+_[a-z_]+\b|^[\s,:;.\-]|[,:;\-]\s*$')


def titre_casse(t):
    t = str(t or "").strip()
    return not t or len(t) < 8 or bool(TITRE_CASSE.search(t))


def theme_de(v):
    """12/12 (leçon theme-de-la-video) : une vidéo se juge avec le thème pour lequel elle a été écrite, sinon celui de la
    chaîne. Changer la niche d'une chaîne (Frigo Drama : cuisine → people) ne jette pas son stock déjà prêt : on bascule
    sans jour vide."""
    return v.get("theme") or config.comptes().get(v.get("compte"), {}).get("theme")


def fourchette_mots(v, fmt=None):
    """13/12 (leçon longueur-meme-source) : la fourchette de mots d'un Short, lue à la même source que la consigne
    d'écriture du rédacteur : réglage de la chaîne, puis du thème, puis de la stratégie. Avant, le contrôle ignorait le
    réglage de la chaîne : la chaîne foot écrit 55 à 95 mots (11/12) et le contrôle en exigeait 65, scripts refusés à tort."""
    fmt = fmt or STRATEGIE["durees"]["short"]
    c = config.comptes().get(v.get("compte"), {}) or {}
    th = config.themes().get(theme_de(v), {}) or {}
    return tuple(c.get("mots") or th.get("mots") or fmt["mots"])


def hors_theme(v):
    """Les règles de SUJET de la chaîne, vérifiables sans fabrication : titre interdit, mot du thème obligatoire, sujet
    d'une autre chaîne. 12/12 : sert aussi au rédacteur, qui les rejoue sur son stock avant de compter ses créneaux."""
    c = {**config.comptes().get(v.get("compte"), {}), "theme": theme_de(v)}
    th = config.themes().get(c.get("theme"), {}) or {}
    script = (v.get("script") or "").strip()
    out, texte = [], f"{v.get('titre', '')} {script[:300]}"
    if th.get("titre_interdit") and re.search(th["titre_interdit"], v.get("titre", ""), re.I):
        out.append(f"titre refusé sur cette chaîne (comparatif / fiche d'info qui floppe) : « {v.get('titre')} » — un humain et un enjeu")
    # 07/12 (leçon sujet-du-theme : un clip GTA écrit pour Frigo Drama, chaîne de bouffe) : le sujet de la chaîne est
    # vérifié par le code — un mot du thème obligatoire, les sujets des autres chaînes interdits.
    if th.get("mots_requis") and not re.search(th["mots_requis"], texte, re.I):
        out.append(f"hors sujet pour cette chaîne ({th.get('nom', c.get('theme'))}) : aucun mot du thème dans le titre ni le début du script")
    # 07/12 (leçon source-lue-par-le-controle : NickEh30 « GTA 6'da hapishaneye… » publié sur Glitch2fou, zéro GTA ; le
    # script ne disait pas « GTA ») : le texte des tweets sources est lu avec le titre et le script.
    texte = f"{texte} {textes_sources(v)}"
    if th.get("sujet_interdit") and re.search(th["sujet_interdit"], texte, re.I):
        out.append(f"sujet d'une autre chaîne : « {re.search(th['sujet_interdit'], texte, re.I).group(0)} » interdit sur {th.get('nom', c.get('theme'))}")
    return out


# 13/12 (leçon plan-sans-type) : un script de Gemini avait 4 plans sans « type » ni « visuels » (« Irlande », la chaîne foot) ;
# le contrôle l'avait accepté et la fabrique s'arrêtait à chaque passage sur « Plan 1 : type « None » inconnu ».
# Même lecture du type ici et dans la fabrique : ce que le contrôle accepte, la fabrique sait le montrer.
TYPES_PLAN = ("titre", "photo", "illustration", "fiche", "compteur", "score", "video")


def type_plan(p):
    """Type d'un plan tel que la fabrique le lit : nettoyé ; un plan qui porte des visuels, une scène ou un motion design
    est une illustration."""
    t = str((p or {}).get("type") or "").strip().lower()
    if t not in TYPES_PLAN and ((p or {}).get("visuels") or (p or {}).get("scene") or isinstance((p or {}).get("motion"), dict)):
        t = "illustration"
    return t


MOTS_TITRE_COMMUNS = {"quand", "pourquoi", "comment", "voici", "cette", "apres", "avant", "enfin", "encore", "elle", "ils",
                      "elles", "leur", "tout", "toute", "personne", "quel", "quelle", "les", "des", "une", "son", "ses", "qui"}


def nom_jamais_dit(titre, script):
    """15/12 (leçon nom-du-sujet-dit, vidéo Vinícius : la voix ne disait que « sa star ») : True si le titre porte des
    noms propres ou sigles (mot à majuscule de 3 lettres ou plus) et que le script n'en prononce AUCUN."""
    import unicodedata
    def n(t): return "".join(c for c in unicodedata.normalize("NFD", str(t).lower()) if unicodedata.category(c) != "Mn")
    noms = [re.split(r"['’]", w)[-1] for w in re.findall(r"[A-ZÉÈÀÂÎÔÛÇ][\w’'-]{2,}", str(titre or ""))]
    noms = [w for w in noms if len(w) >= 3 and n(w) not in MOTS_TITRE_COMMUNS]
    s = n(script)
    return bool(noms) and not any(re.search(r"\b" + re.escape(n(w)) + r"\b", s) for w in noms)


def portes(v, m=None):
    """AUDIT-4PORTES-1812@1 (Squa, 18/12) : portes bloquantes sur les MESURES d'une vidéo finie (`m`, sinon v["portes"],
    sinon controle.mesures). Une mesure absente n'est pas jugée ici (la fabrication ou publier.mesurer_portes la prend).
    → liste de motifs (vide = passe)."""
    if m is None: m = v.get("portes") or ((v.get("controle") or {}).get("mesures") if isinstance(v.get("controle"), dict) else None) or {}
    out, d = [], m.get("duree")
    longue = v.get("type") == "compilation" or v.get("format") == "long"
    try:
        if d is not None and not longue and float(d) < 15:
            out.append(f"écran cassé : Short trop court, {float(d):.1f} s réelles (minimum 15 s)")
        if d is not None and v.get("duree") and abs(float(d) - float(v["duree"])) > 0.1 * float(v["duree"]):
            out.append(f"écran cassé : vidéo tronquée, {float(d):.1f} s réelles pour {float(v['duree']):.1f} s prévues")
    except (TypeError, ValueError): pass
    # PORTES-VISIBLES-1912@1 : durée nulle (fichier vide ou cassé) = refus, Short comme format long
    try:
        if (d is not None and float(d) <= 0) or ("duree" in v and v["duree"] is not None and float(v["duree"]) <= 0):
            out.append("écran cassé : durée de 0 s (fichier vide ou absent)")
    except (TypeError, ValueError): pass
    if "lufs" in m and (m["lufs"] is None or float(m["lufs"]) <= -50):
        out.append("son cassé : son absent ou muet" + (f" ({float(m['lufs']):.0f} LUFS)" if m["lufs"] is not None else ""))
    if (m.get("silence_max_s") or 0) > 2:
        out.append(f"son cassé : silence de {float(m['silence_max_s']):.1f} s (plus de 2 s)")
    return out


CODE_VISIBLE = re.compile(r'["{}]|formule_|_accroche')


def portes_visibles(v):
    """PORTES-VISIBLES-1912@1 (Squa, 19/12) : ce que le public VOIT. Titre ou description avec un morceau de code ou de
    JSON, ou un ancien nom d'une de nos chaînes (titre, description, voix sous-titrée, textes à l'écran) → refus."""
    out = []
    for k in ("titre", "description"):
        t = str(v.get(k) or "")
        if CODE_VISIBLE.search(t): out.append(f"{k} cassé (morceau de code ou de JSON) : « {t[:80]} »")
    anciens = {n for c in (config.comptes() or {}).values() if isinstance(c, dict) for n in (c.get("anciens_noms") or [])}
    vus = " ".join([str(v.get(k) or "") for k in ("titre", "description", "script")]
                   + [str(p.get(k) or "") for p in (v.get("plans") or []) if isinstance(p, dict) for k in ("texte", "titre")])
    for n in sorted(anciens):
        formes = {n, n.upper()} | ({n.lower()} if any(ch.isdigit() for ch in n) else set())   # tel quel, en capitales, story2fou
        if n and any(re.search(r"(?<!\w)" + re.escape(f) + r"(?!\w)", vus) for f in formes):
            out.append(f"ancien nom de chaîne « {n} » visible (titre, description ou écran)")
    return out


def controler(v, autres=()):
    """Renvoie (bloquants, conseils) pour une vidéo et les autres vidéos du même compte."""
    if v.get("refus"): return [v["refus"]], []
    if v.get("type") == "compilation":       # PORTES-VISIBLES-1912@1 : une compilation passe aussi les portes visibles
        b, c = controler_compilation(v)
        return b + portes(v, v.get("portes") or None) + portes_visibles(v), c
    bloq, cons = [], []
    # 18/12 (VIDEO-1S-1812@1) : la durée réelle mesurée au contrôle doit égaler la durée prévue (± 10 %) ; rejoué sur le
    # stock programmé (revoir_programmees) : une vidéo tronquée est retirée et refabriquée
    # AUDIT-4PORTES-1812@1 : + Short ≥ 15 s, son présent, aucun silence > 2 s (qualite.portes)
    mes = ((v.get("controle") or {}).get("mesures") or {}) if isinstance(v.get("controle"), dict) else {}
    bloq += portes(v, {k: mes[k] for k in ("duree", "lufs", "silence_max_s") if k in mes})
    bloq += portes_visibles(v)
    # 18/12 (leçon auteur-du-clip-trie-a-la-source) : un plan pris à une page de reprise ou à un créateur = copie, défaut
    # grave ; rejoué sur le stock pas encore sorti (correctif rétroactif)
    try:
        from . import auteurs
        refuses = auteurs.clips_refuses(v)
        for url, raison in refuses[:3]:
            bloq.append(f"droits : clip {url} : {raison}" if "monde entier" in raison
                        else f"copie : clip {url} repris d'une {raison} ; il faut les images originales du moment")
        # AUDIT-4PORTES-1812@1 (porte c) : source_type officiel ou témoin obligatoire sur chaque clip monté
        deja = {u for u, _ in refuses}
        for url, t in [x for x in auteurs.source_non_admise(v) if x[0] not in deja][:3]:
            bloq.append(f"droits : clip {url} de source « {t} », ni officielle ni témoin : droits non prouvés")
    except Exception as e:
        cons.append(f"auteurs des clips non vérifiés ({e})")
    # 19/12 (Vigie PR n° 1 #7868706091, Chef ; leçon fait-prouve-par-source-datee) : une actualité n'est vraie que si une
    # source DATÉE confirme le fait lui-même (qui, quoi, quand) ; sinon la vidéo est jetée et le créneau réécrit (Zidane :
    # propos de juillet racontés comme une nouvelle en décembre). Rejoué sur le stock pas encore sorti.
    try:
        from . import actu_sortie
        m = actu_sortie.verifier_fait(v)
        if m and actu_sortie.mode_fait() == "observer":
            cons.append("observé, non appliqué : " + m); print(f"fait-prouve observer {v.get('id')} : {m[:160]}", flush=True)
        elif m: bloq.append(m)
    except Exception as e:
        cons.append(f"preuve du fait non vérifiée ({type(e).__name__})")
    # 14/12 (leçon niche-et-nom-a-jour) : vidéo de l'ancienne niche programmée sur la chaîne qui en a changé = hors sujet ;
    # vidéo fabriquée avant le changement de nom de la chaîne = ancien nom à l'écran, à refaire
    try:
        from . import niche
        th = niche.theme(v.get("compte")) if v.get("compte") else None
        if th and v.get("theme") and v["theme"] != th:
            bloq.append(f"hors sujet : vidéo de l'ancienne niche « {v['theme']} » (la chaîne parle maintenant de « {th} »)")
        ren = str((config.comptes().get(v.get("compte")) or {}).get("renomme_le") or "")
        if (ren and v.get("fabriquee_le") and v.get("statut") in ("prete", "envoyee", "a_valider", "a_verifier")
                and str(v["fabriquee_le"])[:16] < ren[:16]):   # à refabriquer : la date sera refaite
            bloq.append(f"ancien nom de la chaîne possible à l'écran : fabriquée le {str(v['fabriquee_le'])[:16]}, chaîne renommée le {ren[:16]} (UTC)")
    except Exception as e:
        cons.append(f"niche et nom de la chaîne non vérifiés ({e})")
    script = (v.get("script") or "").strip()
    lignes = [l.strip() for l in script.split("\n") if l.strip()]
    if script and nom_jamais_dit(v.get("titre"), script):      # 15/12 (leçon nom-du-sujet-dit)
        msg = (f"nom du sujet jamais dit : le titre nomme {v.get('titre')!r} mais la voix ne prononce aucun de ses noms ; "
               "dire le nom (ou le sigle) dès la première phrase")
        (cons if v.get("fabriquee_le") else bloq).append(msg)
    n = len(script.split())
    fmt = STRATEGIE["durees"]["short"]
    if v.get("format", "short") == "short":
        lo, hi = fourchette_mots(v, fmt)   # 13/12 (leçon longueur-meme-source) : comme la consigne d'écriture
        if any(p.get("pause") for p in v.get("plans") or []) or any((w or {}).get("x") for p in v.get("plans") or [] for w in p.get("visuels") or []):
            lo = min(lo, 45)                                    # vidéo de clips : la durée vient des clips et des pauses
        if v.get("court") or v.get("experience") == {"variable": "duree", "valeur": "court"}: lo = min(lo, 40)                    # clip source court : vidéo courte plutôt que des images figées
        if n < lo: bloq.append(f"script trop court : {n} mots (minimum {lo}, soit ~{lo / MOTS_SECONDE:.0f} s)")
        if n > hi + 25: bloq.append(f"script trop long : {n} mots (maximum {hi})")
        elif n > hi: cons.append(f"script un peu long : {n} mots (cible {lo}-{hi})")
    plans = v.get("plans") or []
    sans_type = [i + 1 for i, p in enumerate(plans) if type_plan(p) not in TYPES_PLAN]
    if sans_type:
        bloq.append(f"plan(s) {sans_type} sans type connu ni visuel : la fabrique ne peut rien y montrer ; donne à chacun "
                    f"un « type » ({', '.join(TYPES_PLAN)}) et ses « visuels »")
    sans_a = [i + 1 for i, p in enumerate(plans) if "a" not in (p or {})]   # comme la fabrique
    if sans_a: bloq.append(f"plan(s) {sans_a} sans « a » (les mots du script où le plan commence)")
    # 05/12 (leçon limites-du-theme, Glitch2fou : 6 vidéos GTA de suite alors que la consigne disait « au plus 1 sur 5 »,
    # et des comparatifs « X humilie Y » qui floppent) : les limites du thème sont appliquées par le code, pas par l'IA.
    th = config.themes().get(theme_de(v), {}) or {}
    bloq += hors_theme(v)
    texte = f"{v.get('titre', '')} {script[:300]} {textes_sources(v)}"
    for lim in th.get("limites") or []:
        if not re.search(lim["motif"], texte, re.I): continue
        sur, mx = int(lim.get("sur", 5)), int(lim.get("max", 1))
        vivants = [a for a in autres if a.get("id") != v.get("id") and a.get("compte") == v.get("compte")
                   and a.get("statut") not in ("rejete", "perimee", "remplacee")]
        recents = sorted(vivants, key=lambda a: str(a.get("date_prevue") or ""))[-(sur - 1):] if sur > 1 else []
        n_m = sum(1 for a in recents if re.search(lim["motif"], f"{a.get('titre', '')} {(a.get('script') or '')[:300]}", re.I))
        if n_m >= mx:
            bloq.append(f"trop de « {lim.get('nom', lim['motif'])} » : déjà {n_m} sur les {len(recents)} dernières vidéos (max {mx} sur {sur}) : autre sujet")
    # 05/12 (leçon voix-secours-programmee, manège WTF Club) : voix de secours (Pocket, Edge, Kokoro) = pas la voix de la
    # chaîne et mots écorchés (« harnais » → « armée ») → on refait la voix, même pour une vidéo déjà programmée
    # 06/12 (créateur : « toujours la même voix ») : drama compris (Edge par perso = d'autres voix)
    if voix_refusee(v):
        bloq.append(f"voix de secours « {v.get('voix_utilisee') or 'inconnue'} » : ce n'est pas la voix de la chaîne, refaire la voix")
    # 04/12 (refonte) : brouillon cassé de l'IA de secours (Slingshot : 0 plan, script coupé « Abonne-toi pour d »)
    if not plans: bloq.append("aucun plan : renvoyer la liste « plans » complète")
    # 04/12 (leçon un-seul-clip, régression Iron Man) : vérifié dès l'écriture, pas après fabrication
    sources = {w.get("x") for p in plans for w in p.get("visuels") or [] if (w or {}).get("x")}
    mini = int((config.themes().get(v.get("theme")) or {}).get("clips_mini") or 0)     # 12/12 : vient du thème
    if mini and plans and len(sources) < mini:
        bloq.append(f"seulement {len(sources)} clip(s) différent(s) : ce thème en demande au moins {mini}")
    # 04/12 (leçon clips-trop-courts, tir à l'arc : 6 s de clip pour 21 s de voix → 15 s d'écran noir)
    besoin = n / MOTS_SECONDE
    if sources and all((w or {}).get("x") for p in plans for w in p.get("visuels") or []) and besoin:
        dispo = sum(d for d in (duree_clip(x) for x in sources) if d)
        if 0 < dispo < 0.6 * besoin:
            bloq.append(f"clips trop courts : {dispo:.0f} s de clip pour ~{besoin:.0f} s de voix : ajouter des clips différents ou raccourcir")
    if script and not re.search(r"[.!?…»\"')]\s*$", script): bloq.append("script coupé en plein milieu : finir la dernière phrase")
    try:                                  # 10/12 (leçon mot-qui-n-existe-pas, « vousisseriez-vous » lu et sous-titré sur Story2fou)
        from . import orthographe
        faux = orthographe.mots_inconnus(script, " ".join(str(v.get(k) or "") for k in ("titre", "description", "sujet")))
        if faux: bloq.append("mot qui n'existe pas : " + ", ".join(f"« {w} »" for w in faux[:4]) + " : corriger l'orthographe ou employer un mot courant")
    except Exception as e: print("  orthographe :", str(e)[:100], flush=True)
    # 05/12 (leçon fin-moment-fort, manège WTF : « le clip coupe trop tôt à la fin ») : chaque plan de clip doit avoir
    # assez de clip après son "debut" pour toute sa phrase (+ pause), sinon l'image s'arrête avant la voix.
    mots_s = [_n for _n in re.findall(r"[\wÀ-ÿ'’-]+", script.lower())]
    def _pos(a):
        c = re.findall(r"[\wÀ-ÿ'’-]+", str(a or "").lower())[:4]
        return next((i for i in range(len(mots_s)) if c and mots_s[i:i + len(c)] == c), None)
    reperes = [(_pos(p.get("a")), i, p) for i, p in enumerate(plans)]
    reperes = [r for r in reperes if r[0] is not None]
    # 11/12 (Blanc/Nasri jetée au recontrôle pour « ~1 s » d'écart ESTIMÉ, alors que la vidéo finie était bonne) : cette
    # règle prévoit, avant fabrication, si le clip suffira. Une fois la vidéo fabriquée, c'est l'image réelle qui juge
    # (image figée, écran noir) : l'estimation ne jette plus une vidéo déjà faite.
    if v.get("video_url"): reperes = []
    for k, (pos, i, p) in enumerate(reperes):
        fin_mots = reperes[k + 1][0] if k + 1 < len(reperes) else len(mots_s)
        besoin_p = max(0, fin_mots - pos) / MOTS_SECONDE + float(p.get("pause") or 0)
        for w in p.get("visuels") or []:
            if not (w or {}).get("x") or w.get("debut") is None: continue
            d = duree_clip(w["x"])
            if d and float(w["debut"]) + besoin_p / float(w.get("vitesse") or 1) > d + 0.3:
                bloq.append(f"plan {i + 1} : le clip s'arrête à {d:.0f} s mais la phrase va jusqu'à ~{float(w['debut']) + besoin_p:.0f} s : "
                            "prendre un \"debut\" plus tôt (le moment fort en entier)")
    if v.get("verite") == "verifiee" and any("x.com/" in str(s) for s in v.get("sources") or []) and plans:
        # 02/12 (créateur) : une actu avec des clips de l'événement se MONTRE, elle ne défile pas en photos
        n_clip = sum(1 for p in plans if any((w or {}).get("x") for w in p.get("visuels") or []))
        if n_clip < max(1, -(-len(plans) // 3)):     # 13/12 (M0-04) : un tiers arrondi au-dessus, au moins 1 (avant : 3 exigés)
            bloq.append(f"seulement {n_clip} plan(s) sur {len(plans)} montrent les clips fournis : au moins un tiers")
        # 13/12 (leçon carte-3d-pas-image-fixe) : nos cartes animées (motion du plan ou d'un visuel : titre 3D, podium,
        # compteur) sont du motion design, pas une image fixe ; les compter jetait des vidéos finies (Orelsan, Ninho, Kameto)
        fixes = [i + 1 for i, p in enumerate(plans) if p.get("type") in ("photo", "illustration")
                 and not isinstance(p.get("motion"), dict) and not p.get("scene")
                 and not any((w or {}).get("x") or (w or {}).get("recherche") or isinstance((w or {}).get("motion"), dict)
                             for w in p.get("visuels") or [])]
        if fixes: bloq.append(f"plans {fixes} : image sans clip ni personne nommée (interdit), mettre un clip ou un score")
    p0 = (v.get("plans") or [{}])[0]
    if p0.get("type") in ("titre", "fiche", "compteur"):     # 02/12 (créateur) : 1re seconde floue et figée → 1 vue
        bloq.append("premier plan = carton de texte : la 1re seconde doit montrer le clip en mouvement (le moment le plus fort), "
                    "le texte se pose PAR-DESSUS via « texte » sur un plan illustration")
    if lignes and len(lignes[0].split()) > 10: cons.append(f"accroche trop longue : {len(lignes[0].split())} mots (10 max)")
    if script and v.get("plans"):            # chaque plan et chaque tampon doivent se retrouver dans le script
        from .voix import _norm
        mots_s = [x for x in (_norm(m) for m in script.split()) if x]   # leçon plan-a-ponctuation
        def present(frag, depuis=0):
            cible = [_norm(x) for x in frag.split() if _norm(x)]
            if not cible: return depuis
            return next((k for k in range(depuis, len(mots_s)) if mots_s[k:k + len(cible)] == cible
                         or (len(cible[0]) > 3 and mots_s[k].endswith(cible[0]))), None)
        pos = 0
        for k, p in enumerate(v["plans"][1:], 2):
            j = present(p.get("a", ""), pos)
            if j is None: bloq.append(f"plan {k} : « {p.get('a')} » introuvable dans le script (dans l'ordre)")
            else: pos = j
            t = p.get("tampon")
            if t and present(t.get("a", t.get("texte", ""))) is None:
                bloq.append(f"plan {k} : tampon « {t.get('a', t.get('texte'))} » absent du script")
    if lignes:
        premiere = lignes[0]
        if len(premiere.split()) > 12: cons.append(f"accroche trop longue ({len(premiere.split())} mots, 12 max) : « {premiere[:60]} »")
        if SALUTS.match(premiere): bloq.append("l'accroche commence par une salutation ou une introduction")
    # appel à l'action : obligatoire, mais à la fin (jamais dans l'accroche, ça fait fuir)
    mots_s = script.split()
    debut_txt = " ".join(mots_s[:max(1, len(mots_s) // 4)]); fin_txt = " ".join(mots_s[-max(1, len(mots_s) * 3 // 10):])
    if APPELS.search(debut_txt): bloq.append("appel à s'abonner dans le premier quart du script : le garder pour la fin")
    # 04/12 (créateur) : l'appel n'est plus obligatoire à la fin ; UNE seule action à la fois
    sortes = {k for k, m in (("abonne", r"abonne"), ("like", r"\blike\b|pouce bleu"), ("commente", r"en commentaire|en com\b"),
                              ("partage", r"partage la vid|partage-la|envoie (?:ça|la) à")) if re.search(m, script, re.I)}
    if len(sortes) > 1: bloq.append(f"plusieurs appels à l'action ({', '.join(sorted(sortes))}) : une seule action par vidéo")
    titre = v.get("titre", "")
    if not titre: bloq.append("titre manquant")
    elif titre_casse(titre): bloq.append(f"titre cassé (morceau de code ou de JSON) : « {titre} »")
    ia = sonne_ia(script)
    if len(ia) >= 2:     # leçon ecrit-comme-une-ia
        bloq.append(f"le script sonne écrit par une IA ({' ; '.join(ia[:4])}) : réécrire comme un vrai fan qui raconte à un pote")
    # 06/12 (leçon jamais-sexualiser-un-mineur) : corps, sous-vêtements ou gestes déplacés + personnage pouvant être
    # mineur (écolière, lycéen, uniforme scolaire, anime de lycée…) = sujet interdit, jeté quel que soit le ton
    tout_txt = f"{titre} {script} {v.get('description', '')}".lower()
    if SEXUEL.search(tout_txt) and MINEUR.search(tout_txt):
        bloq.append("sujet interdit : allusion sexuelle ou au corps avec un personnage pouvant être mineur (écolier, lycée, anime scolaire)")
    elif len(titre) > STRATEGIE["titre_miniature"]["titre_max_car"]: cons.append(f"titre trop long ({len(titre)} car.)")
    if v.get("verite") == "verifiee" and len(v.get("sources") or []) < 2: bloq.append("sujet vérifié avec moins de 2 sources")
    if not v.get("description"): cons.append("description manquante")
    # rythme : un plan ne doit pas rester plus de ~5 s
    mots = script.split(); pos = []
    texte = " ".join(mots).lower()
    for p in v.get("plans", []):
        i = texte.find(str(p.get("a", "")).lower())
        if i >= 0: pos.append(len(texte[:i].split()))
    pos = sorted(set(pos)) + [n]
    for a, b in zip(pos, pos[1:]):
        if (b - a) / MOTS_SECONDE > 6: cons.append(f"plan de ~{(b - a) / MOTS_SECONDE:.0f} s vers « {' '.join(mots[a:a + 4])} » : couper en deux"); break
    # 05/12 (leçon clip-montrable-avant-ecriture) : un clip 𝕏 dont presque rien n'est montrable (sous-titres incrustés,
    # noir, flou) est refusé dès l'écriture ; un début qui tombe sur un passage abîmé est signalé.
    for p in v.get("plans") or []:
        for w in p.get("visuels") or []:
            if not isinstance(w, dict) or not w.get("x"): continue
            pid = str(w["x"]).rstrip("/").split("/")[-1].split("?")[0]
            f = config.RACINE / "data" / "x" / "vus" / pid / "vu.json"
            try: m = [x for x in json.loads(f.read_text()).get("medias", []) if x.get("type") == "video"]
            except Exception: continue
            k = int(w.get("media", 1)) - 1
            mo = (m[k] if 0 <= k < len(m) else {}).get("montrable") or {}
            dmax = (m[k] if 0 <= k < len(m) else {}).get("duree") or 0
            from .x import DUREE_MAX_CLIP
            if dmax > DUREE_MAX_CLIP:              # 07/12 (leçon clip-pas-compilation)
                msg = f"clip {pid} : vidéo de {dmax / 60:.0f} min (compilation) — prends UN clip court"
                if msg not in bloq: bloq.append(msg)
                continue
            if "plus_long_s" not in mo: continue
            if mo["plus_long_s"] < 3:
                bloq.append(f"clip {pid} : presque rien de montrable ({mo.get('defauts')}) — prends un autre clip"); continue
            d0 = float(w.get("debut") or 0)
            if mo.get("propres") and not any(a - 0.01 <= d0 < b - 1 for a, b in mo["propres"]):
                cons.append(f"clip {pid} : début {d0:g} s sur un passage abîmé ; passages propres : {mo['propres']}")
    # variété (politique contenu inauthentique) : voir variete.py
    from .variete import comparer
    b2, c2 = comparer(v, autres); bloq += b2; cons += c2
    debut = _debut(script)
    for o in list(autres)[-10:]:
        if debut and _debut(o.get("script") or "") == debut: cons.append(f"même début d'accroche que « {o.get('titre', '?')} » : varier"); break
    if v.get("forme") and v["forme"] not in STRATEGIE["formats"]: cons.append(f"forme « {v['forme']} » inconnue")
    for o in autres:
        if o.get("remplacee_par") or o.get("statut") == "remplacee" or (v.get("remplace") and o.get("youtube_id") == v["remplace"]):
            continue                                   # 05/12 : une version corrigée garde le titre de celle qu'elle remplace
        if o.get("titre", "").strip().lower() == titre.strip().lower(): bloq.append(f"titre identique à une vidéo existante"); break
    # 06/12 (leçon correctif-retroactif) : un épisode de série écrit avant une règle repasse la règle de redite
    if v.get("serie") or v.get("theme") == "drama-objets":
        try:
            from . import drama
            bloq += drama.redite_video(v)
        except Exception as e: cons.append(f"contrôle de redite impossible : {e}")
    try:                                     # 13/12 (leçon hors-sujet-majoritaire) : rejoué sur le stock non sorti
        from . import controle as _ctl
        hs = _ctl.hors_sujet_majoritaire(v)
        if hs: bloq.append(hs)
    except Exception as e: print("  hors-sujet non relu :", str(e)[:80], flush=True)
    try:                                     # 13/12 (leçon details-dans-les-sources) : rejoué sur le stock non sorti
        from . import preuves
        d = config.RACINE / "data" / "videos" / str(v.get("id") or "")
        try: meme = json.loads((d / "video.json").read_text()).get("script") == v.get("script")
        except Exception: meme = False                  # vidéo pas encore rangée (ou même nom, autre script) : rien à relire
        for ph, a in (preuves.relire(v, d) if meme else []):
            bloq.append("détail absent des sources : " + ", ".join(f"« {x} »" for x in a) + f" dans « {ph[:80]} »")
    except Exception as e: print("  preuves non relues :", str(e)[:80], flush=True)
    return bloq, cons


def tout_controler():
    """Toutes les vidéos à fabriquer. Renvoie la liste des problèmes bloquants (texte)."""
    racine = config.RACINE / "data" / "videos"
    vids = sorted(((json.loads(f.read_text()), f.parent.name) for f in racine.glob("*/video.json")), key=lambda x: x[1]) if racine.exists() else []
    problemes = []
    for i, (v, d) in enumerate(vids):
        if v.get("statut") != "a_fabriquer": continue
        autres = [o for o, od in vids[:i] if o.get("compte") == v.get("compte")]
        bloq, cons = controler(v, autres)
        for b in bloq: problemes.append(f"{d} : {b}")
        for c in cons: print(f"conseil — {d} : {c}")
    return problemes


def controler_compilation(v):
    """06/12 (créateur : « les vidéos longues n'ont pas de miniature… certaines sont mal montées », leçon
    compilation-controlee) : la compilation du dimanche n'était pas contrôlée ; 30 Shorts sur 36 rataient les règles
    d'aujourd'hui (voix de secours, scripts trop longs, clips coupés). Chaque Short qu'elle contient repasse le contrôle
    d'aujourd'hui, et elle doit avoir sa miniature."""
    from . import config as _c
    bloq = []
    dossier = _c.RACINE / "data" / "videos" / v.get("id", "")
    if not v.get("miniature") and not (dossier / "miniature.jpg").exists():
        bloq.append("compilation sans miniature")
    for i in v.get("contenu") or []:
        f = _c.RACINE / "data" / "videos" / i / "video.json"
        try: s = json.loads(f.read_text())
        except Exception: bloq.append(f"Short {i} introuvable"); continue
        b, _ = controler(s)
        if b: bloq.append(f"Short {i} rate le contrôle : {b[0][:120]}")
    if len(v.get("contenu") or []) < 8: bloq.append("compilation de moins de 8 Shorts")
    return bloq, []


_TWEETS = {}


def textes_sources(v):
    """Texte des tweets 𝕏 cités en source (data/x/*.json), lu une seule fois par session."""
    ids = [m.group(1) for u in v.get("sources") or [] for m in [re.search(r"x\.com/[^/]+/status/(\d+)", str(u))] if m]
    if not ids: return ""
    if not _TWEETS:
        for fx in sorted((config.RACINE / "data" / "x").glob("*.json"))[-14:]:
            try:
                for p in json.loads(fx.read_text()): _TWEETS[str(p.get("id"))] = p.get("texte") or ""
            except Exception: pass
    return " ".join(_TWEETS.get(i, "") for i in ids)


def hauteur_libre(haut, taille, obstacles, minimum=80, maximum=1700):
    """Bord supérieur libre le plus proche, ou None si aucun intervalle ne suffit."""
    import math
    candidats = {minimum, maximum - taille, haut}
    for a, b in obstacles:
        candidats.update((math.floor(a - taille), math.ceil(b)))
    return min((y for y in candidats if minimum <= y <= maximum - taille
                and all(y + taille <= a or y >= b for a, b in obstacles)),
               key=lambda y: (abs(y - haut), y), default=None)


def corriger_rectangles(rectangles, fixes):
    """Boîtes (début, fin, gauche, haut, droite, bas) en px. Priorité aux sous-titres."""
    poses = list(fixes)
    corrections = {}
    priorite = {"g": 1, "t": 2, "c": 2}
    for nom in sorted(rectangles, key=lambda n: priorite.get(n[0], 0)):
        d, f, x, y, droite, bas = rectangles[nom]
        obstacles = [(h - 20, b + 20) for a, z, g, h, r, b in poses
                     if d < z and f > a and x < r and droite > g]
        delta = 0
        if nom[0] in priorite:
            libre = hauteur_libre(y, bas - y, obstacles)
            if libre is None and nom.startswith(("t", "c")):
                corrections[nom] = None
                continue
            if libre is not None:
                delta = libre - y
                if delta: corrections[nom] = delta
        poses.append((d, f, x, y + delta, droite, bas + delta))
    return corrections, poses


def rectangle_calque(mov, largeur, hauteur):
    """Union des pixels visibles de chaque image, entrée et sortie comprises."""
    import subprocess
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "info", "-i", str(mov),
                        "-vf", f"alphaextract,scale={largeur}:{hauteur},format=gray,bbox=min_val=16", "-f", "null", "-"],
                       capture_output=True, text=True)
    boites = [tuple(map(int, m)) for m in re.findall(r"x1:(\d+) x2:(\d+) y1:(\d+) y2:(\d+)", r.stderr)]
    if r.returncode or not boites: return 0, 0, largeur, hauteur
    x, r, y, b = zip(*boites)
    return min(x), min(y), max(r)+1, max(b)+1
