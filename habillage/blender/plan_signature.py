"""Plan-signature Blender (mission C2, 15/12) : titre 3D extrudé, biseauté, métal brillant (ou verre), éclairage studio
3 points + balayage de lumière, léger flou de profondeur, mouvement de caméra, texture d'arrière-plan. Vertical
1080x1920, 30 i/s. Si un sujet détouré (PNG avec transparence) est donné, il passe DEVANT le titre (titre derrière).

    blender -b --factory-startup -P habillage/blender/plan_signature.py -- --moteur cycles --sortie DOSSIER \
        --fond IMAGE [--sujet PNG] [--images 90] [--echantillons 32] [--texte "HORS\\nNORME"] [--police TTF] [--matiere metal]

Écrit DOSSIER/<moteur>_0001.png ... et DOSSIER/mesures-<moteur>.json (temps par image, total, moteur, réussite).
Cycles tourne en CPU (OpenImageDenoise) ; EEVEE est seulement ESSAYÉ (sans GPU, aucune promesse)."""
import argparse
import json
import math
import os
import platform
import sys
import time
import traceback

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser(prog="plan_signature")
ap.add_argument("--moteur", choices=["cycles", "eevee"], default="cycles")
ap.add_argument("--sortie", required=True)
ap.add_argument("--fond", required=True)
ap.add_argument("--sujet", default="")
ap.add_argument("--images", type=int, default=90)
ap.add_argument("--echantillons", type=int, default=32)
ap.add_argument("--texte", default="HORS\\nNORME")
ap.add_argument("--police", default="")
ap.add_argument("--matiere", choices=["metal", "verre"], default="metal")
ap.add_argument("--largeur", type=int, default=1080)
ap.add_argument("--hauteur", type=int, default=1920)
A = ap.parse_args(argv)
os.makedirs(A.sortie, exist_ok=True)
MESURES = os.path.join(A.sortie, f"mesures-{A.moteur}.json")
mesures = {"moteur": A.moteur, "blender": bpy.app.version_string, "images": A.images, "echantillons": A.echantillons,
           "resolution": f"{A.largeur}x{A.hauteur}", "fps": 30, "coeurs": os.cpu_count(), "machine": platform.machine(),
           "reussite": False, "temps_par_image_s": [], "erreur": ""}

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
R = math.radians


def lier(o):
    sc.collection.objects.link(o)
    return o


def cle(o, chemin, images_valeurs):
    for f, v in images_valeurs:
        setattr(o, chemin, v)
        o.keyframe_insert(data_path=chemin, frame=f)


def viser(o, cible):
    c = o.constraints.new("TRACK_TO")
    c.target, c.track_axis, c.up_axis = cible, "TRACK_NEGATIVE_Z", "UP_Y"


# --- Matières ---------------------------------------------------------------------------------------------------
def matiere_titre():
    m = bpy.data.materials.new("titre")
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    if A.matiere == "metal":                     # or poli : métal pur, reflets nets
        b.inputs["Base Color"].default_value = (1.0, 0.72, 0.30, 1)
        b.inputs["Metallic"].default_value = 1.0
        b.inputs["Roughness"].default_value = 0.13
    else:                                        # verre teinté
        b.inputs["Base Color"].default_value = (0.75, 0.9, 1.0, 1)
        b.inputs["Roughness"].default_value = 0.03
        b.inputs["IOR"].default_value = 1.45
        b.inputs["Transmission Weight"].default_value = 1.0
    return m


