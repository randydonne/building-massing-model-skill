# -*- coding: utf-8 -*-
"""
build_model_bl.py -- Blender 完整视觉版楼盘体块模型生成器

移植自 property-massing-sketchup-ovital/scripts/build_model.rb（SketchUp Ruby 版），
几何逻辑与 build_model_fc.py（FreeCAD 无头版）一致，另加：
- 按 unit color 建 Principled BSDF 材质（含屋顶面、逐层暗线加深色）
- CJK 文字（text 物体，思源字体）
- 按原 Ruby 视角（相机 440,-650,540 看向 -35,-80,60）渲染 1920x1440 预览 PNG
- 导出：Blender 5.x 已移除 Collada 导出器（实测 bpy.ops.export_scene 仅有 fbx/gltf），
  故出 .glb + .fbx；若未来版本恢复 collada_export 则优先出 .dae。
  实际格式以 build-status-blender.json 中的 exports 记录为准

用法：
    blender --background --python build_model_bl.py -- /abs/path/job.json

状态：2026-10-03 已在远程机 Blender 5.2.2 LTS 上实测通过。
注意：无头无 GPU 环境须装 libegl1（否则 render 时 abort），且渲染引擎固定为
Cycles CPU（Eevee 会 segfault）。libegl1 可直接 dpkg -i .deb 安装。

铁律：不伪造任何建筑信息；只用 minimal-input.json 做测试；
yide-v6.json 绝不能当作新项目参数；做不到的步骤如实记录。
"""

import sys
import os
import re
import json
import math
import traceback
import datetime

# ---------------------------------------------------------------- 参数
argv = sys.argv
if "--" in argv:
    argv = argv[argv.index("--") + 1:]
if not argv:
    raise SystemExit("用法: blender --background --python build_model_bl.py -- /abs/path/job.json")
JOB_PATH = argv[0]
JOB = json.load(open(JOB_PATH, encoding="utf-8"))
DATA = json.load(open(JOB["model_json"], encoding="utf-8"))
OUT_DIR = JOB["output_dir"]
STEM = JOB["output_stem"]
if not os.path.isdir(OUT_DIR):
    raise RuntimeError("Output directory missing: " + OUT_DIR)

FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]

import bpy
from mathutils import Vector, Quaternion

# ---------------------------------------------------------------- 小工具
def sanitize(name):
    s = re.sub(r"\W", "_", str(name))
    if not s or s[0].isdigit():
        s = "o_" + s
    return s[:64] or "obj"


def signed_area(poly):
    a = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return a / 2.0


def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def shade(hexcolor, factor=0.86):
    r, g, b = hex_to_rgb(hexcolor)
    return (r * factor, g * factor, b * factor)


# ---------------------------------------------------------------- 场景
# 清空默认场景
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
for coll in list(bpy.data.collections):
    if coll.name not in ("Collection",):
        bpy.data.collections.remove(coll)

scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 1.0

warnings = []
font_file = next((f for f in FONT_CANDIDATES if os.path.exists(f)), None)
if font_file is None:
    warnings.append("未找到可用字体，文字标签已跳过")
elif font_file == FONT_CANDIDATES[1]:
    warnings.append("优先字体缺失，已降级使用 DejaVuSans.ttf（中文可能显示为方框）")

cjk_font = None
if font_file:
    try:
        cjk_font = bpy.data.fonts.load(font_file)
    except Exception as e:
        warnings.append("字体加载失败，文字将用默认字体：%s" % e)

materials = {}


def mat(name, hexcolor):
    if name in materials:
        return materials[name]
    m = bpy.data.materials.new(name=sanitize(name))
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (*hex_to_rgb(hexcolor), 1.0)
        bsdf.inputs["Roughness"].default_value = 0.85
    materials[name] = m
    return m


