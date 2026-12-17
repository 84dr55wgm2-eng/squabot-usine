"""Fabrication d'une vidéo à partir de son fichier video.json : voix, calage, images, rendu, son, miniature."""
import math
import tempfile
import os
import hashlib, json, re, subprocess, time
from pathlib import Path
from . import config, voix, images, son, miniature
from .rendu import Rendu, W, H, FPS


def lire(dossier):
    v = json.loads((Path(dossier) / "video.json").read_text())
    v.setdefault("id", Path(dossier).resolve().name)     # vidéo écrite à la main sans « id » (tournée de nuit, 03/12)
    return v


def ecrire(dossier, v):
    v = {k: x for k, x in v.items() if not k.startswith("_")}
    if isinstance(v.get("plans"), list):     # les repères de travail posés sur les visuels (« _bornes »…) ne sont pas gardés
        v["plans"] = [{**p, "visuels": [{k: x for k, x in w.items() if not str(k).startswith("_")} if isinstance(w, dict) else w
                                         for w in p["visuels"]]} if isinstance(p, dict) and isinstance(p.get("visuels"), list) else p
                      for p in v["plans"]]
    (Path(dossier) / "video.json").write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n")


from .qualite import TYPES_PLAN, type_plan   # 13/12 (leçon plan-sans-type) : une seule lecture du type


def verifier(v):
    c = config.compte(v["compte"])
    niveau = v.setdefault("niveau", c["theme_detail"].get("niveau", "tout-public"))
    if niveau not in config.NIVEAUX:
        raise SystemExit(f"Niveau « {niveau} » inconnu ({', '.join(config.NIVEAUX)}).")
    if not config.niveau_ok(niveau, config.niveau_max_compte(c)):
        raise SystemExit(f"Vidéo « {niveau} » refusée : le compte {v['compte']} est réglé sur nsfw: {c.get('nsfw', 'non')}.")
    if not config.reseaux_autorises(v["compte"], niveau):
        raise SystemExit(f"Aucun réseau du compte {v['compte']} n'accepte le niveau {niveau}.")
    from . import motion3d as _m3
    ret = _m3.chiffres_inventes(v)                 # un chiffre montré est un chiffre dit ou sourcé (leçon chiffre-montre-chiffre-dit)
    if ret: print(f"  plans motion retirés (chiffres ni dits ni sourcés) : {ret}", flush=True)
    for i, p in enumerate(v["plans"]):
        # 05/12 : « Plan 4 : type «  illustration » inconnu » (espace en trop venu du rédacteur) bloquait toute la
        # fabrication. Le type est nettoyé ; un plan avec des visuels ou une scène reste une illustration.
        # 10/12 : « Plan 4 : type « motion » inconnu » — un plan qui porte « motion » est une illustration dont le visuel
        # est la scène de motion design (voir visuels()). La règle vit dans qualite.type_plan, lue aussi par le contrôle.
        t = type_plan(p)
        if t: p["type"] = t
        if p.get("type") not in TYPES_PLAN:
            raise SystemExit(f"Plan {i + 1} : type « {p.get('type')} » inconnu.")
        if "a" not in p:
            raise SystemExit(f"Plan {i + 1} : il manque « a » (les mots du script où le plan commence).")
    return c


def resoudre_plans(v, mots, duree):
    """Place chaque plan sur la voix à partir des mots où il commence."""
    pos, plans = 0, []
    for i, p in enumerate(v["plans"]):
        try: idx = voix.trouver(mots, p["a"], pos) if i else 0
        except ValueError:                   # ancre introuvable : le plan démarre un peu après le précédent
            print(f"  plan {i + 1} : « {p['a']} » introuvable, placé à la suite", flush=True)
            idx = min(len(mots) - 1, pos + 3)
        pos = idx
        q = dict(p, _id=i, _idx=idx, _debut=0.0 if i == 0 else mots[idx]["s"])
        if p.get("tampon"):
            frag = p["tampon"].get("a", p["tampon"]["texte"])
            try: j = voix.trouver(mots, frag, idx)
            except ValueError:
                try: j = voix.trouver(mots, frag, 0)      # mot placé un plan trop tôt
                except ValueError: j = idx; print(f"  tampon « {frag} » introuvable : au début du plan", flush=True)
            q["_tampon_t"] = mots[j]["s"]
        fl = p.get("fleche")
        if isinstance(fl, dict) and fl.get("arret"):
            # 07/12 (créateur, machette : « quand ça parle de bouchon, un freeze, un bruit d'indice et une flèche ») :
            # {"fleche": {"x", "y", "cible", "arret": 1, "a": "bouchon"}} → l'image se fige au mot, la flèche arrive, ding
            try: j = voix.trouver(mots, fl.get("a") or p["a"], idx)
            except ValueError: j = idx
            q["_arret_t"] = mots[j]["s"]
            q.setdefault("_bruits", []).append((mots[j]["s"], "notification-attention-clear", 0.55))
        elif isinstance(fl, dict):       # 11/12 : le sujet s'illumine avec un bruitage doux, même sans arrêt sur image
            q.setdefault("_bruits", []).append((q["_debut"] + 0.1, "shimmer-short-soft", 0.4))
        # 05/12 (créateur, modèle G6HDa6MDVDA : « un bruitage à chaque action ») : {"bruit": {"son": "money-bag-jingle", "a": "paie"}}
        for br in ([p["bruit"]] if isinstance(p.get("bruit"), dict) else p.get("bruit") or []):
            try: j = voix.trouver(mots, br.get("a") or p["a"], idx)
            except ValueError: j = idx
            q.setdefault("_bruits", []).append((mots[j]["s"], br["son"], float(br.get("gain", 0.45))))
        plans.append(q)
    for a, b in zip(plans, plans[1:]): a["_fin"] = b["_debut"]
    plans[-1]["_fin"] = duree
    return plans


def serrer_silences(mots, wav, dossier, laisser=0.25, seuil=0.4):
    """Montage « ultra cut » (idée de Melvynx/video-agent-skills, MIT) : tout blanc de voix plus long que `seuil` est
    ramené à `laisser` secondes, et le silence du début est retiré. On ne coupe que là où le son est vraiment bas.
    Renvoie (wav, mots) décalés."""
    import numpy as np, soundfile as sf
    if not mots: return wav, mots
    a, sr = sf.read(str(wav))
    mono = a if a.ndim == 1 else a.mean(axis=1)
    def calme(i, j):
        z = mono[max(0, i):max(i + 1, j)]
        return not len(z) or 20 * np.log10(np.sqrt((z ** 2).mean()) + 1e-9) < -35
    trous = []                                    # (début, fin) à retirer, en secondes
    if mots[0]["s"] > 0.15 and calme(0, int((mots[0]["s"] - 0.05) * sr)): trous.append((0.0, mots[0]["s"] - 0.05))
    for m, n in zip(mots, mots[1:]):
        g = n["s"] - m["e"]
        if g > seuil:
            d, f = m["e"] + laisser / 2, n["s"] - laisser / 2
            if f - d > 0.05 and calme(int(d * sr), int(f * sr)): trous.append((d, f))
    if not trous: return wav, mots
    garde, pos = [], 0
    for d, f in trous: garde.append(a[pos:int(d * sr)]); pos = int(f * sr)
    garde.append(a[pos:])
    def dec(t): return sum(min(f, t) - d for d, f in trous if t > d)
    mots = [dict(m, s=round(m["s"] - dec(m["s"]), 3), e=round(m["e"] - dec(m["e"]), 3)) for m in mots]
    sortie = Path(dossier) / "voix_serree.wav"
    sf.write(str(sortie), np.concatenate(garde), sr)
    print(f"  ultra cut : {len(trous)} blanc(s) retiré(s), {sum(f - d for d, f in trous):.1f} s gagnées", flush=True)
    return sortie, mots


ACTION = re.compile(r"\b(tap\w*|frapp\w*|cogn\w*|coups?|explos\w*|cass\w*|saut\w*|tomb\w*|percut\w*|tir\w*|claqu\w*|"
                    r"fracass\w*|tranch\w*|d[ée]coup\w*|[ée]cras\w*|chut\w*|crash\w*|plong\w*|renvers\w*|smash\w*|"
                    r"boxe\w*|cogne\w*|but|dunk\w*|lanc\w*|balanc\w*|d[ée]fonc\w*|arrach\w*)\b", re.I)


def _phrase(v, p):
    """La phrase du script qui commence par l'ancre du plan."""
    for l in str(v.get("script", "")).splitlines():
        if p.get("a") and l.strip().startswith(str(p["a"]).strip()): return l
    return ""


def appliquer_pauses(v, mots, wav, dossier):
    """`"pause": secondes` sur un plan : à la fin du plan, la voix se tait et le clip continue avec son son
    d'origine (on laisse l'action se finir, la chute se voit et s'entend). Renvoie (wav, mots) décalés."""
    import numpy as np, soundfile as sf
    pauses, pos = [], 0
    # 07/12 (créateur, machette SoMP2ig5vw8 : « on n'entend pas le son de l'arme à cause de la voix ») : une vidéo de vrais
    # clips qui n'a aucune respiration avant la fin en reçoit une d'office, après la 1re phrase d'ACTION (coups, chute…)
    if any((w or {}).get("x") for p in v["plans"] for w in visuels(p)) and not any(p.get("pause") for p in v["plans"][:-1]):
        for p in v["plans"][1:-1]:
            if not any((w or {}).get("x") for w in visuels(p)): continue          # 10/12 : jamais sur un plan dessiné
            if ACTION.search(" ".join(str(p.get(k, "")) for k in ("a", "dit", "texte"))) or ACTION.search(_phrase(v, p)):
                p["pause"] = 1.2; print(f"  respiration d'action ajoutée après « {p['a']} »", flush=True); break
    for p in v["plans"]:                 # 10/12 (œufs écrasés) : une respiration sur un carton dessiné = 1,2 s de carton muet
        if p.get("pause") and not any((w or {}).get("x") for w in visuels(p)): p.pop("pause")
    for i, p in enumerate(v["plans"]):
        if i:
            try: pos = voix.trouver(mots, p["a"], pos)
            except ValueError: pass
        if p.get("pause"):
            nxt = None
            if i + 1 < len(v["plans"]):
                try: nxt = voix.trouver(mots, v["plans"][i + 1]["a"], pos)
                except ValueError: nxt = None
            if nxt: t = max(mots[nxt - 1]["s"] + 0.05, min(mots[nxt - 1]["e"] + 0.08, mots[nxt]["s"] - 0.02))
            else: nxt, t = len(mots), mots[-1]["e"] + 0.1
            pauses.append((t, min(8.0, max(0.5, float(p["pause"]))), nxt))
    if not pauses: return wav, mots
    a, sr = sf.read(str(wav))
    morceaux, dernier, decal = [], 0, 0.0
    mots = [dict(m) for m in mots]
    pauses = sorted(pauses)
    for t, d, _ in pauses:
        i = int(t * sr); morceaux += [a[dernier:i], np.zeros((int(d * sr),) + a.shape[1:], a.dtype)]; dernier = i
    morceaux.append(a[dernier:])
    for k, m in enumerate(mots):         # décalage par POSITION du mot (Whisper fait chevaucher les mots voisins)
        dec = sum(d for t, d, j in pauses if k >= j)
        m["s"] += dec; m["e"] += dec
    sortie = Path(dossier) / "voix_pauses.wav"
    sf.write(str(sortie), np.concatenate(morceaux), sr)
    print(f"  {len(pauses)} pause(s) : le clip respire avec son son d'origine", flush=True)
    return sortie, mots


def est_essai(v):
    """10/12 : l'essai « Yamal » (écrit tel quel) est ressorti « à fabriquer » (retouches du monteur) dans le dépôt :
    l'usine l'aurait fabriqué puis publié. Un essai (vitrine, « tel_quel », statut ou statut forcé « essai ») ne prend
    JAMAIS un statut publiable."""
    return bool(v.get("tel_quel") or v.get("statut") == "essai" or v.get("statut_force") == "essai"
                or os.environ.get("SQUABOT_VITRINE") == "1")


MOTION_MAX = 2.6     # secondes : durée maximale d'un plan dessiné seul à l'écran dans une vidéo de clips


def visuels(p):
    """Les visuels d'un plan : liste « visuels », ou l'ancien format (fichier / prompt / recherche)."""
    if p.get("visuels"): return p["visuels"]
    if isinstance(p.get("motion"), dict): return [{"motion": p["motion"]}]     # plan motion design seul
    v = {}
    if p.get("fichier"): v["photo"] = p["fichier"]
    if p.get("recherche"): v["recherche"] = p["recherche"]
    if p.get("prompt"): v["prompt"] = p["prompt"]
    return [v] if v else []


SEUIL_PERTINENCE = 0.235


MAUVAIS = ["wax", "tussaud", "calligram", "statue", "stamp", "timbre", "signature", "logo", "coat_of_arms", "blason",
           "map", "carte", "autograph", "poster", "affiche", "caricature", "cartoon"]


def _plat(x):
    import unicodedata
    return unicodedata.normalize("NFD", x.lower()).encode("ascii", "ignore").decode().replace(" ", "_")


def ajuster(nom, recherche, score):
    """CLIP ne reconnaît pas les visages : le nom de la personne dans le fichier compte, les faux portraits non."""
    n = _plat(nom)
    noms_propres = [_plat(m) for m in recherche.split() if m[:1].isupper() and len(m) > 2]
    if noms_propres and all(m in n for m in noms_propres): score += 0.05
    elif noms_propres and any(m in n for m in noms_propres): score += 0.025
    if any(m in n for m in MAUVAIS): score -= 0.08
    return score


def choisir_archive(vis, cache, n=4):
    """Photo d'archive libre (Library of Congress, « no known restrictions ») la plus proche du plan selon CLIP."""
    from . import outils
    import urllib.request
    cands = []
    for k, a in enumerate(outils.archives(vis.get("archive_recherche") or vis["recherche"], n)):
        f = Path(cache) / f"archive_{abs(hash(a['url'])) % 10**10}.jpg"
        try:
            if not f.exists():
                with urllib.request.urlopen(urllib.request.Request(a["url"], headers=outils.UA), timeout=30) as r: f.write_bytes(r.read())
            cands.append((a, str(f)))
        except Exception as e: print(f"  archive illisible : {e}"[:120], flush=True)
    if not cands: return None, None
    try:
        from . import pertinence
        sc = pertinence.scores([f for _, f in cands], [vis.get("decrit") or vis["recherche"]])[:, 0]
        i = int(sc.argmax())
        if sc[i] < SEUIL_PERTINENCE: return None, None
    except Exception: i = 0
    a, f = cands[i]
    print(f"  archive : {a['titre'][:60]} ({a['source']})", flush=True)
    return f, f"{a['source']} : {a['page']}"


AUTRES = []      # autres photos pertinentes trouvées par le dernier choisir_photo (rechange pour varier les images)


def choisir_photo(vis, cache, deja, n=4):
    """Télécharge quelques photos candidates et garde celle que CLIP juge la plus proche du plan (ou aucune)."""
    AUTRES.clear()
    noms = images.chercher_photos(vis["recherche"], n * 2)[:n]     # la même photo peut revenir (ex. le même suspect)
    cands = [(nom, images.photo_commons(nom, cache)) for nom in noms]
    cands = [(nom, f) for nom, f in cands if f]
    if not cands: return None, None
    try:
        from . import pertinence
        texte = vis.get("decrit") or vis["recherche"]
        sc = pertinence.scores([f for _, f in cands], [texte])[:, 0]
        sc = [ajuster(nom, vis["recherche"], x) for (nom, _), x in zip(cands, sc)]
        import numpy as np; sc = np.array(sc)
        i = int(sc.argmax())
        # 04/12 (créateur : « les mêmes images reviennent en boucle ») : les autres bonnes photos servent de rechange
        AUTRES[:] = [(cands[j][1], cands[j][0]) for j in np.argsort(-sc) if j != i and sc[j] >= SEUIL_PERTINENCE
                     and cands[j][0] not in deja and cands[j][0] != cands[i][0]]
        print(f"  photos pour « {texte} » : " + ", ".join(f"{n[:30]} {x:.2f}" for (n, _), x in zip(cands, sc)), flush=True)
        if sc[i] < SEUIL_PERTINENCE:
            print("  aucune assez pertinente, illustration à la place", flush=True); return None, None
        return cands[i][1], cands[i][0]
    except Exception as e:
        print("  analyse d'image impossible, première photo gardée :", e, flush=True)
        return cands[0][1], cands[0][0]


def zoom_qui_tient(z, part, etendue):
    """Le plus grand zoom ≤ z qui garde le sujet entier : `part` = largeur du cadre vertical dans la source (fraction),
    `etendue` = (gauche, droite) de ce qu'on suit. Sujet déjà plus large que le cadre, ou rien de vu → pas de zoom."""
    if not etendue: return 1.0
    return round(min(float(z), max(1.0, float(part) / (etendue[1] - etendue[0] + 0.04))), 2)


def centre_score(vis):
    """Zoom demandé sans cadrage : on vise le score incrusté lu par l'OCR (le plus proche du passage montré)."""
    tid = vis["x"].rstrip("/").split("/")[-1].split("?")[0]
    f = config.RACINE / "data" / "x" / "vus" / tid / "vu.json"
    try:
        m = next(m for m in json.loads(f.read_text())["medias"] if m.get("type") == "video")
        sc = [t for t in m.get("textes_ecran") or [] if t.get("score") and t.get("pos")]
        t = min(sc, key=lambda t: abs(t["t"] - float(vis.get("debut") or 0)))
        x, y = t["pos"]                   # on garde l'action : le centre glisse du score vers le milieu de l'image
        return [round(0.5 + (x - 0.5) * 0.6, 2), round(0.5 + (y - 0.5) * 0.6, 2)]
    except Exception:
        return [0.5, 0.5]


_ENERGIES = {}


def energie_son(mp4, pas=0.1):
    """Énergie du son d'origine d'un clip, par tranche de `pas` s (liste vide si le clip est muet)."""
    if mp4 in _ENERGIES: return _ENERGIES[mp4]
    import numpy as np
    r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", mp4, "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                       capture_output=True, timeout=120)
    a = np.frombuffer(r.stdout, np.int16).astype(np.float32) / 32768 if r.returncode == 0 else np.zeros(0, np.float32)
    n = int(8000 * pas)
    e = [float(np.sqrt(np.mean(a[i:i + n] ** 2))) for i in range(0, len(a) - n + 1, n)]
    _ENERGIES[mp4] = e
    return e


def sur_les_coups(mp4, debut, duree, deja=(), marge=4.0, pas=0.1):
    """Début de fenêtre (durée `duree`) le plus proche de `debut` (±marge) qui contient le plus de PICS de son (coups,
    impacts : écart au bruit de fond local), sans recouvrir un passage déjà montré. Garde `debut` si rien n'est mieux."""
    import numpy as np
    e = np.array(energie_son(mp4, pas))
    if len(e) < 10 or e.max() < 0.01: return debut
    fond = np.convolve(e, np.ones(15) / 15, mode="same")
    pics = np.clip(e - 1.6 * fond, 0, None)               # transitoires : ce qui dépasse nettement le fond
    total = len(e) * pas
    def score(t):
        i, j = int(t / pas), int((t + duree) / pas)
        return float(pics[i:j].sum()) - 0.02 * abs(t - debut)
    libre = lambda t: not any(t < b - 0.2 and t + duree > a + 0.2 for a, b in deja)
    cands = [round(t, 1) for t in np.arange(max(0.0, debut - marge), min(total - duree, debut + marge) + 1e-6, 0.2) if libre(t)]
    if not cands or score(debut) <= 0 and max(score(t) for t in cands) <= 0: return debut
    best = max(cands, key=score)
    if score(best) > 1.3 * max(score(debut), 1e-6) and abs(best - debut) > 0.3:
        print(f"  passage d'action : {Path(mp4).name} part de {best:g} s (coups audibles) au lieu de {debut:g} s", flush=True)
        return float(best)
    return debut


