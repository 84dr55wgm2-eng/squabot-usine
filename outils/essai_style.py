"""12/12 — vidéo TEST d'un chantier, jamais publiée : refait une vidéo déjà écrite (même script, mêmes clips) avec ce
qui est à l'essai, puis la dépose dans le dossier Drive « Essais Squabot » avec sa fiche (data/essais/fiches/<clé>.yaml
du dépôt privé : nom, source, texte).  Usage : python outils/essai_style.py <clé>"""
import json, os, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["SQUABOT_VITRINE"] = "1"           # jamais de créneau, jamais publiée
os.environ["SQUABOT_ESSAI_STYLE"] = "1"       # identités de chaîne à l'essai
from squabot import config, controle, essais, fabrique, public

cle = sys.argv[1]
fi = essais.fiche(cle)
base = config.RACINE / "data" / "videos"
src = base / fi["source"]
v = json.loads((src / "video.json").read_text())
GARDE = ("titre", "script", "description", "tags", "mots_cles", "prononciation", "plans", "compte", "theme", "format", "niveau",
         "verite", "sources", "forme", "appel", "miniature")
vid = f"essai-{cle}"
d = base / vid
if d.exists(): shutil.rmtree(d)
d.mkdir(parents=True)
e = {k: v[k] for k in GARDE if k in v}
e.update(id=vid, statut="essai", tel_quel=True, redige_par=v.get("redige_par", ""), titre="ESSAI — " + v.get("titre", ""))
(d / "video.json").write_text(json.dumps(e, ensure_ascii=False, indent=1))
fabrique.fabriquer(d)
v2 = json.loads((d / "video.json").read_text())
assert v2.get("statut") == "essai", "un essai ne doit jamais changer de statut"
c = controle.controler(v2, str(d / "video.mp4"), ia=False)
n = essais.deposer(d / "video.mp4", cle, fi["texte"], fi["nom"],
                   plus=f"Durée : {c['mesures'].get('duree')} s. Vidéo d'origine (pour comparer) : « {v.get('titre', '')} ».")
public.essai(d / "video.mp4", "ESSAI " + cle, v2.get("compte", ""), f"essai n° {n}")      # aperçu dans le dépôt privé (relecture)
print(f"::notice title=essai::essai n° {n} déposé dans le Drive ({c['mesures'].get('duree')} s)")
sortie = Path("sortie"); sortie.mkdir(exist_ok=True)
for f in ("planche.jpg",):
    if (d / f).exists(): shutil.copy(d / f, sortie / f"essai_{f}")
for f in ("fond.mp4", "mix.wav", "mix.wav.brut.wav", "voix.wav", "cache", "habillage"):      # le dépôt privé garde le léger
    p = d / f
    if p.is_dir(): shutil.rmtree(p, ignore_errors=True)
    elif p.exists(): p.unlink()
