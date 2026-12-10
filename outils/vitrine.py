"""Vidéo vitrine (08/12, créateur : « montre-moi tout ce qu'il sait faire en montage ») : le bot réécrit un sujet avec
recherche d'articles et de clips, voix, bruitages, transitions et tous les outils du moteur, ~60 s, JAMAIS publiée
(statut « essai »), puis l'envoie dans l'appli (Essais à regarder).  Usage : python outils/vitrine.py <id_source>"""
import json, os, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["SQUABOT_VITRINE"] = "1"
from squabot import config, controle, fabrique, redacteur, public
sortie = Path("sortie"); sortie.mkdir(exist_ok=True)
_base, _nom = config.RACINE / "data" / "videos", sys.argv[1].strip("/")
src = _base / _nom if (_base / _nom).is_dir() else next(_base.glob(_nom + "*"))      # le dossier exact d'abord (pas « …-vitrine »)
# 10/12 : un essai déjà écrit (par le relais, « tel_quel ») est fabriqué comme il est : la réécriture par les IA gratuites
# dérivait (autre sujet, aucun plan motion) et l'essai ne montrait rien de ce que le moteur sait faire.
_v = json.loads((src / "video.json").read_text())
vid = src.name if _v.get("tel_quel") and _v.get("statut") == "essai" else redacteur.refaire(src.name, "vitrine")
d = config.RACINE / "data" / "videos" / vid
fabrique.fabriquer(d)
v = json.loads((d / "video.json").read_text())
assert v.get("statut") == "essai", f"statut inattendu {v.get('statut')} : jamais publier la vitrine"
c = controle.controler(v, str(d / "video.mp4"), ia=False)
print(f"::notice title=vitrine {vid}::durée {c['mesures'].get('duree')} s, note {c['note']}")
public.essai(d / "video.mp4", "VITRINE — " + (v.get("titre") or vid), v.get("compte", ""), f"note {c['note']}")
for f in ("planche.jpg", "video.mp4"):
    if (d / f).exists(): shutil.copy(d / f, sortie / f"vitrine_{f}")
