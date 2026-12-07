"""Dessins générés gratuitement par Cloudflare Workers AI (FLUX.1-schnell, 10 000 crédits offerts par jour).
Clés : CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID (secrets GitHub).

    python -m squabot dessin <lot.json> <dossier>     # un dessin par entrée du lot (voir docs/consignes-claude.md du dépôt privé)
"""
import base64, hashlib, json, os, shutil, sys, time, urllib.error, urllib.request
from pathlib import Path

MODELE = "@cf/black-forest-labs/flux-1-schnell"
# FLUX.2 [klein] : accepte jusqu'à 4 images de référence (input_image_0..3, < 512 px) → même personnage d'un plan à l'autre.
# 05/12 (leçon quota-cloudflare-klein) : au tarif actuel le 9B coûte ~1 400 neurons par image 768×1344, le 4B ~160 :
# un épisode drama de 17 plans en 9B (~24 000) a vidé 2 jours de quota. Le 4B (même modèle que le relais Kaggle) passe en premier.
KLEIN = ["@cf/black-forest-labs/flux-2-klein-4b", "@cf/black-forest-labs/flux-2-klein-9b"]
QUOTA_JOUR = 10_000          # neurons offerts par jour
PLAFOND = 9_000              # ne jamais dépasser sur 24 h glissantes (le dépassement du 04/12 a bloqué le compte >24 h)


def cout(modele, largeur=1024, hauteur=1024, etapes=4, refs=0):
    """Neurons estimés d'un appel, d'après la grille officielle (developers.cloudflare.com/workers-ai/platform/pricing)."""
    import math
    tuiles = math.ceil(largeur / 512) * math.ceil(hauteur / 512)
    mp = largeur * hauteur / 1_048_576
    if modele.endswith("flux-1-schnell"): return round(4.8 * tuiles + 9.6 * etapes)
    if modele.endswith("klein-4b"): return round(26.05 * tuiles + 5.37 * refs)
    if modele.endswith("klein-9b"): return round(1363.64 + 181.82 * max(0.0, mp - 1) + 181.82 * 0.25 * refs)
    return 500                   # modèle inconnu : prudence


DEPENSE = []                 # (horodatage, neurons) des appels réussis de CE lancement


def depense_24h(maintenant=None):
    """Neurons dépensés sur les 24 dernières heures : ce lancement + ceux notés par les autres ateliers (data/analyse/conso)."""
    import datetime
    maintenant = maintenant or time.time()
    total = sum(n for t, n in DEPENSE if maintenant - t < 86_400)
    try:
        from . import config
        racine = config.RACINE / "data" / "analyse" / "conso"
        jours = {datetime.datetime.fromtimestamp(maintenant - k * 86_400, datetime.timezone.utc).strftime("%Y-%m-%d") for k in (0, 1, 2)}
        for j in jours:
            for f in (racine / j).glob("*.json") if (racine / j).exists() else []:
                try: d = json.loads(f.read_text()).get("neurons:cloudflare") or {}
                except Exception: continue
                total += sum(n for t, n in d.get("ev", []) if maintenant - t < 86_400)
    except Exception:
        pass
    return total


def _budget(neurons):
    """False (et arrêt des dessins Cloudflare de ce lancement) si l'appel ferait dépasser le plafond sur 24 h."""
    if depense_24h() + neurons <= PLAFOND: return True
    if not PLEIN:
        PLEIN.append(1)
        print(f"  dessin : plafond Cloudflare atteint ({depense_24h()} + {neurons} > {PLAFOND} neurons sur 24 h) : relais", flush=True)
    return False


def _paye(modele, neurons):
    DEPENSE.append((time.time(), neurons))
    try:
        from .conso import noter, evenement
        noter("image:cloudflare"); evenement("neurons:cloudflare", neurons)
    except Exception:
        pass


def _cles():
    import re
    compte, jeton = (os.environ.get("CLOUDFLARE_ACCOUNT_ID") or "").strip(), (os.environ.get("CLOUDFLARE_API_TOKEN") or "").strip()
    m = re.search(r"Bearer\s+([A-Za-z0-9_.\-]+)", jeton)
    return compte, (m.group(1) if m else jeton)


def _multipart(champs, fichiers):
    import uuid
    b = uuid.uuid4().hex; o = bytearray()
    for k, v in champs.items():
        o += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    for k, data in fichiers.items():
        o += f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{k}.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'.encode() + data + b"\r\n"
    o += f"--{b}--\r\n".encode()
    return bytes(o), f"multipart/form-data; boundary={b}"


