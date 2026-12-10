"""Motion design 3D vertical (10/12, créateur : « des effets dans l'ère du temps : relief, formes, liquide, verre… pas du
PowerPoint de 2018 »).

Vraies scènes three.js (matières physiques : verre qui réfracte, reflets de studio, profondeur, caméra qui bouge),
rendues image par image par HyperFrames, en 1080×1920, aux couleurs de la chaîne. Tout est local (three, GSAP, police) :
aucune dépendance réseau au rendu.

    {"motion": {"modele": "verre", "texte": "54 BUTS", "fort": "54", "sous_texte": "en une saison"}}
    {"motion": {"modele": "score3d", "gauche": "PSG", "droite": "OM", "score_gauche": 3, "score_droite": 1, "titre": "LIGUE 1"}}
    {"motion": {"modele": "podium3d", "valeurs": [["Mbappé", 44], ["Haaland", 38], ["Kane", 36]], "titre": "BUTS EN 2026"}}
    {"motion": {"modele": "liquide", "valeur": 87, "unite": "%", "texte": "de possession"}}

Inspiré des blocs glass-hero et extruded-logo du catalogue HyperFrames (Apache-2.0), réécrits pour le vertical."""
import json, shutil, subprocess
from pathlib import Path

MODELES = ("verre", "score3d", "podium3d", "liquide")

GABARITS = Path(__file__).resolve().parent.parent / "habillage" / "motion3d"      # page.html (socle commun) + une scène .js par modèle


def manque(m):
    """Ce qui manque au plan pour être montrable ('' si complet)."""
    m = m or {}; nom = m.get("modele")
    def nombre(x):
        try: float(x); return True
        except (TypeError, ValueError): return False
    if nom == "verre": return "" if str(m.get("texte") or "").strip() else "verre sans « texte »"
    if nom == "score3d":
        ok = str(m.get("gauche") or "").strip() and str(m.get("droite") or "").strip() and nombre(m.get("score_gauche")) and nombre(m.get("score_droite"))
        return "" if ok else "score3d sans « gauche », « droite », « score_gauche », « score_droite »"
    if nom == "podium3d":
        v = m.get("valeurs")
        ok = isinstance(v, list) and len(v) >= 2 and all(isinstance(x, (list, tuple)) and len(x) == 2 and str(x[0]).strip() and nombre(x[1]) for x in v)
        return "" if ok else "podium3d sans « valeurs » [[nom, nombre], …] (2 à 5)"
    if nom == "liquide": return "" if nombre(m.get("valeur")) else "liquide sans « valeur » chiffrée"
    return ""


def _lignes(texte, maxi=11):
    """Coupe un titre en lignes courtes (le vertical veut des mots énormes empilés, pas une ligne minuscule)."""
    if "\n" in texte: return texte
    lignes, cur = [], ""
    for mot in str(texte).split():
        if cur and len(cur) + 1 + len(mot) > maxi: lignes.append(cur); cur = mot
        else: cur = (cur + " " + mot).strip()
    if cur: lignes.append(cur)
    return "\n".join(lignes[:4])


def page(m, duree, couleur="#ff375f", fond="#0b0b10"):
    p = {k: v for k, v in m.items() if k != "modele"}
    if m["modele"] == "verre": p["texte"] = _lignes(str(p.get("texte") or ""))
    return ((GABARITS / "page.html").read_text().replace("__SCENE__", (GABARITS / f"{m['modele']}.js").read_text()).replace("__PARAMS__", json.dumps(p, ensure_ascii=False).replace("</", "<\\/"))
            .replace("__ACCENT__", couleur).replace("__FOND__", fond).replace("__DUREE__", f"{float(duree):.2f}"))


def rendre(m, duree, sortie, couleur="#ff375f", fond="#0b0b10"):
    """Rend le plan 3D en mp4 vertical. → chemin, ou None (le plan retombe alors sur son clip)."""
    from .habillage_html import outil, ICI
    outils = outil()
    if outils is None or (m or {}).get("modele") not in MODELES: return None
    if manque(m):
        print("  plan 3D incomplet, non rendu :", manque(m), flush=True); return None
    nm = outils / "node_modules"
    if not (nm / "three/build/three.module.js").exists():
        print("  plan 3D : three.js absent de l'habillage", flush=True); return None
    projet = Path(sortie).resolve().parent / f"motion3d_{Path(sortie).stem}"; shutil.rmtree(projet, ignore_errors=True); projet.mkdir(parents=True)
    shutil.copy(nm / "gsap/dist/gsap.min.js", projet / "gsap.min.js")
    for f in ("three.module.js", "three.core.js"): shutil.copy(nm / "three/build" / f, projet / f)
    police = next(iter(sorted((ICI / "polices").glob("InterDisplay-Black.otf"))), None) or next(iter(sorted((ICI / "polices").glob("*.ttf"))))
    shutil.copy(police, projet / "police.otf")
    (projet / "index.html").write_text(page(m, duree, couleur, fond))
    try:
        r = subprocess.run([str(nm / ".bin/hyperframes"), "render", str(projet), "-o", str(Path(sortie).resolve()), "-f", "30", "--quiet"],
                           capture_output=True, text=True, cwd=outils, timeout=900)
    except subprocess.TimeoutExpired:
        print("  plan 3D trop long à rendre : abandonné, le plan garde son clip", flush=True); return None
    if r.returncode != 0 or not Path(sortie).exists():
        print("  plan 3D non rendu :", ((r.stdout or "") + (r.stderr or ""))[-300:], flush=True); return None
    return Path(sortie)
