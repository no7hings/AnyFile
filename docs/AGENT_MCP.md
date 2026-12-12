# AnyFile MCP Server

AnyFile 把 MCP 服务直接合并进了 **Flask 网页后端**：`anyfile/mcp_http.py` 在同一个进程、同一个端口上提供 `/mcp`（Streamable HTTP）。因此：

- 桌面版和网页版启动时 MCP 自动就绪，不需要单独的 `start-mcp.bat`，也不需要独立进程；
- MCP 与页面共用同一个 `Library`、SQLite、分类/标签数据；
- 不需要传 `ANYFILE_DATA`，MCP 读到的就是当前 AnyFile 实例的数据；
- 只做归档、标签和分类管理，不移动或删除磁盘文件。

## 启动

正常启动 AnyFile 即可：

- 桌面版双击 `AnyFile.bat`；
- 网页版运行 `python\python.exe app.py --open`。

MCP 地址（默认端口）：

```text
http://127.0.0.1:8848/mcp
```

端口被占用时 AnyFile 会换端口，以控制台输出和 `/api/health` 返回的 `mcp` 字段为准。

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

启动 AnyFile 后连接 `/mcp`，无需额外操作。

## 工具

| 工具 | 用途 |
| --- | --- |
| `overview` | 基础分类、自定义分类树、标签及数量 |
| `list_files` | 按关键词 / 分类 / 标签 / 类型列出文件，拿到文件 ID |
| `create_category` | 新建自定义分类或分组 |
| `update_category` | 改名或修改扩展名 |
| `move_category` | 移动分类/分组 |
| `delete_category` | 删除分类/分组（不含磁盘文件） |
| `create_tag` | 新建标签 |
| `rename_tag` | 标签改名 |
| `delete_tag` | 删除标签 |
| `assign_category` | 批量给文件添加/移除分类 |
| `assign_tag` | 批量给文件添加/移除标签 |
| `apply_operations` | 一次执行多个操作，支持 `dry_run` |

## 推荐使用顺序

1. 调用 `overview` 了解已有分类和标签；
2. 调用 `list_files` 搜索目标文件并拿到 `id`；
3. 先用 `apply_operations` + `dry_run=true` 校验计划；
4. 再实际执行；
5. 在 AnyFile 页面刷新查看结果。

## 协议

- Streamable HTTP：`POST /mcp` 收发 JSON-RPC；`GET /mcp` 提供 SSE 心跳；`DELETE /mcp` 关闭会话；
- MCP `initialize` / `tools/list` / `tools/call` / `ping`；
- 支持 `2024-11-05`、`2025-03-26`、`2025-06-18` 协议版本；
- `tools/call` 同时返回文本 JSON 和 `structuredContent`，便于不同客户端读取；
- 服务无状态，每个 POST 都可独立处理，不依赖会话 ID。

## 安全

- MCP 与 Web 后端共用 `127.0.0.1` 本地监听，不额外监听公网；
- 删除分类/标签只影响 AnyFile 归档关系；
- 如果同一时间桌面版正在运行，SQLite 使用 WAL，可并发读取；批量整理后刷新界面即可。