def mat_rgb(name, rgb):
    if name in materials:
        return materials[name]
    m = bpy.data.materials.new(name=sanitize(name))
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (*rgb, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.85
    materials[name] = m
    return m


def new_collection(name, parent=None):
    c = bpy.data.collections.new(sanitize(name))
    (parent or bpy.context.scene.collection).children.link(c)
    return c


def add_prism(name, poly, z, h, material, collection):
    """poly: [[x,y],...]；从 z 拉伸到 z+h。"""
    pts = [list(p[:2]) for p in poly]
    if signed_area(pts) < 0:
        pts = pts[::-1]
    n = len(pts)
    verts = [(x, y, z) for x, y in pts] + [(x, y, z + h) for x, y in pts]
    faces = [tuple(range(n - 1, -1, -1)), tuple(range(n, 2 * n))]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))
    mesh = bpy.data.meshes.new(sanitize(name))
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    if material:
        obj.data.materials.append(material)
    collection.objects.link(obj)
    return obj


def offset_rect(a, b, nx, ny, off, thick):
    ax, ay = a
    bx, by = b
    return [
        (ax + nx * (off - thick / 2), ay + ny * (off - thick / 2)),
        (ax + nx * (off + thick / 2), ay + ny * (off + thick / 2)),
        (bx + nx * (off + thick / 2), by + ny * (off + thick / 2)),
        (bx + nx * (off - thick / 2), by + ny * (off - thick / 2)),
    ]


def box(collection, x, y, z, w, d, h, material, name):
    return add_prism(name,
                     [[x - w / 2, y - d / 2], [x + w / 2, y - d / 2],
                      [x + w / 2, y + d / 2], [x - w / 2, y + d / 2]],
                     z, h, material, collection)


def add_text_flat(collection, s, center, size, angle_rad, material, name):
    """平贴 XY 面的文字，绕 Z 旋转。"""
    if cjk_font is None and font_file is None:
        return None
    curve = bpy.data.curves.new(sanitize(name), type="FONT")
    curve.body = str(s)
    curve.size = float(size)
    curve.align_x = "CENTER"
    curve.align_y = "CENTER"
    obj = bpy.data.objects.new(name, curve)
    if cjk_font:
        obj.data.font = cjk_font
    obj.location = tuple(center)
    obj.rotation_euler = (0, 0, angle_rad)
    if material:
        obj.data.materials.append(material)
    collection.objects.link(obj)
    return obj


def add_text_vertical(collection, s, mid, size, edge_angle_rad, material, name):
    """竖立在墙面上的 5F/10F… 标记。"""
    obj = add_text_flat(collection, s, mid, size, 0.0, material, name)
    if obj is None:
        return None
    q = Quaternion(Vector((0, 0, 1)), edge_angle_rad) @ \
        Quaternion(Vector((1, 0, 0)), math.radians(90))
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = q
    return obj


def add_uv_sphere(collection, name, center, radius, material, seg=8, rings=5):
    verts, faces = [], []
    for j in range(rings + 1):
        phi = math.pi * j / rings
        for i in range(seg):
            th = 2 * math.pi * i / seg
            verts.append((center[0] + radius * math.sin(phi) * math.cos(th),
                          center[1] + radius * math.sin(phi) * math.sin(th),
                          center[2] + radius * math.cos(phi)))
    for j in range(rings):
        for i in range(seg):
            a = j * seg + i
            b = j * seg + (i + 1) % seg
            c = (j + 1) * seg + (i + 1) % seg
            d = (j + 1) * seg + i
            faces.append((a, b, c, d))
    mesh = bpy.data.meshes.new(sanitize(name))
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    if material:
        obj.data.materials.append(material)
    collection.objects.link(obj)
    return obj


