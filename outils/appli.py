"""Données de l'appli Squabot (artifact « Squabot », base etat/courant).

    SQUABOT_DONNEES=../squabot python outils/appli.py SORTIE

Écrit SORTIE/doc.json (le document à envoyer dans la base de l'appli) et SORTIE/a_televerser.json (miniatures et
avatars pas encore envoyés : {cle: chemin}). Les adresses /_blob/ déjà envoyées sont gardées dans
data/analyse/appli_images.json (dépôt privé) : une image n'est envoyée qu'une fois.
Courbes : vues cumulées par chaîne, un point par jour (14 j), tirées de data/analyse/suivi.json.
"""
import datetime, json, os, sys
from pathlib import Path

RACINE = Path(os.environ.get("SQUABOT_DONNEES", "."))
JOURS = 14


def vignette(src, dst, largeur=270):
    from PIL import Image
    im = Image.open(src).convert("RGB")
    w, h = im.size
    if w > h:                                   # miniature horizontale : on garde le centre en 9:16
        nw = int(h * 9 / 16); im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
    im = im.resize((largeur, int(largeur * 16 / 9)))
    dst.parent.mkdir(parents=True, exist_ok=True); im.save(dst, quality=80, optimize=True)


def series(suivi, chaines):
    """Vues cumulées par chaîne et par jour (dernier relevé de chaque jour, reporté les jours sans relevé)."""
    auj = datetime.date.today()
    jours = [(auj - datetime.timedelta(days=JOURS - 1 - k)).isoformat() for k in range(JOURS)]
    par = {c: [0] * JOURS for c in chaines}
    courbes = {}
    for yid, v in suivi.items():
        h = sorted(v.get("historique") or [])
        if not h: continue
        dernier, k, pts = 0, 0, []
        for j, jour in enumerate(jours):
            while k < len(h) and h[k][0][:10] <= jour: dernier = h[k][1]; k += 1
            pts.append(dernier)
        if v.get("compte") in par:
            par[v["compte"]] = [a + b for a, b in zip(par[v["compte"]], pts)]
        courbes[yid] = pts
    return {"jours": jours, "chaines": par}, courbes


def main(sortie):
    sortie = Path(sortie); sortie.mkdir(parents=True, exist_ok=True)
    etat = json.loads((RACINE / "data/etat.json").read_text())
    suivi_f = RACINE / "data/analyse/suivi.json"
    suivi = json.loads(suivi_f.read_text()) if suivi_f.exists() else {}
    deja_f = RACINE / "data/analyse/appli_images.json"
    deja = json.loads(deja_f.read_text()) if deja_f.exists() else {}
    chaines = [c["id"] for c in etat.get("chaines", [])]
    serie, courbes = series(suivi, chaines)

    videos = {}
    for cle in ("dernieres", "a_venir", "a_poster", "a_traiter"):
        for v in etat.get(cle) or []: videos[v["id"]] = v
    for v in videos.values():
        if v.get("youtube_id") in courbes: v["courbe"] = courbes[v["youtube_id"]]
        if v.get("youtube_id") in suivi: v["vues"] = v.get("vues") or suivi[v["youtube_id"]].get("vues")
        v.pop("miniature", None); v.pop("image", None); v.pop("planche", None)

    a_envoyer = {}
    for vid in videos:
        cle = "mi-" + vid; src = RACINE / "data/videos" / vid / "miniature.jpg"
        if cle not in deja and src.exists():
            dst = sortie / "img" / f"{vid}.jpg"; vignette(src, dst); a_envoyer[cle] = str(dst)
    for c in chaines:
        cle = "av-" + c; src = RACINE / "data/avatars" / f"{c}.jpg"
        if cle not in deja and src.exists():
            dst = sortie / "img" / f"av-{c}.jpg"; vignette(src, dst, 120); a_envoyer[cle] = str(dst)

    garder = ("maj", "publication", "prochaine", "usine", "revenus", "vues", "abonnes", "chaines", "alertes", "sujets",
              "tendances", "capacite")
    e = {k: etat.get(k) for k in garder}
    for cle in ("dernieres", "a_venir", "a_poster", "a_traiter"):
        e[cle] = [videos[v["id"]] for v in etat.get(cle) or []]
    for s in e.get("sujets") or []: s.pop("image", None)
    doc = {"etat": e, "series": serie, "images": {k: v for k, v in deja.items() if k.split("-", 1)[1] in videos or k.startswith("av-")}}
    (sortie / "doc.json").write_text(json.dumps(doc, ensure_ascii=False))
    (sortie / "a_televerser.json").write_text(json.dumps(a_envoyer, ensure_ascii=False, indent=1))
    print(f"doc {len(json.dumps(doc)) // 1024} Ko · {len(videos)} vidéos · {len(a_envoyer)} image(s) à envoyer")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "appli_sortie")
