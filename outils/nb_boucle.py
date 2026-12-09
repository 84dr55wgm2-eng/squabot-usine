# Travailleur de notebook (08/12) : tourne dans une session GPU ouverte à la main. Toutes les minutes, il lit taches/*.json
# (branche main), exécute chaque tâche pas encore faite (même contrat que les scripts kaggle/ : /kaggle/input/entrees →
# /kaggle/working), puis pousse les sorties sur la branche « sorties » sous <id>/. S'arrête après 11 h 45 (limite Kaggle : 12 h) ; 09/12 : plus d'arrêt quand il n'y a pas de travail (le créateur ne
# doit relancer qu'une fois par jour).
import glob, json, os, shutil, subprocess, time
T = os.environ["SYNC_TOKEN"]; DEPOT = f"https://x:{T}@github.com/84dr55wgm2-eng/squabot-usine"
U, S = "/kaggle/temp/u", "/kaggle/temp/s"
sh = lambda c, **k: subprocess.run(c, shell=True, **k)
def sorties_pretes():
    if not os.path.isdir(S):
        if sh(f"git clone -q --depth 1 -b sorties {DEPOT} {S}").returncode:
            sh(f"mkdir -p {S} && cd {S} && git init -q -b sorties && git remote add origin {DEPOT}")
    sh(f"cd {S} && git pull -q origin sorties 2>/dev/null")
    sh(f"cd {S} && git config user.name nb && git config user.email nb@localhost")
debut, calme, pouls = time.time(), time.time(), 0.0
while time.time() - debut < 11.75 * 3600:
    sh(f"cd {U} && git pull -q"); sorties_pretes()
    for f in sorted(glob.glob(f"{U}/taches/*.json")):
        t = json.load(open(f)); i = t["id"]
        if os.path.exists(f"{S}/{i}/fini"): continue
        print("tâche", i, flush=True); calme = time.time()
        # /kaggle/input est en lecture seule en session manuelle : les entrées vont dans /kaggle/temp/entrees
        shutil.rmtree("/kaggle/temp/entrees", ignore_errors=True); os.makedirs("/kaggle/temp/entrees")
        for e in t.get("entrees", []): sh(f"cp -r {U}/{e}/. /kaggle/temp/entrees/")
        open("/kaggle/temp/job.py", "w").write(open(f"{U}/{t['script']}").read().replace("/kaggle/input/entrees", "/kaggle/temp/entrees"))
        os.makedirs(f"{S}/{i}", exist_ok=True); t0 = time.time()
        with open(f"{S}/{i}/job.log", "w") as log:
            r = subprocess.run(["python", "-u", "/kaggle/temp/job.py"], stdout=log, stderr=subprocess.STDOUT, cwd="/kaggle/working")
        for x in glob.glob("/kaggle/working/*"):
            if os.path.isfile(x): shutil.move(x, f"{S}/{i}/")
        json.dump({"code": r.returncode, "secondes": round(time.time() - t0)}, open(f"{S}/{i}/fini", "w"))
        sh(f"cd {S} && git add -A && git commit -qm {i} && git push -q origin sorties")
        print("  fini", i, "code", r.returncode, flush=True)
    if time.time() - pouls > 600:        # pouls : le répartiteur (squabot/calcul.py) sait que le notebook est allumé
        open(f"{S}/vivant", "w").write(str(int(time.time()))); pouls = time.time()
        sh(f"cd {S} && git add vivant && git commit -qm pouls && git push -q origin sorties")
    print("en attente de travail", time.strftime("%H:%M"), flush=True) if int(time.time()) % 900 < 60 else None
    time.sleep(60)
print("travailleur arrêté", flush=True)
