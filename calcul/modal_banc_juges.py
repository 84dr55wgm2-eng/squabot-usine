"""Qwen4 sur L4 du projet : une seule invocation, sans mise en cache ni téléchargement."""
import base64
import glob
import json
import os
import shutil
import subprocess
import time
import urllib.request

import modal

app = modal.App("squabot-banc-juges-isole")
image = (modal.Image.from_registry("ghcr.io/ggml-org/llama.cpp:server-cuda", add_python="3.12")
         .entrypoint([]))
volume = modal.Volume.from_name("squabot-modeles", create_if_missing=False)


@app.function(image=image, gpu="L4", memory=20480, volumes={"/modeles": volume},
              timeout=1740, startup_timeout=180, max_containers=1, scaledown_window=2, retries=0)
def lot_qwen(lot, consigne):
    t0 = time.monotonic()
    timings, reponses, proc = {}, {}, None
    etat = "ok"
    try:
        poids = sorted(glob.glob("/modeles/qwen4/UD-Q3_K_XL/*.gguf"))
        proj = "/modeles/qwen4/mmproj-F16.gguf"
        if not poids or not os.path.isfile(proj):
            etat = "poids Qwen4 absents du volume existant ; aucun téléchargement"
        else:
            cmd = shutil.which("llama-server") or "/app/llama-server"
            proc = subprocess.Popen(
                [cmd, "-m", poids[0], "--mmproj", proj, "-ngl", "99", "-c", "8192",
                 "--host", "127.0.0.1", "--port", "8080", "--jinja"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            while time.monotonic() - t0 < 160:
                if proc.poll() is not None:
                    break
                try:
                    with urllib.request.urlopen("http://127.0.0.1:8080/health", timeout=3) as r:
                        if r.status == 200:
                            break
                except OSError:
                    time.sleep(2)
            else:
                etat = "démarrage Qwen4 hors délai"
            if proc.poll() is not None:
                etat = "serveur Qwen4 arrêté au démarrage"
            for identifiant, images in sorted(lot.items()) if etat == "ok" else []:
                temps = time.monotonic()
                if temps - t0 > 1610:
                    etat = "garde de temps GPU atteinte"
                    break
                contenu = [{"type": "text", "text": consigne}]
                for tc, im in images:
                    contenu.extend([
                        {"type": "text", "text": f"{tc:.3f} s"},
                        {"type": "image_url", "image_url": {
                            "url": "data:image/jpeg;base64," + base64.b64encode(im).decode("ascii")}},
                    ])
                payload = {"messages": [{"role": "user", "content": contenu}],
                           "max_tokens": 512, "temperature": 0, "seed": 13122026,
                           "response_format": {"type": "json_object"}}
                req = urllib.request.Request("http://127.0.0.1:8080/v1/chat/completions",
                                             json.dumps(payload).encode(),
                                             headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=65) as r:
                    data = json.load(r)
                reponses[identifiant] = data["choices"][0]["message"]["content"]
                timings[identifiant] = {"secondes": round(time.monotonic()-temps, 3),
                                        "jetons": data.get("usage")}
    except Exception as exc:
        etat = "échec adaptateur Qwen4 : " + type(exc).__name__
    finally:
        if proc is not None and proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)
    return {"etat": etat, "reponses": reponses, "mesures": {
        "gpu": "L4", "variante": "UD-Q3_K_XL", "secondes_dans_fonction": round(time.monotonic()-t0, 3),
        "inclut_initialisation_serveur": True, "inclut_demarrage_conteneur_ou_facturation": False,
        "clips": timings, "dollars_factures": None}}


def executer(lot, consigne):
    if len(lot) != 20 or sum(len(im) for bloc in lot.values() for _, im in bloc) > 20_000_000:
        raise ValueError("Taille du lot Qwen4 invalide")
    with app.run():
        return lot_qwen.remote(lot, consigne)
