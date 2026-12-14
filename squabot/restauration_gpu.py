"""Agrandissement natif des rushes sur la carte Modal — essai du 14/12 (chantier « image », décision du créateur :
vrai agrandissement plein cadre, jugé sur un avant/après évident, pas sur des chiffres de pixels).

`essai(id)` prend les clips sources d'une vraie vidéo, coupe les passages montés, les envoie à
kaggle/restauration/restaurer.py par calcul/modal_job.py, puis range dans le dépôt privé
(data/analyse/essais/restauration-gpu/<id>/) une planche par passage : chaîne actuelle | chaque modèle, à 100 %.
Carte comptée dans data/analyse/gpu.json. Journal public : chiffres seuls.
"""
import datetime as dt, json, os, subprocess, sys, tempfile
from pathlib import Path

from . import config, oeil_gpu, restauration

DUREE = 2.5
PLAFOND_ESSAI_S = 1500
PLAFOND_JOUR_S = 5400   # 90 min par jour ; le plafond du mois (20 h) reste la vraie limite
PLAFOND_MOIS_H = 20
NOM = "restauration"


def consomme_jour(jour=None):
    jour = jour or dt.datetime.utcnow().strftime("%Y-%m-%d")
    try: h = json.loads(oeil_gpu._journal().read_text())
    except Exception: h = []
    return sum(x.get("secondes", 0) for x in h if x.get("modele") == NOM and str(x.get("quand", "")).startswith(jour))


def restant():
    return int(min(PLAFOND_ESSAI_S, PLAFOND_JOUR_S - consomme_jour(), PLAFOND_MOIS_H * 3600 - oeil_gpu.consomme()))


def disponible():
    """Plafond à part, comme l'effaceur : le gros œil (45 min par jour) ne ferme pas la carte aux essais d'image, et
    l'essai s'arrête de lui-même à 20 h de carte dans le mois, tout compris (crédit offert : ~40 h de L4)."""
    if not (os.environ.get("MODAL_TOKEN_ID") and os.environ.get("MODAL_TOKEN_SECRET")): return False
    return oeil_gpu.consomme() < PLAFOND_MOIS_H * 3600 and consomme_jour() < PLAFOND_JOUR_S


def passages(v, maxi=3):
    """Passages montés d'une vidéo qui viennent d'un clip : [(url, début)], sans doublon de clip + début."""
    vus, r = set(), []
    for p in v.get("plans") or []:
        for x in p.get("visuels") or []:
            cle = (x.get("x"), round(float(x.get("debut") or 0), 1))
            if x.get("x") and cle not in vus: vus.add(cle); r.append(cle)
    return r[:maxi]


def detail(mp4, t=None, seuil=38.0):
    """Détail réel d'une image : la plus petite largeur L telle que réduire à L puis ré-agrandir reste fidèle
    (PSNR ≥ 38 dB). Une vidéo 1440 qui « vaut » 540 n'a que le détail d'une 540. → (L, largeur du fichier)."""
    import re
    w, h, _, duree = restauration._infos(mp4)
    t = duree / 2 if t is None else t
    for L in [x for x in (360, 480, 540, 720, 900, 1080, 1440) if x < w]:
        r = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-ss", f"{t:.2f}", "-i", str(mp4), "-frames:v", "1", "-filter_complex",
                            f"[0:v]split[a][b];[b]scale={L}:-2:flags=bicubic,scale={w}:{h}:flags=bicubic[c];[a][c]psnr", "-f", "null", "-"],
                           capture_output=True, text=True)
        m = re.search(r"average:([0-9.]+|inf)", r.stderr)
        if m and (m.group(1) == "inf" or float(m.group(1)) >= seuil): return L, w
    return w, w


def _image(mp4, t, filtre, sortie):
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{t:.2f}", "-i", str(mp4), "-frames:v", "1",
                    "-vf", filtre, str(sortie)], check=True)


