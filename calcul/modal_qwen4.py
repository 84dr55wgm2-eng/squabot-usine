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
VAR = os.environ.get("SQUABOT_QWEN4_VAR") or "UD-Q3_K_XL"
# 11/12 : le même banc sert au duel — même moteur, mêmes images, même question pour chaque œil (tous Apache 2.0).
MODELES = {
    "qwen4": {"depot": "unsloth/Qwen4-35B-A3B-GGUF", "poids": "{var}/*.gguf", "mmproj": "mmproj-F16.gguf"},
    "qwen3vl8": {"depot": "Qwen/Qwen3-VL-8B-Instruct-GGUF", "poids": "Qwen3VL-8B-Instruct-Q8_0.gguf",
                 "mmproj": "mmproj-Qwen3VL-8B-Instruct-F16.gguf"},          # l'œil en service, en précision haute
    "minicpm": {"depot": "openbmb/MiniCPM-o-2_6-gguf", "poids": "Model-7.6B-Q8_0.gguf", "mmproj": "mmproj-model-f16.gguf"},
}
QUI = os.environ.get("SQUABOT_DUEL") or "qwen4"
GARDE_NOM = ("\n\nNe nomme JAMAIS une personne que tu crois reconnaître : décris-la (maillot, numéro, couleur, place dans l'image). "
             "Un nom n'est permis que s'il est ÉCRIT à l'image.")
CARTE = os.environ.get("SQUABOT_GPU") or "L4"
img_dl = modal.Image.debian_slim(python_version="3.12").pip_install("huggingface_hub")
img = (modal.Image.from_registry("ghcr.io/ggml-org/llama.cpp:server-cuda", add_python="3.12").entrypoint([])
       .apt_install("ffmpeg"))


@app.function(image=img_dl, volumes={"/modeles": vol}, timeout=3600)
def telecharger(var: str, qui: str = "qwen4") -> dict:
    import glob, time
    from huggingface_hub import snapshot_download
    m = MODELES[qui]; motif = m["poids"].format(var=var)
    t0 = time.time(); d = f"/modeles/{qui}"
    if not glob.glob(f"{d}/{motif}") or not os.path.exists(f"{d}/{m['mmproj']}"):
        snapshot_download(m["depot"], allow_patterns=[motif, m["mmproj"]], local_dir=d)
        vol.commit()
    f = sorted(glob.glob(f"{d}/{motif}"))
    return {"fichiers": [os.path.basename(x) for x in f], "go": round(sum(os.path.getsize(x) for x in f) / 1e9, 1),
            "secondes": round(time.time() - t0)}


