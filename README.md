# AnyFile · 本地文件工作台

递归扫描一个或多个资源目录，把任意类型的文件平铺成缩略图墙：视频、图片、音频可在线预览，文档、压缩包、代码等可以直接调用系统程序打开。后端 Flask + SQLite，界面 Vue 3，桌面端用 PySide6 WebEngine 渲染，并用 QDockWidget 管理“分类 / 标签 / 详情”三个子面板。

![AnyFile 桌面界面](Cover.jpg)

> **维护原则：稳定性 > 流畅性 > 炫酷功能。**
> **从源码首次使用：先双击 `setup.bat`，再双击 `AnyFile.bat`。** 完整发布包可自带便携运行时，直接双击 `AnyFile.bat`；MCP / Agent 接入随程序在后台启动，不需要日常配置或额外窗口。
>
> 如果项目位于 DSH 等低完整性（Low Mandatory Level）工作区，`AnyFile.bat` 会先同步到 `%LOCALAPPDATA%\AnyFile\app`，再从该 Medium 完整性副本启动；真实数据仍在 `~/.any-file`。

> 新功能先保证不破坏扫描、播放、图片预览和现有数据；性能优化优先于新增动画。修改播放器、图片查看器、状态同步前先读本文档的“给后续 Agent 的开发说明”。

## 快速开始

### 从 GitHub 源码首次运行

1. 安装 **Python 3.10–3.13**（推荐 3.12）。Windows 安装时勾选 **Add python.exe to PATH**。
2. 双击 **`setup.bat`**。它会创建项目内的 `.venv`，并安装 Flask、PySide6、imageio-ffmpeg 等依赖。
3. 双击 **`AnyFile.bat`** 启动。

`setup.bat` 不会安装或修改你的个人 Python 环境，只在项目目录建立 `.venv/`；依赖下载约几百 MB，首次需要联网。

也可以手动执行：

```powershell
py -3.12 setup.py
.\.venv\Scripts\python.exe app.py --open
.\.venv\Scripts\python.exe tools\make_demo.py
.\.venv\Scripts\python.exe desktop.py --port 8911 --root 资源文件夹
```

> GitHub 仓库**不包含** `python/` 便携运行时（它被 `.gitignore` 排除）。完整发布包可以自带 `python/`，此时可直接双击 `AnyFile.bat`，无需运行 `setup.bat`。

## 功能

- **名称搜索**：顶栏搜索框带「名称」范围标识，只匹配文件名、文件夹名、类型和拼音；正文内容搜索仍走「工具 → 文档内容搜索…」。
- **文档内容搜索**：菜单「工具 → 文档内容搜索…」或 `Ctrl+Shift+F` 打开独立搜索窗口；搜索当前空间索引中的全部文本文档（TXT、Markdown、CSV、日志、代码、DOCX、XLSX、PPTX），窗口显示扫描/搜索进度，搜索完成后弹出结果窗口；结果按文件列出匹配次数，并展示每条命中内容前后 5 行，不在搜索过程中实时刷新结果。

- **拖拽归档**：把文件卡片拖到左侧自定义分类或「收藏」上，可批量加入分类/收藏；基础分类按扩展名自动归类，不接受手动投放。自定义分类/分组也可以拖到其他分组或子分组下，调整分类层级。
- **多空间隔离**：窗口右上角是空间切换器，可切换、新建或进入空间管理；设置里的「空间管理」支持新建/重命名/切换/删除，资源目录页顶部会明确显示当前正在配置的空间；默认空间沿用现有数据库；新空间使用独立数据库、独立资源目录、独立分类/标签，没有“全部空间”聚合视图。
- **多资源目录**：点右上角设置按钮（桌面版会打开同一个原生设置窗口，也可用「偏好 → 设置…」或 `Ctrl+,`）添加任意多个文件夹，各自递归扫描全部子目录；移除目录只影响索引，不会动磁盘文件。扫描目录使用多线程队列，添加大目录时接口立即返回，扫描在后台请求中并行完成；扫描期间页面显示骨架屏、顶部进度条、旋转加载图标和已发现文件数，长时间扫描也会持续显示已用时间。 每个目录可设置**扩展名白名单**（例如只显示 `mkv, mp4`），被过滤的文件不会进入索引。 每个目录还提供「相同内容只保留一份」开关，按文件内容去重，不删除磁盘文件。
- **自动分类**：视频 / 图片 / 音频 / 文档 / 压缩包 / 代码 / 其他，左侧分类树可一键筛选并显示数量。 设置 → 基础分类可以关闭不需要的分类。
- **自定义分类树**：左侧可新建分组/分类，支持多层嵌套；分类面板的「⋯」菜单提供「显示空分类」开关，默认开启，关闭后隐藏没有文件的分类和空分组，逻辑与「显示空标签」一致；分类可绑定扩展名（如 `srt, ass`）。新建分类会自动放入选中的自定义分组，没有分组时会提示先建一个；旧的根级分类启动时会自动收进「我的分类」。右键可继续分组或删除（删除分组会连同子分类）。
- **标签分组**：标签可以归入可拖拽分组，直接把标签 chip 拖到分组标题或分组区域即可移动；支持新建/重命名/删除分组，删除分组只会让标签回到「未分组」；一个文件可以有多个标签，标签以瀑布式 chip 排列；标签面板的「⋯」菜单提供「显示空标签」开关，默认开启，关闭后只显示当前分类下数量大于 0 的标签；多个标签之间取合集（并集），分类与标签同时筛选时取交集。详情面板会显示当前文件的标签，支持「编辑」按钮统一勾选，标签 chip 右键可重命名/删除；分类和标签都可以右键重命名，文件与分类/标签的关联都按数据库 ID 保存，改名不影响已有归档。
- **网格 / 列表视图**：顶栏可切换网格和列表；列表每行上方显示文件名，下方显示类型、大小、修改时间、创建时间、时长/尺寸和所在文件夹；视图模式会记住。

