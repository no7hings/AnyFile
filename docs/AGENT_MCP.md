# AnyFile MCP Server

`anyfile/mcp_server.py` 是一个零额外依赖的 **MCP stdio 服务**，把 AnyFile 的分类/标签整理能力暴露成工具，供 DSH 或其他 MCP 客户端调用。

- 不占端口，通过标准输入输出通信；
- 与桌面版/网页版共用同一个数据目录和 SQLite；
- 只做归档、标签和分类管理，不移动或删除磁盘文件。

## 启动

MCP 客户端启动时直接拉起 `AnyFile.bat --mcp`，不需要单独运行 bat，也不需要先打开桌面窗口：

```bat
AnyFile.bat --mcp
```

`AnyFile.bat` 不带参数时打开桌面窗口；带 `--mcp` 时只运行 stdio MCP 服务。等价命令：

```bat
python\python.exe -m anyfile.mcp_server
```

启动日志会输出到 stderr（例如数据目录），stdout 只输出 MCP JSON-RPC。

## 客户端配置

通用 MCP 客户端配置（JSON）：

```json
{
  "mcpServers": {
    "anyfile": {
      "command": "D:\\WORKSPACE\\AgentProject\\AnyFile\\AnyFile.bat",
      "args": ["--mcp"],
      "cwd": "D:\\WORKSPACE\\AgentProject\\AnyFile",
      "env": {
        "ANYFILE_DATA": "C:\\Users\\<你的用户名>\\.any-file"
      }
    }
  }
}
```

不需要单独部署或手动运行 MCP：客户端每次打开工具/会话时按上面的命令拉起 `AnyFile.bat --mcp`，进程随客户端退出。也可以把 `command` 直接指向 `python\python.exe`，`args` 为 `["-m", "anyfile.mcp_server"]`。

`ANYFILE_DATA` 不是必须的；如果桌面版启动时提示“用户数据目录不可写”并回退到了项目 `data`，这里要填实际的数据目录，否则 MCP 会读不到同一份分类/标签数据。可以在 AnyFile 控制台或 `/api/health` 查看实际目录。

## 工具

| 工具 | 用途 |
| --- | --- |
| `overview` | 基础分类、自定义分类树、标签及数量 |
| `list_files` | 按关键词 / 分类 / 标签 / 类型列出文件，拿到文件 ID |
| `create_category` | 新建自定义分类或分组 |
| `update_category` | 改名或修改扩展名 |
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

- MCP `initialize` / `tools/list` / `tools/call` / `ping`；
- 支持 `2024-11-05`、`2025-03-26`、`2025-06-18` 协议版本；
- `tools/call` 同时返回文本 JSON 和 `structuredContent`，便于不同客户端读取。

## 安全

- 服务只通过 stdio 被父进程拉起，不监听网络；
- 删除分类/标签只影响 AnyFile 归档关系；
- 如果同一时间桌面版正在运行，SQLite 使用 WAL，可并发读取，但建议批量整理后刷新界面。
