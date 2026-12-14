# AnyFile MCP Server

AnyFile 把 MCP 服务直接合并进了 **Flask 网页后端**：`anyfile/mcp_http.py` 在同一个进程、同一个端口上提供 `/mcp`（Streamable HTTP）。因此：

- 桌面版和网页版启动时 MCP 自动就绪，不需要单独的 `start-mcp.bat`，也不需要独立进程；
- MCP 与页面共用同一个 `Library`、SQLite、分类/标签数据；
- 不需要传 `ANYFILE_DATA`，MCP 读到的就是当前 AnyFile 实例的数据；
- 只做归档、标签和分类管理，不移动或删除磁盘文件；
- 所有写操作会触发内容版本号，网页和桌面侧边栏会实时刷新分类、标签和计数；
- 所有工具都作用于**当前活动空间**；空间之间数据库、分类、标签和资源目录完全隔离，没有“全部空间”聚合视图。切换空间请在 AnyFile 桌面侧栏标题中进行。

## 启动

正常启动 AnyFile 即可：

- 桌面版双击 `AnyFile.bat`；
- 网页版运行 `python\python.exe app.py --open`。

MCP 地址（默认端口）：

```text
http://127.0.0.1:8848/mcp
```

端口被占用时 AnyFile 会换端口，以控制台输出、窗口标题和 `/api/health` 返回的 `mcp_url` 字段为准。

> `anyfile/mcp_server.py` 仍保留协议核心（`Organizer`、工具定义、JSON-RPC 处理），但 HTTP 入口不再启动它作为独立进程；客户端也不需要再配 stdio 命令。

## 客户端配置

通用 Streamable HTTP 配置：

```json
{
  "mcpServers": {
    "anyfile": {
      "url": "http://127.0.0.1:8848/mcp",
      "transport": "streamable-http"
    }
  }
}
```

DSH 的 MCP 客户端使用 `transport: streamable-http`、`url` 和可选的 `serverName: anyfile`；`failOnStartupError` 建议设为 `false`，这样 AnyFile 没启动时不会影响 DSH 本身。

DSH Desktop 的 profile patch 文件通常是：

```text
%USERPROFILE%\.dsh\profiles\desktop\cordis.patch.yml
```

在文件末尾追加：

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

重启 DSH 后即可使用 `mcp__anyfile__list_files`、`mcp__anyfile__overview` 等工具。也可以把 `docs/dsh-mcp.patch.yml` 的内容直接复制过去。

启动 AnyFile 后连接 `/mcp`，无需额外操作。DSH 和 AnyFile 需要运行在同一台电脑上；AnyFile 只监听 `127.0.0.1`。

## 工具

| 工具 | 用途 |
| --- | --- |
| `overview` | 基础分类、自定义分类树、标签及数量 |
| `list_roots` | 列出资源目录 |
| `add_root` | 添加本地资源目录（如 `F:\video\film`） |
| `update_root` | 修改目录隐藏状态、扩展名白名单或内容去重 |
| `remove_root` | 移除资源目录，不删除磁盘文件 |
| `scan_library` | 扫描全部资源目录，大目录需要较长等待 |
| `ui_action` | 模拟页面操作：切分类、标签筛选、网格/列表切换、选中/打开文件、搜索、排序、翻页、刷新 |
| `desktop_test` | 测试已打开的桌面窗口：状态、截图、真实“打开文件夹”、按日期读取最新日志 |
| `list_files` | 按关键词 / 分类 / 标签 / 类型列出文件，拿到文件 ID |
| `create_category` | 新建自定义分类或分组 |
| `update_category` | 改名或修改扩展名 |
| `move_category` | 移动分类/分组 |
| `delete_category` | 删除分类/分组（不含磁盘文件） |
| `list_tags` | 列出标签分组、标签及其分组归属 |
| `create_tag` | 新建标签，可传 `group_id` 直接放入分组 |
| `rename_tag` | 标签改名 |
| `move_tag` | 把标签移动到另一个分组，`group_id: null` 表示未分组 |
| `delete_tag` | 删除标签 |
| `create_tag_group` | 新建标签分组 |
| `rename_tag_group` | 标签分组改名 |
| `delete_tag_group` | 删除标签分组，组内标签回到未分组 |
| `assign_category` | 批量给文件添加/移除分类 |
| `assign_tag` | 批量给文件添加/移除标签 |
| `apply_operations` | 一次执行多个操作，支持 `dry_run`；实际执行使用单事务，任一操作失败会整体回滚 |

## 桌面测试接口

`desktop_test` 只操作已经打开的桌面窗口，不需要另开测试实例。它适合在用户正开着 AnyFile 时由 Agent 验证界面和系统交互。

```text
desktop_test {"action":"status"}
desktop_test {"action":"logs","lines":200}
desktop_test {"action":"screenshot"}
desktop_test {"action":"reveal","file_id":"<file id>"}
desktop_test {"action":"reveal","path":"F:\\video\\sample.mkv"}
```

