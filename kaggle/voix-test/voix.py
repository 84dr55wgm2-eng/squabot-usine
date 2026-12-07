# Mesure : VoxCPM2 sur la carte graphique gratuite de Kaggle (2× T4). Lancé par .github/workflows/kaggle-voix-test.yml
import os, subprocess, sys, time, json
t0 = time.time()
subprocess.run("pip install -q 'voxcpm @ git+https://github.com/OpenBMB/VoxCPM' faster-whisper==1.2.1 soundfile pyyaml", shell=True, check=True)
subprocess.run("git clone -q --depth 1 https://github.com/84dr55wgm2-eng/squabot-usine /kaggle/working/u", shell=True, check=True)
print("INSTALLATION", round(time.time() - t0), "s", flush=True)
sys.path.insert(0, "/kaggle/working/u")
os.environ["SQUABOT_VOX_DEVICE"] = "cuda"
import torch
print("GPU", torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else "-", flush=True)
from squabot import vox
from squabot.oral import lisible
texte = lisible("Pas de pluie dans ton GTA 6 ? T'es pas le seul.\nNormalement, le ciel change tout : brouillard, forte pluie, mer agitée.\n"
                "Puis les éclairs, l'orage, et même l'ouragan.\nL'astuce qui tourne : PS5 en mode sans échec, et on reconstruit la base de données.\n"
                "Abonne-toi pour les prochaines astuces GTA 6, et dis-moi en commentaire si t'as la pluie chez toi.")
res = {}
for p in ("homme-naturel", "femme-naturelle"):
    t = time.time()
    vox.generer(texte, f"/kaggle/working/kaggle-{p}.wav", p)
    res[p] = round(time.time() - t)
    print("TEMPS", p, res[p], "s", flush=True)
json.dump(res, open("/kaggle/working/temps.json", "w"))
