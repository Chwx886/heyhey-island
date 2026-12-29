# 喂喂岛 Hey-Hey Island

双人合作的 3D 小岛散步游戏：小猫和小狗一起解开三个谜题，点亮灯塔，找齐 10 颗星星。

用浏览器打开 `index.html` 即可玩（需要联网加载 three.js 和字体，三个文件要放在一起）。

- `index.html`：玩法、画面效果和界面。
- `assets.js`：在 Blender 里做的全部模型和贴图。由 `blender/build_assets.py` 生成，不要手改。
- `voices.js`：小猫和小狗的语音（用 Kokoro 语音模型生成，Apache-2.0）。
- `blender/island_assets.blend`：可以用 Blender 打开查看的模型文件。

重新生成模型：`pip install bpy pillow && python blender/build_assets.py`。直接改 `.blend` 不会影响游戏，要改脚本。

- **同一台设备**：两个人分屏玩，直接打开就行。
- **两台设备联网**：依赖 claude.ai 的联网房间，只有在 claude.ai 里打开时才能用。

操作：小猫用 WASD、空格、E、Q；小狗用方向键、`/`、`.`、`,`。手机和平板会显示摇杆和按钮。点「喊」选一句话，角色会说出来。