def planche(source, rendus, sortie, t=None):
    """Même image, même cadre à 100 % : chaîne actuelle du bot (à gauche) puis chaque modèle. → chemin de la planche."""
    w, h, kb, duree = restauration._infos(source)
    t = duree / 2 if t is None else t
    k = 1440 / min(w, h); W, H = int(round(w * k / 2)) * 2, int(round(h * k / 2)) * 2
    cw, ch = min(720, W), min(900, H); coupe = f"crop={cw}:{ch}:{(W - cw) // 2}:{(H - ch) // 3}"
    d = Path(tempfile.mkdtemp(prefix="pl_")); cases = []
    actuel = f"{restauration.nettoyage(kb, h, w)},scale={W}:{H}:flags=lanczos,cas=0.42,{coupe}"
    _image(source, t, actuel, d / "a.png"); cases.append(("ACTUEL", d / "a.png"))
    for nom, f in rendus:
        _image(f, t, f"scale={W}:{H}:flags=lanczos,{coupe}", d / f"{nom}.png"); cases.append((nom.upper(), d / f"{nom}.png"))
    entrees, filtres = [], []
    for i, (nom, f) in enumerate(cases):
        entrees += ["-i", str(f)]
        filtres.append(f"[{i}]drawtext=text='{nom}':x=14:y=14:fontsize=40:fontcolor=white:box=1:boxcolor=black@0.6[v{i}]")
    filtres.append("".join(f"[v{i}]" for i in range(len(cases))) + f"hstack={len(cases)}")
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", *entrees, "-filter_complex", ";".join(filtres),
                    "-q:v", "2", str(sortie)], check=True)
    return sortie


def _noter(t, secondes, carte, ok):
    with oeil_gpu._VERROU:
        f = oeil_gpu._journal()
        f.parent.mkdir(parents=True, exist_ok=True)
        try: h = json.loads(f.read_text())
        except Exception: h = []
        h.append({"quand": t.strftime("%Y-%m-%d %H:%M"), "secondes": round(secondes), "carte": carte, "modele": NOM, "ok": ok})
        f.write_text(json.dumps(h[-2000:], ensure_ascii=False, indent=0))


