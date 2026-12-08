"""Prépare les entrées du clonage de NOS voix (08/12, créateur : « cloner la voix qu'on a créée ») : pour chaque chaîne,
la dernière voix Gemini publiée → ses ~12 premières secondes + leur texte exact (mots minutés).
  python outils/clone_entrees.py <dossier_donnees> <sortie>"""
import json, pathlib, subprocess, sys

d, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
TEST = {"story2fou": "Mais attends, regarde bien ce qui se passe à la dernière seconde, parce que personne ne l'avait vu venir.",
        "wtfclub": "Ce chat a décidé que le frigo lui appartenait, et franchement, personne n'ose lui dire non.",
        "glitch2fou": "Ce bug a cassé le jeu entier pendant trois jours, et les joueurs en ont profité comme jamais.",
        "frigodrama": "Le citron se croyait le roi du frigo, jusqu'à ce que la moutarde ouvre la porte."}
for cid, test in TEST.items():
    for v in sorted((d / "data/videos").glob("*/video.json"), reverse=True):
        try: j = json.loads(v.read_text()); m = json.loads((v.parent / "mots.json").read_text())
        except Exception: continue
        if j.get("compte") != cid or m.get("voix") != "gemini" or not (v.parent / "voix.ogg").exists(): continue
        mots = [w for w in m["mots"] if w["e"] <= 12.5]
        if len(mots) < 8: continue
        fin = mots[-1]["e"]
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(v.parent / "voix.ogg"), "-t", f"{fin:.2f}",
                        "-ac", "1", "-ar", "24000", str(out / f"{cid}.wav")], check=True)
        (out / f"{cid}.txt").write_text(" ".join(w["w"] for w in mots))
        (out / f"{cid}.test.txt").write_text(test)
        print(cid, v.parent.name, f"{fin:.1f} s"); break
