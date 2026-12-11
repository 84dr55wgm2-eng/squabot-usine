"""Restauration des clips (10/12, créateur : « les clips sont rugueux, remplis de grain, manquent de finesse »).

Constat : un clip 𝕏 de 720p recadré en vertical est agrandi ×2,7 (puis ×1,33 à l'export). L'ancienne chaîne agrandissait
D'ABORD puis renforçait la netteté : le grain et les blocs de compression étaient agrandis et accentués.
Nouvelle chaîne (gratuite, ffmpeg seul) : nettoyer à la taille d'origine (blocs + grain), PUIS agrandir, PUIS une netteté
douce. `essai` compare l'ancienne chaîne, la nouvelle et une IA de restauration (Real-ESRGAN compact, BSD-3) sur de vrais
clips, côte à côte, et mesure le temps : la décision se prend sur l'image, pas sur un nom d'outil.

    python -m squabot restauration-essai <lien 𝕏> [<lien> …]"""
import json, subprocess, time
from pathlib import Path
from . import config

ANCIENNE = "scale=1080:1920:flags=lanczos,unsharp=5:5:0.6:5:5:0,hqdn3d=1.2:1.2:2.5:2.5,cas=0.5"
MODELE_IA = "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesr-general-x4v3.pth"


def nettoyage(debit_kbps, hauteur, largeur=None):
    """Filtres à poser AVANT l'agrandissement, dosés selon la compression du clip (kb/s par million de pixels)."""
    if not largeur: largeur = hauteur * 16 / 9 if hauteur <= 1080 else hauteur * 9 / 16
    if not debit_kbps: return "hqdn3d=1:1:2:2"                        # débit inconnu : on ne force rien
    densite = debit_kbps / max(0.2, largeur * hauteur / 1e6)          # 720×1280 à 1300 kb/s ≈ 1400 ; 1080p à 6000 kb/s ≈ 2900
    if densite < 1800: return "deblock=filter=strong:block=8,nlmeans=s=2.6:p=5:r=7"      # très compressé (vérifié sur image le 10/12)
    if densite < 3200: return "deblock=filter=weak:block=8,nlmeans=s=1.8:p=5:r=5"        # moyen
    return "hqdn3d=1:1:2:2"                                                               # propre : presque rien


def nouvelle(debit_kbps, hauteur, zoom=1.0):
    net = 0.42 if 1920 / max(1, hauteur / zoom) > 1.6 else 0.3
    return f"{nettoyage(debit_kbps, hauteur)},scale=1080:1920:flags=lanczos,cas={net}"


_CLIPS = {}


def pour_clip(mp4, zoom=1.0):
    """(filtres de nettoyage à poser avant l'agrandissement, avec la virgule finale ; force de la netteté finale)."""
    if mp4 not in _CLIPS:
        try: _CLIPS[mp4] = _infos(mp4)
        except Exception: _CLIPS[mp4] = None
    i = _CLIPS[mp4]
    if not i: return "hqdn3d=1:1:2:2,", 0.3
    w, h, kb, _ = i
    net = 0.42 if 1920 / max(1.0, h / max(1.0, zoom)) > 1.6 else 0.3
    return nettoyage(kb, h, w) + ",", net


SOMBRE, CIBLE, DELAVE, BRULE = 96, 114, 120, 190      # luminance (0-255) : médiane trop basse, médiane visée, écart trop faible, médiane trop haute
LUMIERE = {}


def mesure_lumiere(mp4, debut=0.0, duree=4.0, n=6):
    """Ce que le bot voit de la LUMIÈRE du passage : {"sombre" (5e centile), "milieu" (médiane), "clair" (95e centile)}, ou None."""
    import cv2, numpy as np
    cap = cv2.VideoCapture(str(mp4)); v = []
    for k in range(n):
        cap.set(cv2.CAP_PROP_POS_MSEC, (debut + duree * (k + .5) / n) * 1000); ok, im = cap.read()
        if ok: v.append(cv2.cvtColor(cv2.resize(im, (160, 90)), cv2.COLOR_BGR2GRAY).ravel())
    cap.release()
    if not v: return None
    y = np.concatenate(v)
    return {"sombre": float(np.percentile(y, 5)), "milieu": float(np.percentile(y, 50)), "clair": float(np.percentile(y, 95))}