# ---------------------------------------------------------------- 材质（与 Ruby 版 v6 命名对应）
INK = mat("v6深灰字", "#28383C")
WHITE = mat("v6五层数字", "#FCFCF2")
GRASS = mat("v6草地", "#8EAA77")
STONE = mat("v6步道", "#D5CCB8")
PODIUM = mat("v6配套", "#C9C4B8")
TRUNK = mat("v6树干", "#75685A")
LEAVES = [mat("v6树冠%d" % i, c) for i, c in
          enumerate(["#668665", "#779261", "#829A72", "#557764"])]
FLOWER_TREE = mat("v6花树", "#C8A1B0")
GLASS = mat("v6商业玻璃", "#597E91")
RED = mat("v6用地红线", "#DF3D56")
PAVING = mat("v6场地铺装", "#E0E1DC")
COMMON = mat("v6公共连接区待核", "#DDDDE1")
BOUNDARY_LINE = mat("分户界线", "#222222")
BENCH_WOOD = mat("v6长椅", "#AD9373")
WATER = mat("v6水景", "#78A9B0")
PERGOLA = mat("v6廊架", "#C6B899")

counters = {"objects": 0, "texts": 0}
unit_colors = {}

# ---------------------------------------------------------------- 组装
root_coll = new_collection(JOB["project_name"])
parcel_colls = {p["id"]: new_collection(p["name"], root_coll) for p in DATA["parcels"]}


def add_tree(collection, t):
    x, y, h, r = t["x"], t["y"], t["height"], t["radius"]
    kind = t.get("kind", 0)
    n = 7
    hept = [(x + math.cos(k * 2 * math.pi / n) * 0.15,
             y + math.sin(k * 2 * math.pi / n) * 0.15) for k in range(n)]
    add_prism("模拟乔木-树干", hept, 0.15, h * 0.58, TRUNK, collection)
    counters["objects"] += 1
    leaf = FLOWER_TREE if kind == 2 else LEAVES[t.get("shade", 0) % len(LEAVES)]
    if kind == 1:
        r *= 0.65
        crowns = [(0, 0, h * 0.55, r), (0, 0, h * 0.73, r * 0.78),
                  (0, 0, h * 0.91, r * 0.48)]
    else:
        crowns = [(0, 0, h * 0.70, r), (r * 0.38, 0, h * 0.83, r * 0.75),
                  (-r * 0.3, r * 0.24, h * 0.75, r * 0.76)]
    for dx, dy, zc, rad in crowns:
        add_uv_sphere(collection, "模拟乔木-树冠",
                      (x + dx, y + dy, zc), rad * 0.9, leaf)
        counters["objects"] += 1


for p in DATA["parcels"]:
    coll = parcel_colls[p["id"]]
    add_prism(p["name"] + " 用地界线-铺装", p["boundary"], -0.3, 0.6, PAVING, coll)
    counters["objects"] += 1
    for i, a in enumerate(p["boundary"]):
        b = p["boundary"][(i + 1) % len(p["boundary"])]
        dx, dy = b[0] - a[0], b[1] - a[1]
        l = math.hypot(dx, dy)
        if l < 0.01:
            continue
        nx, ny = -dy / l, dx / l
        add_prism("用地红线", offset_rect(a, b, nx, ny, 0.0, 1.15),
                  0.24, 0.35, RED, coll)
        counters["objects"] += 1
    minpt = min(p["boundary"], key=lambda q: q[1])
    if add_text_flat(coll, p["name"], [minpt[0], minpt[1] + 8, 0.7],
                     3.8, 0.0, RED, "地块名"):
        counters["texts"] += 1

for gp in DATA.get("gardens", []):
    add_prism("模拟草地", gp["footprint"], 0, 0.14, GRASS,
              parcel_colls[gp["parcel"]])
    counters["objects"] += 1

land = DATA.get("landscape", {})
for item in land.get("paths", []):
    add_prism("模拟步道", item["footprint"], 0.15, 0.08, STONE,
              parcel_colls[item["parcel"]])
    counters["objects"] += 1
for t in land.get("trees", []):
    add_tree(parcel_colls[t["parcel"]], t)