LARGE_ZOOM_MAX = 1.7      # cadre large resserré sur les sujets vus : zoom maximal


def sujet_large(f, debut, duree, n=5):
    """(oui/non, mesures) : le sujet est une bande horizontale (≥ 55 % des contours dans 35 % de la hauteur) dont près
    de la moitié (≥ 45 %) tombe hors du cadre 9:16 central. Faux pour une source verticale, un terrain, un jeu."""
    import cv2, numpy as np
    cap = cv2.VideoCapture(str(f)); res = []
    for k in range(n):
        cap.set(cv2.CAP_PROP_POS_MSEC, (debut + duree * (k + .5) / n) * 1000); ok, fr = cap.read()
        if not ok: continue
        h, w = fr.shape[:2]
        if w / h < 1.2: cap.release(); return False, {}
        g = cv2.cvtColor(cv2.resize(fr, (320, int(320 * h / w))), cv2.COLOR_BGR2GRAY)
        e = cv2.Canny(cv2.GaussianBlur(g, (5, 5), 0), 60, 150).astype(np.float32) / 255
        hh, ww = e.shape; tot = e.sum() + 1e-6
        if tot < 50: continue
        bh = int(hh * .35); c = np.convolve(e.sum(1), np.ones(bh), "valid"); i = int(c.argmax())
        cols = e[i:i + bh].sum(0); cw = int(hh * 9 / 16); x0 = (ww - cw) // 2
        cum = np.cumsum(cols) / (cols.sum() + 1e-6)
        a, b = int(np.searchsorted(cum, .03)), int(np.searchsorted(cum, .97))
        res.append((c[i] / tot, 1 - cols[x0:x0 + cw].sum() / (cols.sum() + 1e-6), (b - a) / ww, (a + b) / 2 / ww))
    cap.release()
    if not res: return False, {}
    conc, dehors = float(np.median([r[0] for r in res])), float(np.median([r[1] for r in res]))
    ext, cx = float(np.median([r[2] for r in res])), float(np.median([r[3] for r in res]))
    return bool(conc >= .55 and dehors >= .45), {"conc": round(conc, 2), "dehors": round(dehors, 2),
                                                   "etendue": round(ext, 2), "centre": round(cx, 2)}


def plusieurs_au_premier_plan(f, debut, duree):
    """11/12 (créateur, Speed et son guide : « c'est trop zoomé, le sujet est coupé ») : cadrage ADAPTATIF. Deux personnes
    ou plus au premier plan, dont l'ensemble est plus large que la fenêtre 9:16 d'une source horizontale → on garde
    l'image entière (cadre large) plutôt que d'en couper une. Une seule personne, une foule lointaine ou une source
    verticale : le suivi s'en charge. → (oui/non, mesures)."""
    import cv2
    from . import suivi
    cap = cv2.VideoCapture(str(f)); w, h = cap.get(3) or 0, cap.get(4) or 0; cap.release()
    if not w or not h or w / h < 1.2: return False, {}
    try: pp = suivi.premier_plan(f, debut, duree)
    except Exception: pp = None
    if not pp: return False, {}
    part = h * 9 / 16 / w
    return bool(pp[2] >= 2 and pp[1] - pp[0] > part + 0.05), {"gauche": pp[0], "droite": pp[1], "combien": pp[2], "fenetre": round(part, 3)}


def preparer_clip(vis, cache, duree):
    """Vidéo (ou photo) d'un post 𝕏 : téléchargée, puis mise au format vertical 1080x1920 (image entière et nette,
    bandes noires, ou plein cadre avec « remplir »). Renvoie {"clip": mp4} ou {"photo": image}."""
    from . import x, incrustations
    d = cache / ("x_" + vis["x"].rstrip("/").split("/")[-1].split("?")[0])
    veille = incrustations.mode() in ("observer", "appliquer")
    medias = sorted(f for f in d.glob("*") if f.suffix.lower() in (".mp4", ".jpg", ".jpeg", ".png", ".webp")
                    and not (veille and f.name.startswith(("vertical8_", "accroche_")))) if d.exists() else []
    if not medias:
        try: medias = [Path(f) for f in x.telecharger(vis["x"], d)]
        except SystemExit as e: print(" ", e, flush=True); return None
    if not medias: print(f"  rien à télécharger sur {vis['x']}", flush=True); return None
    f = medias[min(len(medias), int(vis.get("media", 1))) - 1]
    if f.suffix.lower() != ".mp4": return {"photo": str(f)}
    # 11/12 (Ronaldo v4, planche regardée : le joueur qui s'excuse coupé au bord, le cadre posé sur le score et un panneau) :
    # un zoom « du réalisateur » veut dire « plus serré sur le sujet », pas « vise le score » → le cadre suit le sujet
    if (vis.get("zoom") or 1) > 1 and not isinstance(vis.get("centre"), list) and vis.get("zoom_par") != "realisateur":
        vis = {**vis, "centre": centre_score(vis)}
    try:                                  # textes lus à l'écran par la veille 𝕏 (repérer les sous-titres anglais)
        vu = config.RACINE / "data" / "x" / "vus" / vis["x"].rstrip("/").split("/")[-1].split("?")[0] / "vu.json"
        archive = json.loads(vu.read_text()) if vu.exists() else {}
        m = archive.get("medias") or []
        n = int(vis.get("media", 1))
        meta = m[n - 1] if 0 < n <= len(m) else {}
        vis = {**vis, "_textes": meta.get("textes_ecran") or [],
               "_indices_rythme": meta.get("rythme_indices") if vis.get("_producteur_rythme") else None}
        normalise = lambda u: str(u or "").split("?", 1)[0].rstrip("/")
        if (veille and normalise(archive.get("url")) == normalise(vis["x"])
                and meta.get("type") == "video" and meta.get("n") == n and meta.get("fichier") == f.name):
            vis["_titres_veille"] = incrustations.indices_veille(meta)
    except Exception: pass
    try:                                  # 10/12 : un temps mort mesuré par l'assembleur de perception n'est jamais monté
        from . import perception
        c1 = (m[0].get("comprendre") or {}) if m and int(vis.get("media", 1)) == 1 else {}
        if c1.get("temps_morts") and isinstance(vis.get("debut"), (int, float)):
            nd = perception.eviter_temps_morts(vis["debut"], duree, c1["temps_morts"], m[0].get("duree"))
            if nd != vis["debut"]:
                print(f"  temps mort évité : passage déplacé de {vis['debut']:g} à {nd:g} s", flush=True); vis = {**vis, "debut": nd}
    except Exception as e: print("  temps morts non lus :", str(e)[:80], flush=True)
    try: return {"clip": vertical(f, d, vis, duree)}
    except PassageInvalide as e: print("  clip écarté :", e, flush=True); return None


VIDES = set("a an the of in on at with to and his her their its into from by for is are while very huge giant big small".split())


def mots_stock(texte, n=4):
    """« a worker in a huge warehouse with a smartphone… » → « worker warehouse smartphone taped » : les banques
    d'images cherchent par mots-clés, une phrase entière ne renvoie rien."""
    mots = [m for m in re.findall(r"[a-zA-Z'-]+", texte.split(",")[0].lower()) if m not in VIDES and len(m) > 2]
    return " ".join(mots[:n]) or texte[:40]


PERSONNES = re.compile(r"\b(man|men|woman|women|girl|boy|guy|person|people|portrait|face|faces|singer|player|players|"
                       r"footballer|coach|referee|actor|actress|athlete|celebrity|star|musician|rapper|fan|fans|elderly|"
                       r"old|young|child|children|kid|kids|family|families|couple|wife|husband|mother|father|son|daughter|"
                       r"crowd|team|teammates|driver|rider|politician|leader)\b", re.I)


def sans_personnes(requete):
    """Actu vérifiée : une banque d'images ne montrera jamais LA vraie personne de l'histoire. On n'y cherche donc
    que des lieux, des objets et des ambiances (« football stadium night », « microphone press »)."""
    return re.sub(r"\s+", " ", PERSONNES.sub(" ", requete)).strip()


DEJA_VU = {}      # source → passages déjà utilisés dans la vidéo en cours (aucune séquence montrée deux fois)
RECALES = []      # (post 𝕏, début écrit par le rédacteur, début monté) quand le moteur a déplacé un passage d'au moins 1 s
PLANS_REGIE = {}   # timeline observée des intermédiaires audités
TEMPS_SOURCE = {}  # extraits dont la relation pts source / image montée reste linéaire
ORIGINE = {}      # clip vertical → (vidéo source, seconde de début) : pour reprendre le son d'origine si demandé
SUIVI = {}        # clip vertical qui glisse vers la cible de la flèche → abscisse (0-1) de la cible dans le cadre final
AGRANDI = {}      # 14/12 : extrait vertical → de combien la zone gardée de la source est agrandie jusqu'à la sortie 1440 (netteté)
LARGE = {}        # clip vertical en cadre large → part de la hauteur 9:16 occupée par l'image entière (pour placer la flèche)
EFFACE = {}     # extrait vertical → (centre px, hauteur px) de la ligne de sous-titre de la source effacée
Y3D = {}          # clé de visuel → hauteur libre des sous-titres pendant un plan 3D
SONS = {}         # clé de visuel → volume du son d'origine à garder sous la voix
VOIX_SEULES = set()   # clés dont on ne garde que les voix (Demucs), quand le clip porte une musique protégée


def clip_continu(w, dernier_clip, prec, suite):
    """Vrai si ce passage est la suite directe du passage précédent du MÊME clip (il le recouvre ou le suit de près)."""
    return bool(dernier_clip and suite is not None and prec is not None and w.get("x") == dernier_clip
                and not w.get("rappel") and isinstance(w.get("debut"), (int, float)) and prec - 2.0 <= w["debut"] <= suite + 1.5)


def suite_clip(url, suite):
    """Visuel qui continue un clip à la seconde `suite` (là où le dernier passage montré s'est arrêté) ; sans repère,
    le monteur choisit lui-même."""
    return {"x": url, "debut": suite} if suite is not None else {"x": url}


class PassageInvalide(Exception):
    """Le clip n'a aucun passage montrable (tout noir, flou, carton…) : le plan prend un autre visuel."""


# 04/12 (lot 2) : une teinte propre à chaque chaîne sur les vrais clips, discrète (jamais de filtre « Instagram »)
# 08/12 (créateur : « de belles couleurs, de belles images, vraiment attirantes ») : base commune à TOUS les clips —
# débruitage léger (pâtés de compression des clips 𝕏), netteté intelligente CAS (sans halos), couleurs ternes ravivées
# (vibrance : épargne les peaux), contraste en S doux (noirs profonds, blancs propres) — puis le look de la chaîne.
BASE_IMAGE = "hqdn3d=1.2:1.2:2.5:2.5,cas=0.5,vibrance=intensity=0.14,curves=all='0/0 0.25/0.225 0.75/0.79 1/1'"
# 11/12 (créateur : « sublimer l'image, une palette par chaîne, comme une signature ») : avant, ces teintes étaient si
# timides (contraste x1,06, balance ±0,03) qu'on ne les voyait pas. Chaque signature a maintenant quatre couches : teinte
# des ombres et des hautes lumières (courbes par couleur), contraste et saturation, relief (netteté large), halo doux sur
# les blancs. Le halo se calcule en vraies couleurs (gbrp), sinon l'image vire au rose (essai du 11/12).
_HALO = "format=gbrp,split[sq1][sq2];[sq2]curves=all='0/0 0.68/0 1/1',gblur=sigma=20[sq3];[sq1][sq3]blend=all_mode=screen:all_opacity={h},curves=all='0/0 0.72/0.715 1/0.95',format=yuv420p"
ETALONNAGES = {
    "punch": "eq=contrast=1.06:saturation=1.16,colorbalance=rm=.025:bm=-.02",                  # vif, chaud
    # Story2fou : cinéma, ombres bleutées et lumières chaudes
    "cine": "format=gbrp,curves=r='0/0 0.25/0.215 0.75/0.795 1/1':b='0/0.035 0.25/0.265 0.75/0.725 1/0.95',eq=contrast=1.05:saturation=1.10,unsharp=13:13:0.45:13:13:0," + _HALO.format(h=0.16),
    # Glitch2fou : froid, net, très saturé
    "neon": "format=gbrp,curves=r='0/0.015 0.3/0.28 1/0.985':b='0/0.05 0.3/0.345 0.75/0.79 1/1',eq=contrast=1.05:saturation=1.28,unsharp=11:11:0.55:11:11:0," + _HALO.format(h=0.20),
    # WTF Club : lumineux, soleil, verts vivants
    "naturel": "format=gbrp,curves=all='0/0.02 0.5/0.5 1/1':g='0/0 0.5/0.52 1/1':b='0/0 0.5/0.505 1/1',vibrance=intensity=0.45:gbal=1.3,eq=contrast=1.03,unsharp=13:13:0.4:13:13:0," + _HALO.format(h=0.16),
    # Frigo Drama : chaud, riche, appétissant
    "gourmand": "format=gbrp,curves=r='0/0 0.4/0.45 1/1':g='0/0 0.5/0.495 1/0.99':b='0/0 0.5/0.42 1/0.90',eq=contrast=1.09:saturation=1.22,unsharp=13:13:0.5:13:13:0," + _HALO.format(h=0.20),
}
ETALONNAGE = [None]          # réglé par preparer_images selon le thème de la vidéo
CADRE_AUTO = [False]         # 07/12 : cadre large automatique (sujet long qui déborde) — thèmes de clips insolites seulement


def rythme(duree, graine="", tf=None, z=1.0):
    """04/12 (créateur : « une image nouvelle toutes les 2 s ») : sur un clip long, recadrage sec toutes les ~2,2 s
    (plan large → serré → moyen…), comme un monteur qui coupe entre deux caméras. Au mot fort : on resserre.
    → filtre ffmpeg (zoompan, une image par image) ou "" si inutile."""
    import random
    if duree < 3.0 or z > 1.4: return ""
    r = random.Random(str(graine)); t, bornes = 0.0, []
    while True:
        t += r.uniform(1.9, 2.5)
        if t >= duree - 0.8: break
        bornes.append(round(t, 2))
    if not bornes and tf is None: return ""
    cycle = [1.0, 1.15, 1.06, 1.2, 1.1]; d0 = r.randrange(len(cycle))
    niveaux = [cycle[(d0 + j) % len(cycle)] for j in range(len(bornes) + 1)]
    if tf is not None:      # pas de saut pendant le ralenti : un seul resserrement net à l'instant du mot fort
        garde = [j for j, b in enumerate(bornes) if b < tf]
        bornes, niveaux = [bornes[j] for j in garde] + [tf], [niveaux[j] for j in garde] + [niveaux[len(garde)], 1.18]
    expr = f"{niveaux[-1]}"
    for b, n in reversed(list(zip(bornes, niveaux))):
        expr = f"if(lt(on/{FPS},{b}),{n},{expr})"
    return (f",zoompan=z='{expr}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s={W}x{H}:fps={FPS}")


GAIN_PAR_SECONDE = 0.012   # ressemblance en plus exigée par seconde d'écart au choix du rédacteur


def ordre_du_recit(plans):
    """10/12 (chien perdu, planche regardée : le script avait les BONNES secondes — 10,1 s « il relève la tête », 12,5 s « il se
    lève » — mais le recalage automatique a envoyé le 1er à 16,1 s et l'histoire s'est déroulée à l'envers → vidéo jetée).
    Chaque passage d'un clip reçoit ses bornes : il ne démarre jamais avant le passage qui le précède dans le script ni
    après celui qui le suit, quand le rédacteur les a écrits dans l'ordre du clip. → nombre de passages bornés."""
    suites, n = {}, 0
    for p in plans:
        vs = [w for w in (p.get("visuels") or []) if isinstance(w, dict) and w.get("x")]
        if len(vs) == 1 and isinstance(vs[0].get("debut"), (int, float)) and not vs[0].get("rappel"):
            suites.setdefault((vs[0]["x"], int(vs[0].get("media", 1))), []).append(vs[0])
    for l in suites.values():
        for i, w in enumerate(l):
            d = float(w["debut"])
            lo = float(l[i - 1]["debut"]) if i and float(l[i - 1]["debut"]) < d else None
            hi = float(l[i + 1]["debut"]) if i + 1 < len(l) and float(l[i + 1]["debut"]) > d else None
            if lo is not None or hi is not None: w["_bornes"] = [lo, hi]; n += 1
            # passages que les AUTRES plans ont choisis dans ce clip (≈ 3 s chacun) : l'ouverture ne s'y installe pas
            w["_reserves"] = [[float(o["debut"]), float(o["debut"]) + 3.0] for o in l if o is not w]
    return n


def caler_les_plans(v):
    """Correction précise sans rejet (règle 2 ajustée le 09/12) : un plan dont « la voix ne colle pas à l'image » (vision) alors
    que le moteur avait déplacé son passage d'au moins 1 s est remonté UNE fois aux secondes exactes écrites par le rédacteur
    ("cale": true : plus de recalage sur ce passage). → nombre de plans calés ; 0 si rien à faire, si déjà fait, ou si la
    vidéo est refusée pour autre chose."""
    if v.get("calee") or v.get("statut_force") or v.get("alerte") or not v.get("recalages"): return 0
    deplaces = {(r["x"], float(r["monte"])) : float(r["ecrit"]) for r in v["recalages"]}
    signales = set()
    for pb in (v.get("controle") or {}).get("problemes") or []:
        m = re.match(r"\(vision, vu deux fois\) la voix dit « (.{8,40})", str(pb.get("quoi")))
        if m: signales.add(m.group(1)[:20].lower())
    if not signales: return 0
    phr = [x.strip() for x in re.split(r"(?<=[.!?…])\s+|\n+", v.get("script") or "") if x.strip()]
    n = 0
    for p in v.get("plans") or []:
        ancre = str(p.get("a") or "").strip()
        ph = next((x for x in phr if ancre and x.startswith(ancre[:25])), "")
        if not ph or ph[:20].lower() not in signales: continue
        for w in p.get("visuels") or []:
            if not (isinstance(w, dict) and w.get("x") and isinstance(w.get("debut"), (int, float))): continue
            ident = w["x"].rstrip("/").split("/")[-1]
            # le plan porte le début MONTÉ (« même clip qui continue ») ou le début écrit : on retrouve l'écrit dans les deux cas
            ecrit = deplaces.get((ident, float(w["debut"])))
            if ecrit is None and any(x == ident and abs(e - float(w["debut"])) < 0.05 for (x, _), e in deplaces.items()): ecrit = float(w["debut"])
            if ecrit is None: continue
            w["debut"] = ecrit; w["cale"] = True; n += 1
    if n: v["calee"] = n
    return n


def dans_l_ordre(debut, bornes):
    """Le départ respecte-t-il les bornes d'ordre du récit ([avant, après], None = libre) ?"""
    if not bornes: return True
    lo, hi = bornes
    return (lo is None or debut > lo - 0.05) and (hi is None or debut < hi - 0.2)