def lumiere(mp4, debut=0.0, duree=4.0):
    """11/12 (créateur : « le bot ne sait pas quand un clip a besoin d'éclairage ») : le bot mesure la lumière du passage et
    la corrige lui-même. Trop sombre → on remonte les tons moyens (au plus x1,6, pour ne pas faire monter le bruit) ;
    délavé → un peu de contraste ; brûlé → on redescend. Clip correct → rien. → filtre ffmpeg avec sa virgule finale, ou ""."""
    import math
    cle = (str(mp4), round(float(debut), 1))
    if cle in LUMIERE: return LUMIERE[cle]
    try: m = mesure_lumiere(mp4, debut, duree)
    except Exception: m = None
    f = []
    if m:
        mil = max(8.0, m["milieu"])
        if mil < SOMBRE: f.append(f"gamma={min(1.6, math.log(mil / 255) / math.log(CIBLE / 255)):.2f}")
        elif mil > BRULE: f.append("gamma=0.86")
        niv = ""
        if m["clair"] - m["sombre"] < DELAVE:
            # délavé : on retend les niveaux (noir et blanc ramenés vers les bords), aux trois quarts pour rester naturel
            bas, haut = min(0.30, 0.75 * m["sombre"] / 255), max(0.70, 1 - 0.75 * (255 - m["clair"]) / 255)
            niv = ",".join(f"{c}imin={bas:.3f}:{c}imax={haut:.3f}" for c in "rgb").replace(",", ":")
            niv = "colorlevels=" + niv
        if f or niv: print(f"    lumière corrigée ({', '.join(f + ([niv[:28]] if niv else []))}) : médiane {mil:.0f}, étendue {m['clair'] - m['sombre']:.0f}", flush=True)
    LUMIERE[cle] = (niv + "," if niv else "") + (("eq=" + ":".join(f) + ",") if f else "")
    return LUMIERE[cle]


def finition(net=0.3):
    """Après l'agrandissement : netteté douce (jamais de débruitage ici, il est fait avant) + couleurs."""
    return f"cas={net},vibrance=intensity=0.14,curves=all='0/0 0.25/0.225 0.75/0.79 1/1'"


def _infos(mp4):
    d = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                   "stream=width,height,bit_rate:format=duration,bit_rate", "-of", "json", str(mp4)],
                                  capture_output=True, text=True).stdout)
    s = d["streams"][0]
    return s["width"], s["height"], int(s.get("bit_rate") or d["format"].get("bit_rate") or 0) // 1000, float(d["format"]["duration"])


def _ia(png_entree, png_sortie, poids):
    """Real-ESRGAN compact (SRVGGNetCompact, 32 couches) sur processeur. → secondes pour l'image."""
    import torch, numpy as np
    from torch import nn
    from PIL import Image

    class Compact(nn.Module):
        def __init__(self, nf=64, nc=32, up=4):
            super().__init__()
            corps = [nn.Conv2d(3, nf, 3, 1, 1), nn.PReLU(nf)]
            for _ in range(nc): corps += [nn.Conv2d(nf, nf, 3, 1, 1), nn.PReLU(nf)]
            corps.append(nn.Conv2d(nf, 3 * up * up, 3, 1, 1))
            self.body = nn.ModuleList(corps); self.upsampler = nn.PixelShuffle(up); self.up = up
        def forward(self, x):
            y = x
            for c in self.body: y = c(y)
            return self.upsampler(y) + nn.functional.interpolate(x, scale_factor=self.up, mode="nearest")
    m = Compact(); e = torch.load(poids, map_location="cpu"); m.load_state_dict(e.get("params", e), strict=True); m.eval()
    im = torch.from_numpy(np.asarray(Image.open(png_entree).convert("RGB")).copy()).permute(2, 0, 1)[None].float() / 255
    t = time.time()
    with torch.no_grad(): out = m(im).clamp(0, 1)
    s = time.time() - t
    Image.fromarray((out[0].permute(1, 2, 0).numpy() * 255).round().astype("uint8")).resize((1080, 1920), Image.LANCZOS).save(png_sortie)
    return s