def _petite(chemin):
    """Référence réduite sous 512 px (limite de Cloudflare), en JPEG."""
    import io
    from PIL import Image
    im = Image.open(chemin).convert("RGB"); im.thumbnail((508, 508))
    buf = io.BytesIO(); im.save(buf, "JPEG", quality=92); return buf.getvalue()


PLEIN = []          # 05/12 : quota du jour épuisé → plus aucun appel dans ce lancement (avant : 96 refus par tournée)


def _plein():
    if not PLEIN:
        PLEIN.append(1)
        print("  dessin : quota Cloudflare épuisé (10 000 neurons ; le 04/12 un épisode en klein 9B en a dépensé ~22 500 et le compte "
              "est resté bloqué plus de 24 h) : arrêt des dessins, relais", flush=True)
        from .conso import noter; noter("image:cloudflare", refus=True, jour=True)
    return None


NVIDIA_PLEIN = []


ABREGES = (  # 06/12 : NVIDIA refuse > 800 caractères (HTTP 422) ; formules longues → courtes, même sens
    ("clean simple Pixar cartoon hands with exactly four fingers each, well-formed fingers, no extra, missing or merged fingers, "
     "hands relaxed or holding a prop", "clean cartoon hands, four well-formed fingers"),
    ("the face is a simple cartoon face drawn directly on the fruit skin itself: big round glossy Pixar eyes and an expressive "
     "cartoon mouth, no human nose, not a mask, not a realistic human face; the neck and hands have the same skin texture and "
     "color as the fruit, no human skin anywhere, Pixar 3D animated movie style",
     "cartoon face drawn on the fruit skin, Pixar eyes, no human nose, not a mask, neck and hands same texture as the fruit, no human skin"),
    ("cartoon faces drawn directly on the fruit skin, no human nose, necks and hands the same texture as their fruit, no human skin anywhere",
     "cartoon faces drawn on the fruit skin, no human skin"),
    ("character design reference, single full body standing front view, neutral pose, plain light grey studio background",
     "full body front view, plain light grey background"),
    ("cinematic lighting, shallow depth of field, highly detailed textures, vibrant colors, vertical composition, no text, no letters, no watermark",
     "cinematic lighting, vibrant colors, no text"),
    ("rich detailed cinematic environment behind them, not a studio backdrop, not a plain background", "detailed environment behind them"),
)


def court(prompt, n=800):
    """Consigne ≤ n caractères : formules abrégées, doublons retirés, puis coupe à la dernière virgule (le début, qui
    porte le sujet et l'action, est toujours gardé)."""
    if len(prompt) <= n: return prompt
    for long_, bref in ABREGES: prompt = prompt.replace(long_, bref)
    vus, parts = set(), []
    for x in (y.strip() for y in prompt.split(",")):
        if x and x.lower() not in vus: vus.add(x.lower()); parts.append(x)
    prompt = ", ".join(parts)
    return prompt if len(prompt) <= n else prompt[:n].rsplit(",", 1)[0]


