"""Plan-signature Blender (mission C2 v2, 15/12) : titre 3D façon grosse chaîne Shorts, direction artistique LE BALLON
(rouge vif #E10600, crème, noir ; stade de nuit enfumé). Titre en VERRE rouge épais : face avant dépolie, biseau et flancs
polis qui accrochent les reflets d'un HDRI studio CC0 (Poly Haven) ; une nappe lumineuse cachée derrière le titre l'éclaire
par transparence (lueur interne). Il tombe et se pose sur un sol noir brillant (reflet + ombre de contact). Fond : fumée
rouge et bokeh de projecteurs. Caméra en poussée lente, flou de profondeur. Vertical 1080x1920, 30 i/s.
Si un sujet détouré (PNG avec transparence) est donné, il passe DEVANT le titre. Lueur, vignette et grain : au montage (ffmpeg).

    blender -b --factory-startup -P habillage/blender/plan_signature.py -- --sortie DOSSIER [--hdri HDR] [--sujet PNG] \
        [--images 90] [--debut 1 --pas 1] [--echantillons 24] [--echelle 100] [--texte "HORS\\nNORME"] [--police TTF] \
        [--matiere verre|metal] [--fond IMAGE]

Répartition sur N machines : la machine i rend les images i+1, i+1+N, ... (--debut i+1 --pas N), mêmes réglages partout.
Écrit DOSSIER/<moteur>_0001.png ... et DOSSIER/mesures-<moteur>-<debut>.json (temps par image, total, réussite).
Cycles tourne en CPU (OpenImageDenoise). EEVEE reste essayable mais écarté (rendu logiciel plus lent que Cycles)."""
import argparse
import json
import math
import os
import platform
import sys
import time
import traceback

import bmesh
import bpy
from mathutils import Matrix, Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser(prog="plan_signature")
ap.add_argument("--moteur", choices=["cycles", "eevee"], default="cycles")
ap.add_argument("--sortie", required=True)
ap.add_argument("--fond", default="", help="image de fond facultative (sinon fond procédural : fumée rouge + bokeh)")
ap.add_argument("--hdri", default="", help="HDRI pour les reflets (Poly Haven, CC0)")
ap.add_argument("--sujet", default="")
ap.add_argument("--images", type=int, default=90)
ap.add_argument("--debut", type=int, default=1)
ap.add_argument("--pas", type=int, default=1)
ap.add_argument("--echantillons", type=int, default=24)
ap.add_argument("--echelle", type=int, default=100, help="pourcentage de la résolution (50 = rendu moitié, agrandi ensuite)")
ap.add_argument("--texte", default="HORS\\nNORME")
ap.add_argument("--police", default="")
ap.add_argument("--matiere", choices=["verre", "metal"], default="verre")
ap.add_argument("--largeur", type=int, default=1080)
ap.add_argument("--hauteur", type=int, default=1920)
A = ap.parse_args(argv)
os.makedirs(A.sortie, exist_ok=True)
MESURES = os.path.join(A.sortie, f"mesures-{A.moteur}-{A.debut:03d}.json")
IMAGES = list(range(A.debut, A.images + 1, max(1, A.pas)))
mesures = {"moteur": A.moteur, "blender": bpy.app.version_string, "images": A.images, "debut": A.debut, "pas": A.pas,
           "rendues": IMAGES, "echantillons": A.echantillons, "echelle": A.echelle, "matiere": A.matiere,
           "resolution": f"{A.largeur * A.echelle // 100}x{A.hauteur * A.echelle // 100}", "fps": 30,
           "coeurs": os.cpu_count(), "machine": platform.machine(), "reussite": False, "temps_par_image_s": [], "erreur": ""}

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
R = math.radians
ROUGE = (0.80, 0.012, 0.004)            # #E10600 en linéaire, un peu plus lumineux pour le verre
CREME = (0.86, 0.79, 0.68)              # #EFE6D6


def lier(o):
    sc.collection.objects.link(o)
    return o


