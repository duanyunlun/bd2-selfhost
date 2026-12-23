# BD2SelfHost 运行时 Spine 贴图 MOD 目录 (`BD2ModLoader`)

**简体中文** | [English](./README_EN.md)

本目录由 `BD2ModLoader.dll` 插件监听，仅在 **自建服模式 (`private`)** 下自动加载；切回 **官服模式 (`official`)** 时该插件会自动停用，不会修改任何官服文件。

> 本仓库仅随附说明文档，不包含任何导出原图或改图成品（本目录下的本地 `.png` / `_dumped` / `hidden_slots.txt` 均已被 `.gitignore` 排除且在热更新时自动保留）。

## 方式一：可视化改图工作台（`BD2 Mod Studio`，推荐）

配套骨架位于 `tools\`（不含任何 AI 模型权重），可通过以下任一方式启停（`http://127.0.0.1:8199`）：
- 启动器界面或桌面快捷方式（`launcher\create_launcher_shortcut.ps1`）
- 命令行：`pwsh tools\mod_studio_ctrl.ps1 -Action start|stop|status`

工作台负责按 `.atlas.txt` 解包旋转、聚光选区预览与本地候选管理；**仅在点击「应用到游戏」后**才会把修改后的 `Straight Alpha` 2048x2048 图集原子写入本目录并触发约 0.35 秒热加载。

## 方式二：无损隐藏图层 (`hidden_slots.txt`) — 最适合去掉独立配件/圣光/肩带

游戏很多 Spine 图集使用了**多边形紧凑打包**，一个零件的矩形框里可能插着另一个身体部位的边缘；直接擦图容易误伤其他零件。对于独立成 Slot/Attachment 的布料、烟雾、饰品，可在 `mods\hidden_slots.txt` 中一行无损隐藏：

- 格式：`<Skeleton 名称或*> : <部件1, 部件2, ...>`（支持 `*` 通配符）
- 保存文件后约 **0.35 秒自动热生效**（或按 `F10` 刷新），加 `#` 注释或删掉即立刻还原。
- 游戏里按 `F9` 时会同时导出 `<角色名>.slots.txt` 列出所有可隐藏 Slot/Attachment 名称。

## 方式三：手动贴图热替换（3 步跑通换图）

1. **导出当前画面原图**：进入游戏到你想替换的角色/大厅/心契之约/过场页面，按 **`F9`**（按 `Shift + F9` 可导出内存中全部已加载的 Spine 图集）。
   - 导出文件位于：`mods\_dumped\<时间戳>\`
   - 包含原版 `.png` 图集、`.atlas.txt` 坐标描述、`*.slots.txt` 与带推荐替换路径的 `manifest.txt`。
2. **改图（保持部件位置不变 & 注意邻近像素边界）**：
   - Spine 动画通过 `.atlas` 坐标框和网格裁剪零件，请在原零件像素位置上修改或重绘，避免擦掉相邻部件。
   - **支持高清放大**：整张图集等比放大（例如 `2048x2048 -> 4096x4096`）可兼容原动画。
3. **放入 `mods\` 目录热生效**：
   - **全局按贴图名匹配**：`mods\<贴图名>.png`（如 `mods\char065193.png`）。
   - **精确作用域匹配（优先，推荐）**：`mods\<Atlas目录名>\<贴图名>.png` 或 `mods\<Atlas前缀>__<贴图名>.png`（名称见 `manifest.txt`）。
   - 保存图片后默认 **约 0.35 秒自动热重载**；也可在游戏中按 **`F10`** 手动刷新。
   - 删掉或移走 `mods\` 下的图片并按 `F10`（或等自动重载）即可立刻还原官方原版贴图。

## Alpha 与性能说明

- 已实测 BD2 的 Spine 图集默认使用 **Straight Alpha（直通透明度）**，`BD2ModLoader` 默认保持直通 PNG 不作额外预乘，在 PS / CSP 里正常透明底导出 32 位 PNG 即可。
- 若某些特殊素材 `.atlas` 明确声明 `pma:true`，插件会自动做 PMA 处理；也可通过 `<贴图名>.pma.png` / `<贴图名>.straight.png` 显式覆盖。
- `BD2ModLoader` 已针对心契之约等含千余 `SkeletonUtilityBone` 的场景加入 Harmony 快路径 `Prefix` 守卫、代际材质缓存与单次纹理上传，确保已改图与未改图角色均保持高帧率运行。
- 以 `_` 或 `.` 开头的子目录（如 `_dumped`、`_disabled`）会被自动忽略，方便随时停用某套 MOD。
