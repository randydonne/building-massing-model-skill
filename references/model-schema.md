# 基础参数与验收

实例使用米制局部坐标、+Y为图面北。未来可扩展更多地块；不要把 north/south、七栋或颐德坐标当通用固定值。

- `title`, `version`, `units`, `north_axis`, `notes`。
- `parcels[]`: `id`, `name`, `boundary`（米制XY环、不重复终点）, `source`, `source_boundary`。保存原图路径、提取索引或图面点便于追溯。
- `buildings[]`: `id`, `name`, `parcel`, `planning_number`, `planning_floors`, `height_m`, `floor_elevations_m`（从0开始，长度=层数+1，严格递增）, `footprint`, `center`, `units[]`。
- `units[]`: `area`（建面展示标签字符串，缺失写待核）, `color`, `footprint`（仅展示分区）, `center`；可附外立面数字位置。
- `amenities[]`, `gardens[]`: `parcel`, `footprint`，配套有 `height_m` 和事实/假设说明。
- `landscape`: 模拟种植/步道参数，需记录模拟属性和固定随机种子。
- 地图落位另存：坐标系、lon/lat、高度模式/数值、旋转、整体比例及XYZ比例、控制点来源、已完成/未完成的精校。

校验脚本检查基础层高、颜色一致性、数据完整性。有Shapely时额外核对分区覆盖和地块包含，缺库时明确报告跳过，不能把跳过叫通过。

几何面积检查只能检查分区无缺漏，不是销售建面核验。应将销售面积的证据和图面分区精度分开记录。
