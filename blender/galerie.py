"""Essai 3D : la Grande Galerie du Louvre en 3D, la caméra avance vers la Joconde. Rendu Cycles (CPU) en 1080x1920.
    blender -b -P blender/galerie.py -- <joconde.jpg> <sortie_dossier> <images>"""
import bpy, math, sys
args = sys.argv[sys.argv.index("--") + 1:]
tableau, sortie, n = args[0], args[1], int(args[2]) if len(args) > 2 else 90
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = "CYCLES"; sc.cycles.device = "CPU"; sc.cycles.samples = 24; sc.cycles.use_denoising = True
sc.render.resolution_x, sc.render.resolution_y = 1080, 1920
sc.frame_start, sc.frame_end = 1, n; sc.render.fps = 30
sc.render.image_settings.file_format = "PNG"; sc.render.filepath = sortie + "/f_"
sc.view_settings.look = "AgX - Medium High Contrast" if hasattr(sc.view_settings, "look") else sc.view_settings.look

def mat(nom, couleur, rugo=0.5, emission=None):
    m = bpy.data.materials.new(nom); m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*couleur, 1); b.inputs["Roughness"].default_value = rugo
    if emission:
        b.inputs["Emission Color"].default_value = (*emission, 1); b.inputs["Emission Strength"].default_value = 3
    return m

def boite(nom, loc, taille, m):
    bpy.ops.mesh.primitive_cube_add(location=loc); o = bpy.context.object; o.name = nom
    o.scale = (taille[0] / 2, taille[1] / 2, taille[2] / 2); o.data.materials.append(m); return o

L = 60  # longueur de la galerie (y)
parquet = mat("parquet", (0.42, 0.24, 0.12), 0.25)
mur = mat("mur", (0.78, 0.66, 0.52), 0.8)
or_ = mat("or", (0.83, 0.62, 0.22), 0.3); or_.node_tree.nodes["Principled BSDF"].inputs["Metallic"].default_value = 1
verre = mat("verriere", (0.9, 0.95, 1.0), 0.1, emission=(0.85, 0.9, 1.0))
boite("sol", (0, L / 2, -0.05), (10, L, 0.1), parquet)
boite("mur_g", (-5, L / 2, 4), (0.2, L, 8), mur)
boite("mur_d", (5, L / 2, 4), (0.2, L, 8), mur)
boite("fond", (0, L, 4), (10, 0.2, 8), mur)
for k in range(13):                                      # arcs de la verrière
    y = k * 5
    bpy.ops.mesh.primitive_torus_add(location=(0, y, 8), rotation=(math.pi / 2, 0, 0), major_radius=5, minor_radius=0.12)
    bpy.context.object.data.materials.append(or_)
boite("verriere", (0, L / 2, 12.5), (10, L, 0.1), verre)
cadres = mat("cadres", (0.3, 0.2, 0.1), 0.6)
for k in range(1, 11):                                   # tableaux le long des murs
    for x in (-4.85, 4.85):
        boite(f"t{k}{x}", (x, k * 5, 3.2), (0.1, 2.2, 2.8), mat(f"toile{k}{x}", (0.25 + 0.05 * (k % 3), 0.2, 0.15), 0.7))
# la Joconde au fond, avec sa vraie image
img = bpy.data.images.load(tableau)
mj = bpy.data.materials.new("joconde"); mj.use_nodes = True
tex = mj.node_tree.nodes.new("ShaderNodeTexImage"); tex.image = img
mj.node_tree.links.new(tex.outputs["Color"], mj.node_tree.nodes["Principled BSDF"].inputs["Base Color"])
bpy.ops.mesh.primitive_plane_add(location=(0, L - 0.15, 3.4), rotation=(math.pi / 2, 0, math.pi))
j = bpy.context.object; j.scale = (1.0, 1.5, 1); j.data.materials.append(mj)
boite("cadre_j", (0, L - 0.08, 3.4), (2.4, 0.1, 3.4), or_)
# lumière chaude + soleil à travers la verrière
bpy.ops.object.light_add(type="SUN", location=(0, 0, 20), rotation=(0.35, 0.2, 0)); bpy.context.object.data.energy = 3
for k in range(0, 60, 10):
    bpy.ops.object.light_add(type="POINT", location=(0, k + 5, 6)); bpy.context.object.data.energy = 400
    bpy.context.object.data.color = (1, 0.85, 0.65)
w = bpy.data.worlds.new("ciel"); sc.world = w; w.use_nodes = True
w.node_tree.nodes["Background"].inputs["Color"].default_value = (0.6, 0.7, 0.9, 1)
# caméra qui avance dans l'allée vers la Joconde
bpy.ops.object.camera_add(location=(0, 2, 1.7), rotation=(math.radians(88), 0, math.pi))
cam = bpy.context.object; cam.data.lens = 24; sc.camera = cam
cam.rotation_euler = (math.radians(88), 0, 0)
cam.location = (0, 2, 1.7); cam.keyframe_insert("location", frame=1)
cam.location = (0, L - 9, 2.6); cam.keyframe_insert("location", frame=n)
bpy.ops.render.render(animation=True)
