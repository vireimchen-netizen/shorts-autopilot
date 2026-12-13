"""🤖 3D-Roboter-Moderator für Shorts Autopilot – läuft IN Blender (blender -b -P robot3d_scene.py -- <json>).

Baut einen eigenen Roboter (weißes Gehäuse, schwarzes Glas-Display als Gesicht mit LED-Augen und LED-Mund) in einem
Studio und rendert eine nahtlose Bewegungsschleife (Kopf neigen/drehen, atmen, blinzeln).
Mundstufe 0 wird als ganzes Bild gerendert, die übrigen Stufen nur als kleiner Ausschnitt um den Mund (schnell).

Argument: JSON mit
  out      Ausgabeordner (Bilder: f0000_m0.png … und f0000_m3.png als Mund-Ausschnitt)
  frames   [von, bis)  Bildnummern der Schleife
  levels   Mundstufen (0…1), z. B. [0, .25, .5, .75, 1]
  seconds  Schleifenlänge, fps, samples, scale (Auflösung 0.1–1), look (Farben), meta (JSON-Datei für Kopfrahmen)
"""
import json
import math
import sys

import bpy
from mathutils import Vector

ARGS = json.loads(sys.argv[sys.argv.index("--") + 1])
OUT = ARGS["out"]
FPS = ARGS.get("fps", 30)
SECONDS = ARGS.get("seconds", 6.0)
N = int(round(SECONDS * FPS))
LEVELS = ARGS.get("levels", [0, 0.25, 0.5, 0.75, 1.0])
LOOK = {"body": (0.86, 0.88, 0.92), "accent": (1.0, 0.80, 0.0), "led": (0.15, 0.85, 1.0),
        "rim1": (0.1, 0.6, 1.0), "rim2": (0.9, 0.2, 1.0), "bg": (0.02, 0.03, 0.08)}
for k, v in (ARGS.get("look") or {}).items():
    if k in LOOK and isinstance(v, (list, tuple)) and len(v) == 3:
        LOOK[k] = tuple(float(x) for x in v)


# ------------------------------------------------------------------ Hilfen
def mat(name, color, rough=0.3, metal=0.0, emit=None, strength=0.0, coat=0.0, alpha=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if "Coat Weight" in b.inputs:
        b.inputs["Coat Weight"].default_value = coat
    if emit is not None:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = strength
    return m


def rounded_box(name, size, loc, bevel, mat_, segs=6, parent=None):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object
    o.name = name
    o.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    md = o.modifiers.new("bevel", "BEVEL")
    md.width, md.segments, md.limit_method = bevel, segs, "NONE"
    o.data.materials.append(mat_)
    bpy.ops.object.shade_smooth()
    if parent:
        o.parent = parent
        o.matrix_parent_inverse = parent.matrix_world.inverted()
    return o


def sphere(name, scale, loc, mat_, parent=None, segs=48):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segs, ring_count=segs // 2, location=loc)
    o = bpy.context.object
    o.name = name
    o.scale = scale
    o.data.materials.append(mat_)
    bpy.ops.object.shade_smooth()
    if parent:
        o.parent = parent
        o.matrix_parent_inverse = parent.matrix_world.inverted()
    return o


def cyl(name, r, depth, loc, rot, mat_, parent=None, verts=48):
    bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=depth, location=loc, rotation=rot, vertices=verts)
    o = bpy.context.object
    o.name = name
    o.data.materials.append(mat_)
    bpy.ops.object.shade_smooth()
    if parent:
        o.parent = parent
        o.matrix_parent_inverse = parent.matrix_world.inverted()
    return o


# ------------------------------------------------------------------ Szene
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.device = "CPU"
sc.cycles.samples = int(ARGS.get("samples", 48))
sc.cycles.use_denoising = bool(ARGS.get("denoise", True))
try:
    sc.cycles.denoiser = "OPENIMAGEDENOISE"
except Exception:  # noqa: BLE001
    pass
