# Sonde : la session Kaggle a-t-elle un TPU ? Écrit sonde.json (image, appareils, variables).
import json, os, subprocess
r = {"env": {k: v for k, v in os.environ.items() if any(w in k for w in ("TPU", "KAGGLE", "ACCELERATOR", "XLA", "PJRT"))}}
r["ls_accel"] = subprocess.run("ls /dev | grep -i -E 'accel|vfio|tpu' ; ls /lib/libtpu* /usr/lib/libtpu* 2>&1 | head", shell=True, capture_output=True, text=True).stdout
for mod in ("jax", "torch_xla", "tensorflow"):
    r[mod] = subprocess.run(["python", "-c", f"import {mod}; print({mod}.__version__)"], capture_output=True, text=True).stdout.strip() or "absent"
try:
    import jax; r["jax_devices"] = [str(d) for d in jax.devices()]
except Exception as e: r["jax_err"] = repr(e)[:300]
print(json.dumps(r, indent=1)); json.dump(r, open("/kaggle/working/sonde.json", "w"), indent=1)