- **资源视图分组**：顶部「分组」菜单支持不分组、名称 A-Z、修改时间和按目录（按当前空间配置的各个资源目录分组）；分组标题显示数量，网格和列表视图都支持，分组方式会随界面状态保存。
- **分页**：文件列表分页显示，每页 **50 / 100 / 200 / 500 / 全部** 可选。
- **缩略图**：视频取 10% 处的画面，图片居中裁切为 16:9，统一由 ffmpeg 生成并缓存；SVG 直接交给浏览器渲染。
- **搜索与排序**：按文件名、文件夹、类型搜索，中文支持全拼和首字母（如 `dianying` / `dy` 都能匹配「电影」），空格会被忽略；按名称（中文拼音）/ 修改时间 / 大小 / 时长排序。
- **缩放**：网格视图下可用 `Ctrl + 鼠标滚轮` 或工具栏滑块调整缩略图大小，偏好会记住。
- **全局静音**：顶栏扬声器按钮（桌面版快捷键 `Ctrl+M`）一键静音所有播放中的视频/音频，状态会记住。
- **单击选中、双击打开**：单击卡片在右侧详情面板查看信息，双击视频/图片/音频进入预览；右键卡片可复制路径、复制文件（资源管理器可直接粘贴）、打开文件夹、设置别名或删除文件（有二次确认，Windows 下移到回收站）；别名只改变 AnyFile 里的显示名称，不改磁盘文件名。右键菜单里的「添加到自定义分组」可以把文件手动归档到某个自定义分类（与扩展名规则并存，可勾选/取消），子菜单里还可以直接新建分类、新建标签并添加当前文件（支持多选批量添加）。 支持 Shift 连选、Ctrl 增减选，以及拖拽多选。
- **启动加载窗口**：无需管理员权限即可启动；先显示 AnyFile 启动窗口，再用进度条展示数据加载、本地服务、主窗口和界面加载阶段；主窗口就绪后启动窗口自动关闭。
- **打开文件/文件夹**：Windows 下优先直接启动 `explorer.exe`，用 file URL 打开文件/文件夹，用 `/select,` 在资源管理器中定位文件；失败时才回退到 Shell COM 和 ShellExecute 兼容路径。
- **大文本懒加载**：文本/代码/日志预览首屏只读取 128 KB，滚动到底部或点击“加载更多”继续读取；不会一次性把整个大文件渲染进页面。
- **UI 渐进渲染**：网格/列表每次最多渲染 120 条，滚动接近底部自动追加；卡片和列表行使用 `content-visibility: auto` 跳过屏外绘制，缩略图通过 IntersectionObserver 只在视口附近加载，并保留原生 `loading="lazy"` 和低优先级请求。
- **扫描进度**：依次显示“统计文件数量”“扫描文件”“保存文件索引”“读取媒体信息”阶段；扫描阶段显示已处理 / 总文件数、百分比、进度条和已用时间，完成后自动隐藏。失效或越界的文件时间戳显示为空，不会中断扫描。
- **视频播放**：网页版用浏览器 `<video>`；桌面版用 QtMultimedia 原生播放器，优先读取本地文件（避免 HTTP 流的 FFmpeg `File ended prematurely`），支持播放列表面板、最大化（F/双击）、全屏按钮、`Esc` 退出全屏、倍速、点击跳转进度、`←/→` 单帧步进、`Ctrl+←/→` ±5s、`J/L` ±10s、全局记忆的音量与静音（`↑/↓` 每次调整 1%，画面中央显示当前音量 2 秒）、循环（关/列表/单集）、续播（可在顶栏扩展菜单关闭）、截图、加载/缓冲动画、画面比例、内嵌音轨/字幕轨，以及同目录外挂 `.srt/.ass/.vtt` 字幕（可调延迟）；上一集/下一集按当前筛选列表顺序切换。滚轮缩放画面（0.25×–5×），按住鼠标中键拖动画布，`Ctrl+0` 复位；底部工具条独立于视频画布，不随缩放变化。

- **进度条悬停预览**：将鼠标悬停在播放器进度条上，会显示对应时间点的时间和视频帧缩略图；帧缩略图由 ffmpeg 按秒缓存到 `~/.any-file/player-previews`，不改变播放位置，也不修改源视频。
- **图片查看器**：打开后占满整个面板，滚轮缩放（0.25×–8×），按住鼠标中键拖动画布，双击复位，`Esc` 关闭，`←/→` 切换。图片使用最长边 1600px 的预览缓存；首次打开先显示原图并在后台生成缓存，加载中显示动画。大图不会再创建永久合成层。
- **文档预览**：txt/md/json/代码/字幕直接阅读；docx/xlsx/pptx 用本地解析提取文字做简单预览（Word 段落、Excel 工作表行列、PPT 分页文字）。旧版 .doc/.xls/.ppt 仍用默认程序打开。
- **MCP 自动接入**：MCP 合并进 Flask 网页后端，启动 AnyFile 后 `/mcp`（Streamable HTTP）自动可用；客户端直接连 `http://127.0.0.1:8848/mcp`，不需要单独 bat 或独立进程。Agent 修改分类/标签/目录后，页面和桌面侧边栏约 1.2 秒内自动刷新。 还支持 `ui_action` 模拟页面操作（切分类、选文件、打开预览等）。
- **默认程序**：设置里可以按基础分类分别指定打开程序；未配置或程序失效时自动回退到系统默认程序。右键菜单额外提供「使用系统默认程序打开」，用于绕过分类配置。
- **顶栏扩展菜单**：竖向三点菜单提供「刷新文件列表」、视图切换、全局静音、资源目录设置，以及「记住上次播放」「记住资源视图页面」「双击使用默认程序打开」三个开关。窄窗口下工具栏改为横向滚动并显示左右箭头，视图、静音、设置和缩放控件不会被隐藏。前两项默认开启；「记住资源视图页面」保存分类、页码、标签筛选、选中文件和滚动位置。
- **收藏**：文件卡片和列表的星标、预览详情的星标，或右键/详情菜单的「收藏」胶囊开关，可收藏/取消收藏；左侧分类最上方固定显示「收藏」，数量实时更新。收藏只写入 AnyFile 数据库，不移动或修改磁盘文件，也不影响分类、标签和「忽略已分类」。
- **忽略已分类**：分类面板「⋯」菜单和顶部「更多」菜单都有胶囊开关，默认关闭。开启后，「全部」和视频/图片等基础分类视图隐藏已经进入自定义分类的文件（包括手动归档和扩展名规则匹配），自定义分类、标签和收藏视图不受影响；关闭后恢复显示。
- **统一开关**：菜单里所有布尔选项（显示空分类/空标签、忽略已分类、视图面板显示、浅色/深色、静音、分类/标签分配、播放列表、外挂字幕）使用胶囊开关；倍速、循环、音轨、字幕轨道这类单选菜单保留选中状态，当前空间用“当前空间”文字标记。
- **分类与标签使用引导**：F1 使用引导第一步说明分类/标签只改 AnyFile 索引、不移动/删除磁盘文件；帮助菜单、分类面板「⋯」和标签面板「⋯」也提供独立的「分类与标签使用引导…」，并说明归档、删除和“忽略已分类”的安全规则。