def montrer(f, debut, lng, deja, texte, rayon=6.0, pas=0.5, gain=0.015, bornes=None):
    """Début (±rayon s) dont les images ressemblent le plus à `texte` (anglais, ce qu'on doit voir : « empty goal net »),
    sans passage déjà montré ni fenêtre invalide. On ne bouge que si c'est nettement mieux que le choix du rédacteur :
    plus on s'en éloigne, plus le gain exigé est grand (10/12 : +0,02 de ressemblance suffisait à sauter de 6 s), et
    jamais hors des bornes d'ordre du récit."""
    try:
        import cv2, numpy as np
        from . import passages, pertinence
        prof = passages.profil(f)
        cap = cv2.VideoCapture(f); fin = (cap.get(7) or 0) / (cap.get(5) or 30)
        d = Path(tempfile.mkdtemp()); ts = []
        t = max(0.0, debut - rayon)
        while t <= min(fin - 0.3, debut + rayon + lng):
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, im = cap.read()
            if ok: cv2.imwrite(str(d / f"{len(ts)}.jpg"), cv2.resize(im, (320, int(320 * im.shape[0] / im.shape[1])))); ts.append(t)
            t += pas
        cap.release()
        if len(ts) < 3: return debut
        sc = pertinence.scores([str(d / f"{i}.jpg") for i in range(len(ts))], [texte])[:, 0]
        def note(a):        # moyenne sur la 1re moitié de la fenêtre : on voit la chose DÈS le début du plan
            v = [x for t, x in zip(ts, sc) if a - 1e-6 <= t <= a + max(pas, lng / 2)]
            return float(np.mean(v)) if v else -1
        cands = [a for a in ts if a + lng <= fin + 0.1 and not any(a < b - 0.2 and a + lng > c + 0.2 for c, b in deja)
                 and (not prof or passages.valide(prof, a, lng)) and dans_l_ordre(a, bornes)]
        if not cands: return debut
        ref = note(debut); best = max(cands, key=lambda a: note(a) - GAIN_PAR_SECONDE * abs(a - debut))
        bouge = note(best) > ref + gain + GAIN_PAR_SECONDE * abs(best - debut)
        print(f"  montrer « {texte} » : {debut:g} s ({ref:.3f}) → {best:g} s ({note(best):.3f})"
              + ("" if bouge or best == debut else " : gain trop faible pour cet écart, on garde le choix du rédacteur"), flush=True)
        return best if bouge else debut
    except Exception as e:
        print("  montrer : impossible,", str(e)[:120], flush=True); return debut


def viser(clip, fleche, t=0.3):
    """Centre (x, y, l, h) de la cible de la flèche sur l'image du clip monté à t s (vision locale), ou None."""
    try:
        import cv2
        from . import vision
        cap = cv2.VideoCapture(str(clip)); cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, float(t)) * 1000 + 40); ok, im = cap.read(); cap.release()
        if not ok: return None
        f = Path(clip).with_suffix(".vise.jpg"); cv2.imwrite(str(f), cv2.resize(im, (540, 960)))
        c = vision.localiser(f, str(fleche["cible"]))
        print(f"  flèche visée sur « {fleche['cible']} » : {c}", flush=True)
        return c
    except Exception as e:
        print("  flèche : vision indisponible,", str(e)[:120], flush=True); return None


def dans_le_clip(f, debut, duree, vit=1.0, lent=1.0, deja=(), textes=()):
    """(début, ralenti) garantissant que le plan a des IMAGES jusqu'au bout : jamais un départ après la fin du clip."""
    total = duree_media(f)
    if not total or total <= 0: return debut, lent
    besoin = duree * vit / max(1.0, lent)                 # secondes de source lues par le plan
    reste = total - 0.15 - debut                          # 0,15 s : dernière image souvent noire ou fondue
    if reste * 1.5 >= besoin: return debut, lent          # assez (ralenti ×1,5 automatique compris)
    from . import passages
    try: r = passages.repli(f, debut, besoin, list(deja), textes)
    except Exception: r = None
    if r and total - 0.15 - r[0] > 0.4 and (total - 0.15 - r[0]) * max(1.0, r[1]) * 1.5 >= duree * vit:
        print(f"  fin de clip : {r[2]} (×{r[1]:g}) à {r[0]:g} s plutôt qu'un plan noir", flush=True)
        return r[0], max(lent, r[1])
    recule = max(0.0, total - 0.15 - besoin)
    if total - 0.15 < besoin:                             # clip plus court que le plan : tout le clip, ralenti
        lent = max(lent, min(3.0, duree * vit / max(0.3, total - 0.15) / 1.0))
        recule = 0.0
    print(f"  fin de clip : départ reculé de {debut:g} à {recule:g} s (×{lent:g}) plutôt qu'un plan noir", flush=True)
    return recule, lent