sc.cycles.use_adaptive_sampling = True
sc.cycles.adaptive_threshold = 0.02
sc.cycles.use_light_tree = True
sc.cycles.max_bounces = 6
sc.cycles.sample_clamp_indirect = 2.0   # keine Glühwürmchen-Pixel
sc.cycles.blur_glossy = 1.0
sc.render.resolution_x, sc.render.resolution_y = 1080, 1920
sc.render.resolution_percentage = int(max(10, min(100, ARGS.get("scale", 1.0) * 100)))
sc.render.image_settings.file_format = "PNG"
sc.render.image_settings.color_mode = "RGB"
sc.view_settings.view_transform = "AgX" if "AgX" in [i.identifier for i in
                                                     sc.view_settings.bl_rna.properties["view_transform"].enum_items] \
    else "Filmic"
sc.view_settings.look = "None"

world = bpy.data.worlds.new("w")
sc.world = world
world.use_nodes = True
world.node_tree.nodes["Background"].inputs["Color"].default_value = (*LOOK["bg"], 1)
world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.6

M_BODY = mat("body", LOOK["body"], rough=0.22, coat=0.6)
M_DARK = mat("dark", (0.04, 0.045, 0.055), rough=0.35, metal=0.6)
M_GLASS = mat("glass", (0.005, 0.006, 0.01), rough=0.04, coat=1.0)
M_LED = mat("led", (0, 0, 0), rough=0.5, emit=LOOK["led"], strength=2.2)
M_ACC = mat("accent", (0.05, 0.04, 0.0), rough=0.3, emit=LOOK["accent"], strength=2.6)
M_FLOOR = mat("floor", (0.03, 0.035, 0.05), rough=0.18, metal=0.2)

# Körper
root = bpy.data.objects.new("root", None)
sc.collection.objects.link(root)
torso = rounded_box("torso", (1.18, 0.56, 0.95), (0, 0.08, 0.60), 0.27, M_BODY, segs=8)
chest = rounded_box("chest", (0.52, 0.04, 0.30), (0, -0.21, 0.76), 0.08, M_GLASS)
for i, z in enumerate((0.82, 0.76, 0.70)):
    rounded_box(f"chestled{i}", (0.30 - i * 0.07, 0.02, 0.022), (0, -0.235, z), 0.01, M_ACC)
for s_ in (-1, 1):
    sphere(f"shoulder{s_}", (0.2, 0.2, 0.2), (s_ * 0.60, 0.08, 0.96), M_DARK)
neck = cyl("neck", 0.10, 0.22, (0, 0.04, 1.16), (0, 0, 0), M_DARK)
for i, z in enumerate((1.13, 1.20)):
    cyl(f"neckring{i}", 0.115, 0.025, (0, 0.04, z), (0, 0, 0), M_BODY)

# Kopf (Drehpunkt am Hals)
head = bpy.data.objects.new("head", None)
sc.collection.objects.link(head)
head.location = (0, 0.02, 1.22)
hc = (0, 0.0, 1.55)
shell = rounded_box("shell", (0.74, 0.58, 0.56), hc, 0.17, M_BODY, parent=head)
screen = rounded_box("screen", (0.60, 0.06, 0.40), (0, -0.27, 1.55), 0.11, M_GLASS, parent=head)
for s in (-1, 1):
    ear = cyl(f"ear{s}", 0.12, 0.08, (s * 0.39, 0, 1.55), (0, math.radians(90), 0), M_DARK, parent=head)
    cyl(f"earled{s}", 0.085, 0.09, (s * 0.395, 0, 1.55), (0, math.radians(90), 0), M_ACC, parent=head)
cyl("antenna", 0.012, 0.22, (0.16, 0.02, 1.92), (0, math.radians(8), 0), M_DARK, parent=head, verts=16)
tip = sphere("tip", (0.035, 0.035, 0.035), (0.175, 0.02, 2.03), M_ACC, parent=head, segs=24)

# LED-Gesicht: Augen + Mund (Pivot in der Mitte, damit Skalieren = Öffnen/Blinzeln)
eyes = []
for s in (-1, 1):
    e = rounded_box(f"eye{s}", (0.10, 0.01, 0.125), (s * 0.13, -0.305, 1.61), 0.049, M_LED, parent=head)
    eyes.append(e)
mouth = rounded_box("mouth", (0.19, 0.01, 0.026), (0, -0.305, 1.445), 0.0125, M_LED, parent=head)

