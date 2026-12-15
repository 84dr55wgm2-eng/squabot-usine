"""15/12, mission C2 (REPARTITION-2) : premier plan-signature Blender rendu sur une machine GitHub sans GPU.
L'atelier `essai-blender.yml` se lance à la main, prend le Blender stable officiel, rend dans les deux moteurs
(Cycles CPU, EEVEE sans promesse), assemble en MP4 et publie vidéo, image clé et mesures. Dépôt public : aucun secret."""
import ast
import importlib.util
from pathlib import Path

import yaml

RACINE = Path(__file__).resolve().parent.parent
ATELIER = RACINE / ".github" / "workflows" / "essai-blender.yml"
SCRIPT = RACINE / "habillage" / "blender" / "plan_signature.py"


def _atelier():
    return yaml.safe_load(ATELIER.read_text())


def test_atelier_blender_structure():
    w = _atelier()
    on = w.get("on", w.get(True))
    assert "workflow_dispatch" in on
    texte = ATELIER.read_text()
    assert "download.blender.org/release" in texte and "linux-x64.tar.xz" in texte and "sha256sum -c" in texte
    rendu = w["jobs"]["rendu"]
    assert sorted(rendu["strategy"]["matrix"]["moteur"]) == ["cycles", "eevee"]
    assert rendu["strategy"].get("fail-fast") is False            # un EEVEE en panne n'arrête pas Cycles
    assert "habillage/blender/plan_signature.py" in texte and "ffmpeg" in texte and "mesures" in texte
    bilan = w["jobs"]["bilan"]
    assert bilan["needs"] == "rendu" and "always()" in str(bilan["if"])
    envoi = [s for s in bilan["steps"] if "upload-artifact" in str(s.get("uses", ""))]
    assert envoi and all(k in str(envoi[0]["with"]["path"]) for k in ("mp4", "png", "mesures"))
    assert "secrets." not in texte                                # dépôt public : rien de privé
    spec = importlib.util.spec_from_file_location("lancer", RACINE / "outils" / "lancer.py")
    l = importlib.util.module_from_spec(spec); spec.loader.exec_module(l)
    assert l.verifier("essai-blender.yml") == [] and l.verifier("essai-blender.yml", {"images": "12"}) == []


def test_script_blender_syntaxe():
    arbre = ast.parse(SCRIPT.read_text())
    noms = {n.id for n in ast.walk(arbre) if isinstance(n, ast.Name)} | {
        n.attr for n in ast.walk(arbre) if isinstance(n, ast.Attribute)}
    texte = SCRIPT.read_text()
    assert "OPENIMAGEDENOISE" in texte and '"CPU"' in texte and "dof" in noms and "extrude" in noms
    assert "--moteur" in texte and "--fond" in texte and "--sujet" in texte and "mesures" in texte