def essai(urls):
    from . import x
    d = config.RACINE / "data" / "analyse" / "essais" / "restauration"; d.mkdir(parents=True, exist_ok=True)
    tmp = Path("/tmp/restauration"); tmp.mkdir(exist_ok=True)
    poids = tmp / "realesr-general-x4v3.pth"
    if not poids.exists(): subprocess.run(["curl", "-fsSL", "-o", str(poids), MODELE_IA], timeout=300)
    bilan = []
    for n, url in enumerate(urls):
        try: fichiers = [f for f in x.telecharger(url, str(tmp / f"c{n}")) if str(f).endswith(".mp4")]
        except Exception as e: print("  téléchargement raté :", str(e)[:120], flush=True); continue
        if not fichiers: continue
        f = fichiers[0]; w, h, kb, duree = _infos(f)
        cadre = f"crop='min(iw,ih*9/16)':ih" if w > h * 9 / 16 else "null"
        t0 = duree * 0.4
        def image(filtre, nom):
            t = time.time()
            subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{t0:.2f}", "-i", str(f), "-frames:v", "1",
                            "-vf", f"{cadre},{filtre}", str(tmp / nom)], check=True)
            return time.time() - t
        image(ANCIENNE, f"a{n}.png"); image(nouvelle(kb, h), f"b{n}.png"); image("null", f"s{n}.png")
        # coût réel de la nouvelle chaîne sur 2 s de vidéo (ce qui compte en fabrication)
        t = time.time()
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{t0:.2f}", "-i", str(f), "-t", "2", "-vf",
                        f"{cadre},{nouvelle(kb, h)}", "-an", "-f", "null", "-"]); cout_b = (time.time() - t) / 2
        try: cout_ia = _ia(tmp / f"s{n}.png", tmp / f"c{n}.png", poids)
        except Exception as e:
            print("  IA de restauration impossible :", str(e)[:160], flush=True); cout_ia = None
        entrees, filtres = [], []
        for k, nom in enumerate([x_ for x_ in ("a", "b", "c") if (tmp / f"{x_}{n}.png").exists()]):
            entrees += ["-i", str(tmp / f"{nom}{n}.png")]
            filtres.append(f"[{k}]crop=540:760:270:520,drawtext=text='{ {'a': 'AVANT', 'b': 'NOUVEAU', 'c': 'IA'}[nom] }':x=12:y=12:fontsize=34:fontcolor=white:box=1:boxcolor=black@0.6[v{k}]")
        k = len(filtres)
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", *entrees, "-filter_complex",
                        ";".join(filtres) + ";" + "".join(f"[v{i}]" for i in range(k)) + f"hstack=inputs={k}", "-q:v", "3",
                        str(d / f"comparaison_{n}.jpg")], check=True)
        bilan.append({"source": f"{w}x{h} à {kb} kb/s", "chaine": nouvelle(kb, h), "cout_nouvelle_s_par_s": round(cout_b, 2),
                      "ia_s_par_image": None if cout_ia is None else round(cout_ia, 1), "image": f"comparaison_{n}.jpg"})
        print("  ", bilan[-1], flush=True)
    (d / "bilan.json").write_text(json.dumps(bilan, ensure_ascii=False, indent=1))
    return bilan