# Studio
bpy.ops.mesh.primitive_plane_add(size=30, location=(0, 0, 0))
bpy.context.object.data.materials.append(M_FLOOR)
bg_m = bpy.data.materials.new("bgwall")
bg_m.use_nodes = True
nt = bg_m.node_tree
nt.nodes.remove(nt.nodes["Principled BSDF"])
tc = nt.nodes.new("ShaderNodeTexCoord")
sep = nt.nodes.new("ShaderNodeSeparateXYZ")
ramp = nt.nodes.new("ShaderNodeValToRGB")
ramp.color_ramp.elements[0].color = (*LOOK["bg"], 1)
ramp.color_ramp.elements[1].color = (LOOK["rim1"][0] * 0.06, LOOK["rim1"][1] * 0.06, LOOK["rim1"][2] * 0.06, 1)
em = nt.nodes.new("ShaderNodeEmission")
em.inputs["Strength"].default_value = 1.0
nt.links.new(tc.outputs["Generated"], sep.inputs[0])
nt.links.new(sep.outputs["Z"], ramp.inputs[0])
nt.links.new(ramp.outputs[0], em.inputs[0])
nt.links.new(em.outputs[0], nt.nodes["Material Output"].inputs[0])
bpy.ops.mesh.primitive_plane_add(size=1, location=(0, 6.5, 3), rotation=(math.radians(90), 0, 0))
wall = bpy.context.object
wall.scale = (14, 8, 1)
wall.data.materials.append(bg_m)
# Neon-Leisten im Hintergrund (unscharf durch Tiefenschärfe)
M_N1 = mat("neon1", (0, 0, 0), emit=LOOK["rim1"], strength=12)
M_N2 = mat("neon2", (0, 0, 0), emit=LOOK["rim2"], strength=10)
M_N3 = mat("neon3", (0, 0, 0), emit=LOOK["accent"], strength=8)
for i, (x, z, h, m_) in enumerate(((-1.7, 1.7, 2.6, M_N1), (1.8, 1.9, 2.2, M_N2), (-0.9, 3.0, 0.9, M_N3),
                                    (1.0, 0.9, 0.8, M_N1), (2.6, 2.8, 1.4, M_N3), (-2.6, 2.6, 1.6, M_N2))):
    cyl(f"neon{i}", 0.04, h, (x * 1.3, 5.4, z), (0, 0, 0), m_, verts=12)
for i in range(14):  # kleine Lichtpunkte (Bokeh)
    x, z = -3 + (i * 0.77) % 6, 0.6 + (i * 1.37) % 3.4
    sphere(f"dot{i}", (0.06, 0.06, 0.06), (x * 1.4, 5.8, z + 0.3), (M_N1, M_N2, M_N3)[i % 3], segs=12)


def light(name, kind, loc, rot, energy, color, size=1.0):
    ld = bpy.data.lights.new(name, kind)
    ld.energy, ld.color = energy, color
    if kind == "AREA":
        ld.size = size
    o = bpy.data.objects.new(name, ld)
    o.location, o.rotation_euler = loc, rot
    sc.collection.objects.link(o)
    return o


light("key", "AREA", (-1.6, -2.4, 2.6), (math.radians(55), 0, math.radians(-35)), 330, (1, 0.97, 0.92), 2.2)
light("fill", "AREA", (2.0, -2.2, 1.6), (math.radians(70), 0, math.radians(40)), 120, (0.85, 0.9, 1.0), 2.5)
light("rim1", "AREA", (-1.4, 1.4, 2.2), (math.radians(-60), 0, math.radians(-150)), 380, LOOK["rim1"], 1.2)
light("rim2", "AREA", (1.5, 1.4, 2.0), (math.radians(-60), 0, math.radians(150)), 340, LOOK["rim2"], 1.2)

cam_d = bpy.data.cameras.new("cam")
cam_d.lens = 70
cam_d.sensor_fit = "VERTICAL"
cam_d.sensor_height = 36
cam_d.dof.use_dof = True
cam_d.dof.aperture_fstop = 1.4
cam = bpy.data.objects.new("cam", cam_d)
sc.collection.objects.link(cam)
cam.location = (0, -4.6, 1.30)
cam.rotation_euler = (math.radians(90), 0, 0)
cam_d.dof.focus_distance = 4.3  # Display-Ebene
sc.camera = cam