- **使用引导**：顶栏「更多」菜单中的「使用引导」，或桌面版「帮助 → 使用引导…」（F1）；按页面上真实按钮位置逐步高亮，介绍搜索、排序、分组、视图、缩略图缩放、静音、设置、文件卡片、分页和更多菜单，支持上一步/下一步/跳过。引导是非模态的，可以在高亮时直接操作页面。
- **命令行帮助**：运行 `AnyFile.exe -h` 或 `AnyFile.exe --help` 会弹出帮助窗口；源码控制台可用 `python desktop.py -h` 打印帮助。桌面版「帮助 → 功能与快捷键说明…」提供同样的内容。
- **桌面外壳**：左侧“分类”和“标签”是两个独立 `QDockWidget`，各自可拖动、浮动、关闭；右侧“详情”也是 `QDockWidget`，并记住窗口与面板布局。
- **关闭与系统托盘**：桌面版托盘图标常驻；关闭主窗口时默认弹窗询问“最小化到托盘”或“退出 AnyFile”，默认按钮为最小化到托盘，可勾选“记住我的选择，下次不再询问”。设置 → 界面 → 关闭主窗口时可改为每次询问 / 最小化到系统托盘 / 退出程序。托盘菜单可显示主窗口或退出；选择退出会关闭播放器与搜索窗口、停止本地服务、取消内容搜索，并结束媒体探测与播放器预览子进程。标准“文件 → 退出”和托盘“退出 AnyFile”始终直接退出，不弹此询问。
- **单窗口保护**：同一用户数据目录只允许一个主窗口运行；重复启动会通知已有窗口并退出，避免两个进程同时写 SQLite。已有窗口若最小化或隐藏在系统托盘会自动恢复，并尝试带到前台；锁文件是 `~/.any-file/desktop.lock`，异常退出后下次启动会自动清理过期锁。调试或自动化测试时可用 `desktop.py --allow-multiple` 临时关闭，默认仍是单窗口。
- **SQLite**：默认空间使用用户数据目录下的 `anyfile.db`；新空间使用 `spaces/<id>/anyfile.db`，各空间完全隔离，二次打开秒开。
- **深色 / 浅色主题**：设置里可切换深色和浅色两套完整配色，桌面版也可以直接勾选或取消「偏好 → 深色（默认开）」即时切换；网页、原生面板和播放器同步生效，选择会写入 `settings.ini`。深色以 `#1f1f1f` 和低饱和淡紫为主。
- **UI 缩放**：设置里提供 50%–200%、步进 25% 的缩放，并可选择是否叠加系统缩放；默认 100%，修改后重启生效。

## 目录结构

```
AnyFile/
├─ app.py                 # 网页版兼容入口，实际实现见 anyfile/web_app.py
├─ desktop.py             # 桌面版兼容入口，实际实现见 anyfile/desktop_app.py
├─ AnyFile.bat            # 双击启动桌面版；低完整性目录会自动同步到普通用户目录
├─ AnyFile.vbs            # 旧式 ShellExecute 启动器（现由 AnyFile.bat 调用）
├─ AnyFile-test-nonadmin.bat # 非管理员/低完整性链路测试入口
├─ requirements.txt       # Flask / imageio-ffmpeg / PySide6
├─ setup.py               # 创建 .venv 并安装依赖
├─ setup.bat              # 双击安装运行环境
├─ anyfile/
│  ├─ __init__.py         # create_app、Flask 页面与全部 HTTP API
│  ├─ agent.py            # /api/agent HTTP Agent API
│  ├─ mcp_http.py         # MCP Streamable HTTP 路由（随 Flask 启动）
│  ├─ web_app.py          # Flask 启动入口
│  ├─ desktop_app.py      # 桌面启动、端口、截图和主函数
│  ├─ desktop_window.py   # AnyFileWindow 主窗口
│  ├─ desktop_player.py   # 播放器 PlayerWindow 与播放控件
│  ├─ desktop_settings.py # 设置窗口、资源目录卡片
│  ├─ desktop_sidebar.py  # 分类树、标签 chip
│  ├─ desktop_widgets.py  # 详情面板、Dock 标题、流式布局等
│  ├─ desktop_theme.py    # 主题色、QSS、调色板
│  ├─ desktop_utils.py    # 格式化、字幕、图标和配置读取
│  ├─ content_search.py   # 当前空间文档内容搜索任务与上下文匹配
│  ├─ desktop_content_search.py # 独立内容搜索窗口和结果窗口
│  ├─ mcp_server.py       # MCP 工具定义 / Organizer / 协议核心
│  ├─ config.py           # 路径、文件分类、MIME、用户数据目录（严格 ~/.any-file）
│  ├─ db.py               # SQLite schema / 迁移 / CRUD
│  ├─ library.py          # 递归扫描 / 元数据 / 缩略图 / 预览 / 打开文件
│  ├─ spaces.py           # 空间注册表 / 多数据库生命周期
│  ├─ pinyin.py           # 中文拼音索引
│  └─ pinyin_data.py
├─ templates/index.html   # 页面结构（Vue 模板）
├─ static/css/style.css   # 深色 + 浅色主题、设计 token
├─ static/js/app.js       # Vue 3 逻辑、图片查看器、状态桥接
├─ static/vendor/         # 本地 Vue 3 生产构建（离线可用）
├─ static/icons/          # 少量自定义 SVG（例如下拉箭头）
├─ docs/
│  ├─ AGENT_API.md        # HTTP Agent API 文档
│  ├─ AGENT_MCP.md        # MCP 配置与工具文档
│  └─ player.png          # 播放器截图
├─ 资源文件夹/            # 默认资源目录，放自己的文件进来
├─ tools/
│  ├─ make_demo.py        # 生成演示视频 / 图片 / 音频 / 文档
│  └─ get_wheels.py       # 下载 PySide6 wheel（离线安装备用）
└─ python/                # 可选：本地/发布包的便携 Python，不提交 Git
```