def nvidia(prompt, sortie, largeur=1024, hauteur=1024):
    """05/12 : FLUX.2 [klein] 4B hébergé par NVIDIA (build.nvidia.com, gratuit avec NVIDIA_API_KEY) : ~1 min par image,
    768×1344 accepté, net (vérifié sur image : yeux et mains propres). Ne touche pas au quota Cloudflare.
    Pas d'image de référence (l'aperçu NVIDIA n'accepte que ses images d'exemple) ni de « seed »."""
    k = (os.environ.get("NVIDIA_API_KEY") or "").strip()
    if not k or NVIDIA_PLEIN: return None
    corps = json.dumps({"prompt": court(prompt), "width": largeur, "height": hauteur, "steps": 4}).encode()
    for essai in range(2):
        try:
            req = urllib.request.Request("https://ai.api.nvidia.com/v1/genai/black-forest-labs/flux.2-klein-4b", data=corps, method="POST",
                                         headers={"Authorization": f"Bearer {k}", "Accept": "application/json", "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=180) as r:
                d = json.load(r)
            b = ((d.get("artifacts") or [{}])[0].get("base64") or d.get("image"))
            if not b: print("  nvidia : réponse vide", str(d)[:200], flush=True); return None
            sortie = Path(sortie); sortie.parent.mkdir(parents=True, exist_ok=True); sortie.write_bytes(base64.b64decode(b))
            try:
                from .conso import noter; noter("image:nvidia")
            except Exception: pass
            return str(sortie)
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:200]
            print(f"  nvidia : HTTP {e.code} {msg}", flush=True)
            if e.code in (401, 402, 403, 429):           # clé refusée ou crédits / débit épuisés : relais Cloudflare pour ce lancement
                NVIDIA_PLEIN.append(1)
                try:
                    from .conso import noter; noter("image:nvidia", refus=True, jour=e.code != 429)
                except Exception: pass
                return None
            if e.code in (400, 404, 422): return None
            time.sleep(15)
        except Exception as e:
            print("  nvidia :", e, flush=True); time.sleep(15)
    return None


def dessiner_ref(prompt, sortie, refs=(), largeur=768, hauteur=1344, graine=1):
    """Image FLUX.2 [klein] (verticale), avec jusqu'à 4 images de référence. Repli sur FLUX.1 sans référence."""
    sortie = Path(sortie)
    if sortie.exists(): return str(sortie)
    if not refs and nvidia(prompt, sortie, largeur, hauteur): return str(sortie)    # sans référence : NVIDIA d'abord (gratuit)
    # 05/12 (Frigo ép. 5 : la patate, l'avocate et l'ananas dessinés en VRAIS HOMMES) : une image avec des fiches de
    # personnages n'est JAMAIS dessinée sans elles. Service plein ou absent → None, et le relais Kaggle (avec fiches) s'en charge.
    if PLEIN: return _sans_ref(prompt, sortie, refs, largeur, hauteur)
    compte, jeton = _cles()
    if not (compte and jeton): print("  dessin : secrets Cloudflare absents", flush=True); return _sans_ref(prompt, sortie, refs, largeur, hauteur)
    fichiers = {f"input_image_{i}": _petite(r) for i, r in enumerate(list(refs)[:4])}
    for modele in KLEIN:
        neurons = cout(modele, largeur, hauteur, refs=len(fichiers))
        if not _budget(neurons): return None
        corps, ctype = _multipart({"prompt": prompt[:2048], "width": largeur, "height": hauteur, "seed": graine}, fichiers)
        url = f"https://api.cloudflare.com/client/v4/accounts/{compte}/ai/run/{modele}"
        for k in range(3):
            try:
                req = urllib.request.Request(url, data=corps, method="POST", headers={"Authorization": f"Bearer {jeton}", "Content-Type": ctype})
                with urllib.request.urlopen(req, timeout=180) as r:
                    brut = r.read(); typ = r.headers.get("Content-Type", "")
                if typ.startswith("image/"): img = brut
                else:
                    d = json.loads(brut); res = d.get("result") or {}
                    img = base64.b64decode(res.get("image") or "") if isinstance(res, dict) else b""
                if not img: print(f"  {modele} : réponse vide", str(brut)[:200], flush=True); break
                sortie.parent.mkdir(parents=True, exist_ok=True); sortie.write_bytes(img)
                _paye(modele, neurons)
                return str(sortie)
            except urllib.error.HTTPError as e:
                msg = e.read().decode(errors='replace')[:300]
                print(f"  {modele} : HTTP {e.code} {msg}", flush=True)
                if e.code == 429 and "daily free allocation" in msg: return _plein()     # quota du jour épuisé : inutile d'insister
                if e.code in (400, 401, 403, 404): break
                time.sleep(10 * (k + 1))
            except Exception as e:
                print(f"  {modele} :", e, flush=True); time.sleep(10 * (k + 1))
    if refs: return _sans_ref(prompt, sortie, refs, largeur, hauteur)
    print("  repli FLUX.1 sans référence", flush=True)
    return dessiner(prompt, sortie, graine)


RELAIS = False      # True : des images à fiches attendent le relais Kaggle (jamais dessinées sans leurs fiches)


def _sans_ref(prompt, sortie, refs, largeur, hauteur):
    global RELAIS
    if refs:
        print(f"  {Path(sortie).name} : personnages à reprendre des fiches, pas de dessin sans référence → relais Kaggle", flush=True)
        RELAIS = True; return None
    return nvidia(prompt, sortie, largeur, hauteur)


def dessiner(prompt, sortie, graine=1, etapes=4):
    """Une image (1024×1024, JPEG). Renvoie le chemin, ou None si refusé / quota atteint.
    05/12 : NVIDIA (FLUX.2 klein 4B, gratuit) d'abord, Cloudflare (quota partagé) seulement en relais."""
    sortie = Path(sortie)
    if sortie.exists(): return str(sortie)
    if nvidia(prompt, sortie): return str(sortie)
    if PLEIN: return None
    compte, jeton = (os.environ.get("CLOUDFLARE_ACCOUNT_ID") or "").strip(), (os.environ.get("CLOUDFLARE_API_TOKEN") or "").strip()
    import re
    m = re.search(r"Bearer\s+([A-Za-z0-9_.\-]+)", jeton)       # secret collé avec la ligne d'exemple « curl … Bearer <jeton> »
    if m: jeton = m.group(1)
    if not (compte and jeton):
        manque = [n for n, v in (("CLOUDFLARE_ACCOUNT_ID", compte), ("CLOUDFLARE_API_TOKEN", jeton)) if not v]
        print("  dessin : secret(s) GitHub absent(s) ou vide(s) :", ", ".join(manque), flush=True); return None
    corps = json.dumps({"prompt": prompt[:2048], "steps": etapes}).encode()   # ce modèle refuse le paramètre « seed »
    neurons = cout(MODELE, 1024, 1024, etapes)     # 4 étapes = réglage normal de FLUX schnell (8 doublait le prix pour rien)
    if not _budget(neurons): return None
    url = f"https://api.cloudflare.com/client/v4/accounts/{compte}/ai/run/{MODELE}"
    for k in range(4):
        try:
            req = urllib.request.Request(url, data=corps, method="POST",
                                         headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as r:
                d = json.load(r)
            img = (d.get("result") or {}).get("image")
            if not img: print("  dessin : réponse vide", str(d)[:200], flush=True); return None
            sortie.parent.mkdir(parents=True, exist_ok=True)
            sortie.write_bytes(base64.b64decode(img))
            _paye(MODELE, neurons)
            return str(sortie)
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:300]
            print(f"  dessin : HTTP {e.code} {msg}", flush=True)
            if e.code == 429 and "daily free allocation" in msg: return _plein()
            if e.code in (401, 403): diagnostic(jeton, compte)
            if e.code in (400, 401, 403): return None
            time.sleep(10 * (k + 1))
        except Exception as e:
            print("  dessin :", e, flush=True); time.sleep(10 * (k + 1))
    return None


def diagnostic(jeton, compte):
    """Dit si le jeton est valable et à quels comptes il donne accès (sans jamais afficher le jeton)."""
    def get(u):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={"Authorization": f"Bearer {jeton}"}), timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            return json.loads(e.read().decode(errors="replace") or "{}")
    v = get("https://api.cloudflare.com/client/v4/user/tokens/verify")
    print(f"  diagnostic : jeton {'valable' if v.get('success') else 'REFUSÉ par Cloudflare'} "
          f"(longueur {len(jeton)}), Account ID de longueur {len(compte)} {'(32 attendu)' if len(compte) != 32 else ''}", flush=True)
    va = get(f"https://api.cloudflare.com/client/v4/accounts/{compte}/tokens/verify")
    print(f"  diagnostic : jeton de compte {'valable' if va.get('success') else 'refusé'} ; forme : "
          f"espaces={' ' in jeton}, guillemets={chr(34) in jeton or chr(39) in jeton}, 'Bearer'={'bearer' in jeton.lower()}, "
          f"'curl'={'curl' in jeton.lower()}, 'http'={'http' in jeton.lower()}, retours={chr(10) in jeton}", flush=True)
    c = get("https://api.cloudflare.com/client/v4/accounts")
    ids = [a.get("id", "") for a in c.get("result") or []]
    if ids: print("  diagnostic : le jeton ouvre", len(ids), "compte(s) ; Account ID", "CORRESPOND" if compte in ids else "NE CORRESPOND PAS", flush=True)


