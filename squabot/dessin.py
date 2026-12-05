"""Dessins générés gratuitement par Cloudflare Workers AI (FLUX.1-schnell, 10 000 crédits offerts par jour).
Clés : CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID (secrets GitHub).

    python -m squabot dessin <lot.json> <dossier>     # un dessin par entrée du lot (voir docs/consignes-claude.md)
"""
import base64, hashlib, json, os, sys, time, urllib.error, urllib.request
from pathlib import Path

MODELE = "@cf/black-forest-labs/flux-1-schnell"
# FLUX.2 [klein] 9B ≈ 340 crédits par image 768×1344 (mesuré le 02/12) : ~29 images par jour, quota partagé par toutes les chaînes.
# FLUX.2 [klein] : accepte jusqu'à 4 images de référence (input_image_0..3, < 512 px) → même personnage d'un plan à l'autre
KLEIN = ["@cf/black-forest-labs/flux-2-klein-9b", "@cf/black-forest-labs/flux-2-klein-4b"]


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
        print("  dessin : quota Cloudflare du jour épuisé (10 000 neurones ; le 05/12 il est resté épuisé de 00:01 à 13:10 UTC alors que Squabot n'avait réussi aucun appel : consommé hors Squabot ou bloqué côté compte) : arrêt des dessins", flush=True)
        from .conso import noter; noter("image:cloudflare", refus=True, jour=True)
    return None


def dessiner_ref(prompt, sortie, refs=(), largeur=768, hauteur=1344, graine=1):
    """Image FLUX.2 [klein] (verticale), avec jusqu'à 4 images de référence. Repli sur FLUX.1 sans référence."""
    sortie = Path(sortie)
    if sortie.exists(): return str(sortie)
    if PLEIN: return None
    compte, jeton = _cles()
    if not (compte and jeton): print("  dessin : secrets Cloudflare absents", flush=True); return None
    fichiers = {f"input_image_{i}": _petite(r) for i, r in enumerate(list(refs)[:4])}
    for modele in KLEIN:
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
                from .conso import noter; noter("image:cloudflare")
                return str(sortie)
            except urllib.error.HTTPError as e:
                msg = e.read().decode(errors='replace')[:300]
                print(f"  {modele} : HTTP {e.code} {msg}", flush=True)
                if e.code == 429 and "daily free allocation" in msg: return _plein()     # quota du jour épuisé : inutile d'insister
                if e.code in (400, 401, 403, 404): break
                time.sleep(10 * (k + 1))
            except Exception as e:
                print(f"  {modele} :", e, flush=True); time.sleep(10 * (k + 1))
    print("  repli FLUX.1 sans référence", flush=True)
    return dessiner(prompt, sortie, graine)


def dessiner(prompt, sortie, graine=1, etapes=8):
    """Une image (1024×1024, JPEG). Renvoie le chemin, ou None si refusé / quota atteint."""
    sortie = Path(sortie)
    if sortie.exists(): return str(sortie)
    if PLEIN: return None
    compte, jeton = (os.environ.get("CLOUDFLARE_ACCOUNT_ID") or "").strip(), (os.environ.get("CLOUDFLARE_API_TOKEN") or "").strip()
    import re
    m = re.search(r"Bearer\s+([A-Za-z0-9_.\-]+)", jeton)       # secret collé avec la ligne d'exemple « curl … Bearer <jeton> »
    if m: jeton = m.group(1)
    if not (compte and jeton):
        manque = [n for n, v in (("CLOUDFLARE_ACCOUNT_ID", compte), ("CLOUDFLARE_API_TOKEN", jeton)) if not v]
        print("  dessin : secret(s) GitHub absent(s) ou vide(s) :", ", ".join(manque), flush=True); return None
    corps = json.dumps({"prompt": prompt[:2048], "steps": etapes}).encode()   # ce modèle refuse le paramètre « seed »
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


def lot(fichier, dossier):
    """Lot JSON : {"style": …, "perso": …, "images": {cle: {"p": …, "perso": bool?, "graine": n?}}}."""
    d = json.loads(Path(fichier).read_text())
    if d.get("modele") == "klein":         # images verticales, personnages repris des fiches (« refs »)
        for cle, i in d["images"].items():
            p = ", ".join(x for x in (i["p"], d.get("style", "")) if x)
            refs = [Path(dossier) / f"{r}.jpg" for r in i.get("refs", [])]
            t = time.time()
            f = dessiner_ref(p, Path(dossier) / f"{cle}.jpg", [r for r in refs if r.exists()], *(i.get("taille") or d.get("taille") or (768, 1344)),
                             graine=i.get("graine", int(hashlib.md5(cle.encode()).hexdigest()[:6], 16)))
            print(f"{cle} : {'ok' if f else 'ÉCHEC'} ({time.time() - t:.1f} s, {len(refs)} réf.)", flush=True)
        return
    for cle, i in d["images"].items():
        perso = i.get("perso", cle.startswith(("voleur", "gardien", "perso")))
        p = ", ".join(x for x in (i["p"], d.get("perso", "") if perso else "", d.get("style", "")) if x)
        t = time.time()
        f = dessiner(p, Path(dossier) / f"{cle}.jpg", i.get("graine", int(hashlib.md5(cle.encode()).hexdigest()[:6], 16)))
        print(f"{cle} : {'ok' if f else 'ÉCHEC'} ({time.time() - t:.1f} s)", flush=True)


if __name__ == "__main__":
    lot(sys.argv[1], sys.argv[2])