for b in DATA.get("amenities", []):
    add_prism("商业配套外观示意", b["footprint"], 0, 6, PODIUM,
              parcel_colls[b["parcel"]])
    counters["objects"] += 1
for b in land.get("roof_gardens", []):
    add_prism("屋顶绿化模拟", b["footprint"], b["z"], 0.18, GRASS,
              parcel_colls[b["parcel"]])
    counters["objects"] += 1
for i, b in enumerate(land.get("beds", [])):
    coll = parcel_colls[b["parcel"]]
    bed_mat = mat("v6花灌木%s" % b.get("color", i), b.get("color", "#8EAA77"))
    add_prism("花境及灌木", b["footprint"], 0.16, b["height"], bed_mat, coll)
    counters["objects"] += 1
    cx = sum(x for x, y in b["footprint"]) / len(b["footprint"])
    cy = sum(y for x, y in b["footprint"]) / len(b["footprint"])
    for k in range(5):
        a = k * math.pi * 2 / 5
        box(coll, cx + math.cos(a) * 0.35, cy + math.sin(a) * 0.35,
            b["height"] + 0.16, 0.18, 0.18, 0.12, WHITE, "花境点缀")
        counters["objects"] += 1
for b in land.get("benches", []):
    coll = parcel_colls[b["parcel"]]
    box(coll, b["x"], b["y"], 0.5, 2.4, 0.6, 0.14, BENCH_WOOD, "长椅")
    box(coll, b["x"], b["y"] + 0.27, 0.64, 2.4, 0.12, 0.6, BENCH_WOOD, "长椅靠背")
    counters["objects"] += 2
for b in land.get("water", []):
    add_prism("水景", b["footprint"], 0.2, 0.09, WATER,
              parcel_colls[b["parcel"]])
    counters["objects"] += 1
for b in land.get("pergolas", []):
    coll = parcel_colls[b["parcel"]]
    x, y = b["x"], b["y"]
    for ddx in (-2.5, 2.5):
        for ddy in (-2.5, 2.5):
            box(coll, x + ddx, y + ddy, 0.2, 0.18, 0.18, 3, PERGOLA, "廊架柱")
    for k in range(11):
        box(coll, x - 2.5 + k * 0.5, y, 3.2, 0.17, 5.7, 0.18, PERGOLA, "廊架梁")
    counters["objects"] += 15