def empreinte(prompt):
    return hashlib.md5(str(prompt).encode()).hexdigest()[:12]


def perimees(dossier, prompts, garder=()):
    """06/12 (créateur, Frigo : « les séquences viennent de la première vidéo », « pourquoi des anciennes versions
    existent encore ») : une image déjà dessinée n'est reprise que si elle a été faite pour la MÊME description. Le
    texte de l'épisode a changé → l'ancienne image est effacée et redessinée (leçon dessin-lie-a-son-texte).
    `prompts` = {cle: prompt complet} ; `garder` = fiches héritées des épisodes précédents (jamais redessinées)."""
    f = Path(dossier) / "empreintes.json"
    try: emp = json.loads(f.read_text())
    except Exception: emp = None
    eff = []
    for cle, p in prompts.items():
        img = Path(dossier) / f"{cle}.jpg"
        if cle in garder or not img.exists() or emp is None or cle not in emp: continue
        if emp[cle] != empreinte(p): img.unlink(); eff.append(cle)
    if eff: print(f"  dessins périmés (texte changé), redessinés : {', '.join(eff)}", flush=True)
    return eff


def remplacer_fiche(src, dossier, cle, lot):
    """Copie la fiche de la série dans le dossier de l'épisode. Si une AUTRE fiche s'y trouvait, chaque plan où ce
    perso apparaît est effacé pour être refait (leçon persos-figes). → True si copiée."""
    src, dst = Path(src), Path(dossier) / f"{cle}.jpg"
    if not src.exists() or (dst.exists() and dst.read_bytes() == src.read_bytes()): return False
    if dst.exists():
        refait = [k for k, i in (lot.get("images") or {}).items() if cle in (i.get("refs") or []) and (Path(dossier) / f"{k}.jpg").exists()]
        for k in refait: (Path(dossier) / f"{k}.jpg").unlink()
        if refait: print(f"  {cle} changée → {len(refait)} plan(s) refait(s) : {', '.join(refait)}", flush=True)
    shutil.copy(src, dst)
    return True


