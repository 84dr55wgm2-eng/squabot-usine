# Preuve de travail (09/12) : le créateur voit le GPU calculer pour de vrai dans la session.
import subprocess, time
print(subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True).stdout, flush=True)
import torch
x = torch.randn(4096, 4096, device="cuda")
for i in range(1, 11):
    t = time.time(); y = x @ x; torch.cuda.synchronize()
    print(f"calcul {i}/10 sur le GPU : {(time.time() - t) * 1000:.0f} ms", flush=True); time.sleep(1)
open("/kaggle/working/preuve.txt", "w").write("GPU ok " + torch.cuda.get_device_name(0))
print("PREUVE TERMINÉE", flush=True)