def vertical(f, d, vis, duree):
    """Met une vidéo au format 1080x1920 à partir de son moment fort (ou de `debut`)."""
    from . import rythme_preuve as rp
    registre = vis.get("_registre_rythme")
    regie = isinstance(registre, dict)
    debut = vis.get("debut", "auto")
    if regie:
        try:
            total, dim, sar = rp.video(f)
            if debut != "auto":
                if not rp.numero(debut): raise rp.MontageInvalide("départ écrit invalide")
                tf0 = vis.get("temps_fort")
                if tf0 is not None and (not rp.numero(tf0) or not 0 <= tf0 <= duree):
                    raise rp.MontageInvalide("ancre de ralenti invalide")
                voulu = rp.mapping(debut, max(1., min(4., float(vis.get("vitesse") or 1))),
                                   max(1., min(5., float(vis.get("ralenti") or 1))),
                                   None if vis.get("cadre") == "large" else tf0, vis.get("arret"), FPS)
                rp.controle_intervalle(debut, rp.source_t(duree, voulu), total, FPS)
        except rp.MontageInvalide as e:
            raise PassageInvalide(str(e)) from e
    deja_clip = DEJA_VU.setdefault(str(f), [])
    # 05/12 (robot, leçon rappel-moteur) : un RAPPEL ("rappel": true, « l'ours, c'est un pote ») ou la FIN remontre
    # exprès un passage déjà vu : on ne le repousse pas après ce qui a déjà été montré
    rappel = bool(vis.get("rappel")) and debut != "auto"
    deja = [] if rappel else deja_clip
    if debut == "auto": debut = moment_fort(str(f), duree, deja)
    else:
        debut = float(debut)
        # 05/12 (manège v3) : on ne REMONTRE jamais un passage déjà montré, mais l'ordre est libre (l'accroche prend souvent
        # la fin du clip : avant, tous les plans suivants étaient repoussés après elle et ne montraient plus ce qu'on dit)
        lng = duree * max(1.0, min(4.0, float(vis.get("vitesse") or 1)))
        for _ in range(len(deja) + 1):
            chev = [b for a, b in deja if debut < b - 0.2 and debut + lng > a + 0.2]
            if not chev: break
            debut = max(chev)
    cale = bool(vis.get("cale")) and vis.get("debut", "auto") != "auto"     # secondes du rédacteur gardées telles quelles
    if vis.get("_action") and not rappel and not cale:
        # 07/12 (créateur, machette : « on voit pas assez les coups », « cuts au mauvais moment ») : une phrase d'action
        # montre le passage où l'action s'ENTEND (pics de son du clip, ±4 s autour du choix du rédacteur, jamais déjà vu)
        d0 = debut
        debut = sur_les_coups(str(f), debut, duree * max(1.0, min(4.0, float(vis.get("vitesse") or 1))), deja)
        if not dans_l_ordre(debut, vis.get("_bornes")):
            print(f"  action audible à {debut:g} s : hors de l'ordre du récit, on garde {d0:g} s", flush=True); debut = d0
    # 03/12 : on ne démarre pas une demi-seconde avant un changement de plan (flash d'un plan coupé net) : on part du
    # nouveau plan
    # "ralenti" (×1 à ×5, rappel d'un instant court comme l'ours de 0,5 s) : on lit duree/ralenti secondes de source
    ral = max(1.0, min(5.0, float(vis.get("ralenti") or 1)))
    c = [t for t in coupes(str(f)) if debut < t <= debut + 0.7]
    if c and not rappel: debut = c[0] + 0.05
    # 04/12 (refonte) : tri des passages AVANT montage — jamais un morceau noir, blanc, uni (carton de fin) ou flou
    from . import passages
    vit0 = max(1.0, min(4.0, float(vis.get("vitesse") or 1)))
    debut, evite = passages.corriger(str(f), debut, duree * vit0 / ral, deja, vis.get("_textes") or (),
                                     explicite=vis.get("debut", "auto") != "auto")
    lent_repli = ral
    if evite == "inconnu":      # 17/12 : clip illisible → écarté pour ce plan (autre clip), jamais monté à l'aveugle
        raise PassageInvalide(f"{Path(f).name} : clip illisible, passage non vérifié")
    if evite == "aucun":
        r = passages.repli(str(f), debut, duree * vit0 / ral, deja, vis.get("_textes") or ())
        if r is None: raise PassageInvalide(f"{Path(f).name} : aucun passage propre de {duree * vit0:.1f} s")
        debut, lent_repli, mode = r; evite = None
        if mode == "replay": vis = {**vis, "zoom": max(float(vis.get("zoom") or 1), 1.25)}     # le replay, plus serré
        print(f"  repli : {mode} (×{lent_repli:g}) à {debut:g} s plutôt qu'une image figée", flush=True)
    if evite: print(f"  passage corrigé ({evite} évité) : {Path(f).name} part de {debut:g} s", flush=True)
    if vis.get("montre") and not rappel and not cale:
        # 07/12 (créateur, Højbjerg : « quand on dit cage vide, on ne voit pas la cage vide ; il frappe, but : on ne voit
        # que la célébration ») : le passage est calé sur la seconde qui MONTRE ce que dit la voix (CLIP, leçon montrer-ce-qui-est-dit)
        debut = montrer(str(f), debut, duree * vit0 / ral, deja, str(vis["montre"]), bornes=vis.get("_bornes"))
    if not rappel: debut = debut_net(str(f), debut, duree)
    accroche = False
    if vis.get("_ouverture"):
        # 10/12 (chien perdu, 2e rejet : « images floues ») : l'ouverture, floue à 25,5 s, était envoyée à 11 s… sur les
        # passages des plans 4 et 5, qui étaient alors repoussés un par un jusque dans la partie floue du clip (10,1 → 13,8 s,
        # 12,5 → 24,5 s, 15,5 → 27,5 s). L'ouverture nette se cherche d'abord HORS des passages choisis par les autres plans ;
        # s'il n'y en a pas, elle reprend 2 s d'un passage montré plus loin sans le « consommer » (une accroche, pas un doublon
        # qui bouscule tout le récit).
        res = [tuple(r) for r in vis.get("_reserves") or []]
        d1 = ouverture_nette(str(f), debut, duree * vit0 / ral, deja_clip + res)
        if d1 == debut and res:
            d1 = ouverture_nette(str(f), debut, duree * vit0 / ral, deja_clip)
            accroche = d1 != debut
        debut = d1
    # 03/12 (créateur) : un geste long (fabrication, chantier, trajet) se montre ACCÉLÉRÉ, du début à la fin (×1 à ×4)
    vit = max(1.0, min(4.0, float(vis.get("vitesse") or 1)))
    # 10/12 (leçon jamais-apres-la-fin-du-clip) : après TOUS les réglages (déjà-vu, coupe, montrer, début net), le
    # départ pouvait tomber à la fin du clip ou après : ffmpeg ne recevait aucune image → plan NOIR (34 vidéos jetées
    # pour 2 publiées le 10/12). Dernier filet : s'il ne reste pas assez de clip, replay ralenti ; sinon on recule.
    debut, lent_repli = dans_le_clip(str(f), float(debut), duree, vit, lent_repli, deja_clip, vis.get("_textes") or ())
    if regie:
        try:
            sha = rp.empreinte(f)
            producteur = vis.get("_producteur_rythme")
            if producteur is not None:
                # Même clip local, avant tout effacement, ralenti ou filtre de rythme.
                # Une piste déjà montée ne peut jamais signer les images de la source.
                registre = producteur.obtenir(f, total, dim, sar, vis.get("_indices_rythme"),
                                              (debut, min(total, debut + duree * vit)))
            evts = rp.evenements(registre, sha, total)
            if rp.numero(vis.get("debut")) and vis.get("cale"):
                voulu = rp.mapping(vis["debut"], vit, ral, None if vis.get("cadre") == "large" else vis.get("temps_fort"), vis.get("arret"), FPS)
                rp.controle_intervalle(vis["debut"], rp.source_t(duree, voulu), total, FPS, evts)
        except rp.MontageInvalide as e:
            raise PassageInvalide(str(e)) from e
    if isinstance(vis.get("debut"), (int, float)) and vis.get("x") and abs(float(debut) - float(vis["debut"])) >= 1.0:
        RECALES.append((vis["x"], float(vis["debut"]), round(float(debut), 2)))
    # 12/12 (créateur : « même notre outil pour flouter les sous-titres pas à nous n'est pas au point ») : les sous-titres
    # de la source sont EFFACÉS, décor reconstruit (effaceur.nettoyer : vrai décor vu sans texte, sinon LaMa) sur une copie
    # de l'extrait ; le flou reste le repli quand l'effaceur renonce (budget, rien relu, texte encore lisible).
    src, deb = str(f), float(debut)
    filtre_titre, recadrage_titre, sig_titre = "", None, ""
    titre_de_veille = False
    from . import incrustations
    if incrustations.mode() in ("observer", "appliquer"):
        essai = {}
        try:
            essai = incrustations.analyser(f)
        except (OSError, ValueError, RuntimeError) as e:
            essai = {"etat":"non_evaluable", "raison":type(e).__name__}
        if essai.get("zones"):
            print(f"  incrustation source : {len(essai['zones'])} candidat(s) fixé(s) au cadre", flush=True)
        zone_lue = incrustations.zone_veille(essai, vis.get("_titres_veille"))
        if incrustations.mode() == "appliquer":
            fin_titre = min(float(essai.get("duree",0)), debut + (duree + .6) * vit)
            action, zone = incrustations.decision_preuve(
                essai, vis.get("incrustation_source_preuve"), debut,
                min(float(essai.get("duree",0)), debut + (duree + .6) * vit + .5))
            if action == "revoir" and zone_lue and essai.get("sha256"):
                sujets = incrustations.actions_suivies(f, debut, fin_titre)
                zone = incrustations.recadrage_veille(zone_lue, sujets)
                action = "recadrer" if zone else "ecarter"
                titre_de_veille = bool(zone)
            if action == "ecarter":
                raise PassageInvalide("titre incrusté confirmé : aucune coupe sûre pour l’action")
            if action in ("effacer", "recadrer"):
                w0,h0 = passages._taille(str(f))
                try: ch = incrustations.filtre(action, zone, w0, h0)
                except ValueError as e: raise PassageInvalide(str(e)) from e
                if action == "effacer":
                    filtre_titre = ch + ","
                else:
                    lw0,lh0,x0,y0 = map(int, ch.removeprefix("crop=").split(":"))
                    recadrage_titre = (x0,y0,lw0,lh0)
                    vis = {**vis, "cadre":"large", "zoom":1.0}
                sig_titre = hashlib.sha256((essai["sha256"]+ch).encode()).hexdigest()[:16]
    if not accroche: deja_clip.append((debut, debut + duree * vit / (ral if vit == 1 else 1)))
    zones_txt = passages.zones_effacees(f, debut, fenetre=duree * 6 + 1)
    if regie:
        try:
            lent_avant = lent_repli
            reste_avant = (duree_media(f) - debut) / vit
            tf_avant = vis.get("temps_fort") if vis.get("cadre") != "large" else None
            if vit == 1 and lent_repli == 1 and tf_avant is None and 0.5 < reste_avant < duree + 0.3:
                lent_avant = float(f"{min(1.5, (duree + 0.3) / reste_avant):.3f}")
            avant = rp.mapping(debut, vit, lent_avant, tf_avant, vis.get("arret"), FPS)
            rp.controle_intervalle(debut, rp.source_t(duree, avant), total, FPS, evts)
        except rp.MontageInvalide as e:
            raise PassageInvalide(str(e)) from e
    if zones_txt:
        from . import effaceur
        propre = effaceur.nettoyer(str(f), float(debut), (duree + 0.6) * vit + 0.5, zones_txt, d, fps=FPS)
        if propre: src, deb = propre, 0.0
    z = min(2.5, max(1.0, float(vis.get("zoom") or 1)))
    cx, cy = ([float(c) for c in vis.get("centre")][:2] if isinstance(vis.get("centre"), list) and len(vis["centre"]) >= 2 else (0.5, 0.5))
    tf = vis.get("temps_fort")
    large = vis.get("cadre") == "large"
    mesure = {}
    if CADRE_AUTO[0] and not large and vis.get("cadre") != "serre" and not vis.get("remplir") and not isinstance(vis.get("centre"), list) \
            and (vis.get("zoom") or 1) <= 1 and vis.get("cible_x") is None:
        # 07/12 (créateur, silencieux X5L6xI9WZO8 : « on voyait l'arme à 50 %, ni le début ni la fin ») : un sujet long et
        # couché (arme, voiture, planche…) dans une source horizontale déborde du cadre 9:16 → image entière (cadre large)
        large, mesure = sujet_large(str(f), float(debut), duree)
        if large: print(f"  cadre large : sujet plus large que le cadre ({mesure})", flush=True)
        if not large:
            large, m2 = plusieurs_au_premier_plan(str(f), float(debut), duree)
            if large: mesure = m2; print(f"  cadre large : {m2['combien']} personnes de premier plan ne tiennent pas dans le vertical ({m2})", flush=True)
    intro = (vis.get("_accroche_cadree") and os.environ.get("SQUABOT_ACCROCHE_CADREE") == "1"
             and os.environ.get("SQUABOT_SUIVI") != "0" and duree > 2.2 and not large and not regie
             and vit == lent_repli == 1 and tf is None and not vis.get("arret") and vis.get("cible_x") is None
             and not zones_txt and not (vis.get("_lot_natif") and vis["_lot_natif"].permis)
             and duree_media(src) - deb >= duree + .6)
    sortie = Path(d) / f"vertical8_{Path(f).stem}_{debut:g}_{duree:.1f}_{int(bool(vis.get('remplir')))}_{z:g}_{cx:g}_{cy:g}_{vit:g}_{tf}_{lent_repli:g}_{ETALONNAGE[0]}c2{'_large2' if large else ''}_s3{'_auto' if mesure and large else ''}{'_suit' + str(vis.get('cible_x')) if vis.get('cible_x') is not None and not large else ''}{'_arret' + str(vis.get('arret')) if vis.get('arret') else ''}{'_flou' if zones_txt else ''}.mp4"
    if zones_txt:
        signature = hashlib.sha1(repr(zones_txt).encode()).hexdigest()[:10]
        sortie = sortie.with_name(sortie.stem + "_" + signature + sortie.suffix)
    if sig_titre: sortie = sortie.with_name(sortie.stem + "_titre" + sig_titre + sortie.suffix)
    if src != str(f): sortie = sortie.with_name(sortie.stem + "_ef" + sortie.suffix)
    if intro and vis.get("rythme", True): sortie = sortie.with_name(sortie.stem + "_baseacc" + sortie.suffix)
    preuve = None
    if regie:
        try:
            total_rendu = rp.video(src)[0]
            reste_image = (total_rendu - deb) / vit
            tf_image = tf if vit == 1 and not large else None
            if tf_image is not None and (not rp.numero(tf_image) or not 0 <= tf_image <= duree):
                raise rp.MontageInvalide("ancre de ralenti invalide")
            lent_image = lent_repli
            reste_filtre = (duree_media(src) - deb) / vit
            if vit == 1 and tf_image is None and lent_repli == 1 and 0.5 < reste_filtre < duree + 0.3:
                lent_image = float(f"{min(1.5, (duree + 0.3) / reste_filtre):.3f}")
            carte = rp.mapping(debut, vit, lent_image, tf_image, vis.get("arret"), FPS)
            fin = rp.source_t(duree, carte)
            rp.controle_intervalle(debut, fin, total, FPS, evts)
            if fin-debut > reste_image*vit + 1e-6: raise rp.MontageInvalide("copie nettoyée trop courte")
            preuve = dict(sha=sha, total=total, dim=dim, sar=sar, evenements=evts, mapping=carte,
                          ecrit=vis.get("_debut_auteur", vis.get("debut")), utile=duree, zooms=[])
            ident = rp.cache_id([rp.VERSION, sha, evts, carte, duree])
            sortie = sortie.with_name(sortie.stem + "_rp" + ident + sortie.suffix)
        except rp.MontageInvalide as e:
            raise PassageInvalide(str(e)) from e
    if large:
        # 05/12 (créateur, robot Unitree : « le gars en noir » coupé par le recadrage, flèche sur le robot) : quand la voix
        # désigne quelqu'un à l'image ou qu'une flèche pointe un détail, on DÉZOOME : image entière, nette, au centre,
        # sur un fond flou d'elle-même (pas de bande noire ni d'assombrissement). La flèche se place sur l'image entière.
        b = recadrage_titre or bords_noirs(str(f), debut, duree)
        if b: lw, lh = b[2], b[3]
        else:
            lw, lh = (int(x) for x in subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                      "stream=width,height", "-of", "csv=p=0:s=x", str(f)], capture_output=True, text=True, timeout=30).stdout.split()[0].split("x")[:2])
        # cadre large automatique : on zoome jusqu'à la largeur de l'objet (marge comprise), pas de l'image entière
        zl = min(1.6, max(1.0, 1 / (mesure.get("etendue", 1) + 0.1))) if mesure else 1.0
        cxl = mesure.get("centre", .5) if mesure else .5
        # 11/12 (créateur, ratons face au chat : le clip tenait sur un tiers de l'écran entre deux bandes floues, sujets
        # minuscules) : quand le bot VOIT les sujets et qu'ils tiennent tous dans un cadre plus serré, il zoome sur eux
        # (au plus LARGE_ZOOM_MAX). Rien de vu, ou des sujets d'un bord à l'autre : image entière, comme avant (leçon
        # designe-visible : la personne désignée par la voix n'est jamais coupée).
        if not recadrage_titre and not mesure and os.environ.get("SQUABOT_SUIVI") != "0":
            from . import suivi
            e = suivi.etendue(str(f), debut, min(8.0, duree * max(1.0, vit) + 0.5))
            if e and e[1] - e[0] < 0.92:
                zl = min(LARGE_ZOOM_MAX, max(1.0, 1 / (e[1] - e[0])))
                cxl = (e[0] + e[1]) / 2
                print(f"    cadre large resserré sur les sujets : ×{zl:.2f} (ils occupent {e[1] - e[0]:.0%} de la largeur)", flush=True)
        LARGE[str(sortie)] = min(1.0, W * zl * lh / lw / H)
        _e = passages.bande_en_sortie(str(f), debut, duree * vit, H, bords=b, large=LARGE[str(sortie)])
        if _e: EFFACE[str(sortie)] = _e
    if not sortie.exists() and large:
        flou_src = "" if src != str(f) else passages.flou_bande(f, debut, fenetre=duree * 6 + 1)
        filtre = ((f"[0:v]{filtre_titre}{flou_src}crop={b[2]}:{b[3]}:{b[0]}:{b[1]}," if b else f"[0:v]{filtre_titre}{flou_src}") +
                  f"split[fa][fb];[fa]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},gblur=sigma=28[fond];" +
                  (f"[fb]scale={int(W * zl) // 2 * 2}:-2:flags=lanczos,crop={W}:ih:'min(max(0,iw*{cxl:.3f}-{W // 2}),iw-{W})':0[av];"
                   if zl > 1.01 else (f"[fb]scale={W}:{H}:force_original_aspect_ratio=decrease:"
                   f"force_divisible_by=2:flags=lanczos[av];" if titre_de_veille else f"[fb]scale={W}:-2:flags=lanczos[av];")) +
                  f"[fond][av]overlay=(W-w)/2:(H-h)/2,setsar=1,fps={FPS}")
        reste = (duree_media(src) - deb) / vit
        if vit > 1: filtre += f",setpts=PTS/{vit:g}"
        elif lent_repli > 1:        # ralenti fluide (rappel court, repli) aussi en cadre large
            filtre += f",setpts={lent_repli:.3f}*PTS,minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
        elif 0.5 < reste < duree + 0.3: filtre += f",setpts={min(1.5, (duree + 0.3) / reste):.3f}*PTS"
        if isinstance(vis.get("arret"), list):        # arrêt sur indice aussi en cadre large
            t0, d0 = vis["arret"]
            filtre += (f",loop=loop={int(d0 * FPS)}:size=1:start={int(t0 * FPS)},setpts=N/{FPS}/TB"
                       f",eq=saturation=0.55:brightness=-0.04:enable='between(t,{t0:.2f},{t0 + d0:.2f})'")
        from . import restauration as _r
        filtre += "," + _r.lumiere(str(f), debut, duree) + BASE_IMAGE + ("," + ETALONNAGES[ETALONNAGE[0]] if ETALONNAGE[0] in ETALONNAGES else "")
        filtre += f",tpad=stop_mode=clone:stop_duration={duree + 1:.2f}"
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{deb:g}", "-i", src,
                        "-t", f"{duree + 0.6:.2f}", "-filter_complex", filtre, "-an", "-c:v", "libx264", "-crf", "10",
                        "-preset", "fast", "-pix_fmt", "yuv420p", str(sortie)], check=True, timeout=600)   # 08/12 : leçon ffmpeg-fige
    lot = vis.get("_lot_natif")
    if not large and (regie or not sortie.exists() or (lot and lot.permis)):
        # 03/12 (créateur) : JAMAIS de bandes noires ni d'assombrissement, l'image du jeu remplit tout l'écran (9:16),
        # cadrée sur l'action (centre du mouvement). Le zoom éventuel (score incrusté) se fait dans ce cadre.
        ax = cx if isinstance(vis.get("centre"), list) else centre_action(str(f), debut, duree)
        b = bords_noirs(str(f), debut, duree)
        axe = ax
        cible = vis.get("cible_x")
        serre = vis.get("zoom_par") == "realisateur"
        if cible is None and (z == 1 or serre) and not isinstance(vis.get("centre"), list) and os.environ.get("SQUABOT_SUIVI") != "0":
            # 10/12 (leçon cadre-suit-le-sujet) : le cadre vertical SUIT ce qu'on regarde au lieu de rester sur un centre fixe.
            # Personne, animal, véhicule : la piste la plus importante. Match en plan large : le ballon, sinon le groupe de joueurs.
            # Zone morte + vitesse limitée + lissage : la caméra ne tremble pas. Rien de net à suivre → centre du mouvement, comme avant.
            from . import suivi
            e, quoi = suivi.axe(str(f), debut, min(12.0, duree * max(1.0, vit) + 0.6), cible=vis.get("montre"))
            if e:
                axe = e; print(f"    cadre qui suit : {quoi.get('classe')} (présent {quoi.get('presence', 0):.0%}, course {quoi.get('course', 0):.0%}, dans le cadre {quoi.get('tenue', 0):.0%})", flush=True)
                if serre and z > 1:
                    z = zoom_qui_tient(z, quoi.get("part", 1.0), suivi.etendue(str(f), debut, min(8.0, duree * max(1.0, vit) + 0.5)))
                    cy = quoi.get("cy", cy)
                    print(f"    zoom du réalisateur gardé à ×{z:g} (le sujet reste entier dans le cadre)", flush=True)
                if quoi.get("zoom", 1) > z and not large:
                    # 10/12 (Mbappé–Arsenal, planche regardée : joueurs minuscules au-dessus d'une pelouse vide) : en plan
                    # large de sport, le cadre se resserre sur le groupe et se pose à sa hauteur
                    z, cy = quoi["zoom"], quoi["cy"]
                    print(f"    cadre resserré sur l'action : ×{z:g}, hauteur {cy:.0%}", flush=True)
        if cible is not None and z == 1:
            # 05/12 (créateur : « décaler la vidéo progressivement à l'endroit où est l'autre perso, même ratio ») : la caméra
            # GLISSE en 0,6 s du centre de l'action vers ce que la voix désigne (flèche), puis s'arrête dessus. Plein écran.
            bx = min(1.0, max(0.0, float(cible)))
            u = "(1-cos(PI*min(1,t/0.6)))/2"
            axe = f"({ax}+({bx}-{ax})*{u})"
            if b: lw, lh = b[2], b[3]
            else:
                lw, lh = (int(x) for x in subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height", "-of", "csv=p=0:s=x", str(f)], capture_output=True, text=True, timeout=30).stdout.split()[0].split("x")[:2])
            cw = min(lw, lh * W / H); gauche = min(max(0, lw * bx - cw / 2), lw - cw)
            SUIVI[str(sortie)] = round((lw * bx - gauche) / cw, 3)
            vis = {**vis, "rythme": False}          # pas de saut de zoom pendant le glissement
        # 10/12 (leçon nettoyer-avant-d-agrandir, créateur : « clips rugueux, remplis de grain ») : on retire les blocs de
        # compression et le grain À LA TAILLE D'ORIGINE, puis on agrandit, puis une netteté douce. Avant : on agrandissait
        # d'abord (×2,7 pour un clip 720p) et on renforçait la netteté → le grain était agrandi ET accentué.
        _e = passages.bande_en_sortie(str(f), debut, duree * vit, H, zoom=z, cy=cy, bords=b)
        if _e: EFFACE[str(sortie)] = _e
        facteur = 0
        try:                                # 14/12 (chantier « image ») : la perte de netteté se mesure plan par plan
            _ws, _hs = (b[2], b[3]) if b else passages._taille(str(f))
            facteur = 1440 / max(1.0, min(_ws, _hs * W / H) / z)
            AGRANDI[str(sortie)] = round(facteur, 2)
        except Exception: pass
        from . import restauration
        propre, net = restauration.pour_clip(str(f), z)
        flou_src = "" if src != str(f) else passages.flou_bande(f, debut, fenetre=duree * 6 + 1)
        cadrage = ((f"[0:v]{filtre_titre}{flou_src}crop={b[2]}:{b[3]}:{b[0]}:{b[1]}[nb];[nb]" if b else f"[0:v]{filtre_titre}{flou_src}") +
                  f"crop='min(iw,ih*{W}/{H})/{z}':'ih/{z}':"
                  f"'min(max(0,iw*{axe}-min(iw,ih*{W}/{H})/{z}/2),iw-min(iw,ih*{W}/{H})/{z})':"
                  f"'min(max(0,ih*{cy}-ih/{z}/2),ih-ih/{z})',")
        filtre = cadrage + f"{propre}scale={W}:{H}:flags=lanczos,setsar=1,fps={FPS}"
        # clip trop court : on le ralentit (jusqu'à ×1,5) plutôt que de figer la dernière image
        reste = (duree_media(src) - deb) / vit
        if tf is not None and vit == 1:
            # vitesse normale jusqu'au mot fort, puis ralenti x0,5 fluide (images calculées) + couleurs qui claquent
            filtre += (f",setpts='if(lt(T,{tf}),PTS,({tf}+(T-{tf})*2)/TB)'"
                       f",minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
                       f",eq=saturation=1.55:contrast=1.15:gamma=0.97:enable='gte(t,{tf})'"
                       f",colorbalance=rs=.06:bs=-.05:rm=.04:bm=-.03:enable='gte(t,{tf})'")
        elif vit > 1: filtre += f",setpts=PTS/{vit:g}"
        elif lent_repli > 1:
            filtre += f",setpts={lent_repli:.3f}*PTS,minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
        elif 0.5 < reste < duree + 0.3:
            lent = min(1.5, (duree + 0.3) / reste)
            filtre += f",setpts={lent:.3f}*PTS"
            if lent > 1.1:      # 04/12 : ralenti FLUIDE (images intermédiaires calculées, ffmpeg minterpolate) au lieu d'images doublées
                filtre += f",minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
        if isinstance(vis.get("arret"), list):
            # arrêt sur image au mot (l'indice) : la même image tenue `d` s, un peu plus sombre et désaturée, puis ça repart
            t0, d0 = vis["arret"]
            filtre += (f",loop=loop={int(d0 * FPS)}:size=1:start={int(t0 * FPS)},setpts=N/{FPS}/TB"
                       f",eq=saturation=0.55:brightness=-0.04:enable='between(t,{t0:.2f},{t0 + d0:.2f})'")
        filtre += "," + restauration.lumiere(str(f), debut, duree) + restauration.finition(net) + ("," + ETALONNAGES[ETALONNAGE[0]] if ETALONNAGE[0] in ETALONNAGES else "")
        if preuve is not None:
            statique = (rp.numero(axe) and preuve["sar"] == "1:1" and src == str(f)
                        and vit == 1 and tf is None and lent_image == 1 and not vis.get("arret")
                        and cible is None and reste_image >= duree + .3)
            if statique and vis.get("rythme", True):
                cadre = rp.projection(preuve["dim"], b, z, axe, cy, W, H)
                preuve["zooms"] = rp.planifier(duree, preuve["evenements"], debut, cadre, z, FPS)
                filtre += rp.filtre(preuve["zooms"], FPS, W, H)
            ancien = str(sortie)
            sortie = sortie.with_name(sortie.stem + "_" + rp.cache_id([axe, cy, z, b, filtre]) + sortie.suffix)
            if ancien in AGRANDI: AGRANDI[str(sortie)] = AGRANDI.pop(ancien)
            if ancien in EFFACE: EFFACE[str(sortie)] = EFFACE.pop(ancien)
            if ancien in SUIVI: SUIVI[str(sortie)] = SUIVI.pop(ancien)
        elif not intro and vis.get("rythme", True): filtre += rythme(duree, f"{Path(f).stem}{debut:g}", tf if vit == 1 else None, z)
        # jamais relu en boucle (« rembobinage ») : s'il manque de la vidéo, la dernière image est tenue
        filtre += f",tpad=stop_mode=clone:stop_duration={duree + 1:.2f}"
        def _rendre(fl, delai):
            cible_rendu = sortie.with_suffix(".part.mp4") if regie else sortie
            try:
                subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{deb:g}", "-i", src,
                                "-t", f"{duree + 0.6:.2f}", "-filter_complex", fl, "-an", "-c:v", "libx264", "-crf", "10",
                                "-preset", "fast", "-pix_fmt", "yuv420p", str(cible_rendu)], check=True, timeout=delai)
                if regie: cible_rendu.replace(sortie)
            finally:
                if regie: cible_rendu.unlink(missing_ok=True)   # 08/12 : leçon ffmpeg-fige   # intermédiaire quasi sans perte
        try:
            if not sortie.exists(): _rendre(filtre, 420)
        except subprocess.TimeoutExpired:
            # 10/12 (leçon flous-regroupes) : un plan trop lourd ne fait plus tomber toute la vidéo — on le refait
            # avec UN seul flou et sans images calculées (ralenti simple)
            print(f"  plan trop lent à rendre ({Path(f).name} à {debut:g} s) : refait en version légère", flush=True)
            if regie:
                sortie.unlink(missing_ok=True)
                raise PassageInvalide("rendu lent : pas de repli qui désynchronise la preuve")
            lourd = passages.flou_bande(f, debut, fenetre=duree * 6 + 1)
            leger = filtre.replace(lourd, passages.flou_bande(f, debut, fenetre=duree * 6 + 1, maxi=1)) if lourd else filtre
            leger = re.sub(r",minterpolate=[^,]*", "", leger)
            _rendre(leger, 420)
        if lot and facteur > 2:
            from .restauration_native import Passage
            avant = cadrage + propre
            lot.passages[str(sortie)] = Passage(src, deb, duree + .6, vit, avant + f"fps={FPS}",
                                                "[0:v]" + filtre[len(avant):])
    if preuve is not None:
        try:
            r_duree, r_dim, _ = rp.video(sortie)
            if r_dim != (W, H) or r_duree + .5/FPS < duree:
                raise rp.MontageInvalide("intermédiaire incomplet ou dimensions inattendues")
        except rp.MontageInvalide as e:
            sortie.unlink(missing_ok=True)
            raise PassageInvalide(str(e)) from e
        PLANS_REGIE[str(sortie)] = {**preuve, "rendu": r_duree}
    if intro and str(sortie) not in EFFACE:
        from . import accroche as ac
        avant = str(sortie)
        sortie = Path(ac.rendre(avant, duree, FPS, W, H, z))
        if str(sortie) != avant and avant in AGRANDI:
            # La mesure de netteté ne doit pas présenter la base comme le plus gros crop.
            AGRANDI[str(sortie)] = round(AGRANDI[avant] * min(1.35, 1.4 / z), 2)
    ORIGINE[str(sortie)] = (str(f), debut)
    if os.environ.get("SQUABOT_REGIE_SON") == "1" and vit == 1 and lent_repli == 1 and tf is None and not vis.get("arret"):
        if duree_media(src) - deb >= duree + 0.305:
            TEMPS_SOURCE[str(sortie)] = {"source": str(f), "debut": debut, "lineaire": True}
    return str(sortie)


def renfort(mp4, z=1.0, b=None):
    """04/12 (créateur : « rendre plus net, sans IA qui déforme ») : léger renforcement de netteté (unsharp 0,6) quand le
    clip est agrandi de plus de 1,3x. Mesuré sur 6 images (docs/upscale.md) : aucune méthode classique (lanczos, CAS,
    spline, débruitage, FSRCNN/ESPCN) ne recrée de détail (écarts < 0,2 dB) ; unsharp léger = image perçue plus nette sans
    halo ni déformation. Plus fort (1,2) ou CAS = halos et score en baisse : refusé."""
    try:
        h = int(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=height",
                                "-of", "csv=p=0", mp4], capture_output=True, text=True, timeout=30).stdout.split()[0])
    except (ValueError, IndexError, subprocess.TimeoutExpired): return ""
    hs = (b[3] if b else h) / max(1.0, z)
    return ",unsharp=5:5:0.6:5:5:0" if H / max(1, hs) > 1.3 else ""


