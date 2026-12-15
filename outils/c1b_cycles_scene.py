"""Public synthetic Cycles fixture; no external objects, textures, fonts, or media."""
import argparse
import math
from pathlib import Path
import sys

import bpy

parser = argparse.ArgumentParser()
parser.add_argument("directory", type=Path)
parser.add_argument("index", type=int)
parser.add_argument("--frames", type=int, default=48)
parser.add_argument("--threads", type=int, default=2)
args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
if not 0 <= args.index < 20 or not 1 <= args.frames <= 96 or not 1 <= args.threads <= 8:
    parser.error("fixture bounds exceeded")
args.directory.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
s = bpy.context.scene
s.render.engine = "CYCLES"
s.cycles.device = "CPU"
s.cycles.samples = 6
s.cycles.use_adaptive_sampling = False
s.cycles.use_denoising = False
s.cycles.max_bounces = 4
s.cycles.seed = 42
s.render.threads_mode = "FIXED"
s.render.threads = args.threads
s.render.resolution_x, s.render.resolution_y, s.render.resolution_percentage = 240, 426, 100
s.render.image_settings.file_format = "PNG"
s.render.image_settings.color_mode = "RGB"
s.render.fps = 24
s.frame_start, s.frame_end = 1, args.frames
s.render.filepath = str(args.directory.resolve() / "frame-")
s.world = bpy.data.worlds.new("fixture world")
s.world.use_nodes = True
s.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.27

def material(name, color, metal, rough):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Metallic"].default_value = metal
    b.inputs["Roughness"].default_value = rough
    return m

from mathutils import Vector
def orient(obj, point):
    obj.rotation_euler = (Vector(point) - obj.location).to_track_quat("-Z", "Y").to_euler()

bpy.ops.mesh.primitive_plane_add(size=200)
bpy.context.object.data.materials.append(material("floor", (0.022, 0.036, 0.06), 0.18, 0.41))
bpy.ops.mesh.primitive_torus_add(major_radius=1.15, minor_radius=.21, major_segments=48,
                               minor_segments=16, location=(0, 0, 1.5))
ring = bpy.context.object
ring.data.materials.append(material("ring", (.92, .27 + .018 * args.index, .05), .72, .28))
for f, a in ((1, 0), (args.frames, 2.65)):
    ring.rotation_euler = (0.8 + a / 3, 0.3 + a, a / 2)
    ring.keyframe_insert(data_path="rotation_euler", frame=f)
bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=.66, location=(0, 0, 1.5))
bpy.context.object.data.materials.append(material("core", (.07, .38, .69), .36, .24))
for pos, energy, size, color in [((1, -3, 5), 900, 3, (1, .75, .54)),
                                ((-3, 2, 4), 1100, 4, (.54, .72, 1))]:
    bpy.ops.object.light_add(type="AREA", location=pos)
    l = bpy.context.object
    l.data.energy, l.data.size, l.data.color = energy, size, color
    orient(l, (0, 0, 1.2))
bpy.ops.object.camera_add(location=(4.6, -7.8, 3.7))
s.camera = bpy.context.object
s.camera.data.lens = 42
orient(s.camera, (0, 0, 1.45))
bpy.ops.render.render(animation=True)