def cle(o, chemin, images_valeurs, interpolation=None):
    for f, v in images_valeurs:
        setattr(o, chemin, v)
        o.keyframe_insert(data_path=chemin, frame=f)
    if interpolation and o.animation_data and o.animation_data.action:
        try:
            for fc in o.animation_data.action.fcurves:
                if fc.data_path == chemin:
                    for k in fc.keyframe_points:
                        k.interpolation = interpolation
        except AttributeError:                     # Blender 5 : actions en couches, on garde le lissage par défaut
            pass


def viser(o, cible):
    c = o.constraints.new("TRACK_TO")
    c.target, c.track_axis, c.up_axis = cible, "TRACK_NEGATIVE_Z", "UP_Y"


def noeuds(m):
    m.use_nodes = True
    return m.node_tree.nodes, m.node_tree.links


# --- Matières ---------------------------------------------------------------------------------------------------
def principled(nom, **v):
    m = bpy.data.materials.new(nom)
    n, _ = noeuds(m)
    b = n["Principled BSDF"]
    for cle_, val in v.items():
        b.inputs[cle_].default_value = val
    return m


def matieres_titre():
    """(face avant, biseau et flancs). Verre : face avant dépolie, flancs polis ; métal : or poli."""
    if A.matiere == "metal":
        m = principled("or", **{"Base Color": (1.0, 0.72, 0.30, 1), "Metallic": 1.0, "Roughness": 0.13})
        return m, m
    commun = {"Base Color": (*ROUGE, 1), "IOR": 1.5, "Transmission Weight": 1.0}
    avant = principled("verre_depoli", Roughness=0.30, **commun)
    flancs = principled("verre_poli", Roughness=0.02, **commun)
    return avant, flancs


def emission(nom, couleur, force):
    m = bpy.data.materials.new(nom)
    n, l = noeuds(m)
    n.remove(n["Principled BSDF"])
    e = n.new("ShaderNodeEmission")
    e.inputs["Color"].default_value = (*couleur, 1)
    e.inputs["Strength"].default_value = force
    l.new(e.outputs[0], n["Material Output"].inputs["Surface"])
    return m, n, l, e


def plan(nom, loc, taille, rotation=(R(90), 0, 0)):
    me = bpy.data.meshes.new(nom)
    me.from_pydata([(-0.5, -0.5, 0), (0.5, -0.5, 0), (0.5, 0.5, 0), (-0.5, 0.5, 0)], [], [(0, 1, 2, 3)])  # 1 x 1
    uv = me.uv_layers.new(name="UVMap")
    for i, c in enumerate([(0, 0), (1, 0), (1, 1), (0, 1)]):
        uv.data[i].uv = c
    o = lier(bpy.data.objects.new(nom, me))
    o.location, o.rotation_euler = loc, rotation
    o.scale = (taille[0], taille[1], 1)
    return o


def plan_image(nom, chemin, largeur, loc, force, alpha, hauteur=None):
    """Plan face caméra (-Y) portant une image en émission (non éclairée), transparente si alpha.
    Taille donnée par la largeur, ou par la hauteur si elle est fournie (proportions de l'image gardées)."""
    img = bpy.data.images.load(os.path.abspath(chemin))
    w, h = img.size
    if hauteur:
        largeur = hauteur * w / h
    o = plan(nom, loc, (largeur, largeur * h / w))
    m = bpy.data.materials.new(nom)
    n, l = noeuds(m)
    n.remove(n["Principled BSDF"])
    tex = n.new("ShaderNodeTexImage"); tex.image = img; tex.extension = "CLIP" if alpha else "EXTEND"
    l.new(n.new("ShaderNodeTexCoord").outputs["Generated"], tex.inputs["Vector"])   # 0..1 sur le plan
    em = n.new("ShaderNodeEmission"); em.inputs["Strength"].default_value = force
    l.new(tex.outputs["Color"], em.inputs["Color"])
    sortie = n["Material Output"]
    if alpha:
        tr = n.new("ShaderNodeBsdfTransparent")
        mx = n.new("ShaderNodeMixShader")
        l.new(tex.outputs["Alpha"], mx.inputs["Fac"])
        l.new(tr.outputs[0], mx.inputs[1]); l.new(em.outputs[0], mx.inputs[2])
        l.new(mx.outputs[0], sortie.inputs["Surface"])
    else:
        l.new(em.outputs[0], sortie.inputs["Surface"])
    if hasattr(m, "cycles") and hasattr(m.cycles, "emission_sampling"):
        m.cycles.emission_sampling = "NONE"      # l'image n'est pas une lampe : moins de bruit
    o.data.materials.append(m)
    o.visible_shadow = False
    return o