def ouverture_nette(mp4, debut, duree, deja=()):
    """06/12 (leçon ouverture-nette, 1er motif de rejet : « début flou » ×6 en 3 jours) : debut_net compare le début au
    reste du MÊME passage ; si tout le passage est flou (mise au point, bougé), la vidéo s'ouvrait floue et le contrôle
    la jetait. Pour le 1er plan, les 2 premières secondes doivent valoir ≥ 60 % de la netteté médiane du CLIP entier
    (ou être nettes dans l'absolu) ; sinon on prend la fenêtre nette la plus proche du clip, hors passages déjà montrés."""
    try:
        import cv2
        from .placement import nettete, NET_SUR, NET_NET
        cap = cv2.VideoCapture(mp4)
        fin = (cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) / (cap.get(cv2.CAP_PROP_FPS) or 25)
        def n(t):
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, fr = cap.read()
            return nettete(cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)) if ok else None
        pas = 0.5
        prof = {round(i * pas, 2): n(i * pas) for i in range(int(fin / pas))}
        cap.release()
        vals = sorted(x for x in prof.values() if x)
        if not vals: return debut
        ref = vals[len(vals) // 2]
        net = lambda t: (prof.get(round(round(t / pas) * pas, 2)) or 0)
        bon = lambda t: all(net(t + u) >= 0.6 * ref or net(t + u) >= NET_SUR for u in (0, 0.5, 1.0, 1.5))
        # 10/12 : le contrôle compare l'ouverture au reste de la VIDÉO, pas du clip. Un clip mou partout (source basse
        # définition, filé de caméra) passait ici puis était signalé. Critère absolu en plus : les 2 premières secondes
        # doivent valoir au moins NET_NET ; sinon on prend la fenêtre libre la plus nette du clip, si elle l'est vraiment plus.
        pire = lambda t: min(net(t + u) for u in (0, 0.5, 1.0, 1.5))
        if bon(debut) and pire(debut) >= NET_NET: return debut
        libres = [t for t in prof if t + duree <= fin + 0.2 and not any(t < b and t + duree > a for a, b in deja)]
        for t in sorted(libres, key=lambda t: abs(t - debut)):
            if bon(t) and pire(t) >= NET_NET:
                print(f"  ouverture floue évitée : {Path(mp4).name} part de {t:g} s au lieu de {debut:g} s", flush=True)
                return t
        if bon(debut):                                     # clip mou partout : sa fenêtre la plus nette, si le gain est réel
            mieux = max(libres, key=pire, default=debut)
            if pire(mieux) >= 1.5 * max(pire(debut), 1) and bon(mieux):
                print(f"  ouverture la plus nette du clip : {Path(mp4).name} part de {mieux:g} s au lieu de {debut:g} s "
                      f"(netteté {pire(mieux):.0f} contre {pire(debut):.0f})", flush=True)
                return mieux
            return debut
        for t in sorted(libres, key=lambda t: abs(t - debut)):
            if bon(t):
                print(f"  ouverture floue évitée : {Path(mp4).name} part de {t:g} s au lieu de {debut:g} s", flush=True)
                return t
        return debut
    except Exception:
        return debut


def debut_net(mp4, debut, duree):
    """04/12 (créateur) : un clip ne démarre jamais sur des images floues (mise au point, flou de bougé, fondu) :
    on avance jusqu'à la première image nette (au plus 2,5 s), nette = au moins 45 % de la netteté du passage."""
    try:
        import cv2
        from .placement import nettete, NET_SUR
        cap = cv2.VideoCapture(mp4)
        def n(t):
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, fr = cap.read()
            return nettete(cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)) if ok else None
        ref = sorted(x for x in (n(debut + duree * u) for u in (.3, .5, .7, .9)) if x)
        if not ref: cap.release(); return debut
        ref = ref[len(ref) // 2]
        t = debut
        while t <= debut + 2.5:
            x = n(t)
            if x is None or x >= 0.45 * ref or x >= NET_SUR: break
            t += 0.25
        cap.release()
        if t > debut: print(f"  début flou évité : {Path(mp4).name} part de {t:g} s au lieu de {debut:g} s", flush=True)
        return round(min(t, debut + 2.5), 2)
    except Exception:
        return debut


def duree_media(mp4):
    try:
        return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", mp4],
                                    capture_output=True, text=True, timeout=30).stdout.strip())
    except (ValueError, subprocess.TimeoutExpired):
        return 0.0


COUPES = {}


def coupes(mp4):
    """Instants des changements de plan d'une vidéo (méthode de PySceneDetect « ContentDetector », BSD, refaite en
    quelques lignes) : écart de teinte/saturation/luminosité entre deux images, 6 images/s."""
    if mp4 in COUPES: return COUPES[mp4]
    import cv2, numpy as np
    cap = cv2.VideoCapture(mp4); fps = cap.get(cv2.CAP_PROP_FPS) or 30
    pas = max(1, int(round(fps / 6))); prec, out, i = None, [], 0
    while True:
        ok = cap.grab()
        if not ok: break
        if i % pas == 0:
            ok, fr = cap.retrieve()
            if ok:
                h = cv2.cvtColor(cv2.resize(fr, (96, 54)), cv2.COLOR_BGR2HSV).astype(np.float32)
                if prec is not None and float(np.abs(h - prec).mean((0, 1)).mean()) > 23 and (not out or i / fps - out[-1] > 0.5):
                    out.append(round(i / fps, 2))
                prec = h
        i += 1
    cap.release()
    COUPES[mp4] = out
    return out


def bords_noirs(mp4, debut, duree):
    """Bandes noires incrustées dans la source (bandes « cinéma », vidéo déjà verticale avec bandes) : (x, y, l, h) de
    l'image utile, ou None. Elles sont retirées avant le cadrage plein écran."""
    import cv2, numpy as np
    cap = cv2.VideoCapture(mp4); acc = None
    for k in range(6):
        cap.set(cv2.CAP_PROP_POS_MSEC, (debut + duree * (k + .5) / 6) * 1000); ok, fr = cap.read()
        if not ok: continue
        g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY).astype(np.float32); acc = g if acc is None else np.maximum(acc, g)
    cap.release()
    if acc is None: return None
    lig, col = acc.mean(1) > 20, acc.mean(0) > 20
    if not lig.any() or not col.any(): return None
    y0, y1 = int(np.argmax(lig)), len(lig) - int(np.argmax(lig[::-1]))
    x0, x1 = int(np.argmax(col)), len(col) - int(np.argmax(col[::-1]))
    h, w = acc.shape
    if (y1 - y0) > 0.97 * h and (x1 - x0) > 0.97 * w: return None
    if (y1 - y0) < 0.3 * h or (x1 - x0) < 0.3 * w: return None
    return (x0 // 2 * 2, y0 // 2 * 2, (x1 - x0) // 2 * 2, (y1 - y0) // 2 * 2)


def centre_action(mp4, debut, duree):
    """Abscisse (0-1) du centre du mouvement entre debut et debut+duree : là où se passe l'action, pour cadrer en 9:16."""
    import cv2, numpy as np
    cap = cv2.VideoCapture(mp4); fps = cap.get(cv2.CAP_PROP_FPS) or 30
    cap.set(cv2.CAP_PROP_POS_MSEC, debut * 1000)
    prec, cumul, n = None, None, 0
    while n < int(duree * fps):
        ok, fr = cap.read()
        if not ok: break
        n += 1
        if n % max(1, int(fps / 6)): continue
        g = cv2.resize(cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY), (160, 90)).astype(np.float32)
        if prec is not None:
            d = np.abs(g - prec); d[d < 12] = 0; cumul = d if cumul is None else cumul + d
        prec = g
    cap.release()
    if cumul is None or cumul.sum() < 1: return 0.5
    col = cumul.sum(0); x = float((col * np.arange(len(col))).sum() / col.sum()) / len(col)
    return round(0.5 + (x - 0.5) * 0.8, 3)          # un peu ramené vers le centre (évite les cadrages extrêmes)


def moment_fort(mp4, duree, deja=()):
    """Début du passage le plus agité de la vidéo (mouvement, changements d'image) : là où il se passe quelque chose.
    `deja` : intervalles (début, fin) de ce clip déjà montrés dans la vidéo, à ne pas remontrer."""
    import cv2, numpy as np
    cap = cv2.VideoCapture(mp4); fps = cap.get(cv2.CAP_PROP_FPS) or 30
    total = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps
    if total <= duree + 1: cap.release(); return 0
    pas, prec, agit = max(1, int(fps / 4)), None, []
    i = 0
    while True:
        ok = cap.grab()
        if not ok: break
        if i % pas == 0:
            ok, fr = cap.retrieve()
            g = cv2.resize(cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY), (96, 54)).astype(np.float32)
            agit.append(0 if prec is None else float(np.abs(g - prec).mean())); prec = g
        i += 1
    cap.release()
    a = np.array(agit); n = max(1, int(duree * 4))
    if len(a) <= n: return 0
    somme = np.convolve(a, np.ones(n), "valid")[: len(a) - n]
    for d0, d1 in deja:                          # passages déjà vus : interdits
        lo, hi = max(0, int((d0 - duree) * 4)), min(len(somme), int(d1 * 4) + 1)
        somme[lo:hi] = -1
    j = int(somme.argmax()) if len(somme) else 0
    return round(max(0, j / 4 - 1.5), 1)        # 1,5 s avant le pic : on voit arriver l'action (créateur, 01/12)