def plan_image(nom, chemin, largeur, loc, force, alpha):
    """Plan face caméra (-Y) portant une image en émission (non éclairée), transparente si alpha."""
    img = bpy.data.images.load(os.path.abspath(chemin))
    w, h = img.size
    bpy.ops.mesh.primitive_plane_add(size=1, location=loc, rotation=(R(90), 0, 0))
    o = bpy.context.object
    o.name = nom
    o.scale = (largeur, largeur * h / w, 1)
    m = bpy.data.materials.new(nom)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.remove(nt.nodes["Principled BSDF"])
    tex = nt.nodes.new("ShaderNodeTexImage"); tex.image = img; tex.extension = "EXTEND"
    em = nt.nodes.new("ShaderNodeEmission"); em.inputs["Strength"].default_value = force
    nt.links.new(tex.outputs["Color"], em.inputs["Color"])
    sortie = nt.nodes["Material Output"]
    if alpha:
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        mx = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(tex.outputs["Alpha"], mx.inputs["Fac"])
        nt.links.new(tr.outputs[0], mx.inputs[1]); nt.links.new(em.outputs[0], mx.inputs[2])
        nt.links.new(mx.outputs[0], sortie.inputs["Surface"])
        if hasattr(m, "surface_render_method"):
            m.surface_render_method = "BLENDED"
        elif hasattr(m, "blend_method"):
            m.blend_method = "BLEND"
    else:
        nt.links.new(em.outputs[0], sortie.inputs["Surface"])
    if hasattr(m, "cycles") and hasattr(m.cycles, "emission_sampling"):
        m.cycles.emission_sampling = "NONE"      # l'image n'est pas une lampe : moins de bruit
    o.data.materials.append(m)
    o.visible_shadow = False
    return o


# --- Scène ------------------------------------------------------------------------------------------------------
cible = lier(bpy.data.objects.new("cible", None))

cu = bpy.data.curves.new("titre", "FONT")
cu.body = A.texte.replace("\\n", "\n")
if A.police and os.path.exists(A.police):
    cu.font = bpy.data.fonts.load(os.path.abspath(A.police))
cu.align_x, cu.align_y = "CENTER", "CENTER"
cu.size, cu.space_line = 1.0, 0.82
cu.extrude, cu.bevel_depth, cu.bevel_resolution, cu.resolution_u = 0.16, 0.03, 4, 16
titre = lier(bpy.data.objects.new("titre", cu))
titre.data.materials.append(matiere_titre())
titre.rotation_euler = (R(90), 0, 0)
bpy.context.view_layer.update()
k = 4.2 / max(titre.dimensions.x, 1e-3)            # 4,2 unités de large, quelle que soit la police
cle(titre, "scale", [(1, (0.55 * k,) * 3), (14, (1.04 * k,) * 3), (22, (k,) * 3)])
cle(titre, "rotation_euler", [(1, (R(90), 0, R(-38))), (24, (R(90), 0, R(-7))), (A.images, (R(90), 0, R(7)))])
cle(titre, "location", [(1, (0, 0, -0.7)), (26, (0, 0, 0))])

plan_image("fond", A.fond, 20, (0, 16, 0), 0.75, alpha=False)
if A.sujet and os.path.exists(A.sujet):              # sujet détouré DEVANT : le titre passe derrière lui
    plan_image("sujet", A.sujet, 5.5, (0.6, -3.0, -1.6), 1.0, alpha=True)
    mesures["sujet"] = os.path.basename(A.sujet)

cam_data = bpy.data.cameras.new("camera")
cam_data.lens = 55
cam_data.dof.use_dof = True
cam_data.dof.focus_object = cible
cam_data.dof.aperture_fstop = 0.4                   # léger flou : le fond (16 u derrière) fond, le titre reste net
cam = lier(bpy.data.objects.new("camera", cam_data))
sc.camera = cam
viser(cam, cible)
cle(cam, "location", [(1, (-2.6, -19.0, -1.3)), (A.images, (1.3, -14.0, 0.5))])   # poussée + léger arc


def lampe(nom, loc, puissance, taille, forme="SQUARE", taille_y=None, couleur=(1, 1, 1)):
    d = bpy.data.lights.new(nom, "AREA")
    d.energy, d.color, d.shape, d.size = puissance, couleur, forme, taille
    if taille_y:
        d.size_y = taille_y
    o = lier(bpy.data.objects.new(nom, d))
    o.location = loc
    o.visible_camera = False
    viser(o, cible)
    return o


lampe("cle", (-5, -7, 5), 900, 3, couleur=(1.0, 0.95, 0.88))       # principale, chaude
lampe("remplissage", (6, -6, -1), 300, 5, couleur=(0.8, 0.88, 1.0))  # douce, froide
lampe("contre", (2, 4, 4), 1600, 2)                                  # contre-jour : liseré des biseaux
balai = lampe("balayage", (-6, -6, 1), 700, 0.35, "RECTANGLE", 9)    # reflet qui traverse les lettres
cle(balai, "location", [(18, (-6, -6, 1)), (72, (6, -6, 1))])

