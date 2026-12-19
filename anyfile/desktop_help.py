"""AnyFile 的帮助文本和帮助窗口。"""

from __future__ import annotations

from . import __version__


def help_text(mcp_url: str | None = None) -> str:
    mcp_url = mcp_url or "http://127.0.0.1:8848/mcp"
    return f"""AnyFile {__version__} · 本地文件工作台

常用操作
  · 添加资源目录：设置（Ctrl+,）→ 资源目录
  · 刷新扫描：F5
  · 搜索：顶部搜索框
  · 内容搜索：Ctrl+Shift+F
  · 打开文件：双击；右键可复制路径/文件、打开文件夹、设置别名
  · 使用引导：帮助 → 使用引导（F1）；分类与标签使用引导：帮助 → 分类与标签使用引导…

关闭与托盘
  · 关闭主窗口默认询问“最小化到托盘”或“退出 AnyFile”，可勾选记住选择。
  · 托盘图标右键可显示主窗口或退出；退出会停止本地服务。
  · 设置（Ctrl+,）→ 界面 → 关闭主窗口时，可改为每次询问/最小化到托盘/退出程序。

播放器快捷键
  · Space 播放/暂停，F 最大化，Esc 退出全屏
  · ←/→ 单帧，Ctrl+←/→ ±5 秒，J/L ±10 秒
  · ↑/↓ 音量 ±1%，M 静音，N/P 上一集/下一集
  · 滚轮缩放画面，按住中键拖动画布，Ctrl+0 复位

命令行
  AnyFile.exe [--root PATH] [--port PORT]
  AnyFile.exe -h 或 AnyFile.exe --help 显示本帮助
  python desktop.py -h 显示命令行帮助

MCP（Agent / DSH）
  MCP 地址：{mcp_url}
  运行 AnyFile 后自动提供 /mcp（Streamable HTTP），不需要单独进程。
  桌面版：帮助 → MCP 接入说明… 可查看 DSH 配置。
  完整文档：安装目录 docs/AGENT_MCP.md

数据目录
  %USERPROFILE%\\.any-file
"""


def show_help_dialog(parent=None, mcp_url: str | None = None) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMessageBox

    box = QMessageBox(parent)
    box.setWindowTitle("AnyFile 帮助")
    box.setIcon(QMessageBox.Information)
    box.setText(f"AnyFile {__version__} · 本地文件工作台")
    box.setInformativeText(help_text(mcp_url))
    box.setTextInteractionFlags(Qt.TextSelectableByMouse)
    box.setStandardButtons(QMessageBox.Ok)
    box.exec()


def category_guide_text() -> str:
    return """分类和标签只记录在 AnyFile 的本地数据库中，不会移动、重命名、修改或删除磁盘文件。

分类
• 左侧「分类」面板可以新建分组和分类。
• 右键文件 → 添加到自定义分组，可勾选/取消；右键菜单还可以直接「新建分类并添加」。
• 分类可以绑定扩展名，匹配到的文件会自动出现在该分类里。
• 把文件卡片或多选文件拖到分类上可以批量归档。
• 删除分类只会删除分类节点和关联关系，不会删除磁盘文件。

收藏
• 文件卡片、列表和预览里的星标，或右键/详情菜单的「收藏」开关，可以收藏/取消收藏。
• 左侧分类最上方固定显示「收藏」，展示所有已收藏文件；收藏不会修改分类、标签或磁盘文件。

标签
• 左侧「标签」面板可以新建标签和标签分组。
• 右键文件 → 标签，可勾选已有标签；也可以「新建标签并添加」。
• 详情面板里可以编辑标签；一个文件可以同时有多个标签。
• 删除标签只会把它从文件上移除，不会删除磁盘文件。

忽略已分类
• 默认关闭。开启后，「全部」和视频/图片等基础分类视图会隐藏已归入自定义分类（手动归档或扩展名匹配）的文件。
• 自定义分类、标签和收藏视图不受影响；关闭后文件恢复显示。
• 可以在分类面板的「⋯」菜单或顶部「更多」菜单切换。

安全规则
• 分类和标签改名不会破坏已有归档关系，关联按数据库 ID 保存。
• 删除分类/标签前会确认；删除只影响 AnyFile 索引，不会触碰资源文件。
• 文件删除是另一项操作，会再次确认，并移动到回收站。
"""


def show_categories_guide_dialog(parent=None) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMessageBox

    box = QMessageBox(parent)
    box.setWindowTitle("分类与标签使用引导")
    box.setIcon(QMessageBox.Information)
    box.setText("分类与标签的使用和安全规则")
    box.setInformativeText(category_guide_text())
    box.setTextInteractionFlags(Qt.TextSelectableByMouse)
    box.setStandardButtons(QMessageBox.Ok)
    box.exec()