def premiere_image(mp4):
    import cv2, numpy as np
    cap = cv2.VideoCapture(mp4); ok, fr = cap.read(); cap.release()
    img = cv2.cvtColor(fr, cv2.COLOR_BGR2RGB) if ok else np.zeros((H, W, 3), np.uint8)
    jpg = mp4[:-4] + ".jpg"; cv2.imwrite(jpg, cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
    return img, jpg


def nette(fichier, mini=560):
    """Une photo affichée en plein écran vertical doit avoir assez de pixels, sinon elle est floue (créateur, 02/12)."""
    try:
        from PIL import Image
        with Image.open(fichier) as im: return min(im.size) >= mini
    except Exception:
        return False


def ensemble_puis_serre(plans):
    """11/12 (créateur, ratons face au chat : 8 plans du même clip, TOUS en image entière sur un tiers de l'écran) :
    l'image entière est un plan d'ENSEMBLE, pas une façon de monter. Par clip, on garde au plus un plan large sur trois
    (le premier, puis un rappel), sauf quand une flèche ou une cible dit qu'il faut voir toute l'image ; les autres
    reviennent au plein écran qui suit le sujet. → nombre de plans rendus au plein écran."""
    vus, n = {}, 0
    for p in plans:
        for vis in visuels(p):
            src = vis.get("x") or vis.get("clip") or vis.get("url")
            if not src or vis.get("cadre") != "large": continue
            if isinstance(p.get("fleche"), dict) or vis.get("cible") or vis.get("cible_x") is not None or vis.get("cadre_voulu"):
                continue
            k = vus.get(src, 0); vus[src] = k + 1
            if k % 3: vis.pop("cadre"); vis["_ensemble_retire"] = True; n += 1
    return n


def _viser_clip(p, clip, instant):
    p["_vise"] = viser(clip, p["fleche"], instant)
    if p["_vise"]: p["fleche"] = {**p["fleche"], "x": p["_vise"][0], "y": p["_vise"][1], "_cadre": p["_vise"]}


def _appliquer_natif(lot, clips, assets, fichiers, visees):
    for cle, (clip, credit) in clips.items():
        if clip not in lot.rendus: continue
        nouveau = lot.rendus[clip]
        img, jpg = lot.apercus[clip]
        assets[cle] = (img, *assets[cle][1:])
        clips[cle] = (nouveau, credit)
        for pid, chemin in fichiers.items():
            if chemin == clip[:-4] + ".jpg": fichiers[pid] = jpg
        for table in (ORIGINE, TEMPS_SOURCE, PLANS_REGIE, EFFACE, SUIVI):
            if clip in table: table[nouveau] = table[clip]
    for p, cle, instant in visees.values(): _viser_clip(p, clips[cle][0], instant)


def preparer_images(v, theme, dossier):
    """Photos tout de suite ; illustrations demandées en arrière-plan (1 toutes les 45 s, limite gratuite),
    et traitées (netteté, profondeur) au fil de leur arrivée : l'attente sert à travailler sur le reste."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    cache = Path(dossier) / "cache"; cache.mkdir(exist_ok=True)
    style = theme["style_visuel"]; teinte = style.get("grade", "sepia")
    assets, sources, fichiers, deja = {}, {}, {}, set()
    clips = {}                               # clé -> mp4 vertical (vidéos réelles)
    sans_ia = theme.get("images_ia") is False
    verifiee = theme.get("verite") == "verifiee" and theme.get("redaction") == "actu"
    compte_regie = config.comptes().get(v.get("compte"), {})
    from .habillage_html import charte_motion
    charte_plan = charte_motion(v["compte"]) if compte_regie.get("charte") else None
    producteur_rythme = None
    if compte_regie.get("rythme_preuve") is True:
        from .rythme_source import Registre
        producteur_rythme = Registre(dossier)
    registre_rythme = producteur_rythme.sources if producteur_rythme else None
    from .restauration_native import Lot
    # 14/12 : agrandissement natif sur carte, mis en service pas à pas (fiche de la vidéo, compte, ou atelier d'essai)
    lot, visees = Lot(bool(v.get("agrandissement_natif") or compte_regie.get("agrandissement_natif")
                           or os.environ.get("SQUABOT_NATIF") == "1")), {}
    AGRANDI.clear()
    v.pop("agrandissement", None)
    DEJA_VU.clear(); ORIGINE.clear(); TEMPS_SOURCE.clear(); PLANS_REGIE.clear(); SONS.clear(); VOIX_SEULES.clear(); Y3D.clear(); RECALES.clear()
    from . import passages
    passages.RENFORT[0] = bool(v.get("effacement_renforce"))   # 12/12 : 2e montage, bandes de sous-titres effacées en entier
    ETALONNAGE[0] = style.get("etalonnage")
    CADRE_AUTO[0] = bool(style.get("cadre_auto"))   # jamais sport ni jeu : leurs plans larges deviendraient minuscules
    pris_stock = set()                       # une même vidéo ou photo libre n'est utilisée qu'une fois
    prets, attente = {}, {}                  # (plan, k) -> (fichier, générée, crédit) ; futur -> (plan, k, vis)
    file = ThreadPoolExecutor(max_workers=1)
    serres = ensemble_puis_serre(v["_plans"])
    if serres: print(f"  plan d'ensemble puis plans serrés : {serres} plan(s) large(s) rendus au plein écran", flush=True)
    for p in v["_plans"]:
        for k, vis in enumerate(visuels(p)):
            fichier, credit = None, None; AUTRES.clear()
            if (p is v["_plans"][0] and p["_debut"] < .1 and len(visuels(p)) == 1
                    and p.get("type") not in ("titre", "fiche", "compteur", "score")
                    and not p.get("fleche") and not vis.get("motion")
                    and p["_fin"] - p["_debut"] > 2.2):
                vis = {**vis, "_accroche_cadree": True}
            if isinstance(vis.get("motion"), dict):
                # 08/12 (créateur : montage 2026) : séquence de motion design (globe, barres, compteur, titre, versus…)
                from . import motion, motion3d
                mo = motion.rendre(vis["motion"], max(1.5, p["_fin"] - p["_debut"]), cache / f"motion_{p['_id']}_{k}.mp4",
                                   # 10/12 : la couleur d'accent et le fond de la CHAÎNE (style_visuel.couleurs du thème) ; avant,
                                   # « couleur » n'existait dans aucun thème : tous les plans motion sortaient en jaune par défaut.
                                   couleur=style.get("couleur") or (style.get("couleurs") or {}).get("accent") or "#ffd60a",
                                   polices=style.get("polices"),
                                   **({"charte": charte_plan} if charte_plan else {}),
                                   fond=(style.get("couleurs") or {}).get("fond") or "#0b1020",
                                   image=next(reversed(list(fichiers.values())), None),        # le décor du plan 3D = le clip d'avant, flouté
                                   sujet=f"{v.get('titre') or ''} {p.get('texte') or ''}", theme=f"{style.get('decor') or ''} {theme.get('nom') or ''}",   # objets du décor = ceux du sujet
                                   # 12/12 (leçon decor-selon-le-sport) : un seul sport pour toute la vidéo (thème, sinon titre + script)
                                   sport_defaut=motion3d.sport_video(v.get("titre"), v.get("script"), str(theme.get("decor_sport") or "")))
                if mo:
                    import numpy as np
                    from . import motion3d                        # 10/12 : chaque scène en volume a sa signature sonore
                    p.setdefault("_bruits", []).extend(motion3d.sons(motion3d.vers_3d(vis["motion"], f"motion_{p['_id']}_{k}"), p["_debut"], p["_fin"] - p["_debut"]))
                    modele = vis["motion"].get("modele")
                    if modele == "loupe-de-preuve":
                        p["_bruits"].extend([(p["_debut"] + .2, "click-snap-firm", .45),
                                             (p["_debut"] + 1.4, "whoosh-fast-medium", .3)])
                    elif modele == "duel-de-chiffres":
                        p["_bruits"].extend((p["_debut"] + .3 + j * .08, "data-tick", .18) for j in range(10))
                        if int(vis["motion"]["g"]) != int(vis["motion"]["d"]):
                            p["_bruits"].append((p["_debut"] + 1.1, "impact-deep-firm", .5))
                    cle = f"{p['_id']}.{k}"; img, jpg = premiere_image(str(mo))
                    y3 = motion3d.y_sous(motion3d.vers_3d(vis["motion"], f"motion_{p['_id']}_{k}"))
                    if y3: Y3D[cle] = y3                      # 10/12 : le sous-titre passe à la hauteur libre du plan 3D
                    clips[cle] = (str(mo), "animation Squabot"); assets[cle] = (img, np.zeros(img.shape[:2], np.float32), 0.5, 0.45)
                    sources[cle] = "animation Squabot"; fichiers.setdefault(p["_id"], jpg)
                    continue
            if vis.get("x"):
                if registre_rythme is not None: vis = {**vis, "_debut_auteur": vis.get("debut")}
                auteur = vis["x"].split("x.com/")[-1].split("/")[0]
                n_clips = sum(1 for w in visuels(p) if w.get("x")) or 1
                if p.get("_tampon_t") is not None and n_clips == 1:
                    # 04/12 (créateur, « remontada ») : le temps fort passe au RALENTI fluide et change de couleur à l'instant du mot
                    vis = {**vis, "temps_fort": round(max(0.0, p["_tampon_t"] - p["_debut"]), 2)}
                if n_clips == 1 and isinstance(p.get("fleche"), dict) and "_fleche_large" not in p and vis.get("cadre") != "large":
                    # 05/12 (leçon designe-visible) : la caméra glisse vers ce que la flèche montre (x lu sur l'image entière)
                    vis = {**vis, "cible_x": float(p["fleche"].get("x", .5))}
                if p["_debut"] < 0.1 and k == 0: vis = {**vis, "_ouverture": True}   # leçon ouverture-nette
                # 10/12 (Ronaldo) : un passage choisi seconde par seconde sur le découpage (« passages_exacts ») n'est pas recalé
                # sur les coups : le recalage (11 → 14,4 s) avait mangé les images des plans suivants.
                # (le relais et la tournée écrivent en regardant la planche du clip, seconde par seconde : leurs secondes sont
                # gardées telles quelles, ni « action audible » ni « montrer ce qui est dit » — leçon recalage-respecte-le-recit)
                exact = (v.get("passages_exacts") or str(v.get("redige_par") or "").startswith("claude")) and isinstance(vis.get("debut"), (int, float))
                if exact: vis = {**vis, "cale": True}
                if exact:
                    try:                                  # 10/12 (leçon passage-ecrit-sur-une-image-vue) : jamais un plan que l'auteur n'a pas vu
                        from .x import plan_vu
                        tid = vis["x"].rstrip("/").split("/")[-1].split("?")[0]
                        vuj = json.loads((config.RACINE / "data" / "x" / "vus" / tid / "vu.json").read_text())
                        med = next(m for m in vuj.get("medias", []) if m.get("type") == "video")
                        d1, change = plan_vu(med, float(vis["debut"]), (p["_fin"] - p["_debut"]) / n_clips)
                        if change:
                            print(f"  passage écrit sur un plan jamais montré ({vis['debut']:g} s) : on part du plan vu, {d1:g} s", flush=True)
                            vis = {**vis, "debut": d1}
                    except Exception: pass
                if n_clips == 1 and not exact and not vis.get("rappel") and (ACTION.search(str(p.get("texte", ""))) or ACTION.search(_phrase(v, p))):
                    vis = {**vis, "_action": True}        # leçon action-audible : le passage est calé sur les coups qu'on entend
                if n_clips == 1 and p.get("_arret_t") is not None:
                    fl = p["fleche"]; d_arret = 1.0 if fl.get("arret") is True else min(1.1, max(0.6, float(fl["arret"])))
                    vis = {**vis, "arret": [round(max(0.0, p["_arret_t"] - p["_debut"]), 2), round(d_arret, 2)]}
                r = preparer_clip({**vis, "_registre_rythme": registre_rythme, "_producteur_rythme": producteur_rythme, "_lot_natif": lot}, cache,
                                  (p["_fin"] - p["_debut"]) / n_clips)
                if r and r.get("clip") in EFFACE and "_y_efface" not in p:
                    # 11/12 (créateur) : notre sous-titre se pose là où celui de la source a été effacé, à sa taille
                    p["_y_efface"], p["_h_efface"] = EFFACE[r["clip"]]
                if r and isinstance(p.get("fleche"), dict) and "_fleche_large" not in p:
                    fl = p["fleche"]
                    if r.get("clip") in LARGE:       # cadre large (deux choses éloignées à montrer ensemble) : image entière
                        p["fleche"] = {**fl, "y": round(0.5 + (float(fl.get("y", .45)) - 0.5) * LARGE[r["clip"]], 3)}; p["_fleche_large"] = True
                    elif r.get("clip") in SUIVI:     # caméra qui glisse : la flèche arrive quand le cadre est posé sur la cible
                        p["fleche"] = {**fl, "x": SUIVI[r["clip"]], "retard": 0.6}; p["_fleche_large"] = True
                if r and r.get("clip") and isinstance(p.get("fleche"), dict) and p["fleche"].get("cible") and "_vise" not in p and p["_id"] not in visees:
                    # 07/12 (créateur, Højbjerg : « une flèche sur le joueur, pause un instant ») : la flèche pointe là où le
                    # modèle de vision VOIT la cible sur l'image réellement montée (leçon fleche-visee), plus au jugé
                    instant = (vis.get("arret") or [0.3])[0]
                    if lot.permis and r["clip"] in lot.passages:
                        visees.setdefault(p["_id"], (p, f"{p['_id']}.{k}", instant))
                    else: _viser_clip(p, r["clip"], instant)
                if r and vis.get("arret") and isinstance(p.get("fleche"), dict):     # la flèche arrive sur l'image figée
                    p["fleche"] = {**p["fleche"], "retard": max(float(p["fleche"].get("retard", 0)), vis["arret"][0])}
                if r and r.get("clip"):
                    import numpy as np
                    cle = f"{p['_id']}.{k}"; img, jpg = premiere_image(r["clip"])
                    from .x import credit
                    clips[cle] = (r["clip"], "via Reddit" if "reddit.com" in vis["x"] or "redd.it" in vis["x"] else credit(auteur))
                    # 01/12 (créateur) : on entend TOUJOURS le son d'origine des clips (sous la voix, pleinement dans les pauses)
                    son_v = vis.get("son", True)
                    if p.get("vo") and son_v is True: son_v = 0.8     # 08/12 : passage VO — le son du clip remonte
                    if son_v == "voix": VOIX_SEULES.add(cle); son_v = True      # musique protégée : on n'en garde que les voix
                    if son_v is not False and son_v != 0:
                        SONS[cle] = min(0.8, float(son_v)) if not isinstance(son_v, bool) else 0.6
                    assets[cle] = (img, np.zeros(img.shape[:2], np.float32), 0.5, 0.45)
                    sources[cle] = f"𝕏 @{auteur} : {vis['x']}"; fichiers.setdefault(p["_id"], jpg)
                    continue
                if r and r.get("photo"):
                    fichier, credit = r["photo"], f"𝕏 @{auteur} : {vis['x']}"
            if fichier is None and verifiee and vis.get("recherche"):   # la vraie photo officielle (Google Knowledge Graph)
                fichier, credit = images.photo_kg(vis["recherche"], cache)
            if fichier is None and verifiee and vis.get("recherche"):   # sinon la vraie photo Wikimedia, par son nom
                fichier, nom = choisir_photo(vis, cache, deja)
                if fichier: credit = f"Wikimedia Commons : {nom}"; deja.add(nom)
            if fichier is None and vis.get("recherche") and (vis.get("archive") or verifiee):   # archives libres (loc.gov)
                fichier, credit = choisir_archive(vis, cache)
            requete = vis.get("stock") or (vis.get("prompt") if sans_ia and not vis.get("photo") and not vis.get("recherche") else None)
            if requete and verifiee:
                requete = None      # 02/12 (créateur) : plus d'images de banque « sans rapport » dans une actu réelle
            if fichier is None and requete:
                # banques libres : vraie vidéo d'abord (Pexels), sinon vraie photo (Pexels, Openverse)
                requete = mots_stock(requete)
                mp4, info = images.stock_video(requete, cache, pris_stock, min(8, p["_fin"] - p["_debut"]))
                if mp4:
                    import numpy as np
                    pris_stock.add(info[0]); cle = f"{p['_id']}.{k}"
                    try: clip = vertical(mp4, cache, {**vis, "remplir": vis.get("remplir", True), "_registre_rythme": registre_rythme, "_producteur_rythme": producteur_rythme, "_lot_natif": lot},
                                         p["_fin"] - p["_debut"])
                    except PassageInvalide as e: print("  vidéo libre écartée :", e, flush=True); clip = None
                if mp4 and clip:
                    img, jpg = premiere_image(clip)
                    clips[cle] = (clip, info[1])
                    assets[cle] = (img, np.zeros(img.shape[:2], np.float32), 0.5, 0.45)
                    sources[cle] = f"{info[1]} (vidéo libre)"; fichiers.setdefault(p["_id"], jpg)
                    continue
                fichier, info = images.stock_photo(requete, cache, pris_stock)
                if fichier: pris_stock.add(info[0]); credit = info[1]
            if fichier is None and vis.get("photo"):
                fichier = images.photo_commons(vis["photo"], cache)
                if fichier: credit = f"Wikimedia Commons : {vis['photo']}"; deja.add(vis["photo"])
            if fichier is None and vis.get("recherche"):
                fichier, nom = choisir_photo(vis, cache, deja)
                if fichier: credit = f"Wikimedia Commons : {nom}"; deja.add(nom)
            if fichier and verifiee and not nette(fichier):
                print(f"  photo trop petite, écartée (floue en plein écran) : {Path(str(fichier)).name}", flush=True); fichier = None
            if fichier:
                prets[(p["_id"], k)] = (fichier, False, credit, vis)
                # plan long avec peu de photos : une photo DIFFÉRENTE toutes les ~2,2 s au lieu de la même en boucle
                manque = int((p["_fin"] - p["_debut"]) / theme.get("densite", 2.2)) - len(visuels(p))
                if credit and credit.startswith("Wikimedia") and manque > 0:
                    for j, (f2, nom2) in enumerate(AUTRES[:min(manque, 2)]):
                        if nom2 in deja or (verifiee and not nette(f2)): continue
                        deja.add(nom2); prets[(p["_id"], 100 + k * 10 + j)] = (f2, False, f"Wikimedia Commons : {nom2}", vis)
                AUTRES.clear()
            elif vis.get("prompt") and not sans_ia:
                f = file.submit(images.illustration, vis["prompt"], style.get("prompt", ""), cache, vis.get("graine", p.get("graine", 1)))
                attente[f] = (p["_id"], k, vis)

    if lot.passages:
        v["agrandissement"] = {"natif": lot.terminer(cache, clips, premiere_image)}
        _appliquer_natif(lot, clips, assets, fichiers, visees)

    def traiter(pid, k, fichier, generee, credit, vis):
        cle = f"{pid}.{k}"
        try:
            img, dep = images.preparer(fichier, teinte, generee, vis.get("recadrage"))
        except Exception as e:                    # image illisible (format inconnu, page web) : on s'en passe
            print(f"  image ignorée ({Path(str(fichier)).name}) : {str(e)[:80]}", flush=True); return
        assets[cle] = (img, dep, *images.point_fort(dep))
        sources[cle] = credit; fichiers.setdefault(pid, fichier)

    for (pid, k), (fichier, generee, credit, vis) in prets.items():   # pendant que les illustrations arrivent
        traiter(pid, k, fichier, generee, credit, vis)
    for f in as_completed(attente):
        pid, k, vis = attente[f]
        fichier = f.result()
        if fichier: traiter(pid, k, fichier, True, "Illustration générée (Pollinations)", vis)
    file.shutdown()
    for p in v["_plans"]:
        p["_cles"] = sorted((c for c in assets if c.split(".")[0] == str(p["_id"])), key=lambda c: int(c.split(".")[1]))
    return assets, sources, fichiers, clips


CAMS = ["avance", "recule"]      # 02/12 (créateur) : une image fixe, c'est juste un zoom, rien qui la déforme ou la balade


def image_voisine(plans, i):
    """Clé de la photo la plus proche du plan i (d'abord avant, puis après), ou None."""
    for j in list(range(i - 1, -1, -1)) + list(range(i + 1, len(plans))):
        if plans[j].get("_cles"): return plans[j]["_cles"][-1 if j < i else 0]
    return None


def decouper(plans, densite=2.2, clips=None):
    """Chaque plan devient des sous-plans. Images fixes : un visuel toutes les `densite` secondes environ, puis gros plans
    quand un visuel revient. Vraies vidéos : chaque clip est joué UNE fois, en continu, à la suite (pas de va-et-vient
    entre clips, pas de boucle). Les plans de texte gardent la vidéo précédente (ou un visuel flouté) en fond."""
    clips = clips or {}
    dernier, joue = None, 0.0           # dernier clip montré et combien de secondes en ont déjà été jouées
    tous = [c for p in plans for c in p.get("_cles", [])]
    for i, p in enumerate(plans):
        cles = p.get("_cles", [])
        if p["type"] in ("titre", "fiche", "compteur", "score"):
            p["_fond"] = cles[0] if cles else (dernier or (tous[0] if tous else None))
            propre = [c for c in cles if c in clips]
            if propre:                   # 05/12 (Yamal) : le carton a son propre passage de clip → il joue derrière, jamais figé
                p["_sous"] = [{"debut": p["_debut"], "fin": p["_fin"], "cle": propre[0], "decalage": 0}]
                dernier, joue = propre[0], p["_fin"] - p["_debut"]; continue
            if dernier not in clips:     # carton AVANT tout clip (souvent le tout début) : le 1er clip démarre déjà derrière,
                suivant = next((c for c in tous if c in clips), None)        # jamais une image figée (02/12, 1 vue)
                if suivant: dernier, joue = suivant, 0.0
            # pendant un carton, la dernière vidéo continue (image tenue si elle est finie) au lieu d'une image figée
            p["_sous"] = [{"debut": p["_debut"], "fin": p["_fin"], "cle": dernier, "decalage": joue}] if dernier in clips else []
            joue += p["_fin"] - p["_debut"]
            continue
        if not cles:
            # 04/12 (Odetari : photo introuvable → 11 s d'écran noir) : un plan resté sans image garde le clip en cours
            # (ou prend le prochain clip), comme un carton ; jamais un fond noir
            if dernier not in clips: dernier, joue = next((c for c in tous if c in clips), None), 0.0
            p["_sous"] = [{"debut": p["_debut"], "fin": p["_fin"], "cle": dernier, "decalage": joue}] if dernier in clips else []
            if not p["_sous"]:
                # 12/12 (Regragui, rejet « écran noir » + « grandes bandes noires ») : vidéo sans aucun clip et photo
                # introuvable → le plan restait NOIR. Il reprend la photo voisine (précédente, sinon suivante), autre mouvement.
                photo = image_voisine(plans, i)
                if photo:
                    p["_sous"] = [{"debut": p["_debut"], "fin": p["_fin"], "cle": photo, "camera": CAMS[(i + 1) % len(CAMS)],
                                   "zoom": 1.0, "focus": p.get("focus", 0.5)}]
                    print(f"  plan {i} sans image : il reprend la photo voisine {photo} plutôt qu'un écran noir", flush=True)
            joue += p["_fin"] - p["_debut"]; continue
        d = p["_fin"] - p["_debut"]
        if all(c in clips for c in cles):
            pas = d / len(cles)
            dessins = [c for c in cles if clips[c][1] == "animation Squabot"]
            durs = [pas] * len(cles)
            if dessins and len(dessins) < len(cles) and pas > MOTION_MAX:      # le dessin est plafonné, les clips prennent le reste
                reste = (d - MOTION_MAX * len(dessins)) / (len(cles) - len(dessins))
                durs = [MOTION_MAX if c in dessins else reste for c in cles]
            t, sous = p["_debut"], []
            for j, c in enumerate(cles):
                suite = c == dernier and all(x in dessins for x in cles[:j])   # le clip commencé avant (ou sous un carton) continue
                sous.append({"debut": t, "fin": t + durs[j], "cle": c, "decalage": joue if suite else 0,
                             "camera": "fixe", "zoom": 1.0, "focus": 0.5})
                t += durs[j]
            p["_sous"] = sous
            reels = [c for c in cles if c not in dessins]
            if reels: dernier, joue = reels[-1], (joue if sous[cles.index(reels[-1])]["decalage"] else 0) + durs[cles.index(reels[-1])]
            continue
        n = max(len(cles), min(int(round(d / densite)), int(d // 1.2) or 1))
        pas = d / n
        p["_sous"] = []
        for j in range(n):
            cle = cles[j % len(cles)]
            detail = j >= len(cles) and (j // len(cles)) % 2 == 1
            p["_sous"].append({"debut": p["_debut"] + j * pas, "fin": p["_debut"] + (j + 1) * pas, "cle": cle,
                               "camera": p.get("camera", CAMS[(i + j) % len(CAMS)]) if j == 0 else CAMS[(i + j) % len(CAMS)],
                               "zoom": 1.0, "focus": p.get("focus", 0.5)})      # plus de « gros plan » x1,55 : flou
        dernier = cles[-1]
    return plans


def a_du_son(mp4):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(mp4)],
                       capture_output=True, text=True)
    return bool(r.stdout.strip())


def niveau_db(src, deb=None, duree=None):
    """Niveau moyen d'un son en dB (ffmpeg volumedetect) ; None s'il est illisible ou muet."""
    cmd = ["ffmpeg", "-nostdin", "-hide_banner"] + (["-ss", f"{deb:.2f}"] if deb is not None else []) + (["-t", f"{duree:.2f}"] if duree else []) + \
          ["-i", str(src), "-vn", "-af", "volumedetect", "-f", "null", "-"]
    m = re.search(r"mean_volume:\s*(-?[\d.]+) dB", subprocess.run(cmd, capture_output=True, text=True).stderr or "")
    return float(m.group(1)) if m and float(m.group(1)) > -80 else None


def gain_clip(voix_db, clip_db, vol):
    """11/12 (créateur, ratons laveurs : « la bande son est au même niveau que la voix, on entend mal ») : le son d'un clip
    était posé à un volume fixe (×0,3), quel que soit son niveau d'origine — un clip déjà fort, avec sa propre musique,
    couvrait la voix. Il est maintenant calé SUR la voix : 14 dB dessous (10 dB si le plan demande un son fort, ≥ 0,6),
    avant même la compression pendant que la voix parle. Jamais amplifié de plus de 6 dB. → gain en dB."""
    if voix_db is None or clip_db is None: return round(20 * math.log10(max(0.02, min(float(vol), 1.0) * 0.5)), 1)   # sans mesure : prudent
    ecart = 10 if float(vol) >= 0.6 else 14
    return round(min(6.0, (voix_db - ecart) - clip_db), 1)


def son_des_clips(plans, clips, mix, ratio=8, voix_seule=None, raccords=()):
    """Le son d'origine d'un clip (une chanson, un cri, une réplique) joué sous la voix pendant son passage,
    quand le plan le demande (`"son": true` ou un volume 0-1). Sinon les clips restent muets sous la voix."""
    from . import regie_son
    pistes, bilan = [], []
    for p in plans:
        for sp in p.get("_sous", []):
            cle = sp.get("cle")
            if cle not in SONS or cle not in clips: continue
            src, deb = ORIGINE.get(clips[cle][0], (None, 0))
            if src and not a_du_son(src):           # 07/12 : un clip sans piste son faisait échouer tout le mixage
                print(f"  clip muet (aucune piste son) : {Path(src).name}", flush=True); continue
            if src:
                continu = bool(raccords and clips[cle][0] in TEMPS_SOURCE)
                pistes.append(regie_son.Piste(src, deb + sp.get("decalage", 0), sp["debut"], sp["fin"] - sp["debut"],
                                              SONS[cle], cle in VOIX_SEULES, cle, continu,
                                              regie_son.duree_audio(src) if continu else 0.0))
    if not pistes: return []
    if raccords:
        pistes, bilan = regie_son.raccorder(pistes, raccords)
    entrees, filtres = ["-i", str(mix)], []
    # 07/12 (créateur, machette : « on n'entend pas le son de l'arme ») : la clé de compression est la VOIX seule. Avant,
    # c'était le mix entier (voix + musique continue) : le son des clips restait écrasé du début à la fin.
    cle_voix = len(pistes) + 1
    if voix_seule and Path(str(voix_seule)).exists(): pistes_cle = ["-i", str(voix_seule)]
    else: pistes_cle, cle_voix = [], 0
    from .surete import voix_seules
    voix_db = niveau_db(voix_seule if cle_voix else mix)
    for k, piste in enumerate(pistes, 1):
        src, deb, t0, d = piste.source, piste.source_debut, piste.debut, piste.duree
        vol, seules = piste.volume, piste.voix_seules
        # son d'origine entier (bruitages, moteur, cris : c'est ce qui rend le clip vivant) ; Demucs seulement si demandé
        propre = voix_seules(src, deb, d, Path(str(mix)).parent / "cache" / "sons") if seules else None
        if propre: entrees += ["-t", f"{d:.2f}", "-i", str(propre)]
        else: entrees += ["-ss", f"{deb:.2f}", "-t", f"{d:.2f}", "-i", src]
        g = gain_clip(voix_db, niveau_db(propre or src, None if propre else deb, d), vol)
        print(f"  son du clip {k} : {g:+.1f} dB (calé sous la voix)", flush=True)
        filtres.append(f"[{k}:a]volume={g}dB,afade=t=in:d={piste.fondu_in:g}:curve={piste.courbe_in},"
                       f"afade=t=out:st={max(0,d-piste.fondu_out):.3f}:d={piste.fondu_out:g}:curve={piste.courbe_out},"
                       f"adelay={int(t0 * 1000)}|{int(t0 * 1000)}[s{k}]")
    # le son des clips passe SOUS la voix : compressé dès que la voix parle (sidechain), puis mêlé au mix
    filtres.append("".join(f"[s{k}]" for k in range(1, len(pistes) + 1)) +
                   (f"amix=inputs={len(pistes)}:normalize=0[clips];" if len(pistes) > 1 else "anull[clips];") +
                   (f"[{cle_voix}:a]aresample=48000,aformat=channel_layouts=stereo,apad[v2];[0:a]anull[v1];" if cle_voix else "[0:a]asplit=2[v1][v2];") +
                   f"[clips][v2]sidechaincompress=threshold=0.03:ratio={ratio:g}:attack=15:release=120[cd];"
                   "[v1][cd]amix=inputs=2:normalize=0:duration=first[m]")
    sortie = Path(str(mix) + ".son.wav")
    try:
        r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", *entrees, *pistes_cle,
                            "-filter_complex", ";".join(filtres), "-map", "[m]", str(sortie)],
                           capture_output=True, text=True, timeout=120)
        if r.returncode == 0:
            sortie.replace(mix); print(f"  son d'origine gardé sur {len(pistes)} passage(s)", flush=True)
            return bilan
    except (OSError, subprocess.TimeoutExpired):
        pass
    sortie.unlink(missing_ok=True)
    print("  son d'origine non mixé : piste indisponible", flush=True)
    return []


def agrandir(mp4, hauteur=2560):
    """Export vertical 1440p par défaut. YouTube choisit le codec de diffusion.
    Conserve le fichier source si la dernière passe échoue.
    """
    # Petit noyau sur la luminance seule pour limiter les halos autour des titres.
    filtre = f"scale=-2:{hauteur}:flags=lanczos,unsharp=3:3:0.25:3:3:0"
    mp4 = Path(mp4); tmp = mp4.with_name(mp4.stem + "_1440.mp4")
    r = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(mp4), "-vf", filtre,
                        "-c:v", "libx264", "-preset", "medium", "-crf", "14", "-profile:v", "high", "-pix_fmt", "yuv420p", "-c:a", "copy",
                        "-movflags", "+faststart", str(tmp)])
    if r.returncode == 0 and tmp.exists() and tmp.stat().st_size > 1000: tmp.replace(mp4); print("  export 1440×2560", flush=True)
    else: tmp.unlink(missing_ok=True); print("  export 1440 raté : reste en 1080", flush=True)