@app.function(image=img, gpu=CARTE, volumes={"/modeles": vol}, memory=20480, timeout=2400)
def essai(var: str, entrees: bytes, demande: dict, qui: str = "qwen4") -> dict:
    import base64, glob, shutil, subprocess, time, urllib.request
    m = MODELES[qui]
    out = {"modele": qui, "variante": var if qui == "qwen4" else m["poids"], "carte": CARTE, "essais": []}
    os.makedirs("/tmp/e", exist_ok=True); tarfile.open(fileobj=io.BytesIO(entrees)).extractall("/tmp/e")
    f = sorted(glob.glob(f"/modeles/{qui}/" + m["poids"].format(var=var)))
    if not f: return {**out, "erreur": "poids absents du volume"}
    serveur = shutil.which("llama-server") or "/app/llama-server"

    def smi():
        try: return subprocess.run(["nvidia-smi", "--query-gpu=name,memory.used,memory.total", "--format=csv,noheader"],
                                   capture_output=True, text=True).stdout.strip()
        except Exception: return ""

    def lancer(ngl):
        log = open("/tmp/serveur.log", "w")
        p = subprocess.Popen([serveur, "-m", f[0], "--mmproj", f"/modeles/{qui}/{m['mmproj']}", "-ngl", str(ngl), "-c", "8192",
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


@app.function(image=img, gpu=CARTE, volumes={"/modeles": vol}, memory=20480, timeout=3000)
def oeil(var: str, entrees: bytes, qui: str = "qwen4") -> dict:
    """11/12 : le gros œil EN SERVICE (même contrat que kaggle/oeil/oeil.py : clip.mp4 + demande.json → oeil.json).
    Duel sur 8 clips : Qwen4 plus juste que l'œil 8B sur 5, égal sur 3. Garde : il ne nomme jamais une personne."""
    import base64, glob, shutil, subprocess, time, urllib.request
    t0 = time.time(); m = MODELES[qui]
    os.makedirs("/tmp/e", exist_ok=True); tarfile.open(fileobj=io.BytesIO(entrees)).extractall("/tmp/e")
    d = json.load(open("/tmp/e/demande.json")); clip = "/tmp/e/clip.mp4"
    r = {"modele": f"{qui} {var}" if qui == "qwen4" else m["poids"], "carte": CARTE, "decoupage": "", "reponses": []}
    f = sorted(glob.glob(f"/modeles/{qui}/" + m["poids"].format(var=var)))
    if not f: return {**r, "erreur": "poids absents du volume"}
    serveur = shutil.which("llama-server") or "/app/llama-server"
    p = subprocess.Popen([serveur, "-m", f[0], "--mmproj", f"/modeles/{qui}/{m['mmproj']}", "-ngl", "99", "-c", "12288",
                          "--host", "127.0.0.1", "--port", "8080", "--jinja"], stdout=open("/tmp/serveur.log", "w"), stderr=subprocess.STDOUT)
    pret = False
    while time.time() - t0 < 900 and p.poll() is None and not pret:
        try: pret = urllib.request.urlopen("http://127.0.0.1:8080/health", timeout=5).status == 200
        except Exception: time.sleep(3)
    if not pret:
        p.kill(); return {**r, "erreur": "le serveur ne démarre pas : " + open("/tmp/serveur.log", errors="ignore").read()[-300:]}
    r["chargement_s"] = round(time.time() - t0, 1)
    try: duree = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", clip],
                                      capture_output=True, text=True).stdout.strip() or 0)
    except Exception: duree = 0.0
    r["duree"] = round(duree, 1); os.makedirs("/tmp/im", exist_ok=True)

    def images(de, a, n, cote, zone=None, nom="[{t} s]"):
        out = []
        for k in range(n):
            t = de + (a - de) * (k + 0.5) / n; g = f"/tmp/im/{de:.2f}_{k}_{cote}_{int(bool(zone))}.jpg"
            vf = (f"crop=iw*{max(0.02, zone[2] - zone[0]):.4f}:ih*{max(0.02, zone[3] - zone[1]):.4f}:iw*{zone[0]:.4f}:ih*{zone[1]:.4f}," if zone else "")
            vf += f"scale='if(gt(iw,ih),{cote},-2)':'if(gt(iw,ih),-2,{cote})':flags=lanczos"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", clip, "-frames:v", "1", "-vf", vf, "-q:v", "3", g])
            if os.path.exists(g): out.append((nom.format(t=round(t, 1)), g))
        return out

    def demander(ims, texte, jetons):
        contenu = []
        for etiq, g in ims:
            contenu += [{"type": "text", "text": etiq}, {"type": "image_url", "image_url": {
                "url": "data:image/jpeg;base64," + base64.b64encode(open(g, "rb").read()).decode()}}]
        contenu.append({"type": "text", "text": texte + GARDE_NOM})
        corps = {"messages": [{"role": "user", "content": contenu}], "max_tokens": jetons, "temperature": 0.1}
        q = urllib.request.Request("http://127.0.0.1:8080/v1/chat/completions", data=json.dumps(corps).encode(),
                                   headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(q, timeout=420) as rep: x = json.loads(rep.read().decode())
        return (x["choices"][0]["message"].get("content") or "").strip()

    try:
        if d.get("consigne") and duree > 0:
            n = int(min(20, max(8, duree * 2)))
            r["decoupage"] = demander(images(0, duree, n, 448), d["consigne"] + f"\n\nTu vois {n} images du clip dans l'ordre, "
                                      "chacune précédée de son minutage entre crochets. Réponds par le JSON demandé, rien d'autre.", 7000)
        for q in d.get("questions") or []:
            de, a = float(q["de"]), float(q["a"]); z = q.get("zone"); rep = ""
            for cote in (560, 448):                       # si la demande dépasse la mémoire de lecture, images plus petites
                ims = (images(de, a, 2, 384, nom="[vue entière, {t} s]") + images(de, a, 8, cote, zone=z, nom="[zoom sur l'action, {t} s]")) if z \
                    else images(de, a, 8, cote)
                try: rep = demander(ims, q["texte"], 2500)      # la réflexion du modèle compte dans ce plafond
                except Exception as e: r["erreur_passage"] = f"{type(e).__name__} {str(e)[:120]}"; continue
                if rep: break
            r["reponses"].append({"id": q.get("id"), "texte": rep})
            print("passage", q.get("id"), round(time.time() - t0), "s", flush=True)
    except Exception as e:
        r["erreur"] = str(e)[:300]
    p.kill(); r["secondes"] = round(time.time() - t0, 1)
    return r


@app.local_entrypoint()
def main(entrees: str, sortie: str, mode: str = "essai"):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t: t.add(entrees, arcname=".")
    demande = json.load(open(os.path.join(entrees, "demande.json")))
    tele = telecharger.remote(VAR, QUI)
    print("poids :", tele["go"], "Go en", tele["secondes"], "s", flush=True)
    if mode == "oeil":
        res = oeil.remote(VAR, buf.getvalue(), QUI)
        os.makedirs(sortie, exist_ok=True)
        json.dump(res, open(os.path.join(sortie, "oeil.json"), "w"), ensure_ascii=False)
        print({k: v for k, v in res.items() if k not in ("decoupage", "reponses")}, len(res.get("reponses") or []), "réponse(s)", flush=True)
        return
    res = essai.remote(VAR, buf.getvalue(), demande, QUI)
    os.makedirs(sortie, exist_ok=True)
    json.dump({"telechargement": tele, **res}, open(os.path.join(sortie, "qwen4.json"), "w"), ensure_ascii=False, indent=1)
    for e in res.get("essais", []): print("démarrage :", {k: e[k] for k in ("couches_sur_carte", "demarre", "secondes", "carte")}, flush=True)
    t = res.get("texte") or {}
    print("texte :", t.get("secondes"), "s,", t.get("mots_par_s"), "jetons/s", "| erreur :", (t.get("erreur") or res.get("erreur") or "aucune")[:150], flush=True)
    for n, c in (res.get("clips") or {}).items(): print("clip", n, ":", c.get("images"), "images,", c.get("secondes"), "s,", c.get("mots_par_s"), "jetons/s", flush=True)