# --- Titre : courbe de texte -> maillage soudé -> biseau borné (pas d'écharde aux angles aigus du N) -------------
def construire_titre():
    cu = bpy.data.curves.new("titre_courbe", "FONT")
    cu.body = A.texte.replace("\\n", "\n")
    if A.police and os.path.exists(A.police):
        cu.font = bpy.data.fonts.load(os.path.abspath(A.police))
    cu.align_x, cu.align_y = "CENTER", "CENTER"
    cu.size, cu.space_line, cu.space_character = 1.0, 0.86, 1.10      # lettres décollées (v1 : collées)
    cu.extrude, cu.bevel_depth, cu.resolution_u = 0.17, 0.0, 10        # épaisseur de verre ; biseau fait plus bas
    try:
        cu.fill_mode = "BOTH"
    except (TypeError, AttributeError):
        pass
    tmp = lier(bpy.data.objects.new("titre_tmp", cu))
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(tmp.evaluated_get(dg))
    bpy.data.objects.remove(tmp)
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)           # faces avant et flancs soudés
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    aretes = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0) > R(30)]
    try:
        bmesh.ops.bevel(bm, geom=aretes, offset=0.022, segments=3, profile=0.5, affect="EDGES", clamp_overlap=True)
        mesures["biseau"] = f"maillage, {len(aretes)} arêtes, borné"
    except Exception as ex:                                            # noté : rendu sans biseau plutôt qu'en panne
        mesures["biseau"] = f"échec ({ex})"
    bm.to_mesh(me); bm.free()
    # debout face caméra (-Y), base au sol (z = 0), 4,2 m de large
    me.transform(Matrix.Rotation(R(90), 4, "X"))
    xs = [v.co.x for v in me.vertices]; zs = [v.co.z for v in me.vertices]; ys = [v.co.y for v in me.vertices]
    k = 4.2 / max(max(xs) - min(xs), 1e-3)
    me.transform(Matrix.Scale(k, 4) @ Matrix.Translation((-(max(xs) + min(xs)) / 2, -(max(ys) + min(ys)) / 2, -min(zs))))
    avant, flancs = matieres_titre()
    me.materials.append(avant); me.materials.append(flancs)
    for p in me.polygons:
        p.material_index = 0 if p.normal.y < -0.97 else 1
        p.use_smooth = p.normal.y > -0.97 and p.normal.y < 0.97
    if hasattr(me, "set_sharp_from_angle"):
        me.set_sharp_from_angle(angle=R(40))
    o = lier(bpy.data.objects.new("titre", me))
    hauteur = (max(zs) - min(zs)) * k
    return o, hauteur


titre, H = construire_titre()
mesures["titre_hauteur_m"] = round(H, 2)
cle(titre, "location", [(1, (0, 0, 3.4)), (12, (0, 0, 0)), (16, (0, 0, 0.10)), (20, (0, 0, 0))])
cle(titre, "rotation_euler", [(1, (0, 0, R(-26))), (20, (0, 0, R(-5))), (A.images, (0, 0, R(5)))])
cle(titre, "scale", [(1, (0.9, 0.9, 0.9)), (12, (1.03, 1.03, 0.97)), (18, (1, 1, 1))])