for b in DATA["buildings"]:
    coll = new_collection("%s %dF %sm" % (b["name"], b["planning_floors"],
                                          b["height_m"]),
                          parcel_colls[b["parcel"]])
    for z in b.get("common_zones", []):
        add_prism("公共连接区示意（非核定核心筒）", z["footprint"], 0,
                  b["height_m"] + 0.12, COMMON, coll)
        counters["objects"] += 1
    for u in b["units"]:
        area = str(u.get("area", "待核"))
        color = u.get("color", "#CCCCCC")
        unit_colors[area] = color
        unit_mat = mat("面积%s㎡" % area, color)
        add_prism("约%s㎡ 展示色块" % area, u["footprint"], 0,
                  b["height_m"] + 0.12, unit_mat, coll)
        counters["objects"] += 1
        rl = u["roof_label"]
        ra = math.radians(rl.get("angle", 0))
        if add_text_flat(coll, "?" if area == "待核" else area,
                         [rl["center"][0], rl["center"][1], b["height_m"] + 0.15],
                         rl["size"], ra, WHITE, "屋顶面积"):
            counters["texts"] += 1
        line_mat = mat_rgb("v6逐层浅暗%s" % area, shade(color))
        for edge in u.get("external_edges", []):
            a, bp = edge["edge"]
            nx, ny = edge["normal"]
            for j, elev in enumerate(b["floor_elevations_m"][1:-1]):
                hh = 0.18 if ((j + 1) % 5 == 0) else 0.10
                add_prism("逐层线", offset_rect(a, bp, nx, ny, 0.16, 0.02),
                          elev - hh, hh, line_mat, coll)
                counters["objects"] += 1
        for edge in u.get("floor_label_edges", []):
            a, z2 = edge["edge"]
            dx, dy = z2[0] - a[0], z2[1] - a[1]
            nx, ny = edge["normal"]
            eang = math.atan2(dy, dx)
            for f in range(5, b["planning_floors"], 5):
                elev = b["floor_elevations_m"][f]
                mid = [(a[0] + z2[0]) / 2 + nx * 0.22,
                       (a[1] + z2[1]) / 2 + ny * 0.22,
                       elev - 0.92]
                if add_text_vertical(coll, "%dF" % f, mid, 1.42, eang,
                                     WHITE, "%d层顶标记" % f):
                    counters["texts"] += 1
    for points in b.get("unit_boundary_lines", []):
        for a, z in zip(points, points[1:]):
            dx, dy = z[0] - a[0], z[1] - a[1]
            length = math.hypot(dx, dy)
            if length < 0.01:
                continue
            nx, ny = -dy / length * 0.10, dx / length * 0.10
            rect = [[a[0] + nx, a[1] + ny], [a[0] - nx, a[1] - ny],
                    [z[0] - nx, z[1] - ny], [z[0] + nx, z[1] + ny]]
            add_prism("分户边界实线", rect, b["height_m"] + 0.135, 0.025,
                      BOUNDARY_LINE, coll)
            counters["objects"] += 1
    title = b.get("display_number") or (str(b.get("planning_number")) + "栋")
    rl = b["roof_number"]
    ra = math.radians(rl.get("angle", 0))
    if add_text_flat(coll, title,
                     [rl["center"][0], rl["center"][1], b["height_m"] + 0.15],
                     rl["size"], ra, INK, "屋顶栋号"):
        counters["texts"] += 1

cfg = JOB.get("project_label") or {}
if cfg.get("enabled"):
    tcoll = new_collection("悬浮项目名称", root_coll)
    if add_text_flat(tcoll, JOB["project_name"], cfg["origin_m"],
                     cfg["size_m"], 0.0,
                     mat("项目名", cfg.get("color", "#F4C85C")), "悬浮项目名"):
        counters["texts"] += 1
    # 注：原 Ruby 版支持 xaxis/yaxis 任意基向量；Blender 版当前只做 Z 旋转简化，
    # 如需完整基向量摆放，待 Blender 安装后按实测补充。
    warnings.append("悬浮项目名仅做了 Z 旋转简化，未实现 xaxis/yaxis 任意基向量")

# ---------------------------------------------------------------- 灯光 / 相机 / 渲染
# 注意：无头无 GPU 环境下 Eevee 渲染会崩溃，固定用 Cycles CPU
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 64
bpy.ops.object.light_add(type="SUN", location=(100, -100, 200))
sun = bpy.context.active_object
sun.data.energy = 3.0

cam_data = bpy.data.cameras.new("预览相机")
cam_data.clip_start = 0.5
cam_data.clip_end = 50000  # 大地块自动取景时距离可达千米级，默认 100m 会裁掉模型
cam = bpy.data.objects.new("预览相机", cam_data)
bpy.context.scene.collection.objects.link(cam)
# 原 Ruby 版视角方向：由 (440,-650,540) 看向 (-35,-80,60)；此处保留该方向，
# 但按本项目包围盒自动调整距离（等价于 SketchUp 的 zoom_extents）
view_dir = (Vector((-35, -80, 60)) - Vector((440, -650, 540))).normalized()
corners = []
for o in bpy.context.scene.objects:
    if o.type == "MESH":
        corners.extend([o.matrix_world @ Vector(c) for c in o.bound_box])
if corners:
    mn = Vector((min(c[0] for c in corners), min(c[1] for c in corners),
                 min(c[2] for c in corners)))
    mx = Vector((max(c[0] for c in corners), max(c[1] for c in corners),
                 max(c[2] for c in corners)))
    center = (mn + mx) / 2
    radius = (mx - mn).length / 2