## 给后续 Agent 的开发说明

### 1. 启动与进程模型

- **网页版**：`app.py` 是兼容入口，`anyfile/web_app.py` 调用 `anyfile.create_app()`，Werkzeug 单进程 threaded 服务。
- **桌面版**：`desktop.py` 是兼容入口；`anyfile/desktop_app.py` 先用 `make_server("127.0.0.1", port, app, threaded=True)` 启动后台 Flask 线程，再创建 `QApplication` 和 `AnyFileWindow`，窗口里的 `QWebEngineView` 加载 `http://127.0.0.1:<port>/`；关闭窗口时 `server.shutdown()` 并等待线程退出。
- **关闭与托盘实现**：`window/closeAction` 控制 `ask`（默认）/`minimize`/`quit`；`quit_application()` 是文件菜单和托盘退出的强制入口。托盘模式会设置 `QApplication.setQuitOnLastWindowClosed(False)`，正式退出必须显式调用 `QApplication.quit()`，并在退出前关闭播放器/搜索窗口、停止 Flask/MCP 服务、取消内容搜索；主循环结束后 `library.close()` 会取消探测队列并强制结束仍在运行的 ffmpeg 子进程；播放器关闭时也会终止自己的 seek 预览 ffmpeg 子进程。
- 桌面版端口默认 8848，被占用时自动找空闲端口。不要写死 8848。
- 所有用户数据（DB、缩略图、预览缓存、WebEngine 缓存、设置、备份）都在 `data_dir()` 下，正常运行时严格固定为 `~/.any-file`；测试时显式设置 `ANYFILE_TESTING=1` 和 `ANYFILE_DATA` 指向项目内临时目录；正常启动会忽略 `ANYFILE_DATA`。

### 2. 数据流

```
扫描/数据库/API
      │
      ▼
Flask API ──HTTP──► Vue 页面（app.js）
      ▲                 │
      │                 │ window.anyfile.* 桥接
      │                 ▼
      └──────── PySide6 原生窗口（desktop.py）
```

- 页面每 450ms 通过 `JS_STATE = "window.anyfileState ? JSON.stringify(window.anyfileState) : ''"` 把状态回传给桌面端；`_apply_state()` 负责更新左侧分类树、详情、标签计数、Toast 提示和播放器请求。
- 桌面端用 `run_js()` 调用页面桥接对象 `window.anyfile`：`setMode`、`setMuted`、`setTheme`、`selectOnly`、`setNote`、`reloadCategories`、`reloadTags`、`reloadFavorites`、`openById` 等。收藏状态通过 `window.anyfileState.counts.favorites`、`selectedFavoriteAll` 和 `selected.favorite` 回传。
- 新增“桌面 → 页面”能力时，优先扩展桥接对象，不要让 Python 直接操作 WebEngine DOM。
- 新增“页面 → 桌面”能力时，先写入 `window.anyfileState`，再在 `_apply_state()` 读取；注意 450ms 轮询和旧响应覆盖问题。
- 扫描 worker 必须保留逐文件异常隔离：损坏的时间戳/元数据不能让线程退出或让整批 128 个文件丢失。文件时间格式化统一使用 `_file_time_text()`；扫描阶段依次为 `counting / scanning / saving / metadata`，前端 `loadingText()` 按阶段显示文案。

### 3. 分类树同步（易回归）

分类切换出现过“点 B 先跳 A 再回 B”，现有代码有三层保护，改这里要保留：

1. `QTreeWidget.itemPressed` 在**鼠标按下**时调用 `_activate_category()`，先锁 `_pending_mode`；
2. `_pending_mode` 在 `_apply_state()` 中最多保留 5 秒，期间不用轮询结果改树选中；
3. 普通状态同步增加 `_mode_candidate`，只有连续两次轮询结果一致才移动树选中。

相关函数：`_on_category_pressed()`、`_on_category_clicked()`、`_activate_category()`、`_apply_state()`。

- 「收藏」是虚拟分类而不是 `category_nodes` 里的自定义分类：桌面树最上方使用 key `favorites` 的固定节点，前端模式也是 `favorites`，数据来自文件的 `favorite` 字段；不要把它实现成普通分类，避免被重命名/删除或受“忽略已分类”影响。

### 4. 界面状态与设置

**页面 UI 状态**保存在 SQLite 的 `settings` 表，key 为 `ui`，JSON 结构：

```json
{
  "mode": "video",
  "sort": "name",
  "density": 320,
  "muted": false,
  "doubleClickDefault": false,
  "rememberPlayback": true,
  "rememberView": true,
  "pageSize": 100,
  "page": 2,
  "tagFilters": [1, 2],
  "selectedId": "abc123",
  "scrollY": 640
}
```

- `rememberView=false` 时不再恢复/保存 `mode/page/tagFilters/selectedId/scrollY`，排序、密度、每页数量等偏好仍保留。
- `rememberPlayback` 会同步到桌面 `settings.ini` 的 `player/remember`；关闭时桌面端会删除所有 `player/pos/*`。
- 桌面 `settings.ini` 还保存：`ui/theme`、`ui/scale`、`ui/followSystem`、`ui/expandedGroups`、`ui/sidebarSplitter`、`ui/dockWidths`、`window/geometry`、`window/state`、`window/closeAction`、`player/loop`、`player/subDelay`、`player/volume`、`player/speed`、`player/remember`、`player/pos/<file-id>`。
- 页面状态读写 API：`GET/PUT /api/ui-state`，Body 为 `{"state": {...}}`。

### 5. 数据库

SQLite 文件：默认空间为 `<data_dir>/anyfile.db`，新空间为 `<data_dir>/spaces/<id>/anyfile.db`；WAL 模式，schema `user_version = 12`。主要表：

