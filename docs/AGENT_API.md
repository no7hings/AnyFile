# AnyFile Agent API

AnyFile 自带一组给自动化 Agent 使用的 JSON 接口，用于读取资源、整理自定义分类和标签。
接口和网页/桌面版共享同一个 SQLite 数据库，不需要额外启动服务；只要 AnyFile 的 Web 服务在运行即可。

- 地址：`http://127.0.0.1:<端口>/api/agent`
- 端口：默认 `8848`，被占用时桌面版启动会在控制台打印实际地址
- 数据目录：与控制台打印的“数据目录”一致（默认 `~/.any-file`）
- 当前空间：所有接口默认作用于当前活动空间；空间之间数据库隔离，不提供跨空间聚合

## 认证（可选）

默认只监听本机、不校验。若设置了环境变量 `ANYFILE_AGENT_TOKEN`，请求需要带：

```http
Authorization: Bearer <token>
```

或：

```http
X-Agent-Token: <token>
```

`GET /api/agent/manifest` 会返回当前是否开启认证。

## 概念

| 概念 | 说明 |
| --- | --- |
| 基础分类 | 按扩展名自动归类，例如视频/图片/文档；规则在设置里配置，不能手动给文件指定 |
| 自定义分类 | 数据库里的分类节点，`id` 是整数；可手动添加文件，也可按扩展名自动匹配；`is_group=true` 是分组 |
| 标签 | 多选标签，一个文件可以有多个，和分类独立 |
| 文件 ID | 扫描生成，路径变化后会变化；先从 `/api/agent/files` 获取 |

整理文件时优先使用**自定义分类**做归档，**标签**做跨分类的主题标记。

## 接口

### 1. 能力清单

```http
GET /api/agent/manifest
```

返回可用接口、操作类型、限制和概念说明。

### 2. 概览

```http
GET /api/agent/overview
```

返回：

- 资源目录；
- 基础分类及文件数；
- 自定义分类树（含每个分类/分组的文件数）；
- 标签及文件数。

### 3. 文件列表 / 搜索

```http
GET /api/agent/files?q=关键词&category=custom:3&tags=1,2&kind=video&limit=50&offset=0
```

| 参数 | 说明 |
| --- | --- |
| `q` | 文件名或路径关键词 |
| `category` | 基础分类 key（如 `video`）或自定义分类 ID（`3` / `custom:3`） |
| `tag` / `tags` | 标签 ID，逗号分隔；命中任意一个即返回 |
| `kind` | 基础类型：`video/image/audio/document/archive/code/other` |
| `limit` | 1–200，默认 50 |
| `offset` | 偏移量 |

返回每个文件的 `id`、`name`、`path`、`category`、`kind`、`categories`、`tags`，可直接用于后续批量操作。

### 4. 文件详情

```http
GET /api/agent/files/<file_id>
```

### 5. 实时刷新

页面和桌面侧边栏会定时读取：

```http
GET /api/revision
```

分类、标签、资源目录、备注、别名、快速查看发生变化时，SQLite 触发器会递增 revision；页面检测到变化后自动重载分类树、标签和文件列表，不需要手动 F5。

### 6. 资源目录

```http
GET /api/agent/roots
POST /api/agent/roots
PUT /api/agent/roots/<id>
DELETE /api/agent/roots/<id>
```

添加目录：

```json
{"path": "F:\\video\\film"}
```

- `POST` 只添加到索引，不移动磁盘文件；随后调用扫描接口；
- `POST` 可带 `filter`，例如 `{"filter":{"include_ext":["mkv","mp4"]}}`；
- `PUT` 的 Body 可以是 `{"hidden": true}`、`{"filter":{"include_ext":["mkv","mp4"]}}`、`{"dedupe": true}`；`{"filter":{}}` 恢复全部文件；
- `DELETE` 只移除索引关系，不删除磁盘文件。

### 7. 扫描

```http
GET /api/agent/scan-status
POST /api/agent/scan
```

```json
{"refresh": true}
```

`POST /api/agent/scan` 会同步扫描全部资源目录并返回 `total` 和扫描状态；目录很大时 Agent 需要留足超时时间。

### 8. 批量执行整理操作

```http
POST /api/agent/apply
Content-Type: application/json
```

```json
{
  "dry_run": true,
  "operations": [
    {
      "action": "create_category",
      "name": "字幕",
      "extensions": ["srt", "ass", "vtt"]
    },
    {
      "action": "assign_category",
      "category_id": 3,
      "file_ids": ["a1b2c3d4e5f6"],
      "assign": true
    }
  ]
}
```

`dry_run=true` 只校验并返回计划，不写入；确认后再以 `dry_run=false` 调用。

支持的 `action`：

| action | 参数 |
| --- | --- |
| `create_category` | `name`，可选 `parent_id`、`is_group`、`extensions` |
| `update_category` | `id`，至少一个 `name` / `extensions` |
| `delete_category` | `id`（级联子分类，不影响磁盘文件） |
| `create_tag` | `name` |
| `rename_tag` | `id`、`name` |
| `delete_tag` | `id` |
| `assign_category` | `category_id`（必须是分类，不能是分组）、`file_ids`、`assign` |
| `assign_tag` | `tag_id`、`file_ids`、`assign` |

限制：单次最多 50 个操作，每个操作最多 1000 个文件。所有操作会先整体校验，校验失败时不会执行任何操作。

## 示例

```bash
curl http://127.0.0.1:8848/api/agent/overview

curl "http://127.0.0.1:8848/api/agent/files?q=字幕&limit=20"

curl -X POST http://127.0.0.1:8848/api/agent/roots \
  -H "Content-Type: application/json" \
  -d '{"path":"F:\\video\\film"}'

curl -X POST http://127.0.0.1:8848/api/agent/scan \
  -H "Content-Type: application/json" \
  -d '{"refresh":true}'

curl -X POST http://127.0.0.1:8848/api/agent/apply \
  -H "Content-Type: application/json" \
  -d '{"operations":[{"action":"create_tag","name":"待整理"}]}'
```

### 新建「电影」分组并分类

1. 先创建分组，拿到返回的 `id`：

```json
{"operations":[{"action":"create_category","name":"电影","is_group":true}]}
```

2. 在返回结果里读取分组 `id`，再创建子分类（例如科幻、动作、剧情）：

```json
{"operations":[
  {"action":"create_category","name":"科幻","parent_id":7},
  {"action":"create_category","name":"动作","parent_id":7},
  {"action":"create_category","name":"剧情","parent_id":7}
]}
```

3. 用 `/api/agent/files` 拿视频文件 ID，再批量归类：

```json
{"operations":[
  {"action":"assign_category","category_id":8,"file_ids":["id1","id2"],"assign":true}
]}
```

## 注意

- 整理结果写入 SQLite 后会递增内容版本号，网页和桌面侧边栏约 1.2 秒内自动刷新；
- 删除分类/标签只删除 AnyFile 的归档关系，不删除磁盘文件；
- 文件 ID 来自当前扫描，移动文件后旧 ID 失效；
- 大批量整理建议分页读取文件，并先用 `dry_run` 校验。
