# Agrandissement natif de rushes sur carte (14/12, chantier « image », essai) : chaque clip de /kaggle/input/entrees est
# agrandi image par image par chaque modèle, plein cadre, puis ramené à 1440 px de petit côté (format de sortie du bot).
# Modèles (BSD-3, Real-ESRGAN) : « compact » = realesr-general-x4v3 (rapide), « rrdb » = RealESRGAN_x4plus (lourd).
# Sorties : /kaggle/working/<clip>__<modele>.mp4 + mesures.json (images/s, mémoire de carte). Aucune dépendance hors torch.
import glob, json, os, subprocess, time, urllib.request
import numpy as np, torch
from torch import nn
import torch.nn.functional as F

SORTIE, PETIT_COTE = "/kaggle/working", 1440
POIDS = {"compact": "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesr-general-x4v3.pth",
         "rrdb": "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth"}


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
        return self.upsampler(y) + F.interpolate(x, scale_factor=self.up, mode="nearest")


class RDB(nn.Module):
    def __init__(self, nf=64, gc=32):
        super().__init__()
        for i in range(1, 6): setattr(self, f"conv{i}", nn.Conv2d(nf + (i - 1) * gc, gc if i < 5 else nf, 3, 1, 1))

    def forward(self, x):
        l = lambda t: F.leaky_relu(t, 0.2)
        x1 = l(self.conv1(x)); x2 = l(self.conv2(torch.cat((x, x1), 1))); x3 = l(self.conv3(torch.cat((x, x1, x2), 1)))
        x4 = l(self.conv4(torch.cat((x, x1, x2, x3), 1)))
        return self.conv5(torch.cat((x, x1, x2, x3, x4), 1)) * 0.2 + x


class RRDB(nn.Module):
    def __init__(self):
        super().__init__(); self.rdb1, self.rdb2, self.rdb3 = RDB(), RDB(), RDB()

    def forward(self, x): return self.rdb3(self.rdb2(self.rdb1(x))) * 0.2 + x


class RRDBNet(nn.Module):
    def __init__(self, nf=64, nb=23):
        super().__init__()
        self.conv_first = nn.Conv2d(3, nf, 3, 1, 1); self.body = nn.Sequential(*[RRDB() for _ in range(nb)])
        self.conv_body, self.conv_up1, self.conv_up2 = (nn.Conv2d(nf, nf, 3, 1, 1) for _ in range(3))
        self.conv_hr = nn.Conv2d(nf, nf, 3, 1, 1); self.conv_last = nn.Conv2d(nf, 3, 3, 1, 1)

    def forward(self, x):
        l = lambda t: F.leaky_relu(t, 0.2)
        f = self.conv_first(x); f = f + self.conv_body(self.body(f))
        f = l(self.conv_up1(F.interpolate(f, scale_factor=2, mode="nearest")))
        f = l(self.conv_up2(F.interpolate(f, scale_factor=2, mode="nearest")))
        return self.conv_last(l(self.conv_hr(f)))


def charger(nom):
    f = f"/tmp/{nom}.pth"
    if not os.path.exists(f): urllib.request.urlretrieve(POIDS[nom], f)
    e = torch.load(f, map_location="cpu"); e = e.get("params_ema") or e.get("params") or e
    m = Compact() if nom == "compact" else RRDBNet()
    m.load_state_dict(e, strict=True)
    return m.eval().half().cuda()


def infos(mp4):
    d = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                   "stream=width,height,avg_frame_rate", "-of", "json", mp4], capture_output=True, text=True).stdout)
    s = d["streams"][0]; a, b = s["avg_frame_rate"].split("/")
    return s["width"], s["height"], float(a) / max(1.0, float(b))


def agrandir(mp4, nom, modele):
    w, h, fps = infos(mp4)
    k = PETIT_COTE / min(w, h); W, H = int(round(w * k / 2)) * 2, int(round(h * k / 2)) * 2
    sortie = f"{SORTIE}/{os.path.splitext(os.path.basename(mp4))[0]}__{nom}.mp4"
    lit = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-i", mp4, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    ecrit = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", f"{fps:.3f}",
                              "-i", "-", "-c:v", "libx264", "-crf", "12", "-preset", "fast", "-pix_fmt", "yuv420p", sortie], stdin=subprocess.PIPE)
    n, t = 0, time.time(); torch.cuda.reset_peak_memory_stats()
    while True:
        brut = lit.stdout.read(w * h * 3)
        if len(brut) < w * h * 3: break
        x = torch.frombuffer(bytearray(brut), dtype=torch.uint8).view(h, w, 3).permute(2, 0, 1)[None].cuda().half() / 255
        with torch.no_grad():
            y = modele(x).float().clamp(0, 1)
            y = F.interpolate(y, size=(H, W), mode="bicubic", antialias=True, align_corners=False).clamp(0, 1)
        ecrit.stdin.write((y[0].permute(1, 2, 0) * 255).round().byte().cpu().numpy().tobytes()); n += 1
    ecrit.stdin.close(); ecrit.wait(); lit.wait()
    s = time.time() - t
    return {"clip": os.path.basename(mp4), "modele": nom, "source": [w, h], "sortie": [W, H], "images": n, "secondes": round(s, 1),
            "images_par_s": round(n / max(s, 0.01), 2), "memoire_go": round(torch.cuda.max_memory_allocated() / 2**30, 1)}


def reglage(nom, defaut):
    # les variables d'environnement locales n'arrivent pas dans le conteneur : les réglages voyagent avec les entrées
    try: return open(f"/kaggle/input/entrees/{nom}.txt").read().strip() or defaut
    except Exception: return defaut


DEPART, BUDGET_S = time.time(), float(reglage("budget", "900"))
mesures = {"carte": torch.cuda.get_device_name(0), "modeles": reglage("modeles", "compact"), "essais": []}
clips = sorted(glob.glob("/kaggle/input/entrees/*.mp4"))
for nom in mesures["modeles"].split(","):
    if time.time() - DEPART > BUDGET_S: mesures["essais"].append({"modele": nom, "erreur": "budget de carte atteint"}); continue
    try: modele = charger(nom)
    except Exception as e: mesures["essais"].append({"modele": nom, "erreur": type(e).__name__ + ": " + str(e)[:300]}); continue
    for c in clips:
        if time.time() - DEPART > BUDGET_S: mesures["essais"].append({"clip": os.path.basename(c), "modele": nom, "erreur": "budget de carte atteint"}); continue
        try: mesures["essais"].append(agrandir(c, nom, modele))
        except Exception as e: mesures["essais"].append({"clip": os.path.basename(c), "modele": nom, "erreur": type(e).__name__ + ": " + str(e)[:300]})
        json.dump(mesures, open(f"{SORTIE}/mesures.json", "w"))
    del modele; torch.cuda.empty_cache()
json.dump(mesures, open(f"{SORTIE}/mesures.json", "w")); print(json.dumps(mesures))
