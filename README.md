# 喂喂岛 Hey-Hey Island

双人合作的 3D 小岛散步游戏：小猫和小狗一起解开三个谜题，点亮灯塔，找齐 10 颗星星。

运行：`npm install && npm start`，然后打开 http://localhost:3000 （端口可用环境变量 `PORT` 改）。

**部署时请运行 `server.js`（Node 18 以上，只开一个实例，要支持 WebSocket）**，两台设备才能联网一起玩。只放静态文件的话，只能同一台设备分屏玩。公开网址请用 https。

- `index.html`：玩法、画面效果和界面。
- `assets.js`：在 Blender 里做的全部模型和贴图。由 `blender/build_assets.py` 生成，不要手改。
- `voices.js`：小猫和小狗的语音（Kokoro 语音模型生成后调成小动物的音色，再配上真实的喵声和汪声；Kokoro 为 Apache-2.0）。
- `blender/island_assets.blend`：可以用 Blender 打开查看的模型文件。

重新生成模型：`pip install bpy pillow && python blender/build_assets.py`。直接改 `.blend` 不会影响游戏，要改脚本。

- **同一台设备**：两个人分屏玩，直接打开就行。
- **两台设备联网**：两边填同一个房间号，各选一个角色。在 claude.ai 里打开时用它自带的房间，不用填号。
- `server.js`：提供网页，并在同一房间的两台设备之间转发数据，不保存任何内容。
- `faces.js`：小猫和小狗的头像、背包里的食物图标，由游戏模型渲染而成。
- `three.min.js`：three.js 0.160.0（MIT）。

取名：选好角色后可以取名字，游戏里点「名字」随时能改，两边会同步显示。名字只存在各自的设备上。

操作：小猫用 WASD、空格、E、Q；小狗用方向键、`/`、`.`、`,`。手机和平板会显示摇杆和按钮。点「喊」选一句话，角色会说出来。

一起玩的：钓鱼、摘草莓、荡秋千、你追我跑、Spotted!（两人比谁先找到相同图案，有三档难度，也可以一起闯关）、合影、踢球、蹦蘑菇、击掌。每完成一项，贴纸册里就多一张贴纸。

帐篷：走到营地的大帐篷门口按「进帐篷」，画面会切换成帐篷里面。两个人都进去后合成一个大画面。走到床边可以睡觉，动一动就醒。按「返回小岛」，两个人一起出来。

背包和肚子饿：摘的草莓、钓的鱼会放进自己的背包。点小猫小狗的背包（或按 R、M）就能打开看。过一阵子头上会冒出泡泡，显示想吃什么；在背包里点一下就能吃。饿着也不会输。

声音来源：喵声取自 peridactyloptrix 的 “Cat meowing x5”，汪声取自 Ligidium 的 “Miniature Dachshund Bark - Indoors”，都来自 freesound.org，CC0。