cible = lier(bpy.data.objects.new("cible", None))
cible.location = (0, -0.2, H * 0.5)

# nappe lumineuse derrière le titre : invisible pour la caméra et les reflets, vue À TRAVERS le verre (lueur interne)
nappe = plan("nappe", (0, 1.3, H * 0.5), (5.4, H * 1.3))
m, n, l, e = emission("nappe", (1.0, 0.16, 0.06), 9.0)
tc = n.new("ShaderNodeTexCoord"); mp = n.new("ShaderNodeMapping")
mp.inputs["Location"].default_value = (-1, -1, 0); mp.inputs["Scale"].default_value = (2, 2, 1)
grad = n.new("ShaderNodeTexGradient"); grad.gradient_type = "SPHERICAL"     # 1 au centre, 0 au bord
l.new(tc.outputs["Generated"], mp.inputs["Vector"]); l.new(mp.outputs[0], grad.inputs[0])
mul = n.new("ShaderNodeMath"); mul.operation = "MULTIPLY"; mul.inputs[1].default_value = 9.0
l.new(grad.outputs["Fac"], mul.inputs[0]); l.new(mul.outputs[0], e.inputs["Strength"])
nappe.data.materials.append(m)
nappe.visible_camera = nappe.visible_glossy = nappe.visible_shadow = False

# sol noir brillant : reflet du titre et ombre de contact
sol = plan("sol", (0, 10, 0), (80, 80), rotation=(0, 0, 0))
msol = principled("sol", **{"Base Color": (0.012, 0.010, 0.010, 1), "Roughness": 0.16, "Specular IOR Level": 0.6})
sol.data.materials.append(msol)

# fond : stade de nuit (fumée rouge + bokeh de projecteurs), procédural ; ou image fournie
if A.fond and os.path.exists(A.fond):
    plan_image("fond", A.fond, 70, (0, 34, 12), 0.6, alpha=False)