def lancer(ent, res, modeles="compact", carte="L4", plafond=None):
    """Un seul appel, borné par les deux crédits restants, essai et fabrication confondus."""
    delai = restant() if plafond is None else min(restant(), int(plafond))   # la fabrication n'attend jamais la carte plus que son plafond
    if delai <= 0 or not disponible(): return dt.datetime.utcnow(), 0, {}, False, -3, "plafond"
    (ent / "modeles.txt").write_text(modeles); (ent / "budget.txt").write_text(str(max(1, delai - min(300, delai // 5))))
    t = dt.datetime.utcnow(); mesures, ok, code, erreur = {}, False, -1, ""
    try:
        r = subprocess.run([sys.executable, "-m", "modal", "run", str(oeil_gpu.MOTEUR / "calcul" / "modal_job.py"), "--script",
                            str(oeil_gpu.MOTEUR / "kaggle" / "restauration" / "restaurer.py"), "--entrees", str(ent), "--sortie", str(res)],
                           capture_output=True, text=True, timeout=delai, env={**os.environ, "SQUABOT_GPU": carte})
        code, erreur = r.returncode, (r.stderr or "")[-3000:]
    except subprocess.TimeoutExpired: erreur = "délai dépassé"; code = -2
    except Exception as e: erreur = type(e).__name__
    finally:   # le temps de carte est noté quoi qu'il arrive (délai dépassé compris) : c'est du temps observé, pas la facture Modal
        secondes = (dt.datetime.utcnow() - t).total_seconds()
        try: mesures = json.loads((res / "mesures.json").read_text())
        except Exception: mesures = {}
        if not isinstance(mesures, dict): mesures = {}
        essais = mesures.get("essais")
        ok = isinstance(essais, list) and code == 0 and any(isinstance(e, dict) and e.get("images") for e in essais)
        try: _noter(t, secondes, carte, ok)
        except Exception: code, erreur, ok = -4, "journal indisponible", False
    return t, round(secondes), mesures, ok, code, erreur


def essai(ident, modeles="compact", carte="L4"):
    from . import x
    v = json.loads((config.RACINE / "data" / "videos" / ident / "video.json").read_text())
    tmp = Path(tempfile.mkdtemp(prefix="rest_")); ent = tmp / "entrees"; ent.mkdir()
    sources, facteurs, zooms = {}, {}, {}
    for p in v.get("plans") or []:
        for vis in p.get("visuels") or []:
            zooms.setdefault((vis.get("x"), round(float(vis.get("debut") or 0), 1)), max(1.0, float(vis.get("zoom") or 1)))
    for n, (url, debut) in enumerate(passages(v)):
        if url not in sources:
            try: sources[url] = next((f for f in x.telecharger(url, str(tmp / f"src{len(sources)}")) if str(f).endswith(".mp4")), None)
            except Exception as e: print("  essai : clip non téléchargé", type(e).__name__, flush=True); sources[url] = None
        if not sources[url]: continue
        # la carte reçoit la ZONE GARDÉE par le montage à sa taille d'origine (jamais un clip préagrandi) : c'est elle
        # que le bot étire, et c'est là que le flou naît (source 1920×1080 → zone 607×1080 étirée ×2,4)
        z = zooms.get((url, debut), 1.0); w, h, _, _ = restauration._infos(sources[url])
        cw = int(min(w, h * 9 / 16) / z / 2) * 2; chh = int(min(h, cw * 16 / 9) / 2) * 2
        facteurs[f"p{n}"] = round(1440 / cw, 2)
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{debut:.2f}", "-i", str(sources[url]), "-t", str(DUREE),
                        "-an", "-vf", f"crop={cw}:{chh}", "-c:v", "libx264", "-crf", "10", "-preset", "fast", str(ent / f"p{n}.mp4")])
    clips = sorted(ent.glob("p*.mp4"))
    if not clips: print("  essai : aucun rush récupéré", flush=True); return None
    t, secondes, mesures, ok, code, erreur = lancer(ent, tmp / "sortie", modeles, carte)
    if code == -3: print("  essai : carte non permise aujourd'hui", flush=True); return None
    res = tmp / "sortie"
    sortie = config.RACINE / "data" / "analyse" / "essais" / "restauration-gpu" / ident; sortie.mkdir(parents=True, exist_ok=True)
    journal, details = "", {}
    try: journal = (res / "job.log").read_text()[-4000:]
    except Exception: pass
    for c in clips:
        rendus = [(m, res / f"{c.stem}__{m}.mp4") for m in modeles.split(",") if (res / f"{c.stem}__{m}.mp4").exists()]
        if not rendus: continue
        try: details[c.stem] = {"source": detail(c), **{m: detail(f) for m, f in rendus}}
        except Exception: pass
        try: planche(c, rendus, sortie / f"{c.stem}.jpg")
        except Exception as e: print("  essai : planche ratée", type(e).__name__, flush=True)
    (sortie / "essai.json").write_text(json.dumps({"quand": t.strftime("%Y-%m-%d %H:%M"), "secondes_carte": round(secondes), "carte": carte,
                                                   "mesures": mesures, "details": details, "facteurs": facteurs, "code": code, "journal": journal,
                                                   "erreur": erreur if not ok else ""}, ensure_ascii=False, indent=1))
    for e in mesures.get("essais", []):
        print(f"  essai : {e.get('modele')} {e.get('source')}→{e.get('sortie')} {e.get('images_par_s')} img/s "
              f"{e.get('memoire_go')} Go {'ERREUR' if e.get('erreur') else ''}", flush=True)
    for k, fa in facteurs.items(): print(f"  essai : {k} zone gardée étirée ×{fa}", flush=True)
    if mesures.get("modeles") and mesures["modeles"] != modeles: print("  essai : MODÈLES CHARGÉS DIFFÉRENTS DE LA DEMANDE", flush=True)
    for k, d in details.items(): print(f"  essai : {k} détail réel " + ", ".join(f"{n} {a}/{b}" for n, (a, b) in d.items()), flush=True)
    print(f"  essai : {len(list(sortie.glob('p*.jpg')))} planche(s), {secondes:.0f} s de carte comptées, {'réussi' if ok else 'échec'}", flush=True)
    return ok
