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
NOM = "restauration"


def passages(v, maxi=3):
    """Passages montés d'une vidéo qui viennent d'un clip : [(url, début)], sans doublon de clip + début."""
    vus, r = set(), []
    for p in v.get("plans") or []:
        for x in p.get("visuels") or []:
            cle = (x.get("x"), round(float(x.get("debut") or 0), 1))
            if x.get("x") and cle not in vus: vus.add(cle); r.append(cle)
    return r[:maxi]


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


def essai(ident, modeles="compact,rrdb", carte="L4"):
    from . import x
    v = json.loads((config.RACINE / "data" / "videos" / ident / "video.json").read_text())
    tmp = Path(tempfile.mkdtemp(prefix="rest_")); ent = tmp / "entrees"; ent.mkdir()
    sources = {}
    for n, (url, debut) in enumerate(passages(v)):
        if url not in sources:
            try: sources[url] = next((f for f in x.telecharger(url, str(tmp / f"src{len(sources)}")) if str(f).endswith(".mp4")), None)
            except Exception as e: print("  essai : clip non téléchargé", type(e).__name__, flush=True); sources[url] = None
        if not sources[url]: continue
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{debut:.2f}", "-i", str(sources[url]), "-t", str(DUREE),
                        "-an", "-c:v", "libx264", "-crf", "10", "-preset", "fast", str(ent / f"p{n}.mp4")])
    clips = sorted(ent.glob("p*.mp4"))
    if not clips: print("  essai : aucun rush récupéré", flush=True); return None
    if not oeil_gpu.disponible(): print("  essai : carte non permise aujourd'hui", flush=True); return None
    t = dt.datetime.utcnow(); res = tmp / "sortie"
    r = subprocess.run([sys.executable, "-m", "modal", "run", str(oeil_gpu.MOTEUR / "calcul" / "modal_job.py"), "--script",
                        str(oeil_gpu.MOTEUR / "kaggle" / "restauration" / "restaurer.py"), "--entrees", str(ent), "--sortie", str(res)],
                       capture_output=True, text=True, timeout=PLAFOND_ESSAI_S + 600,
                       env={**os.environ, "SQUABOT_GPU": carte, "MODELES": modeles})
    secondes = (dt.datetime.utcnow() - t).total_seconds()
    try: mesures = json.loads((res / "mesures.json").read_text())
    except Exception: mesures = {}
    ok = bool(mesures.get("essais")) and any(e.get("images") for e in mesures["essais"])
    with oeil_gpu._VERROU:
        f = oeil_gpu._journal()
        try: h = json.loads(f.read_text())
        except Exception: h = []
        h.append({"quand": t.strftime("%Y-%m-%d %H:%M"), "secondes": round(secondes), "carte": carte, "modele": NOM, "ok": ok})
        f.write_text(json.dumps(h[-2000:], ensure_ascii=False, indent=0))
    sortie = config.RACINE / "data" / "analyse" / "essais" / "restauration-gpu" / ident; sortie.mkdir(parents=True, exist_ok=True)
    journal = ""
    try: journal = (res / "job.log").read_text()[-4000:]
    except Exception: pass
    for c in clips:
        rendus = [(m, res / f"{c.stem}__{m}.mp4") for m in modeles.split(",") if (res / f"{c.stem}__{m}.mp4").exists()]
        if not rendus: continue
        try: planche(c, rendus, sortie / f"{c.stem}.jpg")
        except Exception as e: print("  essai : planche ratée", type(e).__name__, flush=True)
    (sortie / "essai.json").write_text(json.dumps({"quand": t.strftime("%Y-%m-%d %H:%M"), "secondes_carte": round(secondes), "carte": carte,
                                                   "mesures": mesures, "code": r.returncode, "journal": journal,
                                                   "erreur": (r.stderr or "")[-3000:] if not ok else ""}, ensure_ascii=False, indent=1))
    for e in mesures.get("essais", []):
        print(f"  essai : {e.get('modele')} {e.get('source')}→{e.get('sortie')} {e.get('images_par_s')} img/s "
              f"{e.get('memoire_go')} Go {'ERREUR' if e.get('erreur') else ''}", flush=True)
    print(f"  essai : {len(list(sortie.glob('p*.jpg')))} planche(s), {secondes:.0f} s de carte comptées, {'réussi' if ok else 'échec'}", flush=True)
    return ok
