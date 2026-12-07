import subprocess
print("sonde ok")
print(subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True).stdout or "pas de carte graphique")