def planche_video(mp4, chemin, pas=1.0):
    """Planche-contact d'après la vidéo finale : une image par seconde, 8 par ligne."""
    from . import habillage_html
    rangs = max(1, -(-int(habillage_html._duree(mp4) / pas) // 8))
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(mp4), "-vf",
                    f"fps={1 / pas},scale=216:384,tile=8x{rangs}", "-frames:v", "1", "-q:v", "3", str(chemin)], check=True, timeout=180)


def faire_miniature(v, dossier, fichiers, th, candidats=()):
    """Miniature d'un Short : verticale, la meilleure image de la vidéo (nette, colorée) + les 3 mots de la miniature.
    Sans images candidates : l'ancienne miniature 16:9 (plans choisis dans « miniature.plans »)."""
    m = v.get("miniature", {})
    if candidats:
        try:                                         # 11/12 : composée comme une affiche (polices modernes, sujet en gros plan)
            from . import miniature_html
            # 11/12 : on essaie les trois meilleures images et on garde la première où le texte ne couvre pas la tête
            mes, choisie = None, None
            for cand in miniature.classer(list(candidats))[:3]:
                m2 = miniature_html.composer(dossier / "miniature_essai.jpg", cand, m.get("titre") or v["titre"], config.compte(v["compte"]).get("theme"),
                                             (th.get("style_visuel") or {}).get("miniature"), v["compte"])
                if mes is None or m2.get("tete_couverte", 0) < mes.get("tete_couverte", 0) - 0.1:
                    mes, choisie = m2, cand; (dossier / "miniature_essai.jpg").replace(dossier / "miniature.jpg")
                if mes.get("tete_couverte", 0) <= 0.25: break
            (dossier / "miniature_essai.jpg").unlink(missing_ok=True)
            v["miniature_mesures"] = mes
            print(f"  miniature affiche : {Path(choisie).name} {mes}", flush=True); return
        except Exception as e:
            print("  miniature affiche impossible :", str(e)[:160], flush=True)
        try:
            choisie = miniature.verticale(dossier / "miniature.jpg", candidats, m.get("titre") or v["titre"],
                                          th["style_visuel"]["couleurs"])
            print(f"  miniature verticale : {Path(choisie).name}", flush=True); return
        except Exception as e:
            print("  miniature verticale impossible :", e, flush=True)
    choix = [i - 1 for i in m.get("plans", [])] or sorted(fichiers)[:2]
    imgs = [fichiers[i] for i in choix if i in fichiers][:2]
    miniature.fabriquer(dossier / "miniature.jpg", *(imgs + [None, None])[:2], m.get("titre", v["titre"]),
                        m.get("tampon"), th["style_visuel"]["couleurs"])


def clips_x_absents(dossier, v):
    """Clips 𝕏 du script qui restent à télécharger alors que la source 𝕏 est en panne. → liste de liens (vide si tout va bien)."""
    from . import x as _x
    if not _x.compte_ko(): return []
    cache = Path(dossier) / "cache"; out = []
    for p in v.get("plans") or []:
        for vis in (p.get("visuels") or []) + ([p["visuel"]] if isinstance(p.get("visuel"), dict) else []):
            lien = vis.get("x") if isinstance(vis, dict) else None
            if not lien or not _x.est_x(lien): continue
            d = cache / ("x_" + lien.rstrip("/").split("/")[-1].split("?")[0])
            if not (d.exists() and any(f.suffix.lower() in (".mp4", ".jpg", ".jpeg", ".png", ".webp") for f in d.glob("*"))) and lien not in out:
                from . import reserve
                if reserve.contient(lien): continue          # 12/12 : déjà chez nous (réserve), 𝕏 n'est pas nécessaire
                out.append(lien)
    return out


