"""Essai de Qwen4-35B-A3B (Apache 2.0) sur NOTRE carte Modal actuelle (L4, 24 Go), sans rien louer de plus (11/12, créateur :
« t'as pas de solution pour le faire tourner chez nous ? »).

L'idée : le modèle pèse 31 Go mais il se range en deux fichiers — la partie qui calcule (19 Go en précision réduite, tient
sur la carte) et une grande table de 11,5 Go que llama.cpp lit sur le disque à la demande (elle n'occupe pas la mémoire).
Moteur : llama.cpp officiel (MIT), image publique avec CUDA. Poids gardés dans un volume Modal : téléchargés une seule fois,
sur une machine SANS carte (on ne paie pas la carte pendant le téléchargement).
Banc séparé de la production : le gros œil actuel (Qwen3-VL) n'est pas touché.

  modal run calcul/modal_qwen4.py --entrees /tmp/e --sortie /tmp/s
"""
import io, json, os, tarfile
import modal

app = modal.App("squabot-qwen4")
vol = modal.Volume.from_name("squabot-modeles", create_if_missing=True)
DEPOT = "unsloth/Qwen4-35B-A3B-GGUF"
VAR = os.environ.get("SQUABOT_QWEN4_VAR") or "UD-Q3_K_XL"
CARTE = os.environ.get("SQUABOT_GPU") or "L4"
img_dl = modal.Image.debian_slim(python_version="3.12").pip_install("huggingface_hub")
img = (modal.Image.from_registry("ghcr.io/ggml-org/llama.cpp:server-cuda", add_python="3.12").entrypoint([])
       .apt_install("ffmpeg"))


@app.function(image=img_dl, volumes={"/modeles": vol}, timeout=3600)
def telecharger(var: str) -> dict:
    import glob, time
    from huggingface_hub import snapshot_download
    t0 = time.time(); d = "/modeles/qwen4"
    if not glob.glob(f"{d}/{var}/*.gguf") or not os.path.exists(f"{d}/mmproj-F16.gguf"):
        snapshot_download(DEPOT, allow_patterns=[f"{var}/*.gguf", "mmproj-F16.gguf"], local_dir=d)
        vol.commit()
    f = sorted(glob.glob(f"{d}/{var}/*.gguf"))
    return {"fichiers": [os.path.basename(x) for x in f], "go": round(sum(os.path.getsize(x) for x in f) / 1e9, 1),
            "secondes": round(time.time() - t0)}


@app.function(image=img, gpu=CARTE, volumes={"/modeles": vol}, memory=20480, timeout=2400)
def essai(var: str, entrees: bytes, demande: dict) -> dict:
    import base64, glob, shutil, subprocess, time, urllib.request
    out = {"variante": var, "carte": CARTE, "essais": []}
    os.makedirs("/tmp/e", exist_ok=True); tarfile.open(fileobj=io.BytesIO(entrees)).extractall("/tmp/e")
    f = sorted(glob.glob(f"/modeles/qwen4/{var}/*.gguf"))
    if not f: return {**out, "erreur": "poids absents du volume"}
    serveur = shutil.which("llama-server") or "/app/llama-server"

    def smi():
        try: return subprocess.run(["nvidia-smi", "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader"],
                                   capture_output=True, text=True).stdout.strip()
        except Exception: return ""

    def lancer(ngl):
        log = open("/tmp/serveur.log", "w")
        p = subprocess.Popen([serveur, "-m", f[0], "--mmproj", "/modeles/qwen4/mmproj-F16.gguf", "-ngl", str(ngl), "-c", "8192",
                              "--host", "127.0.0.1", "--port", "8080", "--jinja"], stdout=log, stderr=subprocess.STDOUT)
        t0 = time.time()
        while time.time() - t0 < 900:
            if p.poll() is not None: return None, round(time.time() - t0)
            try:
                if urllib.request.urlopen("http://127.0.0.1:8080/health", timeout=5).status == 200: return p, round(time.time() - t0)
            except Exception: time.sleep(3)
        p.kill(); return None, 900

    p = None
    for ngl in (99, 30, 12):                                   # tout sur la carte, sinon une partie seulement, le reste en mémoire
        p, t = lancer(ngl)
        fin = open("/tmp/serveur.log", errors="ignore").read()[-1500:]
        out["essais"].append({"couches_sur_carte": ngl, "demarre": bool(p), "secondes": t, "carte": smi(), "fin_journal": "" if p else fin})
        if p: break
    if not p: return {**out, "erreur": "le serveur ne démarre pas"}

    def demander(contenu, maxi=1500):
        corps = {"messages": [{"role": "user", "content": contenu}], "max_tokens": maxi, "temperature": 0.2}
        r = urllib.request.Request("http://127.0.0.1:8080/v1/chat/completions", data=json.dumps(corps).encode(),
                                   headers={"Content-Type": "application/json"})
        t0 = time.time()
        try:
            with urllib.request.urlopen(r, timeout=600) as rep: d = json.loads(rep.read().decode())
        except Exception as e:
            return {"erreur": f"{type(e).__name__} {str(e)[:200]}", "secondes": round(time.time() - t0, 1)}
        m = d["choices"][0]["message"]; tm = d.get("timings") or {}
        return {"texte": m.get("content") or "", "reflexion_car": len(m.get("reasoning_content") or ""), "secondes": round(time.time() - t0, 1),
                "mots_par_s": round(tm.get("predicted_per_second") or 0, 1), "lecture_par_s": round(tm.get("prompt_per_second") or 0, 1),
                "jetons": (d.get("usage") or {})}

    out["texte"] = demander(demande["texte"])
    out["clips"] = {}
    for mp4 in sorted(glob.glob("/tmp/e/*.mp4")):
        nom = os.path.basename(mp4)[:-4]; os.makedirs(f"/tmp/im/{nom}", exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-t", "8", "-i", mp4, "-vf", "fps=1,scale=448:-2", f"/tmp/im/{nom}/%02d.jpg"])
        ims = sorted(glob.glob(f"/tmp/im/{nom}/*.jpg"))[:8]
        contenu = [{"type": "text", "text": demande["clip"].format(n=len(ims))}]
        for i in ims:
            contenu.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(open(i, "rb").read()).decode()}})
        out["clips"][nom] = {"images": len(ims), **demander(contenu, 3500)}
    out["carte_apres"] = smi()
    p.kill()
    return out


@app.local_entrypoint()
def main(entrees: str, sortie: str):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t: t.add(entrees, arcname=".")
    demande = json.load(open(os.path.join(entrees, "demande.json")))
    tele = telecharger.remote(VAR)
    print("poids :", tele["go"], "Go en", tele["secondes"], "s", flush=True)
    res = essai.remote(VAR, buf.getvalue(), demande)
    os.makedirs(sortie, exist_ok=True)
    json.dump({"telechargement": tele, **res}, open(os.path.join(sortie, "qwen4.json"), "w"), ensure_ascii=False, indent=1)
    for e in res.get("essais", []): print("démarrage :", {k: e[k] for k in ("couches_sur_carte", "demarre", "secondes", "carte")}, flush=True)
    t = res.get("texte") or {}
    print("texte :", t.get("secondes"), "s,", t.get("mots_par_s"), "jetons/s", "| erreur :", (t.get("erreur") or res.get("erreur") or "aucune")[:150], flush=True)
    for n, c in (res.get("clips") or {}).items(): print("clip", n, ":", c.get("images"), "images,", c.get("secondes"), "s,", c.get("mots_par_s"), "jetons/s", flush=True)