| 表 | 用途 |
| --- | --- |
| `roots` | 资源目录，`hidden` 控制是否在 UI 显示 |
| `files` | 文件索引、媒体元数据（时长、宽高、分类） |
| `settings` | 键值设置，`ui` 存页面状态 |
| `category_nodes` | 自定义分类/分组树 |
| `category_files` | 文件到自定义分类的关联 |
| `tag_groups` / `tags` / `file_tags` | 标签分组、标签与文件-标签关联 |
| `file_aliases` | 文件显示别名 |
| `file_notes` | 文件备注（`file_id PRIMARY KEY`） |
| `file_favorites` | 文件收藏状态（`file_id PRIMARY KEY`） |
| `quick_views` | 旧版快速查看排序（保留数据，当前界面不展示） |

- 新增表/字段时在 `db.py` 里提升 `user_version` 并写迁移逻辑；不要直接删用户数据。
- 文件 ID 是 `root|rel` 的 SHA1 前 12 位。改名/移动后 ID 会变化，关联需要重新建立。
- 缓存的可靠键是 `id + mtime`：缩略图 `thumbs/<id>_<mtime>.jpg`，图片预览 `previews/<id>_<mtime>.jpg`。

### 6. 播放器（anyfile/desktop_player.py · PlayerWindow）


- 进度条悬停预览由 `SeekSlider.hovered` 发出位置，`SeekPreviewPopup` 显示时间；主线程用 120ms 防抖，后台线程调用 ffmpeg 截取当前秒的帧并写缓存，完成后通过 Qt 信号回主线程加载 `QPixmap`。不要在主线程执行 ffmpeg，也不要在鼠标移动时调用 `QMediaPlayer.setPosition` 来取帧。
- **视频源**：桌面端优先 `QUrl.fromLocalFile(item["path"])`；只有路径不存在时才回退到 `/api/stream/<id>`。不要改回总是走 HTTP，Matroska/WebM 会出现 FFmpeg `File ended prematurely`。
- **加载**：`_set_source()` 显示 loading overlay；`_start_playback()` 只设置源并置 `_autoplay_waiting=True`，等 `LoadedMedia/BufferedMedia` 后才 `play()`。加载遮罩最后在 `_maybe_finish_loading()` 中根据首帧、播放进度和状态收起。
- **错误**：`_on_error()` 会暂停并提示，不再继续播放残帧；`Demuxing failed` 等不支持编码应提示改用系统播放器。
- **缩放/拖动**：`video_stage` 是视口，`video_surface` 是实际视频画布；缩放只改 surface 大小，中键只 `move()` 不再重复 resize；`video_input` 是透明输入层，保证原生 QVideoWidget 上也能收到滚轮/中键；底部工具条在视口外，不参与缩放。
- **帧步进**：`←/→` 调用 `_step_frame()`，帧率来自 `QMediaMetaData.VideoFrameRate`，读不到按 25fps；`Ctrl+←/→` 为 `_seek_relative(±5)`；`J/L` 为 ±10s。
- **续播**：`_resume_key()` 为 `player/pos/<id>`；只有 `player/remember` 为真且位置在 5s–(duration-10s) 之间才恢复/保存。
- 修改播放器后至少验证：本地 MP4、带字幕视频、队列上下集、全屏、错误文件、关闭重开。

### 7. 图片查看器（static/js/app.js + style.css）

- 图片地址优先 `current.preview`，由 `/api/preview/<id>` 返回 1600px 缓存 JPEG；首次请求最多等 0.8 秒，超时先返回原图并在后台生成预览。
- **不要重新加回** `.modal` 的全屏 `backdrop-filter: blur()`。QtWebEngine 是软件渲染，整页模糊会让鼠标移动都卡。
- 图片在 1× 时必须 `transform: none`；只有缩放/拖动时才加 transform 和 `will-change`。
- 缩放/拖动事件用 `requestAnimationFrame` 合并；中键拖动时才挂 `window.mousemove`，平时不挂。
- 图片缩放范围 0.25×–8×，双击复位，`Esc` 关闭，`←/→` 切换。
- 预览缓存生成逻辑：`Library.ensure_preview()`；失败回退原图，不要让接口 500。

### 8. 标签编辑

- 详情面板标签区有「编辑」「+」两个按钮：
  - 「编辑」打开 `TagEditDialog`，勾选/取消当前文件标签，并可在弹窗内新建、重命名、删除标签；
  - 「+」是快速勾选菜单；
  - 标签 chip 右键可重命名/删除。
- 文件-标签关系 API：`POST /api/files/tags`（批量 `file_ids` + `tag_id` + `assign`）和单文件 `POST/DELETE /api/files/<id>/tags...`。
- 编辑标签后通过 `window.anyfile.reloadTags()` 刷新页面，并让状态轮询更新详情。

### 9. 主题、字体与间距 token

- 网页控件统一高度 `--control-h: 28px`，控件文字统一 `--fs-control: 12px`；顶栏 52px，分页按钮、排序、分组、搜索、输入框都用同一高度。
- 原生标准按钮/输入框/下拉框统一约 28px 高、12px 字号；胶囊开关统一 32×18px（轨道 32×18、滑块 14px）。
- 除标题、文件卡片正文和辅助说明外，不要再单独引入 24/25/30/32px 等控件高度。

- 字体大小统一用 CSS 变量：`--fs-xs/sm/md/base/lg/xl/2xl`（11/12/13/14/16/18/22px），不要再写 10.5/11.5 这类半像素字号。
- 页面左右和顶部边距统一 `--page-gutter: 12px` / `--page-top: 12px`；卡片间距 `--grid-gap: 18px`；所有控件高度 `--control-h: 28px`。
- 分类树行高 32px；底部分页条高 32px。
- 深色主题中性色使用 `--bg`、`--surface-*`、`--line-*`、`--text-*`、`--muted`；强调色深色为 `--accent: #b8a9dd`、浅色为 `#6a559e`。浅色主题通过 `html[data-theme="light"]` 覆盖，不要硬编码黑色/白色；系统开启“提高对比度”时由 `prefers-contrast: more` 提供更深的辅助文字和更明显的分隔线。
- 原生 Qt 控件由 QSS + palette 跟随主题；新增控件要同时检查深色/浅色。

### 10. 开发与验证

项目没有 Node/npm 构建链，Vue 是本地 global 生产构建，直接改 `templates/index.html`、`static/js/app.js`、`static/css/style.css` 即可。

最低验证：

