"""15/12, mission C2 v2 : plan-signature Blender (titre 3D en verre rouge LE BALLON) rendu sur 20 machines GitHub en parallèle.
L'atelier `essai-blender.yml` se lance à la main : un travail choisit l'image de rendu GHCR (Blender épinglé par digest),
20 travaux rendent chacun une image sur 20 (plein format, ou moitié agrandie par Real-ESRGAN), un dernier assemble le MP4
(lueur, vignette, grain) et publie vidéo, image clé et mesures. Dépôt public : aucun secret."""
import ast
import importlib.util
from pathlib import Path

import yaml

RACINE = Path(__file__).resolve().parent.parent
ATELIER = RACINE / ".github" / "workflows" / "essai-blender.yml"
SCRIPT = RACINE / "habillage" / "blender" / "plan_signature.py"
AGRANDIR = RACINE / "habillage" / "blender" / "agrandir_images.py"
SUJET = RACINE / "habillage" / "blender" / "sujet-essai.png"


def _atelier():
    return yaml.safe_load(ATELIER.read_text())


def test_atelier_blender_repartition_20_machines():
    w = _atelier()
    on = w.get("on", w.get(True))
    entrees = on["workflow_dispatch"]["inputs"]
    assert {"images", "echantillons", "mode", "voies"} <= set(entrees)
    assert set(entrees["mode"]["options"]) == {"plein", "demi"}
    texte = ATELIER.read_text()
    assert "ghcr.io/84dr55wgm2-eng/squabot-usine-c1b-" in texte and "digest('render')" in texte  # image GHCR
    assert "@sha256:" in texte                                       # épinglée par digest
    rendu = w["jobs"]["rendu"]
    assert rendu["needs"] == "plan" and "container" in rendu
    assert rendu["strategy"].get("fail-fast") is False and rendu["strategy"]["max-parallel"] >= 20
    assert "--debut" in texte and "--pas" in texte                   # chaque machine prend une image sur N
    assert "dl.polyhaven.org" in texte and "md5" in texte             # HDRI CC0 vérifié
    assert "agrandir_images.py" in texte                              # mode demi : Real-ESRGAN du moteur
    fin = w["jobs"]["assemblage"]
    assert fin["needs"] == ["plan", "rendu"] and "always()" in str(fin["if"])
    assert "gblur" in texte and "noise=" in texte and "vignette" in texte  # lueur, grain, vignette au montage
    envoi = [s for s in fin["steps"] if "archive-chiffree" in str(s.get("uses", ""))]
    assert envoi and all(k in str(envoi[0]["with"]["path"]) for k in ("mp4", "png", "mesures"))
    assert "secrets." not in texte.replace("secrets.SQUABOT_CLE", "")   # dépôt public : rien de privé (sauf la clé qui scelle les archives)
    spec = importlib.util.spec_from_file_location("lancer", RACINE / "outils" / "lancer.py")
    l = importlib.util.module_from_spec(spec); spec.loader.exec_module(l)
    assert l.verifier("essai-blender.yml") == [] and l.verifier("essai-blender.yml", {"images": "12", "mode": "demi"}) == []


def test_script_blender_verre_reparti():
    arbre = ast.parse(SCRIPT.read_text())
    noms = {n.id for n in ast.walk(arbre) if isinstance(n, ast.Name)} | {
        n.attr for n in ast.walk(arbre) if isinstance(n, ast.Attribute)}
    texte = SCRIPT.read_text()
    assert "OPENIMAGEDENOISE" in texte and '"CPU"' in texte and "dof" in noms and "extrude" in noms
    for opt in ("--moteur", "--fond", "--sujet", "--hdri", "--debut", "--pas", "--echelle", "--matiere"):
        assert opt in texte, opt
    assert "space_character" in noms                    # lettres espacées (défaut v1 : lettres collées)
    assert "clamp_overlap" in texte                      # biseau en maillage borné : plus d'écharde aux angles aigus
    assert "Transmission Weight" in texte and "ShaderNodeTexEnvironment" in texte
    ast.parse(AGRANDIR.read_text())


def test_sujet_essai_detoure():
    from PIL import Image
    im = Image.open(SUJET)
    assert im.mode == "RGBA" and min(im.size) >= 500
    a = im.getchannel("A")
    assert a.getextrema() == (0, 255)                    # vrai détourage : du transparent et de l'opaque