# ------------------------------------------------------------------ Bewegung (nahtlose Schleife)
def pose(f):
    t = f / FPS
    w = 2 * math.pi / SECONDS
    head.rotation_euler = (math.radians(2.2 * math.sin(2 * w * t + 1.0) + 1.0 * math.sin(3 * w * t)),
                           math.radians(2.0 * math.sin(w * t + 2.0)),
                           math.radians(5.0 * math.sin(w * t) + 1.6 * math.sin(3 * w * t + 0.5)))
    torso.scale = (1, 1, 1 + 0.008 * math.sin(2 * w * t))
    head.location.z = 1.22 + 0.006 * math.sin(2 * w * t)
    # Blinzeln (0,15 s) an festen Stellen der Schleife
    bl = 1.0
    for b in (0.16, 0.61, 0.83):
        d = abs(t / SECONDS - b) * SECONDS
        if d < 0.08:
            bl = min(bl, 0.12 + 0.88 * d / 0.08)
    for e in eyes:
        e.scale = (1, 1, bl)
    M_ACC.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = 2.2 + 1.2 * (
        0.5 + 0.5 * math.sin(2 * w * t))


def set_mouth(level):
    # geschlossen: schmale Linie; offen: höher und etwas schmaler (wie ein sprechender Mund)
    mouth.scale = (1 - 0.18 * level, 1, 1 + 2.1 * level)


def px(world):
    """Weltpunkt → Bildpixel (1080×1920, oben links = 0); Kamera mit sensor_fit VERTICAL."""
    co = cam.matrix_world.inverted() @ world
    d = max(1e-6, -co.z)
    xm, ym = co.x / d * cam_d.lens, co.y / d * cam_d.lens
    return 540 + xm / (cam_d.sensor_height * 1080 / 1920) * 1080, 960 - ym / cam_d.sensor_height * 1920


def head_box():
    """Kopfrahmen im Bild (Pixel, oben links = 0) aus den Ecken der Kopfschale."""
    bpy.context.view_layer.update()
    pts = [px(o.matrix_world @ Vector(v)) for o in (shell, screen) for v in o.bound_box]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return [min(xs), min(ys), max(xs), max(ys)]


def mouth_rect(pad=34):
    """Bildausschnitt um den Mund für alle Stufen (Pixel)."""
    set_mouth(1.0)
    bpy.context.view_layer.update()
    pts = [px(mouth.matrix_world @ Vector(v)) for v in mouth.bound_box]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return [max(0, min(xs) - pad), max(0, min(ys) - pad), min(1080, max(xs) + pad), min(1920, max(ys) + pad)]


meta = {"n": N, "fps": FPS, "frames": {}}
f0, f1 = ARGS.get("frames", [0, N])
for f in range(f0, f1):
    pose(f)
    rect = mouth_rect()
    meta["frames"][f] = {"head": head_box(), "mouth": rect}
    for li, lev in enumerate(LEVELS):
        if ARGS.get("only_meta"):
            break
        set_mouth(lev)
        if li == 0:
            sc.render.use_border = False
        else:
            sc.render.use_border, sc.render.use_crop_to_border = True, True
            x0, y0, x1, y1 = rect
            sc.render.border_min_x, sc.render.border_max_x = x0 / 1080, x1 / 1080
            sc.render.border_min_y, sc.render.border_max_y = 1 - y1 / 1920, 1 - y0 / 1920
        sc.render.filepath = f"{OUT}/f{f:04d}_m{li}.png"
        if ARGS.get("skip_existing") and __import__("os").path.exists(sc.render.filepath):
            continue
        try:
            bpy.ops.render.render(write_still=True)
        except RuntimeError as ex:  # Blender ohne Entrauscher (z. B. Ubuntu-Paket) → mehr Samples statt Entrauschen
            if "Denoise" not in str(ex) or not sc.cycles.use_denoising:
                raise
            sc.cycles.use_denoising = False
            sc.cycles.samples = max(sc.cycles.samples, int(ARGS.get("samples_nodenoise", 256)))
            print("NODENOISE", flush=True)
            bpy.ops.render.render(write_still=True)
        print(f"DONE {f} {li}", flush=True)
if ARGS.get("meta"):
    with open(ARGS["meta"], "w") as fh:
        json.dump(meta, fh)