- `status`：窗口标题、主题、播放器数量、当前选中文件、命令桥状态；
- `screenshot`：保存到 `~/.any-file/debug/desktop-YYYYmmdd-HHMMSS-N.png`，返回绝对路径；
- `reveal`：在当前 GUI 线程执行真实的打开文件夹流程，返回 `shell`、`qtdesktop` 和错误信息；
- `logs`：读取 `~/.any-file/logs/anyfile-*.log` 的最新文件尾部，默认 100 行；
- 网页版没有桌面窗口时，状态/截图/打开文件夹会返回“桌面窗口未连接”。

## 推荐使用顺序

1. `list_roots` 看已有资源目录；没有目标目录就 `add_root`，再 `scan_library`；
2. 调用 `overview` 了解已有分类和标签；
3. 调用 `list_files` 搜索目标文件并拿到 `id`；
4. 先用 `apply_operations` + `dry_run=true` 校验计划；
5. 再实际执行；
6. AnyFile 页面约 1.2 秒内自动刷新分类树、标签和文件列表，无需手动刷新。

### 目录去重

```text
update_root {"id": 3, "dedupe": true}
scan_library {}
```

开启后，相同内容的文件在该目录只保留一条索引；未开启去重的目录仍保留自己的副本。所有副本所在目录都开启时只保留一份。原始文件不会被删除。

### 只把视频加入索引

```text
update_root {"id": 3, "filter": {"include_ext": ["mkv","mp4","avi","rmvb","ts","m2ts","webm","mov","wmv"]}}
scan_library {}
```

传 `{"filter": {}}` 恢复全部文件；原始文件不会移动或删除。

### 模拟页面操作

`ui_action` 会把命令排入 UI 队列，正在运行的 AnyFile 页面每 0.7 秒领取并执行，通常 1 秒内完成；工具会等待最多 4 秒并返回执行结果。

```json
{"action": "set_mode", "mode": "custom:4"}
{"action": "set_view_mode", "view_mode": "list"}
{"action": "set_tag_filters", "tag_filters": [1, 2]}
{"action": "select_file", "file_id": "a1b2c3d4e5f6"}
{"action": "open_file", "file_id": "a1b2c3d4e5f6"}
{"action": "set_query", "query": "报告"}
{"action": "set_sort", "sort": "mtime"}
{"action": "set_page", "page": 2}
{"action": "refresh"}
{"action": "close_viewer"}
{"action": "open_settings"}
```

这些操作只改变页面状态，不删除、不移动磁盘文件；页面未打开时命令会排队。

### 标签分组示例

```text
list_tags {}
create_tag_group {"name": "状态"}
create_tag {"name": "待读", "group_id": 1}
move_tag {"tag_id": 2, "group_id": 1}
move_tag {"tag_id": 2, "group_id": null}
rename_tag_group {"id": 1, "name": "阅读状态"}
delete_tag_group {"id": 1}
```

删除分组不会删除标签；标签会回到「未分组」。这些操作只修改索引里的标签元数据，不移动文件。

### 分类电影示例

1. `create_category`：`{"name":"电影","is_group":true}`，拿到分组 id；
2. 再创建子分类：`{"name":"科幻","parent_id":<分组id>}`，动作/剧情等同理；
3. `list_files` 过滤 `kind=video`，获取文件 id；
4. `assign_category` 直接把文件加入对应子分类；
5. 最后刷新 AnyFile 页面。

## 协议

- Streamable HTTP：`POST /mcp` 收发 JSON-RPC；`GET /mcp` 提供 SSE 心跳；`DELETE /mcp` 关闭会话；
- MCP `initialize` / `tools/list` / `tools/call` / `ping`；
- 支持 `2024-11-05`、`2025-03-26`、`2025-06-18` 协议版本；
- `tools/call` 同时返回文本 JSON 和 `structuredContent`，便于不同客户端读取；
- 服务无状态，每个 POST 都可独立处理，不依赖会话 ID。

## 安全边界

MCP 是“整理归档”的工具层，不是文件操作层：

- **不会移动、重命名或删除磁盘文件**；
- `add_root` / `update_root` / `remove_root` 只增删索引里的资源目录记录，不碰目录内容；
- 目录可设置扩展名白名单，例如只把 `mkv/mp4` 加入索引；原始文件仍在磁盘上；
- 删除分类/标签只删除 AnyFile 的归档关系，不删除文件；
- 所有分类/标签/备注/别名变更只写 SQLite，并自动递增 revision 让 UI 实时刷新；
- 写库前有启动自动备份（`~/.any-file/backups/`），批量操作可先用 `dry_run` 预览；
- `apply_operations` 实际执行使用单事务，任一操作失败会整体回滚，并在结果里返回 `rolled_back: true`；
- MCP 与 Web 后端共用 `127.0.0.1` 本地监听，不额外监听公网。
