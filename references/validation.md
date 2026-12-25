# 2026-09-05运行验证

在本机SketchUp2026用examples/minimal-input.json经prepare_model.py生成参数，validate_model通过，通用build_model.rb在新文档成功生成并保存SKP和DAE；实际查看预览，屋顶数字与栋号、内侧灰色区、逐层线、5F正常。该示例是合成测试，非建筑设计依据。
完整颐德v6另用项目脚本导入奥维并重启检查；地图三角形381148、旧版隐藏。WorkBuddy/Terra/Luna各自客户端并未逐个实测，需对方按runbook首次完成最小样例。
SketchUp默认模板可能含人物：通用脚本不删除其他对象，导出前请使用无其他可见实体的文档，或明确隐藏模板人物；不要把无关对象一起交付。


v8：prepare_model.py合成项目运行通过；Ruby语法和Skill验证通过。SketchUp内打开色板面板，应用当前设置，另存SKP/DAE/配色JSON成功。未单独验证WorkBuddy。分户界线由共享边生成实体细线，v8导出381392三角形。