def noter_empreintes(dossier, prompts):
    f = Path(dossier) / "empreintes.json"
    try: emp = json.loads(f.read_text())
    except Exception: emp = {}
    for cle, p in prompts.items():
        if (Path(dossier) / f"{cle}.jpg").exists(): emp.setdefault(cle, empreinte(p))
    f.write_text(json.dumps(emp, indent=1))


def prompts_du_lot(d):
    if d.get("modele") == "klein":
        return {cle: ", ".join(x for x in (i["p"], d.get("style", "")) if x) + "|" + ",".join(i.get("refs", []))
                for cle, i in d["images"].items()}
    return {cle: i["p"] for cle, i in d["images"].items()}


def lot(fichier, dossier):
    """Lot JSON : {"style": …, "perso": …, "images": {cle: {"p": …, "perso": bool?, "graine": n?}}}."""
    d = json.loads(Path(fichier).read_text())
    Path(dossier).mkdir(parents=True, exist_ok=True)
    tous = prompts_du_lot(d)
    perimees(dossier, tous, garder=set(d.get("fiches_de") or {}))
    try: return _lot(d, dossier)
    finally: noter_empreintes(dossier, tous)


def _lot(d, dossier):
    if d.get("modele") == "klein":         # images verticales, personnages repris des fiches (« refs »)
        # 06/12 (leçon persos-figes) : les fiches d'abord, puis les plans ; un plan dessiné avec une ancienne fiche
        # (le perso a changé de peau ou de tenue) est redessiné avec la nouvelle.
        fe = Path(dossier) / "empreintes.json"
        for cle, i in sorted(d["images"].items(), key=lambda x: not x[0].startswith("fiche_")):
            p = ", ".join(x for x in (i["p"], d.get("style", "")) if x)
            refs = [Path(dossier) / f"{r}.jpg" for r in i.get("refs", [])]
            sig = hashlib.md5(b"".join(r.read_bytes() for r in refs if r.exists())).hexdigest()[:12] if refs else ""
            try: emp = json.loads(fe.read_text())
            except Exception: emp = {}
            img = Path(dossier) / f"{cle}.jpg"
            if img.exists() and sig and emp.get(f"refs:{cle}") not in (None, sig):
                img.unlink(); print(f"  {cle} : fiche d'un perso changée → plan redessiné", flush=True)
            t = time.time()
            f = dessiner_ref(p, Path(dossier) / f"{cle}.jpg", [r for r in refs if r.exists()], *(i.get("taille") or d.get("taille") or (768, 1344)),
                             graine=i.get("graine", int(hashlib.md5(cle.encode()).hexdigest()[:6], 16)))
            print(f"{cle} : {'ok' if f else 'ÉCHEC'} ({time.time() - t:.1f} s, {len(refs)} réf.)", flush=True)
            if f and sig:
                try: emp = json.loads(fe.read_text())
                except Exception: emp = {}
                emp[f"refs:{cle}"] = sig; fe.write_text(json.dumps(emp, indent=1))
        return
    for cle, i in d["images"].items():
        perso = i.get("perso", cle.startswith(("voleur", "gardien", "perso")))
        p = ", ".join(x for x in (i["p"], d.get("perso", "") if perso else "", d.get("style", "")) if x)
        t = time.time()
        f = dessiner(p, Path(dossier) / f"{cle}.jpg", i.get("graine", int(hashlib.md5(cle.encode()).hexdigest()[:6], 16)))
        print(f"{cle} : {'ok' if f else 'ÉCHEC'} ({time.time() - t:.1f} s)", flush=True)


if __name__ == "__main__":
    lot(sys.argv[1], sys.argv[2])
