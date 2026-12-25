# FreeCAD / Blender 工具链运行说明

本文件对应原 `references/runbook.md` 的 SketchUp 流程在 Linux 上的移植。
SketchUp 没有 Linux 桌面版，参数化生成改由 FreeCAD（无头几何）+ Blender（视觉/渲染/导出）完成。
流程前两步（材料盘点、二维轮廓与分户确认）与原 runbook 完全一致，仍按 `partition-review.md` 执行。

## 环境

- Python3 + Shapely（prepare/validate，与原来相同）
- FreeCAD 1.1.4：`~/workspace/tools/freecadcmd`（无头 console 模式，无 GUI、无 ViewObject）
- Blender 5.2.2 LTS：`~/workspace/tools/blendercmd --background`（无头渲染）
  - 渲染前须保证 `libEGL.so.1` 可用（否则 render 时 abort；可用 `dpkg -i libegl1*.deb` 直接装）
  - 渲染引擎固定为 Cycles CPU（无头无 GPU 环境下 Eevee 会 segfault）
- 中文字体：优先 `/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc`，
  缺失时降级 `/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf`（会在状态中注明）

## 命令（路径替换为本机绝对路径）

```sh
# 1. 参数整理（与原来相同）
python3 scripts/prepare_model.py input.json prepared-model.json

# 2. 参数校验（与原来相同）
python3 scripts/validate_model.py prepared-model.json

# 3. FreeCAD 无头生成几何：输出 .FCStd + .step + build-status.json
#    （用环境变量传参：freecadcmd 会把 .json 参数当作待打开文件）
PROPERTY_MODEL_JOB=/absolute/path/job.json ~/workspace/tools/freecadcmd scripts/build_model_fc.py

# 4. Blender 生成完整视觉模型：输出 .blend + 预览 PNG + .dae（或 .glb/.obj）+ build-status-blender.json
blender --background --python scripts/build_model_bl.py -- /absolute/path/job.json
```

`templates/job.json` 字段与原来一致：
`project_id / project_name / model_json / output_dir / output_stem / project_label`。
输出目录需预先创建。`project_label.enabled` 默认 false。

## 与原 runbook 的关键差异

1. **单位**：原 Ruby 版 SketchUp 内部单位是英寸，脚本里有 `I=39.37` 换算；
   FreeCAD/Blender 直接使用米，JSON 里的米制坐标不再换算。

2. **颜色与材质**：FreeCAD 无头模式没有 ViewObject，**不能设置 ShapeColor/材质**，
   几何体只按"项目/地块/楼栋/户"分组命名。颜色与材质统一由 Blender 步骤完成
   （按 unit color 建 Principled BSDF 材质，逐层线用 0.86 加深色）。
   FreeCAD 的 build-status.json 会如实记录"颜色未应用（无头模式限制），几何已生成"。

3. **文字**：FreeCAD 版用 `Draft.makeShapeString` 生成平面字形（无厚度）；
   Blender 版用 text 物体。字体加载失败时会跳过文字并在状态中记录，不伪造。

4. **图层/标签**：SketchUp 的 layers/tags 在 FreeCAD 中不存在，改用
   `App::DocumentObjectGroup` 分组，Label 沿用中文命名；Blender 版用 Collection 分组。

5. **导出格式**：
   - FreeCAD 版输出 `.FCStd`（可编辑）+ `.step`（用 Import 模块导出）；
     DAE 是否可导出由运行时实测决定并在状态中如实记录，不伪造"已导出 DAE"。
   - Blender 版输出 `.blend` + 1920x1440 预览 PNG；Blender 5.x 已移除 Collada
     导出器（实测 `bpy.ops.export_scene` 仅有 fbx/gltf），故出 `.glb` + `.fbx`；
     若未来版本恢复 collada_export，脚本会优先出 `.dae`。实际格式以
     build-status-blender.json 的 exports 记录为准。

6. **相机视角**：原 Ruby 版设置相机 `(440,-650,540)` 看向 `(-35,-80,60)` 后做
   zoom_extents；Blender 版保留该**视角方向**，但按本项目包围盒自动计算距离
   （等价于 zoom_extents），任何项目尺寸都能正常取景。FreeCAD 无头模式无相机概念。

7. **奥维导入与地图验收**：仍需在奥维桌面端实际完成。`build-status.json` 的 ok
   只代表"几何/文件已生成"，绝不等于"地图验收完成"——这一点与原 runbook 一致。

8. **树冠**：原 Ruby 版是 4 环 16 边形的 loft 低多边形树冠；
   FreeCAD 版简化为叠放截锥体，Blender 版简化为低多边形球体。
   均为示意性园林，不代表实际景观设计。

## freecadcmd 已知坑（已在脚本内处理，记录备查）

1. freecadcmd 以模块方式 exec 脚本，`__name__` 是模块名而非 `"__main__"`：
   脚本结尾不要用 `if __name__ == "__main__"` 守卫，直接调用 main()。
2. 不要把 job.json 作为命令行参数传给 freecadcmd（会被当作待打开文件，
   且中文名 JSON 会触发 ascii 解码报错）：用环境变量
   `PROPERTY_MODEL_JOB=/abs/path/job.json` 传参（沿用原 Ruby 版 `$property_model_job` 思路）。
3. freecadcmd 内 Python 的 `sys.getfilesystemencoding()` 为 ascii，
   中文路径不能直接 `os.path.exists/getsize`：脚本内改用 `os.listdir`
  （surrogateescape 可往返）匹配后缀取文件大小；`print` 只输出 ASCII。
4. 无头模式没有 ViewObject：不要尝试设置 ShapeColor/材质，会崩溃；
   颜色与材质一律留给 Blender 步骤。

## 测试约定（铁律）

- 只允许用 `examples/minimal-input.json`（合成双户测试数据）做流程测试。
- `examples/yide-v6.json` 是颐德案例的真实参数，**绝不能**当作新项目的参数使用，
  也不得复制其坐标/朝向/层高/分户。
- 任何做不到的步骤（如 Blender 未安装、DAE 导出不支持）必须在 build-status 中
  如实记录为未完成/不支持，不得把"脚本通过"说成"地图验收完成"。