```powershell
cd D:\WORKSPACE\AgentProject\AnyFile
$env:PYTHONPYCACHEPREFIX='D:\WORKSPACE\AgentProject\.agent\pycache'
.\python\python.exe -m compileall -q app.py desktop.py anyfile
.\python\python.exe -B -m unittest discover -s tests -v
```

测试和截图等临时文件统一放在 `D:\WORKSPACE\AgentProject\.agent`，不要写进项目目录。

非管理员/低完整性链路验证可用 `AnyFile-test-nonadmin.bat`：必须从资源管理器以 Medium 身份启动，会把源码同步到 `%LOCALAPPDATA%\AnyFileMediumTest\app` 并用 8869 端口运行隔离测试数据，不影响真实库。正式启动仍使用 `AnyFile.bat`。

启动独立测试服务（不要占用户正在用的 8848）：

```powershell
$env:ANYFILE_TESTING='1'
$env:ANYFILE_DATA='D:\WORKSPACE\AgentProject\.agent\dev-data'
$env:PYTHONIOENCODING='utf-8'
.\python\python.exe app.py --port 8911 --root '资源文件夹'
```

桌面端截图（内置了常用模式）：

```powershell
.\python\python.exe desktop.py --port 8912 --root '资源文件夹' --screenshot ..\.agent\shot.png --screenshot-mode grid
.\python\python.exe desktop.py --port 8912 --root '资源文件夹' --screenshot ..\.agent\player.png --screenshot-mode video
```

- `--screenshot-mode` 可选：`grid`、`video`、`image`、`audio`、`file`、`selected`、`settings`、`muted`、`detailmenu`、`sortmenu`、`pagemenu`、`selectall`。
- 页面静态资源设置为 `no-store`，改 JS/CSS 后刷新页面即可；改 Python、模板结构或原生控件后必须完全重启桌面程序。
- Windows 中文路径/终端输出可能乱码；`PYTHONIOENCODING=utf-8`，读取文件优先用编辑器/read 工具而不是依赖终端 `cat`。
- QtWebEngine 当前由 `anyfile/desktop_app.py` 设置默认 `QTWEBENGINE_CHROMIUM_FLAGS=--no-sandbox --disable-gpu`、`QT_OPENGL=software`；本机 GPU 初始化失败时不要删这两项默认值。
- 桌面版默认单窗口，重复启动会恢复已有窗口；仅在测试时使用 `--allow-multiple` 关闭单实例保护，避免同时用两个桌面实例写同一份数据目录。

### 11. 已知限制 / 待办

- QtMultimedia 的解码能力取决于当前 Qt/FFmpeg 构建；部分 4K HEVC、RMVB、特殊封装仍可能 `Demuxing failed`，此时播放器会暂停并提示，右键/更多菜单可改用系统播放器。不要为了“能播”把错误吞掉继续播放残帧。
- 图片查看器在纯软件渲染下仍受图片本身尺寸影响；优先保持 1600px 预览、1× 无 transform、无全屏 blur，不要重新引入大面积实时滤镜。
- 当前有 `tests/` 下的后端安全/文档/去重回归测试，但还没有自动化 UI 测试；UI 仍依赖临时服务 + `desktop.py --screenshot` + 手动交互。新增核心逻辑时优先补纯函数测试。
- 分类切换的“按下锁定 + 连续两次确认”逻辑比较敏感，修改 `_apply_state()` 时跑一次“慢速按下→松开”“顶部标签切换”“程序化 setMode”三种场景。
- `data/` 只是旧版迁移来源，不再是活动数据目录；不要往里面写测试数据，测试统一放在 `D:\WORKSPACE\AgentProject\.agent`，并同时设置 `ANYFILE_TESTING=1`、`ANYFILE_DATA` 隔离。

### 12. 文档内容搜索

- 后端任务在 `anyfile/content_search.py`，只读取当前空间 `Library.scan()` 返回的已索引文档；不跨空间。
- 搜索期间只返回 `phase / processed / total_files / percent`，`results` 在 `status == "done"` 时才可读取，避免实时刷新结果。
- 结果片段固定取命中行前后 5 行；`desktop_content_search.py` 负责独立窗口、进度条和完成后的结果弹窗；结果详情显示文件大小和修改时间，右键可「打开文件」或「打开文件夹」。
- 支持 TXT/Markdown/CSV/日志/代码和 DOCX/XLSX/PPTX；不读取 PDF（当前项目没有 PDF 解析依赖）。

## 资源目录设置

- 网页里点右上角齿轮，或在桌面版菜单「偏好 → 设置…」（`Ctrl+,`）。
- 支持绝对路径，例如 `D:\Videos`、`E:\电影\收藏`；可添加多个。
- 目录列表按空间保存在各自的 `anyfile.db` 中；切换空间后设置页只管理当前空间的目录。
- 首次启动如果没有目录，会自动创建并加入项目下的 `资源文件夹`。

## 设置面板

桌面版「偏好 → 设置…」（`Ctrl+,`）采用左侧分区、右侧内容的布局，新增设置页只需加一个页面：

- **资源目录**：添加 / 移除 / 打开资源目录；
- **基础分类**：表格方式编辑名称、扩展名和预览类型；可点「新增分类」添加自定义基础分类（例如字幕、电子书），自定义分类同样能出现在左侧分类树里。保存后会立即重新扫描，按新规则重新分类；未匹配的扩展名归入“其他”。
- **界面**：深色/浅色主题、UI 缩放（50%–200%，步进 25%）、是否跟随系统缩放，以及关闭主窗口时的行为（每次询问 / 最小化到系统托盘 / 退出程序）；
- **默认程序**：按基础分类指定可执行文件。

## Agent / MCP

AnyFile 提供两种给 Agent 整理分类和标签的接入方式：

- **HTTP Agent API**：`/api/agent/...`，支持概览、文件检索、批量创建/改名/删除分类和标签、`dry_run` 预览；详见 [docs/AGENT_API.md](docs/AGENT_API.md)；
- **MCP Server**：`anyfile/mcp_http.py` 在同一个 Flask 后端提供 `/mcp`（Streamable HTTP），随 AnyFile 启动；暴露 `overview`、`list_files`、`assign_category`、`assign_tag` 等工具，不需要单独 bat 或进程。配置和工具说明见 [docs/AGENT_MCP.md](docs/AGENT_MCP.md)。

### 其他 DSH 用户怎样接入