else:
    fond = plan("fond", (0, 34, 14), (90, 60))
    m, n, l, e = emission("fond", (1, 1, 1), 1.0)
    tc = n.new("ShaderNodeTexCoord")
    bruit = n.new("ShaderNodeTexNoise"); bruit.noise_dimensions = "4D"
    bruit.inputs["Scale"].default_value = 3.0; bruit.inputs["Detail"].default_value = 6.0
    bruit.inputs["W"].default_value = 0.0
    bruit.inputs["W"].keyframe_insert("default_value", frame=1)
    bruit.inputs["W"].default_value = 0.6
    bruit.inputs["W"].keyframe_insert("default_value", frame=A.images)
    l.new(tc.outputs["Generated"], bruit.inputs["Vector"])
    rampe = n.new("ShaderNodeValToRGB")
    r_ = rampe.color_ramp.elements
    r_[0].position, r_[0].color = 0.35, (0.004, 0.002, 0.002, 1)
    r_[1].position, r_[1].color = 0.75, (0.55, 0.03, 0.01, 1)
    l.new(bruit.outputs["Fac"], rampe.inputs["Fac"])
    # fumée plus dense près de l'horizon, nuit en haut
    sepa = n.new("ShaderNodeSeparateXYZ"); l.new(tc.outputs["Generated"], sepa.inputs[0])
    hz = n.new("ShaderNodeMapRange"); hz.inputs["From Min"].default_value = 0.55; hz.inputs["From Max"].default_value = 0.05
    l.new(sepa.outputs["Y"], hz.inputs["Value"])
    fumee = n.new("ShaderNodeMix"); fumee.data_type = "RGBA"; fumee.blend_type = "MULTIPLY"
    fumee.inputs["Factor"].default_value = 1.0
    l.new(rampe.outputs["Color"], fumee.inputs[6])
    l.new(hz.outputs["Result"], fumee.inputs[7])
    # projecteurs : disques doux (Voronoi), seulement dans le haut, crème chaud
    vor = n.new("ShaderNodeTexVoronoi"); vor.inputs["Scale"].default_value = 18.0
    if "Randomness" in vor.inputs:
        vor.inputs["Randomness"].default_value = 0.9
    rond = n.new("ShaderNodeMapping"); rond.inputs["Scale"].default_value = (1.5, 1, 1)   # plan 90 x 60 : disques ronds
    l.new(tc.outputs["Generated"], rond.inputs["Vector"]); l.new(rond.outputs[0], vor.inputs["Vector"])
    disque = n.new("ShaderNodeMapRange")
    disque.inputs["From Min"].default_value = 0.16; disque.inputs["From Max"].default_value = 0.10
    l.new(vor.outputs["Distance"], disque.inputs["Value"])
    tri = n.new("ShaderNodeMath"); tri.operation = "GREATER_THAN"; tri.inputs[1].default_value = 0.62
    l.new(vor.outputs["Color"], tri.inputs[0])                       # une cellule sur cinq environ
    haut = n.new("ShaderNodeMapRange"); haut.inputs["From Min"].default_value = 0.45
    haut.inputs["From Max"].default_value = 0.62
    l.new(sepa.outputs["Y"], haut.inputs["Value"])
    m1 = n.new("ShaderNodeMath"); m1.operation = "MULTIPLY"; l.new(disque.outputs["Result"], m1.inputs[0])
    l.new(tri.outputs[0], m1.inputs[1])
    m2 = n.new("ShaderNodeMath"); m2.operation = "MULTIPLY"; l.new(m1.outputs[0], m2.inputs[0])
    l.new(haut.outputs["Result"], m2.inputs[1])
    m3 = n.new("ShaderNodeMath"); m3.operation = "MULTIPLY"; m3.inputs[1].default_value = 6.0
    l.new(m2.outputs[0], m3.inputs[0])
    lum = n.new("ShaderNodeMix"); lum.data_type = "RGBA"; lum.blend_type = "ADD"
    l.new(m3.outputs[0], lum.inputs["Factor"])
    l.new(fumee.outputs[2], lum.inputs[6])
    lum.inputs[7].default_value = (*CREME, 1)
    l.new(lum.outputs[2], e.inputs["Color"])
    fond.data.materials.append(m)
    fond.visible_shadow = False
    if hasattr(m, "cycles") and hasattr(m.cycles, "emission_sampling"):
        m.cycles.emission_sampling = "NONE"

if A.sujet and os.path.exists(A.sujet):              # sujet détouré DEVANT : le titre passe derrière lui
    s = plan_image("sujet", A.sujet, 0, (1.45, -1.9, 0), 0.95, alpha=True, hauteur=H * 1.05)
    s.location.z = s.scale.y / 2 - 0.03             # posé au sol, devant à droite, de dos : il regarde le titre
    s.visible_glossy = True
    mesures["sujet"] = os.path.basename(A.sujet)

cam_data = bpy.data.cameras.new("camera")
cam_data.lens = 50
cam_data.dof.use_dof = True
cam_data.dof.focus_object = cible
cam_data.dof.aperture_fstop = 0.3                   # ~45 px de bokeh au fond (34 m), titre net
cam = lier(bpy.data.objects.new("camera", cam_data))
sc.camera = cam
viser(cam, cible)
cle(cam, "location", [(1, (-1.4, -13.6, 0.55)), (A.images, (0.9, -11.2, 0.8))])   # poussée lente, contre-plongée


def lampe(nom, loc, puissance, taille, forme="SQUARE", taille_y=None, couleur=(1, 1, 1), viser_cible=True):
    d = bpy.data.lights.new(nom, "AREA")
    d.energy, d.color, d.shape, d.size = puissance, couleur, forme, taille
    if taille_y:
        d.size_y = taille_y
    o = lier(bpy.data.objects.new(nom, d))
    o.location = loc
    o.visible_camera = False
    if viser_cible:
        viser(o, cible)
    return o