def fabriquer(dossier, planche_seule=False):
    from .garde_fabrication import etape
    etape("verification")
    dossier = Path(dossier); v = lire(dossier)
    try:                                         # 11/12 : chrono des étapes lourdes (chrono.py)
        from . import chrono as _chrono; _chrono.installer()
    except Exception: _chrono = None
    from . import qualite                     # 04/12 : un brouillon cassé est jeté et réécrit, jamais une panne en boucle
    # 13/12 (leçon plan-sans-type) : un plan sans type ni visuel ne se fabrique jamais : jeté et réécrit, pas d'échec en boucle
    casse = [b for b in qualite.controler(v)[0] if b.startswith(("aucun plan", "script coupé", "plan(s) "))]
    if casse:
        from . import verdict                  # 13/12 : le décideur unique est le seul à jeter (leçon decideur-unique)
        verdict.jeter(v, "brouillon cassé : " + " ; ".join(casse), "fabrique"); v["rejet_auto"] = time.strftime("%Y-%m-%d %H:%M")
        ecrire(dossier, v); (config.RACINE.parent / "refaire.flag").write_text(v["id"])
        print("  " + v["rejet"] + " → créneau réécrit", flush=True); return
    manque = clips_x_absents(dossier, v)
    if manque and not planche_seule:
        # 10/12 (compte 𝕏 suspendu) : monter sans ses clips donnait une vidéo sans image, jetée, puis réécrite, en boucle.
        # On attend : le script reste « à fabriquer » et repart dès que la source revient (ou qu'une autre voie est décidée).
        from . import x as _x
        v["attend"] = f"source 𝕏 en panne depuis {(_x.compte_ko() or {}).get('depuis')} UTC : {len(manque)} clip(s) à télécharger"
        ecrire(dossier, v); print("  " + v["attend"] + " → fabrication remise à plus tard", flush=True); return
    v.pop("attend", None)
    c = verifier(v); th = c["theme_detail"]
    t0 = time.time()
    if v.get("dialogue"): v["script"] = " ".join(r["dit"].strip() for r in v["dialogue"])   # texte dit = toutes les répliques
    else:                                        # 14/12 : le stock déjà écrit suit les règles de voix (leçons appel-jamais-dit,
        from .redacteur import appel_a_la_fin, negation_complete     # negation-complete) avant que la voix soit faite
        if appel_a_la_fin(v) + negation_complete(v): ecrire(dossier, v)
    script = v["script"].strip()
    from .oral import a_dire                     # 04/12 : l'empreinte suit le texte DIT (prononciation corrigée → voix refaite)
    dit = a_dire(script, c.get("langue", "fr"), c.get("registre", "jeune"), c.get("accent"), v.get("prononciation"))
    empreinte = hashlib.md5(f"{script}{dit}{c['voix']}{v.get('voix_persos')}{'fixe2' if v.get('dialogue') else ''}".encode()).hexdigest()[:10]
    wav, calage_f = dossier / "voix.wav", dossier / "mots.json"
    sauve = dossier / "cache" / f"voix_{empreinte}.wav"           # la voix survit d'une fabrication à l'autre
    etape("voix")
    if not wav.exists() and sauve.exists(): import shutil; shutil.copy(sauve, wav)
    # 07/12 (créateur : « le bot fait la voix une fois, la colle, puis fait les ajustements avec la voix déjà générée ») :
    # la voix est gardée compressée DANS le dossier de la vidéo (voix.ogg, enregistré dans le dépôt, le .wav ne l'est pas).
    # Refabrication, correctif de montage, essai : même texte + même voix = aucun nouvel appel payant.
    ogg = dossier / "voix.ogg"
    if not wav.exists() and ogg.exists() and calage_f.exists() and json.loads(calage_f.read_text()).get("empreinte") == empreinte:
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(ogg), "-ar", "48000", "-ac", "1", str(wav)], check=True, timeout=120)
        print("Voix reprise (déjà faite pour ce texte, aucun nouvel appel)", flush=True)
    # 06/12 (leçon voix-cache-moteur) : une voix gardée n'est reprise que si son moteur est connu et accepté ; sinon une
    # vidéo « refaite avec la voix Gemini » ressortait avec l'ancienne voix de secours restée en cache.
    from .qualite import voix_refusee
    ancien = json.loads(calage_f.read_text()) if calage_f.exists() else {}
    if ancien.get("empreinte") == empreinte and (not ancien.get("voix") or voix_refusee({"voix_utilisee": ancien["voix"]})):
        print(f"Voix en cache rejetée (moteur « {ancien.get('voix') or 'inconnu'} ») : voix refaite", flush=True)
        for f in (wav, sauve, calage_f): f.unlink(missing_ok=True)
    elif ancien.get("empreinte") == empreinte: v["voix_utilisee"] = ancien["voix"]
    if not wav.exists() or not calage_f.exists() or json.loads(calage_f.read_text()).get("empreinte") != empreinte:
        voix.MODELE_PRO["nom"] = (c.get("voix") or {}).get("modele_gemini")    # 07/12 : modèle payant de la chaîne
        manques_nb, nb, lue = [], [], False     # 13/12 : nombres non entendus à chaque essai (voir voix.nombres_non_entendus)
        for essai in range(3):     # la voix peut dérailler sur une phrase : on la refait avec un autre tirage
            os.environ["SQUABOT_VOX_GRAINE"] = str(100 * essai)
            etape("voix")
            print("Voix…" + (f" (essai {essai + 1})" if essai else ""), flush=True)
            if v.get("dialogue"):                # plusieurs personnages, une voix chacun (format drama)
                _, utilisee = voix.synthese_dialogue(v["dialogue"], wav, v.get("voix_persos") or {}, v.get("consigne_jeu", ""))
            else:
                _, utilisee = voix.synthese_auto(script, wav, c["voix"], c.get("langue", "fr"), c.get("registre", "jeune"), c.get("accent"),
                                                 v.get("prononciation"))
            v["voix_utilisee"] = utilisee
            etape("calage")
            print("Calage mot à mot…", flush=True)
            mots = voix.calage(wav, script, langue=c.get("langue", "fr"))
            fautes = [] if v.get("dialogue") else voix.fautes_orales(script)
            lue = bool(voix.consigne_lue(script, v.get("consigne_jeu") if v.get("dialogue") else (c.get("voix") or {}).get("consigne", "")))
            if lue:
                print("  la voix a lu sa consigne à voix haute : voix refaite", flush=True); continue
            nb = [] if v.get("dialogue") else voix.nombres_non_entendus(script)
            manques_nb.append(set(nb))
            if not voix.mal_dit(mots) and not fautes and not nb: break
            print("  voix mal prononcée par endroits" + (f" : {fautes}" if fautes else "") + (f" ; nombres non entendus : {nb}" if nb else ""), flush=True)
        else:
            # 13/12 (leçon nombres-entendus-mot-a-mot) : un nombre faux est un fait faux. Mais si le MÊME nombre manque à
            # chaque tirage, c'est la transcription qui l'entend mal (« quatre-vingt-quatorze » → « 84 dans ») : noté, pas jeté.
            constant = set.intersection(*manques_nb) if manques_nb else set()
            if not lue and not voix.mal_dit(mots) and not fautes and nb and set(nb) <= constant:
                v["voix_nombres_douteux"] = sorted(constant)
                print(f"  nombres jamais entendus sur 3 tirages (transcription) : {sorted(constant)} — gardé", flush=True)
            else:
                v["alerte"] = ("voix mal prononcée par endroits" + (f" (« {fautes[0][0]} » dit « {fautes[0][1]} »)" if fautes else "")
                               + (f" (nombre non dit : « {nb[0]} »)" if nb else "") + " : à écouter avant de poster")
        calage_f.write_text(json.dumps({"empreinte": empreinte, "voix": v.get("voix_utilisee"), "mots": mots}, ensure_ascii=False))
        sauve.parent.mkdir(exist_ok=True); import shutil; shutil.copy(wav, sauve)
        try: subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(wav), "-c:a", "libopus", "-b:a", "64k", str(ogg)], check=True, timeout=120)
        except Exception as e: print("  voix non gardée :", str(e)[:120], flush=True)
    v.pop("voix_reessayer_apres", None)
    mots = json.loads(calage_f.read_text())["mots"]
    if v.get("ultra_cut", True):
        wav, mots = serrer_silences(mots, wav, dossier, laisser=0.35 if v.get("dialogue") else 0.25)
    wav, mots = appliquer_pauses(v, mots, wav, dossier)
    # minutage de la voix TELLE QU'ELLE EST DANS LA VIDÉO (après ultra cut et pauses) : la suite (clips H3, sous-titres)
    # doit lire celui-ci, pas mots.json (voix brute) — sinon tout se décale (bug du loyer, 03/12)
    (dossier / "mots_montage.json").write_text(json.dumps({"mots": mots}, ensure_ascii=False))
    import soundfile as sf
    duree = round(sf.info(str(wav)).duration + 0.4, 2)
    etape("realisation")
    try:                                         # 07/12 : bruitages et zooms posés par Gemini avant le montage (realisateur.py)
        from . import realisateur
        realisateur.realiser(v)
    except Exception as e: print("  réalisateur :", str(e)[:120], flush=True)
    v["_plans"] = resoudre_plans(v, mots, duree)
    nb = ordre_du_recit(v["_plans"])
    if nb: print(f"  ordre du récit : {nb} passage(s) bornés par leurs voisins dans le clip", flush=True)
    # vidéos de clips : un plan sans image (carton « MAGIE ? »…) garde le clip en cours au lieu d'un écran noir
    dernier_clip, suite = None, None
    prec = None
    for p in v["_plans"]:
        vs = visuels(p)
        if any(w.get("x") for w in vs):
            w0 = [w for w in vs if w.get("x")][-1]
            if len(vs) == 1 and clip_continu(w0, dernier_clip, prec, suite):
                # 10/12 (créateur, Mbappé–Arsenal : « une transition alors que le clip continue », « un rembobinage, on
                # repart quelques secondes avant ») : le même clip qui continue s'enchaîne sans effet, pile où il s'est arrêté
                print(f"  même clip qui continue : {w0['debut']:g} → {suite:g} s, sans transition", flush=True)
                w0["debut"] = suite; p["transition"] = "coupe"
            dernier_clip = w0["x"]; prec = w0["debut"] if isinstance(w0.get("debut"), (int, float)) else None
            # 10/12 (œufs, planche regardée : le clip « reprenait » sur le plat fini, avant que la voix y arrive) : la
            # suite d'un clip, c'est la seconde qui suit le dernier passage montré, pas son moment le plus fort
            suite = round(float(w0["debut"]) + (p["_fin"] - p["_debut"]) * max(1.0, float(w0.get("vitesse") or 1)), 1) \
                if isinstance(w0.get("debut"), (int, float)) else None
        elif not vs and dernier_clip and th.get("images_ia") is False and not th.get("photos"):
            p["visuels"] = [suite_clip(dernier_clip, suite)]
            if suite is not None: suite = round(suite + p["_fin"] - p["_debut"], 1)
        elif dernier_clip and len(vs) == 1 and isinstance(vs[0].get("motion"), dict) and p["_fin"] - p["_debut"] > MOTION_MAX + 0.6:
            # 10/12 (œufs écrasés : carton « ÉCRASAGE TOTAL » resté 6 s pendant que la voix décrit l'écrasage) : un plan
            # dessiné ne tient jamais l'écran plus de MOTION_MAX secondes ; ensuite le clip reprend là où il en était.
            p["visuels"] = [{"motion": vs[0]["motion"]}, suite_clip(dernier_clip, suite)]
            if suite is not None: suite = round(suite + (p["_fin"] - p["_debut"]) / 2, 1)
            print(f"  plan dessiné trop long ({p['_fin'] - p['_debut']:.1f} s) : le clip reprend après {MOTION_MAX} s", flush=True)
    etape("medias")
    candidats = []
    anime = v.get("format_visuel") == "anime"           # histoire en dessin animé (anime.py)
    if anime:
        print("Dessins et scènes animées…", flush=True)
        assets, sources, clips = {}, {}, {}
        html = True
        impacts = [p["_debut"] for p in v["_plans"] if p.get("tampon")]
    else:
        print("Images…", flush=True)
        assets, sources, fichiers, clips = preparer_images(v, th, dossier)
        decouper(v["_plans"], th.get("densite", 2.2), clips)
        if config.comptes().get(v.get("compte"), {}).get("rythme_preuve") is True:
            from . import rythme_preuve as rp
            rows = rp.verifier_montage(v["_plans"], clips, PLANS_REGIE, FPS)
            (dossier / "rythme-observe.json").write_text(json.dumps({"version": 1, "plans": rows}, indent=2) + "\n")
        html = (th.get("style_visuel") or {}).get("habillage", "html") == "html"   # 04/12 : HTML (style viral) par défaut partout
        r = Rendu(v, mots, assets, th, duree, clips, nu=html)
        impacts = r.impacts
        if not html: r.planche(dossier / "planche.jpg")
    if planche_seule: return
    etape("son")
    print("Son…", flush=True)
    dernier = v["_plans"][-1]["_debut"]
    recents = []                              # musiques des 12 dernières vidéos de la chaîne : on n'en reprend aucune
    for f in sorted((config.RACINE / "data" / "videos").glob("*/video.json"))[-80:]:
        try: w = json.loads(f.read_text())
        except Exception: continue
        if w.get("compte") == v["compte"] and w.get("id") != v["id"] and w.get("credit_musique"): recents.append(w["credit_musique"])
    # 07/12 (créateur : « les musiques sont guez ») : musique originale de la chaîne (Lyria) d'abord, la banque Mixkit sinon
    # 07/12 (créateur : « on en a déjà créé, on va les utiliser aussi ») : les morceaux Lyria déjà faits ET la banque libre,
    # une vidéo sur deux ; on n'en crée plus (leçon zero-generation-sans-accord)
    from . import lyria                   # (hashlib est importé en tête du module : un import local ici cassait la fabrique)
    ordre = [lambda: lyria.choisir(v["compte"], v["id"], recents[-12:]),
             lambda: son.choisir_musique(th.get("musique", "enquete"), v["id"], recents[-12:], compte=v["compte"])]
    if int(hashlib.md5(v["id"].encode()).hexdigest(), 16) % 2: ordre.reverse()
    fichier_musique, credit_musique = None, None
    for f in ordre:
        fichier_musique, credit_musique = f()
        if fichier_musique: break
    if html and v.get("personnes"):       # 11/12 : la personne citée surgit en portrait détouré quand son nom est dit
        try:
            from . import portraits, silhouette as _sil
            poses = portraits.preparer(v, mots, v["_plans"], dossier / "cache", _sil.couleur_chaine(v["compte"]))
            for c in v.pop("_credits_portraits", []):
                if c not in (v.get("credits_images") or []): v.setdefault("credits_images", []).append(c)
            v["portraits"] = [{"nom": n, "t": t, "sorte": s_} for n, t, s_ in poses]
        except Exception as e: print("  portraits :", str(e)[:120], flush=True)
    regie = {}
    v.pop("regie_son", None)
    if os.environ.get("SQUABOT_REGIE_SON") == "1" and not anime:
        from . import regie_son
        regie = regie_son.lire(dossier)
        cales = regie_son.caler(v["_plans"], clips, TEMPS_SOURCE, regie.get("contacts") or (), FPS,
                               son.kit, regie_son.attaque_source, set(SONS) - VOIX_SEULES)
        if cales:
            v["regie_son"] = {"contacts": cales}
    son.mixer(wav, dossier / "mix.wav", duree, impacts, "nappe-sombre", dernier, fichier_musique,
              coupes=[(p["_debut"], p.get("_transition")) for p in v["_plans"][1:]], bruits=[x for p in v["_plans"] for x in p.get("_bruits", [])],
              gain_musique=float((v.get("mix") or {}).get("musique", 1.0)) * float(th.get("musique_gain", 1.0)))
    raccords = son_des_clips(v["_plans"], clips, dossier / "mix.wav",
                            float((v.get("mix") or {}).get("ratio_clips", 4)), voix_seule=wav, raccords=regie.get("raccords") or ())
    if raccords:
        v.setdefault("regie_son", {})["raccords"] = raccords
    etape("rendu")
    print("Rendu…", flush=True)
    sortie = dossier / ("fond.mp4" if html else "video.mp4")
    if anime:
        if v.get("moteur") == "cartoon":                 # personnages du moteur maison (cartoon.py)
            from . import cartoon
            sortie, fichiers = cartoon.rendre(v, v["_plans"], dossier, duree, dossier / "mix.wav", mots)
        else:
            from . import anime as an
            sortie, fichiers = an.rendre(v, v["_plans"], dossier, duree, dossier / "mix.wav")
    p = None if anime else subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                          "-r", str(FPS), "-i", "-", "-i", str(dossier / "mix.wav"), "-c:v", "libx264", "-preset", "slow" if not html else "fast",
                          "-crf", "17" if not html else "12", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest",
                          "-movflags", "+faststart", str(sortie)], stdin=subprocess.PIPE)
    n = int(duree * FPS)
    for i in range(n if p else 0):
        p.stdin.write(r.image(i / FPS).tobytes())
        if i % 300 == 0: print(f"  {i}/{n}", flush=True)
    if p:
        etape("encodage")
        p.stdin.close()
        try:
            code = p.wait(timeout=120)
        except subprocess.TimeoutExpired:
            p.kill(); p.wait()
            raise
        if code != 0:
            raise subprocess.CalledProcessError(code, "ffmpeg")
    if html:
        etape("habillage")
        print("Habillage HTML (HyperFrames)…", flush=True)
        from . import habillage_html
        srcs = []                                # badges de source : qui a posté le clip à l'écran
        for q in v["_plans"]:
            noms = [clips[c][1] for c in q.get("_cles", []) if c in clips]
            if not noms: continue
            if srcs and srcs[-1][2] == noms[0] and abs(srcs[-1][1] - q["_debut"]) < .05: srcs[-1] = (srcs[-1][0], q["_fin"], noms[0])
            else: srcs.append((q["_debut"], q["_fin"], noms[0]))
        c = config.compte(v["compte"])
        style_h = "conte" if anime else th["style_visuel"].get("habillage_style", "viral")   # 04/12 : serif + barre rouge bannis
        if not anime: style_h = habillage_html.style_chaine(v["compte"], style_h)   # 15/12 : charte de la chaîne (fiche), sinon essai d'identité
        try:                                     # 04/12 : fond sans texte → netteté du début + place du texte par plan
            from . import placement
            mf = placement.mesurer(sortie, v["_plans"], duree)
            v["mesures_fond"] = {"net": mf["net"], "ouverture": placement.ouverture_floue(mf["net"])}
            print("  place du texte :", {k: y for k, y in mf["y"].items() if y != 960} or "milieu partout", flush=True)
            dep = {i: q["_y_titre"] for i, q in enumerate(v["_plans"]) if q.get("_y_titre")}
            if dep: print("  titre posé sous un texte du clip :", dep, flush=True)
        except Exception as e: print("  mesures du fond :", e, flush=True)
        for q in v["_plans"]:                    # 10/12 : fenêtres des plans 3D → hauteur de sous-titre imposée
            q["_y3d"] = [(u["debut"], u["fin"], Y3D[u["cle"]]) for u in q.get("_sous") or [] if u.get("cle") in Y3D]
        habillage_html.reperer_doublons(v["_plans"], mots)
        titres3d = []
        try:
            from . import motion3d
            if not anime: titres3d = motion3d.preparer_titres(v, v["_plans"], dossier, fond=sortie)        # 12/12 (essai) : titres en volume
        except Exception as e: print("  titres en volume :", e, flush=True)
        sortie = habillage_html.rendre(v, mots, v["_plans"], sortie, dossier, style_h,
                                       (c or {}).get("nom", v["compte"]), srcs, th["style_visuel"].get("polices"))
        try:                                     # 04/12 (lot 2) : titre de l'accroche DERRIÈRE le sujet, s'il reste lisible
            from . import derriere
            derriere.appliquer(sortie, dossier / "fond.mp4", v["_plans"])
        except Exception as e: print("  texte derrière le sujet :", e, flush=True)
        if titres3d:
            try:
                import shutil
                pose = motion3d.incruster(sortie, titres3d, Path(dossier) / "avec_titres3d.mp4")
                if pose: shutil.move(str(pose), str(sortie))
            except Exception as e: print("  incrustation des titres en volume :", e, flush=True)
        try: candidats = miniature.images_cles(dossier / "fond.mp4", v["_plans"], dossier)   # images SANS textes
        except Exception as e: print("  images de miniature :", e, flush=True)
        (dossier / "fond.mp4").unlink(missing_ok=True)    # fond sans habillage : lourd, plus utile
    etape("miniature")
    if (config.compte(v["compte"]) or {}).get("appel_action", True):
        from . import appel                       # 04/12 : UN bouton tiré au hasard, au milieu ou à la fin
        appel.ajouter(sortie, v, mots)
    agrandir(sortie)
    if html: planche_video(sortie, dossier / "planche.jpg")
    faire_miniature(v, dossier, fichiers, th, candidats)
    depot = os.environ.get("SQUABOT_DEPOT_DONNEES") or os.environ.get("GITHUB_REPOSITORY")
    if depot:                                    # la vidéo est rangée dans une release du dépôt des données
        v["video_url"] = f"https://github.com/{depot}/releases/download/{v['id']}/video.mp4"
    v["duree"] = duree
    v["credits_images"] = sorted(set(x for x in sources.values() if x))
    if any(isinstance(p.get("badge"), dict) and p["badge"].get("emoji") for p in v.get("plans") or []):
        v["credits_images"].append("Émojis : Twemoji (CC-BY 4.0)")       # licence des graphismes : crédit obligatoire
    v["credit_musique"] = credit_musique
    try:                                         # 11/12 : toutes les décisions sur une seule ligne de temps, relue par un jury
        from . import feuille
        fe = feuille.depuis_plans(v, duree, None if anime else getattr(r, "gestes", None), credit_musique)
        fe.ecrire(dossier); v["feuille"] = fe.resume()
        print("Feuille de décisions :", v["feuille"], flush=True)
        for c in fe.conflits()[:10]: print(f"  {c['t']:.1f} s  {c['regle']} : {c['detail']}", flush=True)
    except Exception as e: print("  feuille de décisions :", str(e)[:160], flush=True)
    # minutage des plans : sert à relier la courbe de décrochage YouTube au plan qu'on voyait (palmares.py)
    v["minutage"] = [[round(p.get("_debut", 0), 2), p.get("type"), (p.get("a") or "")[:40],
                      "clip" if any(w.get("x") for w in (p.get("visuels") or [])) else
                      "image" if p.get("visuels") or p.get("fichier") else "graphique", (p.get("texte") or "")[:30]]
                     for p in v["_plans"]]
    # 12/12 (leçon sous-titres-source-effaces) : où la ligne de sous-titre de la source a été effacée, plan par plan
    # (fractions de la hauteur), et ce qu'elle disait : le contrôle vérifie qu'aucun de ces textes ne reste lisible
    v["effacements"] = [[round(p.get("_debut", 0), 2), round(p.get("_fin", 0), 2), round(p["_y_efface"] / H, 3), round(p["_h_efface"] / H, 3)]
                        for p in v["_plans"] if p.get("_y_efface") and p.get("_h_efface")]
    from . import passages
    v["textes_source"] = sorted({t for f, _ in ORIGINE.values() for t in passages.TEXTES_EFFACES.get(str(f), [])})[:80]
    for k in ("effacements", "textes_source"):
        if not v[k]: v.pop(k)
    # 10/12 : ce que le moteur a déplacé par rapport aux secondes du rédacteur (visible dans la fiche, lu par caler_les_plans)
    v["recalages"] = [{"x": x.rstrip("/").split("/")[-1], "ecrit": e, "monte": m} for x, e, m in RECALES]
    if not v["recalages"]: v.pop("recalages")
    from . import surete                         # filet NudeNet : rien de dénudé ne part seul
    nu = surete.nudite(sortie)
    if nu:
        v["alerte"] = f"nudité possible à {', '.join(f'{t:.0f} s' for t, _, _ in nu[:5])} : à regarder avant de poster"
        print("  " + v["alerte"], flush=True)
    etape("controle")
    try:                                         # contrôle comme le créateur la regarderait (controle.py)
        from . import controle
        c = controle.controler(v, sortie, ia=True)
        v["controle"] = c
        print("Contrôle :", controle.resume(c), flush=True)
        graves = [p["quoi"] for p in c["problemes"] if p["gravite"] == "grave" and not p["quoi"].startswith("(IA)")]
        if graves and not v.get("alerte"):
            v["alerte"] = "contrôle : " + " ; ".join(graves)
        # 13/12 (Kane : « hors-sujet » grave confirmé, gardé puis programmé) : la nature donnée par le contrôle suit le motif,
        # le décideur la lit même quand la phrase de l'IA ne contient pas les mots attendus
        ia_graves = [p["quoi"] + (f" [nature : {p['nature']}]" if p.get("nature") and p["nature"] != "autre" else "")
                     for p in c["problemes"] if p["gravite"] == "grave" and p["quoi"].startswith("(IA)")]
        if ia_graves and not v.get("alerte") and not v.get("statut_force"):
            v["alerte"] = "contrôle IA : " + " ; ".join(ia_graves)[:400]
        from . import incrustations
        if (incrustations.mode()=="appliquer" and not v.get("alerte") and not v.get("statut_force")
                and not v.get("youtube_id") and int(v.get("reparations") or 0)<1):
            motif_titre = incrustations.motif_ia(c["problemes"])
            if motif_titre:
                v["alerte"] = motif_titre
    except Exception as e:
        print("  contrôle impossible :", str(e)[:200], flush=True)
        # 10/12 (leçon controle-va-au-bout) : un contrôle qui plante ne laisse jamais partir une vidéo non vérifiée.
        # Second essai sans IA (mesures seules) ; s'il plante aussi, la vidéo est refusée et le créneau réécrit.
        try:
            from . import controle
            c = controle.controler(v, sortie, ia=False)
            v["controle"] = c
            print("Contrôle (mesures seules) :", controle.resume(c), flush=True)
            graves = [p["quoi"] for p in c["problemes"] if p["gravite"] == "grave"]
            if graves and not v.get("alerte"): v["alerte"] = "contrôle : " + " ; ".join(graves)
        except Exception as e2:
            if not v.get("alerte"): v["alerte"] = "contrôle impossible (vidéo non vérifiée) : " + str(e2)[:120]
    # 03/12 (créateur) : 1 vidéo par jour minimum. Une vidéo qui ne passe pas le contrôle n'attend personne : elle est
    # rejetée et le rédacteur réécrit tout de suite son créneau. Chaîne en validation manuelle : on la montre.
    # 06/12 : en validation auto, plus de « à vérifier » : tout refus est jeté (réécriture jusqu'à 8 refus par jour et par chaîne).
    if v.get("alerte") and not v.get("statut_force"):
        manuel = str((config.compte(v.get("compte")) or {}).get("validation", "auto")).startswith("manuel")
        jour = time.strftime("%Y-%m-%d")
        deja = sum(1 for f in (config.RACINE / "data" / "videos").glob("*/video.json")
                   if f'"rejet_auto": "{jour}' in f.read_text() and f'"compte": "{v.get("compte")}"' in f.read_text())
        # 06/12 (créateur : « les vidéos à vérifier, j'ai pas le temps ») : plus jamais « à vérifier » en validation auto :
        # toute vidéo qui rate le contrôle est jetée ; au-delà de 8 refus du jour sur la chaîne on ne réécrit plus
        # (la ronde cherche la cause, publier.combler remplit le jour avec une vidéo prête)
        if not manuel:
            # 13/12 (leçon decideur-unique, demande 43 de Chat) : le décideur unique tranche. Grave → jetée et créneau
            # réécrit ; grave mais réparable (passage noir, voix…) → refabriquée UNE fois ; non grave → gardée, défaut noté.
            from . import verdict
            motif = "contrôle auto : " + v.pop("alerte")
            action = verdict.jeter(v, motif, "fabrique", cle="statut_force")
            if action == "a_fabriquer":
                print(f"  {motif[:160]} → réparée une fois : refabriquée (décideur)", flush=True)
            elif action == "garde":
                print(f"  {motif[:160]} → défaut non grave : gardée, défaut noté (décideur)", flush=True)
            else:
                v["rejet_auto"] = time.strftime("%Y-%m-%d %H:%M")
                try:
                    from . import lecons
                    v["lecon"] = lecons.classer(v["rejet"])
                except Exception: pass
                with (config.RACINE / "data" / "analyse" / "apprentissages.md").open("a") as fh:
                    fh.write(f"\n- {time.strftime('%d/%m/%Y')} · contrôle auto ({v.get('compte')}) : « {v.get('titre')} » refusée — "
                             + v["rejet"][15:300] + ". Ne pas refaire ce montage.\n")
                if deja < 8: (config.RACINE.parent / "refaire.flag").write_text(v["id"])
                print(("  refusée, créneau réécrit : " if deja < 8 else "  refusée (8 refus aujourd'hui, pas de réécriture) : ")
                      + v["rejet"][:200], flush=True)
    try:                                         # 10/12 : la voix ne colle pas à l'image sur un passage que le moteur a déplacé
        if not est_essai(v) and caler_les_plans(v):
            v["statut_force"] = "a_fabriquer"
            print(f"  passages recalés à tort ({v['calee']}) : vidéo remontée une fois aux secondes exactes du rédacteur", flush=True)
    except Exception as e: print("  calage :", str(e)[:120], flush=True)
    # 13/12 (leçon une-seule-refabrication) : recalage, effacement renforcé et retouches du monteur se cumulent dans UNE
    # refabrication (avant : une par raison, jusqu'à 3 fabrications d'une même vidéo)
    try:                                         # 12/12 : un sous-titre du clip encore lisible → remontée UNE fois, bandes effacées en entier
        if not est_essai(v) and v.get("statut_force") in (None, "a_fabriquer") and not v.get("effacement_renforce") and \
                any(p.get("nature") == "sous-titres-source" for p in (v.get("controle") or {}).get("problemes") or []):
            v["effacement_renforce"] = 1; v["statut_force"] = "a_fabriquer"
            print("  sous-titre du clip encore lisible : vidéo remontée une fois, bandes des sous-titres effacées en entier", flush=True)
    except Exception as e: print("  effacement :", str(e)[:120], flush=True)
    try:                                         # 07/12 : bonne mais perfectible → remontée une fois avec les retouches du monteur
        from . import realisateur
        if not est_essai(v) and realisateur.a_retoucher(v):
            v["statut_force"] = "a_fabriquer"
            print(f"  retouches du monteur ({len(v['retouches_monteur'])}) : vidéo remontée au prochain passage", flush=True)
    except Exception as e: print("  retouches :", str(e)[:120], flush=True)
    essai = est_essai(v)
    v["statut"] = v.pop("statut_force", None) or ("a_verifier" if v.get("alerte") else "prete")   # prête : partira seule
    if essai: v["statut"] = "essai"; v.pop("alerte", None)      # 10/12 : un essai reste un essai quoi qu'il arrive
    if v["statut"] == "prete" and v.get("rejet"):               # 10/12 (poisson Frigo Drama) : refabriquée après un rejet, elle
        v["rejet_ancien"] = v.pop("rejet")                      # gardait le vieux motif et n'était jamais envoyée, sans un mot
    if v.get("alerte"):
        from .notif import envoyer
        envoyer(f"À vérifier : {v.get('titre', v['id'])}", v["alerte"], 4, "warning")
    v["fabriquee_le"] = time.strftime("%Y-%m-%d %H:%M")
    try:
        v["chrono"] = _chrono.bilan(time.time() - t0)
        if AGRANDI:
            _a = sorted(AGRANDI.values())
            v["agrandissement"] = {**v.get("agrandissement", {}), "plans": len(_a), "mediane": _a[len(_a) // 2], "max": _a[-1], "au_dessus_de_2": sum(1 for x in _a if x > 2)}
            print(f"Agrandissement des clips jusqu'à la sortie : médiane ×{_a[len(_a) // 2]}, max ×{_a[-1]}, {v['agrandissement']['au_dessus_de_2']} plan(s) au-dessus de ×2", flush=True)
        print("Chrono (s, les étapes se recouvrent) :", " ; ".join(f"{k} {t:g}" + (f" ×{n}" if n > 1 else "") for k, n, t in v["chrono"]), flush=True)
    except Exception as e: print("  chrono :", str(e)[:80], flush=True)
    ecrire(dossier, v)
    etape("fin")
    print(f"Terminé en {time.time() - t0:.0f} s : {sortie}", flush=True)
