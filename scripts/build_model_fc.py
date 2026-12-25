# -*- coding: utf-8 -*-
"""
build_model_fc.py -- FreeCAD 无头版楼盘体块模型生成器

移植自 property-massing-sketchup-ovital/scripts/build_model.rb（SketchUp Ruby 版）。
几何逻辑与 Ruby 版一一对应（棱柱/红线 ribbon/楼栋拉伸/逐层线/分户界线/文字标签），
单位直接使用米（SketchUp 版内部是英寸，FreeCAD/Blender 直接用米，无需换算）。

用法：
    PROPERTY_MODEL_JOB=/abs/path/job.json ~/workspace/tools/freecadcmd build_model_fc.py
    （用环境变量传参：freecadcmd 会把 .json 参数当作待打开文件处理，
    故沿用原 Ruby 版 $property_model_job 的思路）

job.json 字段与 templates/job.json 一致：
    project_id / project_name / model_json / output_dir / output_stem / project_label

无头模式限制（如实记录，不伪造）：
- 没有 ViewObject，不能设置 ShapeColor / 材质 / 渲染：颜色与材质留给 Blender 步骤。
- 图层（SketchUp layers/tags）在 FreeCAD 中不存在，改用 App::DocumentObjectGroup 分组，
  按"项目/地块/楼栋/户"命名，标签（Label）沿用 Ruby 版的中文命名。
- 文字用 Draft.makeShapeString 生成平面字形；若字体或 Draft 不可用则跳过并记录。
- DAE 导出：freecadcmd 的 Import 模块是否支持 DAE 由运行时实测决定，如实记录，
  不伪造"已导出 DAE"。

输出：
    <output_stem>.FCStd 、 <output_stem>.step 、 build-status.json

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

# ---------------------------------------------------------------- 字体
FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",  # 优先：思源宋体 Bold（中文）
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",        # 兜底：DejaVu
]

# ---------------------------------------------------------------- 小工具
def sanitize(name):
    """FreeCAD 内部对象名只允许 ASCII；Label 另行设置中文。"""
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


def main():
    warnings = []
    job_path = os.environ.get("PROPERTY_MODEL_JOB") or \
        (sys.argv[1] if len(sys.argv) > 1 else None)
    if not job_path:
        print("用法: PROPERTY_MODEL_JOB=/abs/path/job.json freecadcmd build_model_fc.py",
              file=sys.stderr)
        sys.exit(2)
    job = json.loads(open(job_path, encoding="utf-8").read())
    project_id = job["project_id"]
    project_name = job["project_name"]
    data = json.loads(open(job["model_json"], encoding="utf-8").read())
    out_dir = job["output_dir"]
    stem = job["output_stem"]
    if not os.path.isdir(out_dir):
        raise RuntimeError("Output directory missing: %s" % out_dir)

    import FreeCAD
    import Part

    # Draft 只用于文字；不可用则跳过文字并记录
    draft_ok = True
    try:
        import Draft  # noqa: F401
    except Exception as e:  # pragma: no cover
        draft_ok = False
        warnings.append("Draft 模块不可用，文字标签已跳过：%s" % e)

    font_file = next((f for f in FONT_CANDIDATES if os.path.exists(f)), None)
    if font_file is None:
        warnings.append("未找到可用字体，文字标签已跳过")
    font_note = font_file or "none"
    if font_file == FONT_CANDIDATES[1]:
        warnings.append("优先字体缺失，已降级使用 DejaVuSans.ttf（中文可能显示为方框）")

    doc = FreeCAD.newDocument(sanitize(project_id))
    FreeCAD.setActiveDocument(doc.Name)
    doc.Comment = "；".join(data.get("notes", []))

    counters = {"objects": 0, "texts": 0, "texts_skipped": 0}
    unit_colors = {}   # area -> color，供 Blender 步骤使用
    text_failed = False

    # ------------------------------------------------------------ 基础构造
    def new_group(name, parent=None):
        g = doc.addObject("App::DocumentObjectGroup", sanitize(name))
        g.Label = name
        if parent is not None:
            parent.addObject(g)
        return g

    def prism(parent, poly, z, h, label):
        """poly: [[x,y],...]（不闭合也行）；从 z 拉伸到 z+h。"""
        pts = [list(p[:2]) for p in poly]
        if signed_area(pts) < 0:
            pts = pts[::-1]
        wire = Part.makePolygon([FreeCAD.Vector(x, y, z) for x, y in pts] +
                                [FreeCAD.Vector(pts[0][0], pts[0][1], z)])
        try:
            face = Part.Face(wire)
        except Exception as e:
            raise RuntimeError("Invalid face for %s: %s" % (label, e))
        solid = face.extrude(FreeCAD.Vector(0, 0, h))
        obj = doc.addObject("Part::Feature", sanitize(label))
        obj.Shape = solid
        obj.Label = label
        parent.addObject(obj)
        counters["objects"] += 1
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

    def box(parent, x, y, z, w, d, h, label):
        return prism(parent,
                     [[x - w / 2, y - d / 2], [x + w / 2, y - d / 2],
                      [x + w / 2, y + d / 2], [x - w / 2, y + d / 2]],
                     z, h, label)

    # ------------------------------------------------------------ 文字
    def add_text_flat(parent, s, center, size, angle_rad, label):
        """屋顶/地块文字：平贴 XY 面，绕 Z 旋转 angle_rad，中心对齐。"""
        nonlocal text_failed
        if not draft_ok or not font_file or text_failed:
            counters["texts_skipped"] += 1
            return None
        try:
            obj = Draft.makeShapeString(str(s), font_file, float(size))
            bb = obj.Shape.BoundBox
            pre = FreeCAD.Placement(FreeCAD.Vector(-bb.Center.x, -bb.Center.y, -bb.ZMin),
                                    FreeCAD.Rotation())
            rot = FreeCAD.Placement(FreeCAD.Vector(),
                                    FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1),
                                                     math.degrees(angle_rad)))
            post = FreeCAD.Placement(FreeCAD.Vector(*center), FreeCAD.Rotation())
            obj.Placement = post * rot * pre
            obj.Label = label
            parent.addObject(obj)
            counters["texts"] += 1
            return obj
        except Exception as e:
            text_failed = True
            counters["texts_skipped"] += 1
            warnings.append("文字生成失败（已跳过后续文字）：%s" % e)
            return None

    def add_text_vertical(parent, s, mid, size, edge_angle_rad, label):
        """5F/10F… 层顶标记：竖立在墙面平面（X 沿墙边方向，Y 朝上为世界 Z）。"""
        nonlocal text_failed
        if not draft_ok or not font_file or text_failed:
            counters["texts_skipped"] += 1
            return None
        try:
            obj = Draft.makeShapeString(str(s), font_file, float(size))
            bb = obj.Shape.BoundBox
            pre = FreeCAD.Placement(FreeCAD.Vector(-bb.Center.x, -bb.Center.y, -bb.ZMin),
                                    FreeCAD.Rotation())
            # 先绕 X 转 90° 让文字竖立（文字 Y -> 世界 Z），再绕世界 Z 对齐墙边方向
            rx = FreeCAD.Rotation(FreeCAD.Vector(1, 0, 0), 90.0)
            rz = FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), math.degrees(edge_angle_rad))
            post = FreeCAD.Placement(FreeCAD.Vector(*mid), FreeCAD.Rotation())
            obj.Placement = post * FreeCAD.Placement(FreeCAD.Vector(), rz) \
                * FreeCAD.Placement(FreeCAD.Vector(), rx) * pre
            obj.Label = label
            parent.addObject(obj)
            counters["texts"] += 1
            return obj
        except Exception as e:
            text_failed = True
            counters["texts_skipped"] += 1
            warnings.append("文字生成失败（已跳过后续文字）：%s" % e)
            return None

    # ------------------------------------------------------------ 树（简化）
    def add_tree(parent, t):
        x, y, h, r = t["x"], t["y"], t["height"], t["radius"]
        kind = t.get("kind", 0)
        trunk_r = 0.15
        hept = [(x + math.cos(k * 2 * math.pi / 7) * trunk_r,
                 y + math.sin(k * 2 * math.pi / 7) * trunk_r) for k in range(7)]
        prism(parent, hept, 0.15, h * 0.58, "模拟乔木-树干")
        if kind == 1:
            r *= 0.65
            crowns = [(0, 0, h * 0.55, r), (0, 0, h * 0.73, r * 0.78),
                      (0, 0, h * 0.91, r * 0.48)]
        else:
            crowns = [(0, 0, h * 0.70, r), (r * 0.38, 0, h * 0.83, r * 0.75),
                      (-r * 0.3, r * 0.24, h * 0.75, r * 0.76)]
        # 原 Ruby 版是 4 环 16 边形 loft 树冠；无头简化为叠放的截锥体
        rings = [(-0.8, 0.32), (-0.25, 0.97), (0.35, 0.86), (0.85, 0.18)]
        for ci, (dx, dy, zc, rad) in enumerate(crowns):
            for (zz0, rr0), (zz1, rr1) in zip(rings, rings[1:]):
                z0, z1 = zc + zz0 * rad, zc + zz1 * rad
                cone = Part.makeCylinder(rad * rr1, rad * rr0, z1 - z0,
                                         FreeCAD.Vector(x + dx, y + dy, z0),
                                         FreeCAD.Vector(0, 0, 1))
                obj = doc.addObject("Part::Feature", sanitize("crown_%d_%d" % (ci, zz0)))
                obj.Shape = cone
                obj.Label = "模拟乔木-树冠"
                parent.addObject(obj)
                counters["objects"] += 1

    # ------------------------------------------------------------ 组装
    root = new_group(project_name)
    parcel_groups = {}
    for p in data["parcels"]:
        parcel_groups[p["id"]] = new_group(p["name"], root)

    for p in data["parcels"]:
        g = new_group(p["name"] + " 用地界线", parcel_groups[p["id"]])
        prism(g, p["boundary"], -0.3, 0.6, "场地铺装")
        for i, a in enumerate(p["boundary"]):
            b = p["boundary"][(i + 1) % len(p["boundary"])]
            dx, dy = b[0] - a[0], b[1] - a[1]
            l = math.hypot(dx, dy)
            if l < 0.01:
                continue
            nx, ny = -dy / l, dx / l
            prism(g, offset_rect(a, b, nx, ny, 0.0, 1.15), 0.24, 0.35, "用地红线")
        minpt = min(p["boundary"], key=lambda q: q[1])
        add_text_flat(g, p["name"], [minpt[0], minpt[1] + 8, 0.7], 3.8, 0.0, "地块名")

    for gp in data.get("gardens", []):
        g = parcel_groups[gp["parcel"]]
        prism(g, gp["footprint"], 0, 0.14, "模拟草地")

    land = data.get("landscape", {})
    for item in land.get("paths", []):
        prism(parcel_groups[item["parcel"]], item["footprint"], 0.15, 0.08, "模拟步道")
    for t in land.get("trees", []):
        add_tree(parcel_groups[t["parcel"]], t)
    for b in data.get("amenities", []):
        prism(parcel_groups[b["parcel"]], b["footprint"], 0, 6, "商业配套外观示意")
    for b in land.get("roof_gardens", []):
        prism(parcel_groups[b["parcel"]], b["footprint"], b["z"], 0.18, "屋顶绿化模拟")
    for b in land.get("beds", []):
        g = parcel_groups[b["parcel"]]
        prism(g, b["footprint"], 0.16, b["height"], "花境及灌木")
        cx = sum(x for x, y in b["footprint"]) / len(b["footprint"])
        cy = sum(y for x, y in b["footprint"]) / len(b["footprint"])
        for k in range(5):
            a = k * math.pi * 2 / 5
            box(g, cx + math.cos(a) * 0.35, cy + math.sin(a) * 0.35,
                b["height"] + 0.16, 0.18, 0.18, 0.12, "花境点缀")
    for b in land.get("benches", []):
        e = parcel_groups[b["parcel"]]
        box(e, b["x"], b["y"], 0.5, 2.4, 0.6, 0.14, "长椅")
        box(e, b["x"], b["y"] + 0.27, 0.64, 2.4, 0.12, 0.6, "长椅靠背")
    for b in land.get("water", []):
        prism(parcel_groups[b["parcel"]], b["footprint"], 0.2, 0.09, "水景")
    for b in land.get("pergolas", []):
        e = parcel_groups[b["parcel"]]
        x, y = b["x"], b["y"]
        for ddx in (-2.5, 2.5):
            for ddy in (-2.5, 2.5):
                box(e, x + ddx, y + ddy, 0.2, 0.18, 0.18, 3, "廊架柱")
        for i in range(11):
            box(e, x - 2.5 + i * 0.5, y, 3.2, 0.17, 5.7, 0.18, "廊架梁")

    for b in data["buildings"]:
        bg = new_group("%s %dF %sm" % (b["name"], b["planning_floors"], b["height_m"]),
                       parcel_groups[b["parcel"]])
        for z in b.get("common_zones", []):
            prism(bg, z["footprint"], 0, b["height_m"] + 0.12,
                  "公共连接区示意（非核定核心筒）")
        for u in b["units"]:
            area = str(u.get("area", "待核"))
            color = u.get("color")
            if color:
                unit_colors[area] = color
            prism(bg, u["footprint"], 0, b["height_m"] + 0.12,
                  "约%s㎡ 展示色块" % area)
            rl = u["roof_label"]
            ra = math.radians(rl.get("angle", 0))
            add_text_flat(bg, "?" if area == "待核" else area,
                          [rl["center"][0], rl["center"][1], b["height_m"] + 0.15],
                          rl["size"], ra, "屋顶面积（平贴无底板）")
            # 逐层暗线：每条外墙边、每个内部层高处贴墙细盒；每 5 层加高
            for edge in u.get("external_edges", []):
                a, bp = edge["edge"]
                nx, ny = edge["normal"]
                for j, elev in enumerate(b["floor_elevations_m"][1:-1]):
                    hh = 0.18 if ((j + 1) % 5 == 0) else 0.10
                    prism(bg, offset_rect(a, bp, nx, ny, 0.16, 0.02),
                          elev - hh, hh, "逐层线")
            # 5F/10F… 层顶标记
            for edge in u.get("floor_label_edges", []):
                a, z2 = edge["edge"]
                dx, dy = z2[0] - a[0], z2[1] - a[1]
                l = math.hypot(dx, dy)
                nx, ny = edge["normal"]
                eang = math.atan2(dy, dx)
                for f in range(5, b["planning_floors"], 5):
                    elev = b["floor_elevations_m"][f]
                    mid = [(a[0] + z2[0]) / 2 + nx * 0.22,
                           (a[1] + z2[1]) / 2 + ny * 0.22,
                           elev - 0.92]
                    add_text_vertical(bg, "%dF" % f, mid, 1.42, eang,
                                      "%d层顶标记" % f)
        for points in b.get("unit_boundary_lines", []):
            for a, z in zip(points, points[1:]):
                dx, dy = z[0] - a[0], z[1] - a[1]
                length = math.hypot(dx, dy)
                if length < 0.01:
                    continue
                nx, ny = -dy / length * 0.10, dx / length * 0.10
                rect = [[a[0] + nx, a[1] + ny], [a[0] - nx, a[1] - ny],
                        [z[0] - nx, z[1] - ny], [z[0] + nx, z[1] + ny]]
                prism(bg, rect, b["height_m"] + 0.135, 0.025, "分户边界实线")
        title = b.get("display_number") or (str(b.get("planning_number")) + "栋")
        rl = b["roof_number"]
        ra = math.radians(rl.get("angle", 0))
        add_text_flat(bg, title,
                      [rl["center"][0], rl["center"][1], b["height_m"] + 0.15],
                      rl["size"], ra, "屋顶栋号（平贴无底板）")

    # 悬浮项目名（默认 disabled）
    cfg = job.get("project_label") or {}
    if cfg.get("enabled"):
        tg = new_group("悬浮项目名称 无底板", root)
        xa, ya = [float(v) for v in cfg["xaxis"]], [float(v) for v in cfg["yaxis"]]
        za = [xa[1] * ya[2] - xa[2] * ya[1],
              xa[2] * ya[0] - xa[0] * ya[2],
              xa[0] * ya[1] - xa[1] * ya[0]]
        basis = FreeCAD.Matrix(xa[0], ya[0], za[0], 0,
                               xa[1], ya[1], za[1], 0,
                               xa[2], ya[2], za[2], 0,
                               0, 0, 0, 1)
        try:
            obj = Draft.makeShapeString(str(job["project_name"]), font_file,
                                        float(cfg["size_m"]))
            bb = obj.Shape.BoundBox
            pre = FreeCAD.Placement(FreeCAD.Vector(-bb.Center.x, -bb.Center.y,
                                                   -bb.ZMin), FreeCAD.Rotation())
            post = FreeCAD.Placement(FreeCAD.Vector(*[float(v) for v in cfg["origin_m"]]),
                                     FreeCAD.Rotation())
            obj.Placement = post * FreeCAD.Placement(FreeCAD.Vector(),
                                                     FreeCAD.Rotation(basis)) * pre
            obj.Label = "悬浮项目名称"
            tg.addObject(obj)
            counters["texts"] += 1
        except Exception as e:
            warnings.append("悬浮项目名生成失败：%s" % e)
            counters["texts_skipped"] += 1

    # ------------------------------------------------------------ 输出
    warnings.append("颜色未应用（无头模式无 ViewObject，不能设 ShapeColor），几何已生成；"
                    "颜色与材质由 Blender 步骤完成。")

    def dir_file_size(suffix):
        """freecadcmd 内 Python 文件系统编码可能是 ascii，直接用中文路径会失败；
        改用 listdir（surrogateescape 可往返）匹配后缀。"""
        try:
            for f in os.listdir(out_dir):
                if f.endswith(suffix):
                    return os.path.getsize(os.path.join(out_dir, f))
        except Exception:
            pass
        return 0

    fcstd_path = os.path.join(out_dir, stem + ".FCStd")
    doc.saveAs(fcstd_path)

    step_path = os.path.join(out_dir, stem + ".step")
    step_ok, step_note = False, ""
    try:
        import Import
        shapely_objs = [o for o in doc.Objects if hasattr(o, "Shape")]
        Import.export(shapely_objs, step_path)
        step_ok = dir_file_size(".step") > 0
        step_note = "Import.export"
    except Exception as e:
        step_note = "STEP 导出失败：%s" % e
        warnings.append(step_note)

    dae_path = os.path.join(out_dir, stem + ".dae")
    dae_ok, dae_note = False, ""
    try:
        import Import
        Import.export([o for o in doc.Objects if hasattr(o, "Shape")], dae_path)
        if os.path.exists(dae_path) and os.path.getsize(dae_path) > 0:
            dae_ok = True
            dae_note = "Import.export（实测）"
        else:
            dae_note = "Import.export 未产生文件：该扩展名无可用导出器"
    except Exception as e:
        dae_note = "DAE 导出不受支持/失败：%s" % e
    if not dae_ok:
        warnings.append(dae_note)

    status = {
        "ok": True,
        "project_id": project_id,
        "project_name": project_name,
        "fcstd": fcstd_path,
        "fcstd_bytes": dir_file_size(".FCStd"),
        "step": step_path if step_ok else None,
        "step_bytes": dir_file_size(".step") if step_ok else 0,
        "step_note": step_note,
        "dae": dae_path if dae_ok else None,
        "dae_note": dae_note,
        "font_used": font_note,
        "warnings": warnings,
        "counts": counters,
        "unit_colors": unit_colors,
        "notes": data.get("notes", []),
        "time": datetime.datetime.now().isoformat(timespec="seconds"),
        "tool": "FreeCAD %s (freecadcmd headless)" % FreeCAD.Version()[0],
    }
    status_path = os.path.join(out_dir, "build-status.json")
    with open(status_path, "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=2)
    # 控制台可能是 ASCII 编码，print 只用 ASCII
    print("PROPERTY MODEL (FreeCAD) saved OK: %s" % fcstd_path.encode(
        "ascii", "replace").decode("ascii"))


# 注意：freecadcmd 以模块方式 exec 脚本，__name__ 为模块名而非 "__main__"，
# 故此处无条件执行 main()（本文件作为脚本使用，不作库导入）。
try:
    main()
except Exception:
        err = traceback.format_exc()
        print(err, file=sys.stderr)
        try:
            jp = os.environ.get("PROPERTY_MODEL_JOB")
            job = json.loads(open(jp, encoding="utf-8").read()) if jp else {}
            out_dir = job.get("output_dir", "/tmp")
            os.makedirs(out_dir, exist_ok=True)
            with open(os.path.join(out_dir, "build-status.json"), "w",
                      encoding="utf-8") as f:
                json.dump({"ok": False, "error": err.splitlines()[-1:],
                           "traceback": err.splitlines()[-8:]}, f,
                          ensure_ascii=False, indent=2)
        except Exception:
            pass
        sys.exit(1)