monde = bpy.data.worlds.new("studio")             # dégradé « horizon » vu seulement dans les reflets du métal
sc.world = monde
monde.use_nodes = True
nt = monde.node_tree
coord = nt.nodes.new("ShaderNodeTexCoord")
sep = nt.nodes.new("ShaderNodeSeparateXYZ")
rampe = nt.nodes.new("ShaderNodeValToRGB")
e = rampe.color_ramp.elements
e[0].position, e[0].color = 0.0, (0.03, 0.02, 0.015, 1)
e[1].position, e[1].color = 1.0, (0.05, 0.07, 0.11, 1)
milieu = e.new(0.07); milieu.color = (0.95, 0.82, 0.62, 1)
nt.links.new(coord.outputs["Generated"], sep.inputs[0])
nt.links.new(sep.outputs["Z"], rampe.inputs["Fac"])
nt.links.new(rampe.outputs["Color"], nt.nodes["Background"].inputs["Color"])
nt.nodes["Background"].inputs["Strength"].default_value = 0.8

# --- Rendu ------------------------------------------------------------------------------------------------------
r = sc.render
r.resolution_x, r.resolution_y, r.resolution_percentage = A.largeur, A.hauteur, 100
r.fps, sc.frame_start, sc.frame_end = 30, 1, A.images
r.image_settings.file_format, r.image_settings.color_mode = "PNG", "RGB"
r.use_persistent_data = True
try:
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
except TypeError:
    pass

try:
    if A.moteur == "cycles":
        r.engine = "CYCLES"
        cy = sc.cycles
        cy.device = "CPU"
        cy.samples = A.echantillons
        cy.use_adaptive_sampling, cy.adaptive_threshold = True, 0.03
        cy.use_denoising, cy.denoiser = True, "OPENIMAGEDENOISE"
        cy.max_bounces, cy.diffuse_bounces, cy.glossy_bounces, cy.transmission_bounces = 8, 2, 4, 8
        cy.sample_clamp_indirect = 6
        mesures["reglages"] = f"Cycles CPU {A.echantillons} échantillons adaptatifs + OpenImageDenoise"
    else:
        for nom in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):   # nom selon la version de Blender
            try:
                r.engine = nom
                break
            except TypeError:
                continue
        ee = sc.eevee
        ee.taa_render_samples = A.echantillons
        if hasattr(ee, "use_raytracing"):
            ee.use_raytracing = True
        mesures["reglages"] = f"{r.engine} {A.echantillons} échantillons"
    mesures["moteur_blender"] = r.engine
    print(f"PLAN-SIGNATURE {r.engine} Blender {bpy.app.version_string} {os.cpu_count()} cœurs", flush=True)
    debut = time.perf_counter()
    for f in range(1, A.images + 1):
        sc.frame_set(f)
        r.filepath = os.path.join(A.sortie, f"{A.moteur}_{f:04d}.png")
        t = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        dt = round(time.perf_counter() - t, 2)
        mesures["temps_par_image_s"].append(dt)
        print(f"IMAGE {f}/{A.images} {dt} s", flush=True)
        if not os.path.exists(r.filepath):
            raise RuntimeError(f"image {f} non écrite")
    mesures["temps_total_s"] = round(time.perf_counter() - debut, 1)
    mesures["temps_moyen_image_s"] = round(sum(mesures["temps_par_image_s"]) / A.images, 2)
    mesures["reussite"] = True
except Exception as ex:                                       # noté, pas caché : l'atelier lit « reussite »
    mesures["erreur"] = f"{type(ex).__name__}: {ex}"
    traceback.print_exc()
finally:
    with open(MESURES, "w") as fh:
        json.dump(mesures, fh, ensure_ascii=False, indent=1)
    print("MESURES", json.dumps({k: v for k, v in mesures.items() if k != "temps_par_image_s"}, ensure_ascii=False))
sys.exit(0 if mesures["reussite"] else 1)
