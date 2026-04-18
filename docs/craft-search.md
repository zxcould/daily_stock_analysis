# Craft 文档搜索（Web + API）

在 Web 侧边栏打开 **Craft**，可在浏览器里搜索已连接的 Craft 空间文档。

## 后端要求

1. 在 Craft 中创建工作流 MCP 链接，将完整 URL 写入环境变量 **`CRAFT_MCP_URL`**（服务端访问，勿提交到仓库）。
2. 重启 API / `main.py --serve-only` 等进程使变量生效。

## 精确搜索

调用 Craft MCP 的 `documents_search`，使用关键词子串匹配（`include`）。可选按文件夹缩小范围。

## 语义搜索（块级）

在已配置嵌入 API 的前提下，后端会：

1. 用 MCP `documents_list` 列出文档（可按文件夹限制数量）；
2. 对每个文档用 `blocks_get`（JSON）抽取带 `markdown` 的文本块；
3. 调用 OpenAI 兼容的 **`POST .../v1/embeddings`** 计算查询与块的向量，按余弦相似度排序返回 Top-K。

环境变量（见根目录 `.env.example`）：

- **`CRAFT_SEARCH_OPENAI_API_KEY`**：专用 Key（推荐）；若留空则依次尝试 **`AIHUBMIX_KEY`**、**`OPENAI_API_KEY`**。
- **`CRAFT_SEARCH_OPENAI_BASE_URL`**：专用 Base URL；留空则复用 **`OPENAI_BASE_URL`**（并自动补全为以 `/v1` 结尾）。
- **`CRAFT_SEARCH_EMBEDDING_MODEL`**：默认 `text-embedding-3-small`（需与所选供应商支持的模型一致）。

## HTTP 接口

前缀：`/api/v1/craft`

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/status` | MCP 是否配置、连接探测 |
| GET | `/folders` | 文件夹列表 |
| GET | `/documents` | 文档列表，`folderIds` / `location` 查询参数 |
| POST | `/search/exact` | 精确搜索 body：`query` 或 `regexp` / `regexps` |
| POST | `/search/semantic` | 语义搜索 body：`query`，可选 `folderIds`、`topK` 等 |

启用 **ADMIN_AUTH_ENABLED** 时，上述接口与站内其他 `/api/v1/*` 一样需要登录 Cookie。
