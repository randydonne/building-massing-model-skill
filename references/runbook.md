# 通用运行说明

## 环境

Python3 + Shapely；PDF判读可选PyMuPDF。SketchUp桌面具备Ruby Console和DAE导出；奥维桌面具备模型导入。中文字体示例Heiti SC仅适合相应机器，跨平台改为实际安装字体，并测试字形。不要假设WorkBuddy拥有与Codex同名的工具。

## 输入JSON

最小可执行文件见examples/minimal-input.json。坐标全为本地米制，x/y平面、z向上；经纬度单独放地图设置，不能混进几何。每个多边形点不重复末点；逆时针、无自交、避免小于0.001m的重复点；不能用大容差抹掉阳台。

parcels: id/name/boundary。
buildings: id/name/parcel/planning_number/display_number/planning_floors/footprint/roof_rotation_deg/partition_review；units含area字符串、color十六进制、footprint；common_zones含footprint。所有unit和common合起来恰好覆盖整栋。
层高提供floor_heights_m完整逐层数组，或typical_floor_height_m和top_floor_height_m（仅顶层特殊）。缺值先澄清不能默猜。
可选gardens/amenities条目均含parcel/footprint；landscape.paths同结构。默认空装饰数组；新版仅支持简单园林，复杂景观要另审。
源图文件、页号、比例尺、原点、北向、坐标变换应另存source-map.json；不同项目不可继承示例坐标。

## 命令（路径替换为本机绝对路径）

```sh
python3 scripts/prepare_model.py input.json prepared-model.json
python3 scripts/validate_model.py prepared-model.json
```

prepare_model不会生成分户线，只整理已经判读的分区。标签空间不足会报错；调整标签大小/位置，不能改大核心区让字放得下。与单纯几何校验配合目视检查。

复制templates/job.json到项目输出目录，修改project_id/project_name/model_json/output_dir/output_stem，输出目录先创建。项目名默认disabled，需要时设置无底板文字位置/字号/方向，确保不会直接横穿楼群。

在一个空SketchUp文档，或该job输出目录内已有同项目文档的Ruby Console执行：

```ruby
$property_model_job='/absolute/path/job.json'
load '/absolute/path/skill/scripts/build_model.rb'
```

脚本只重建同project_id命名组，其他对象不删除/不隐藏。导出会包含其他可见对象，故新项目优先空文档，修改时核对可见集合。SketchUp仍需GUI执行，不把Ruby当系统ruby脚本运行（系统ruby -c仅语法检查）。

查看build-status.json ok与error，核对SKP/DAE文件时间、非零尺寸、预览。DAE导入要在奥维实际完成；仅状态ok不算地图已交付。

## 跨Agent接力任务示例

“先读这个目录的SKILL.md。新项目图纸在……；面积参考在……；层高……。先核对栋号与轮廓，给二维分色稿；确认后生成SKP和DAE，再导入奥维。最终报告来源、推定项、当前版本和实际导入状态。不要复用颐德经纬度。”

任务移交需带：source-map.json、模型参数、job、确认记录、build-status及最后一张地图截图。接手人先核实现状，不再从聊天回忆坐标。