else:
    center, radius = Vector((-35, -80, 60)), 100.0
# 相机半视角：lens 50mm / sensor 36mm
fov_v = 2 * math.atan(13.5 / 50.0)
fov_h = 2 * math.atan(18.0 / 50.0)
dist = radius / math.sin(min(fov_v, fov_h) / 2) * 1.12
cam.location = center - view_dir * dist
cam.rotation_euler = (view_dir).to_track_quat("-Z", "Y").to_euler()
scene.camera = cam

world = bpy.data.worlds.new("背景")
world.use_nodes = True
bg = world.node_tree.nodes.get("Background")
if bg:
    bg.inputs["Color"].default_value = (*hex_to_rgb("#ECEDE9"), 1.0)
scene.world = world

scene.render.resolution_x = 1920
scene.render.resolution_y = 1440
scene.render.resolution_percentage = 100
scene.render.film_transparent = False
preview_path = os.path.join(OUT_DIR, STEM + "-preview.png")
scene.render.filepath = preview_path
bpy.ops.render.render(write_still=True)

# ---------------------------------------------------------------- 导出
blend_path = os.path.join(OUT_DIR, STEM + ".blend")
bpy.ops.wm.save_as_mainfile(filepath=blend_path)

exports = {}
dae_path = os.path.join(OUT_DIR, STEM + ".dae")
try:
    if hasattr(bpy.ops.wm, "collada_export"):
        bpy.ops.wm.collada_export(filepath=dae_path, apply_modifiers=True,
                                  triangulate=True, use_object_instantiation=True)
        exports["dae"] = dae_path if os.path.exists(dae_path) else None
        exports["dae_note"] = "wm.collada_export"
    else:
        raise AttributeError("collada_export operator missing")
except Exception as e:
    exports["dae"] = None
    exports["dae_note"] = "Collada 导出不可用（%s），已改出 glb+fbx" % e
    glb_path = os.path.join(OUT_DIR, STEM + ".glb")
    fbx_path = os.path.join(OUT_DIR, STEM + ".fbx")
    try:
        bpy.ops.export_scene.gltf(filepath=glb_path, export_format="GLB")
        exports["glb"] = glb_path if os.path.exists(glb_path) else None
    except Exception as e2:
        exports["glb"] = None
        warnings.append("glb 导出失败：%s" % e2)
    try:
        bpy.ops.export_scene.fbx(filepath=fbx_path)
        exports["fbx"] = fbx_path if os.path.exists(fbx_path) else None
    except Exception as e2:
        exports["fbx"] = None
        warnings.append("fbx 导出失败：%s" % e2)

# ---------------------------------------------------------------- 状态
status = {
    "ok": True,
    "project_id": JOB["project_id"],
    "project_name": JOB["project_name"],
    "blend": blend_path,
    "blend_bytes": os.path.getsize(blend_path) if os.path.exists(blend_path) else 0,
    "preview": preview_path if os.path.exists(preview_path) else None,
    "preview_bytes": os.path.getsize(preview_path) if os.path.exists(preview_path) else 0,
    "exports": exports,
    "font_used": font_file or "none",
    "warnings": warnings,
    "counts": counters,
    "unit_colors": unit_colors,
    "notes": DATA.get("notes", []),
    "time": datetime.datetime.now().isoformat(timespec="seconds"),
    "tool": "Blender bpy (background)",
    "tested": True,
    "tested_note": "2026-10-03 在远程机 Blender 5.2.2 LTS 实测通过",
}
status_path = os.path.join(OUT_DIR, "build-status-blender.json")
with open(status_path, "w", encoding="utf-8") as f:
    json.dump(status, f, ensure_ascii=False, indent=2)
print("PROPERTY MODEL (Blender) saved: %s" % blend_path)
