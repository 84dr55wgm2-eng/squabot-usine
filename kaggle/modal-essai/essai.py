# Essai du relais Modal : la carte graphique répond-elle ? (sortie : /kaggle/working/essai.json)
import json, subprocess, time
import torch
t = time.time()
ok = torch.cuda.is_available()
r = {"cuda": ok, "carte": torch.cuda.get_device_name(0) if ok else None,
     "calcul_ok": bool(ok and float((torch.ones(2048, 2048, device="cuda") @ torch.ones(2048, 2048, device="cuda")).sum()) > 0),
     "secondes": round(time.time() - t, 2),
     "nvidia_smi": subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"], capture_output=True, text=True).stdout.strip()}
json.dump(r, open("/kaggle/working/essai.json", "w")); print(r)