AnyFile 运行后，`http://127.0.0.1:8848/mcp` 就是 MCP 地址；如果 8848 被占用，以 `帮助 → MCP 接入说明…` 或 `/api/health` 的 `mcp_url` 为准。

DSH Desktop 在 `%USERPROFILE%\.dsh\profiles\desktop\cordis.patch.yml` 追加：

```yaml
- insert:
    - id: anyfile-mcp
      name: '@deepseek-ai/dsh-mcp-client'
      config:
        serverName: anyfile
        transport: streamable-http
        url: http://127.0.0.1:8848/mcp
        failOnStartupError: false
```

然后重启 DSH。DSH 和 AnyFile 必须运行在同一台电脑上，AnyFile 未启动时不影响 DSH。EXE 安装目录的 `docs/` 包含完整 MCP 文档，程序内也有 `帮助 → MCP 接入说明…`。

## 数据位置

**运行时只使用用户目录**：`~/.any-file`（Windows 即 `C:\Users\<用户名>\.any-file`）。除 Python 自动生成的 `.pyc` 外，程序不会把数据库、缓存、配置或状态写到项目目录。

| 文件 / 目录 | 内容 |
| --- | --- |
| `anyfile.db` | 默认空间的 SQLite：资源目录、文件索引、媒体元数据、界面状态、标签、备注 |
| `spaces.json` | 空间清单（默认空间 + 新建空间） |
| `spaces/<id>/` | 新空间的独立数据库、缩略图、预览、备份 |
| `spaces-trash/` | 删除空间时移动到这里，便于恢复；不涉及资源文件 |
| `thumbs/` | 默认空间缩略图缓存 |
| `player-previews/` | 播放器进度条悬停帧缩略图缓存 |
| `previews/` | 图片查看器预览缓存（最长边 1600px） |
| `backups/` | 启动时自动生成的数据库备份（最多保留 10 份） |
| `settings.ini` | 桌面窗口/面板布局、主题、UI 缩放、分类展开状态、播放器设置、续播位置 |
| `webview/`、`webview-cache/` | WebEngine 的配置与缓存 |

- 界面状态（分类、页码、排序、缩略图大小、静音、最后选中的文件）会随操作自动保存；可在顶栏扩展菜单关闭「记住资源视图页面」。
- 播放续播位置保存在 `settings.ini` 的 `player/pos/<id>`；可在顶栏扩展菜单关闭「记住上次播放」。
- 旧版项目内 `data/` 如果存在且用户目录还没有数据库，首次启动会**复制**到 `~/.any-file`；复制后项目 `data/` 不再被读写，也不会被当作缓存清理。
- `ANYFILE_DATA` 只在 `ANYFILE_TESTING=1` 时用于自动化测试隔离；正常使用即使误设也不会改变数据目录。
- 如果 `~/.any-file` 不可写，程序会明确报错并退出，**不会**偷偷回退到项目目录或临时目录。
- 如果 `AnyFile.bat` 本身以 Low 完整性运行（例如从 DSH 终端/受限工具进程启动），Windows 会让子进程也保持 Low，Explorer 和 Shell COM 都无法打开文件夹；此时入口会明确拒绝启动。请在 Windows 资源管理器中双击 `AnyFile.bat`。
- 如果 `pythonw.exe` 文件带有 `Low Mandatory Level`（DSH `workspace-write` 工作区会这样），Windows 即使以普通用户启动也会按 Low 运行。`AnyFile.bat` 会自动把程序同步到 `%LOCALAPPDATA%\AnyFile\app` 后从该副本启动；真实数据仍在 `~/.any-file`。首次需要复制便携 Python，可能稍慢。
- 复制/启动前，`AnyFile.bat` 会请求 `http://127.0.0.1:8848/api/health` 判断是否已有 AnyFile 在运行（不会误把 TIME_WAIT 连接当成占用）；如果主窗口最小化到了系统托盘，会提示先右键托盘图标选择“退出 AnyFile”，避免边运行边覆盖程序文件。
- 仍提示无法启动时，用任务管理器「文件 → 运行新任务」启动 `AnyFile.bat`，或检查安全软件是否拦截 `python.exe`。
- 清理项目目录时永远不要删除 `~/.any-file`；数据库启动备份在 `~/.any-file/backups/`。

## 配置

| 方式 | 说明 |
| --- | --- |
| `--root` | 额外添加一个资源目录，例如 `AnyFile.bat D:\Videos` 或 `python app.py --root D:\Videos` |
| `ANYFILE_ROOT` | 环境变量；首次启动（还没有任何目录）时作为默认目录 |
| `ANYFILE_DATA` | 仅测试用；必须同时设置 `ANYFILE_TESTING=1`，否则忽略 |
| `--port` | 服务端口，默认 `8848`，被占用时自动换一个空闲端口 |
| `--open` | 网页版启动后自动打开浏览器 |

## API

### 文件与浏览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查（含 `mcp` 路径） |
| POST | `/api/content-search` | 启动当前空间内容搜索，Body：`{"query": "...", "case_sensitive": false}` |
| GET | `/api/content-search/<job_id>` | 查询进度；只有在 `done` 时返回 results |
| POST | `/api/content-search/<job_id>/cancel` | 取消搜索任务 |
| GET | `/api/spaces` | 空间列表和当前空间 |
| POST | `/api/spaces` | 新建空空间 |
| POST | `/api/spaces/<id>/activate` | 切换当前空间 |
| PUT | `/api/spaces/<id>` | 重命名空间 |
| DELETE | `/api/spaces/<id>` | 删除非默认空间（元数据移入 spaces-trash） |
| GET | `/api/revision` | 内容版本号，用于页面实时刷新 |
| POST/GET/DELETE | `/mcp` | MCP Streamable HTTP（随 Flask 服务启动） |
| GET | `/api/files?refresh=1` | 扫描并返回全部文件（含分类、大小、时长、缩略图/预览地址） |
| GET | `/api/scan-status` | 后台扫描进度 |
| GET | `/api/file/<id>` | 单文件详情 |
| PUT | `/api/file/<id>/alias` | 设置/清除显示别名 |
| PUT | `/api/file/<id>/note` | 设置/清除备注（最长 5000 字符） |
| DELETE | `/api/file/<id>` | 删除文件（Windows 进回收站，有确认） |
| GET | `/api/thumb/<id>` | 缩略图 JPEG |
| GET | `/api/preview/<id>` | 图片查看器预览 JPEG；首次后台生成，失败回退原图 |
| GET | `/api/raw/<id>` | 原始文件 |
| GET | `/api/text/<id>` | 文本预览（1 MB 上限） |
| GET | `/api/document/<id>` | 文本文档分段预览（`offset`、`limit`、`encoding`），Office 文档解析预览 |
| GET | `/api/stream/<id>` | 音视频流（支持 Range，供网页版使用） |
| POST | `/api/open/<id>` | 用分类默认程序打开；未配置时回退系统默认 |
| POST | `/api/open/<id>?system=1` | 强制系统默认程序 |
| POST | `/api/reveal/<id>` | 打开所在文件夹并定位文件 |
| POST | `/api/open-folder` | 打开第一个资源目录 |
| PUT | `/api/file/<id>/favorite` | 收藏/取消收藏，Body：`{"favorite": true}` |
| POST | `/api/files/favorite` | 批量收藏/取消收藏，Body：`{"file_ids": [...], "favorite": true}` |

