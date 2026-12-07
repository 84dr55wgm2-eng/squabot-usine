"""Relais Kaggle des dessins (05/12, créateur : « pourquoi Kaggle n'est pas utilisé alors qu'on est bloqué sur
Cloudflare ? » → leçon « service-bloque-relais »). Quand le quota Cloudflare est épuisé, les plans manquants des
épisodes en « dessins » sont dessinés sur le GPU gratuit de Kaggle, même modèle (FLUX.2 [klein] 4B), mêmes fiches.

    python -m squabot.dessin_kaggle preparer <dossier>      → noyau + entrées (tous les épisodes en « dessins »)
    python -m squabot.dessin_kaggle ranger <sortie Kaggle>  → images dans data/dessins/<vidéo>/

Ensuite la tournée drama retrouve les images déjà faites et passe l'épisode « à fabriquer »."""
import base64, hashlib, io, json, shutil, sys
from pathlib import Path
from . import config

UTILISATEUR = "squajv"
NOYAU = "squabot-dessins"


def a_dessiner():
    """[(vid, lot)] : épisodes drama en « dessins » avec au moins une image manquante."""
    out = []
    for f in sorted((config.RACINE / "data" / "videos").glob("*/video.json")):
        try: v = json.loads(f.read_text())
        except Exception: continue
        lotf = config.RACINE / "lots" / f"{v.get('id')}.json"
        if v.get("statut") != "dessins" or not lotf.exists(): continue
        lot = json.loads(lotf.read_text())
        d = config.RACINE / "data" / "dessins" / v["id"]
        if any(not (d / f"{k}.jpg").exists() for k in lot["images"]): out.append((v["id"], lot))
    return out


def _b64(chemin):
    from PIL import Image
    im = Image.open(chemin).convert("RGB"); im.thumbnail((508, 508))
    b = io.BytesIO(); im.save(b, "JPEG", quality=92); return base64.b64encode(b.getvalue()).decode()


def travaux():
    t = []
    for vid, lot in a_dessiner():
        d = config.RACINE / "data" / "dessins" / vid; d.mkdir(parents=True, exist_ok=True)
        # 06/12 (leçon persos-figes) : fiches prises dans la bible au moment d'envoyer ; un épisode qui attend la nouvelle
        # fiche d'un perso (dessinée par l'épisode d'avant) ne part pas sur Kaggle avec l'ancienne
        try:
            from . import drama
            v = json.loads((config.RACINE / "data" / "videos" / vid / "video.json").read_text())
            if drama.bible(v.get("compte")):
                drama.fiches_a_jour(v["compte"], vid, lot)
                if lot.pop("_attend", None): continue
        except Exception as e: print(f"  {vid} : fiches non vérifiées ({e})", flush=True)
        if any(not (config.RACINE / src).exists() and not (d / f"{cle}.jpg").exists()
               for cle, src in (lot.get("fiches_de") or {}).items()): continue   # 06/12 : attend les fiches de l'épisode précédent
        for cle, src in (lot.get("fiches_de") or {}).items():          # fiches de la bible : mêmes persos
            s = config.RACINE / src
            from . import dessin
            dessin.remplacer_fiche(s, d, cle, lot)
        fe = d / "empreintes.json"
        try: emp = json.loads(fe.read_text())
        except Exception: emp = {}
        for cle, i in sorted(lot["images"].items(), key=lambda x: not x[0].startswith("fiche_")):
            if (d / f"{cle}.jpg").exists(): continue
            # empreinte des fiches de référence notée à l'envoi : si la fiche change ensuite, le plan sera refait
            rf = [d / f"{r}.jpg" for r in i.get("refs", [])]
            if rf and all(r.exists() for r in rf):
                emp[f"refs:{cle}"] = hashlib.md5(b"".join(r.read_bytes() for r in rf)).hexdigest()[:12]
            elif rf: emp.pop(f"refs:{cle}", None)
            refs = [{"cle": r, "b64": _b64(d / f"{r}.jpg")} if (d / f"{r}.jpg").exists() else {"cle": r} for r in i.get("refs", [])]
            w, h = i.get("taille") or lot.get("taille") or (768, 1344)
            t.append({"vid": vid, "cle": cle, "prompt": ", ".join(x for x in (i["p"], lot.get("style", "")) if x), "refs": refs,
                      "w": int(w) // 16 * 16, "h": int(h) // 16 * 16,
                      "graine": i.get("graine", int(hashlib.md5(cle.encode()).hexdigest()[:6], 16))})
        if emp: fe.write_text(json.dumps(emp, indent=1))
    return t


def preparer(dossier):
    dossier = Path(dossier); k = dossier / "k"; e = dossier / "entrees"
    k.mkdir(parents=True, exist_ok=True); e.mkdir(parents=True, exist_ok=True)
    tr = travaux()
    if not tr: print("rien à dessiner"); return 0
    (e / "travaux.json").write_text(json.dumps(tr))
    (e / "dataset-metadata.json").write_text(json.dumps({"title": f"{NOYAU}-entrees", "id": f"{UTILISATEUR}/{NOYAU}-entrees",
                                                         "licenses": [{"name": "other"}]}))
    (k / "kernel-metadata.json").write_text(json.dumps({
        "id": f"{UTILISATEUR}/{NOYAU}", "title": NOYAU, "code_file": "dessins.py", "language": "python",
        "kernel_type": "script", "is_private": True, "enable_gpu": True, "enable_internet": True,
        "dataset_sources": [f"{UTILISATEUR}/{NOYAU}-entrees"], "competition_sources": [], "kernel_sources": []}))
    shutil.copy(Path(__file__).resolve().parent.parent / "kaggle" / "dessins" / "dessins.py", k / "dessins.py")
    vids = sorted({x["vid"] for x in tr})
    print(f"{len(tr)} image(s) à dessiner sur Kaggle : {', '.join(vids)}")
    return len(tr)


def ranger(sortie):
    n = 0
    for f in Path(sortie).glob("*/*.jpg"):
        d = config.RACINE / "data" / "dessins" / f.parent.name
        if not (config.RACINE / "data" / "videos" / f.parent.name).exists(): continue
        d.mkdir(parents=True, exist_ok=True)
        # 06/12 (leçon dessin-lie-a-son-texte) : une image d'une ancienne version du texte est remplacée, pas gardée
        from . import dessin
        try: lot = json.loads((config.RACINE / "lots" / f"{f.parent.name}.json").read_text())
        except Exception: lot = None
        if lot: dessin.perimees(d, dessin.prompts_du_lot(lot), garder=set(lot.get("fiches_de") or {}))
        if not (d / f.name).exists(): shutil.copy(f, d / f.name); n += 1
        if lot: dessin.noter_empreintes(d, {k: v for k, v in dessin.prompts_du_lot(lot).items() if k == f.stem})
    r = Path(sortie) / "rapport.json"
    if r.exists():
        rap = json.loads(r.read_text())
        rates = [k for k, x in rap.get("images", {}).items() if (x.get("essais") or ["?"])[-1] != "ok"]
        print(f"Kaggle ({rap.get('gpu')}, {rap.get('dtype')}, {rap.get('duree_s')} s) : {n} image(s) rangée(s)"
              + (f", ratées : {', '.join(rates)}" if rates else ""))
        if n:
            from .conso import noter; noter("image:kaggle", n=n)
    return n


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["preparer"] and len(a) == 2: sys.exit(0 if preparer(a[1]) else 3)
    elif a[:1] == ["ranger"] and len(a) == 2: ranger(a[1])
    else: print(__doc__); sys.exit(2)