lampe("cle", (-5, -6, 6), 700, 3, couleur=(1.0, 0.93, 0.85))
lampe("douche", (0, -1.2, 7.5), 900, 4.5, couleur=(1.0, 0.95, 0.9))          # flaque de lumière au sol
lampe("contre_g", (-4.5, 3.5, 2.5), 1400, 0.4, "RECTANGLE", 6, (1.0, 0.85, 0.75))   # liserés des biseaux
lampe("contre_d", (4.5, 3.5, 2.5), 1400, 0.4, "RECTANGLE", 6, (1.0, 0.85, 0.75))
balai = lampe("balayage", (-6, -5, 1.5), 900, 0.3, "RECTANGLE", 8)        # reflet qui traverse les lettres
cle(balai, "location", [(20, (-6, -5, 1.5)), (80, (6, -5, 1.5))])

monde = bpy.data.worlds.new("studio")
sc.world = monde
monde.use_nodes = True
nt = monde.node_tree
fond_monde = nt.nodes["Background"]
if A.hdri and os.path.exists(A.hdri):               # reflets riches du HDRI, que la caméra ne voit pas directement
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(os.path.abspath(A.hdri))
    nt.links.new(env.outputs["Color"], fond_monde.inputs["Color"])
    fond_monde.inputs["Strength"].default_value = 0.9
    mesures["hdri"] = os.path.basename(A.hdri)
else:
    fond_monde.inputs["Color"].default_value = (0.05, 0.04, 0.04, 1)
noir = nt.nodes.new("ShaderNodeBackground"); noir.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1)
chemin = nt.nodes.new("ShaderNodeLightPath")
mix = nt.nodes.new("ShaderNodeMixShader")
nt.links.new(chemin.outputs["Is Camera Ray"], mix.inputs["Fac"])
nt.links.new(fond_monde.outputs[0], mix.inputs[1]); nt.links.new(noir.outputs[0], mix.inputs[2])
nt.links.new(mix.outputs[0], nt.nodes["World Output"].inputs["Surface"])

# --- Rendu ------------------------------------------------------------------------------------------------------
r = sc.render
r.resolution_x, r.resolution_y, r.resolution_percentage = A.largeur, A.hauteur, A.echelle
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
        cy.use_adaptive_sampling, cy.adaptive_threshold = True, 0.04
        cy.use_denoising, cy.denoiser = True, "OPENIMAGEDENOISE"
        cy.max_bounces, cy.diffuse_bounces, cy.glossy_bounces = 12, 2, 4
        cy.transmission_bounces, cy.transparent_max_bounces = 12, 8
        cy.caustics_reflective = cy.caustics_refractive = False
        cy.sample_clamp_indirect = 8
        mesures["reglages"] = f"Cycles CPU {A.echantillons} éch. adaptatifs + OpenImageDenoise, {A.echelle} %"
    else:
        for nom in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):   # nom selon la version de Blender
            try:
                r.engine = nom
                break
            except TypeError:
                continue
        sc.eevee.taa_render_samples = A.echantillons
        mesures["reglages"] = f"{r.engine} {A.echantillons} échantillons"
    mesures["moteur_blender"] = r.engine
    print(f"PLAN-SIGNATURE {r.engine} Blender {bpy.app.version_string} {os.cpu_count()} cœurs, images {IMAGES}", flush=True)
    debut = time.perf_counter()
    for f in IMAGES:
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
    mesures["temps_moyen_image_s"] = round(sum(mesures["temps_par_image_s"]) / max(1, len(IMAGES)), 2)
    mesures["reussite"] = True
except Exception as ex:                                       # noté, pas caché : l'atelier lit « reussite »
    mesures["erreur"] = f"{type(ex).__name__}: {ex}"
    traceback.print_exc()
finally:
    with open(MESURES, "w") as fh:
        json.dump(mesures, fh, ensure_ascii=False, indent=1)
    print("MESURES", json.dumps({k: v for k, v in mesures.items() if k != "temps_par_image_s"}, ensure_ascii=False))
sys.exit(0 if mesures["reussite"] else 1)