### 分类、标签

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET/POST | `/api/categories` | 读取/新建自定义分类树 |
| PUT | `/api/categories/<id>` | 改分类名称、扩展名 |
| PUT | `/api/categories/<id>/move` | 拖动改变父级 |
| DELETE | `/api/categories/<id>` | 删除分组/分类及子分类 |
| POST | `/api/categories/<id>/files` | 批量加入/移出分类 |
| GET/POST | `/api/tags` | 标签列表/新建 |
| PUT/DELETE | `/api/tags/<id>` | 重命名/删除标签 |
| POST | `/api/files/<id>/tags` | 给单文件加标签，Body：`{"tag_id": 1}` |
| DELETE | `/api/files/<id>/tags/<tag_id>` | 移除单文件标签 |
| POST | `/api/files/tags` | 批量设置文件标签，Body：`{"file_ids": [...], "tag_id": 1, "assign": true}` |
| GET/POST | `/api/quick-views` | 快速查看列表/添加 |
| POST | `/api/quick-views/remove` | 移除快速查看 |

### 设置与资源目录

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET/PUT | `/api/ui-state` | 读取/保存页面 UI 状态 |
| GET/PUT | `/api/default-apps` | 分类默认程序 |
| GET/PUT | `/api/basic-categories` | 基础分类编辑 |
| GET/PUT | `/api/basic-extensions` | 扩展名规则编辑 |
| GET/PUT | `/api/basic-labels` | 分类显示名编辑 |
| GET/POST | `/api/roots` | 资源目录列表/添加 |
| PUT/DELETE | `/api/roots/<id>` | 隐藏/移除资源目录 |

Agent API 的路由、幂等性和 `dry_run` 约定见 [docs/AGENT_API.md](docs/AGENT_API.md)。

## Git / 发布包约定

本目录按普通 Git 仓库组织，`.gitignore` 已排除运行时和本机数据：

- **不提交**：`python/` 内置运行时、`资源文件夹/` 里的实际媒体、`data/`、`.tmp*/`、`__pycache__/`、数据库/缩略图/预览/WebEngine 缓存、桌面 `settings.ini`、日志和编辑器目录。
- **保留**：源码、模板、静态资源、`docs/` 文档与截图、`requirements.txt`、启动脚本，以及 `资源文件夹/.gitkeep` 占位文件。
- clone 后如果没有内置运行时：双击 `setup.bat` 安装到 `.venv`，或从完整发布包复制 `python/`；`资源文件夹` 不存在时首次启动会自动创建。
- 样本媒体不要用 Git LFS 提交；需要演示数据时运行 `.venv\Scripts\python.exe tools\make_demo.py`。
- 提交前建议检查：

```powershell
git status --short
git diff --cached --stat
```

- 代码风格：Python 4 空格；JS/CSS/HTML/Markdown 2 空格；UTF-8；源码 LF，`.bat` 使用 CRLF（见 `.gitattributes` 和 `.editorconfig`）。
- 提交信息使用 `type: summary`，例如 `fix: keep category selection stable`、`docs: add agent development guide`。

## 说明

- 视频缩略图依赖 ffmpeg，项目通过 `imageio-ffmpeg` 自带可执行文件，无需单独安装。
- 桌面版启动代码默认加了 `--disable-gpu`（当前机器的 GPU 初始化会失败，软件渲染足够），显卡正常可改掉 `anyfile/desktop_app.py` 中的默认环境变量。
- QtWebEngine 官方构建不含 H.264，所以桌面版双击视频会打开原生播放器；网页版直接使用浏览器播放。
- 浏览器能直接播放的格式取决于编码：MP4(H.264/AAC) 最稳；RMVB、部分 AVI/MKV 会提示用系统播放器打开。
- `~/.any-file` 可以随时删除：下次启动会重新建立 SQLite 索引并重新生成缩略图/预览，界面状态也会重置。
- 调试日志位于 `~/.any-file/logs/anyfile-YYYY-MM-DD.log`：按天建文件，单个超过 2 MB 后转 `.1`/`.2`，默认保留 7 天；包含启动环境、未捕获异常，以及“打开文件夹”失败时的 Shell 错误码。

## 打包 EXE

双击项目根目录的 `build_exe.bat`。脚本会自动检查并安装 PyInstaller，然后生成：

```text
dist\AnyFile\AnyFile.exe
dist\AnyFile\_internal\
```

第一次打包需要联网安装 PyInstaller，之后会复用。输出是目录形式而不是单文件，启动更快；分发时需要把整个 `dist\AnyFile` 文件夹一起复制。

**不要运行 `build\AnyFile\AnyFile.exe`**：`build` 是 PyInstaller 的中间目录，没有 `_internal` 运行库，会报 `Failed to load Python DLL ... python312.dll`。正确入口只有 `dist\AnyFile\AnyFile.exe`，且必须保留同目录的 `_internal` 文件夹。

用户数据仍然保存在 `%USERPROFILE%\.any-file`，不会写进 EXE 目录。首次运行会在 EXE 同目录创建空的 `资源文件夹`，也可以在设置里添加自己的资源目录。

## License

本项目采用 MIT License，详见 [LICENSE](LICENSE)。

