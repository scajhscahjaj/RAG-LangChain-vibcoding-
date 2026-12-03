# 商品知识库智能问答系统

基于 LangChain、FastAPI、React 和阿里云百炼的商品知识库 RAG 系统。系统支持用户注册登录、多用户多会话、知识库管理、流式问答、来源引用、会话恢复、管理员审计和调用量保护。

## 技术架构

- 前端：React 19、TypeScript、Ant Design、Vite、TanStack Query
- 后端：FastAPI、LangChain LCEL、SQLAlchemy
- 业务数据：SQLite WAL
- 向量数据：Chroma 本地持久化
- AI 服务：阿里云百炼北京区域
- 默认对话模型：`deepseek-v4.1-flash`
- 默认向量模型：`text-embedding-v4`
- 默认重排序模型：`gte-rerank-v2`

系统不需要 Docker、PostgreSQL、Redis、Celery 或本地 GPU。

## 首次安装

要求：

- Windows 10/11
- Python 3.12 或 3.13
- Node.js 20 或更高版本
- 可访问阿里云百炼和国内 pip/npm 镜像

在 PowerShell 中运行：

```powershell
.\setup.ps1
```

该脚本会创建 `.venv`、安装依赖、安装前端依赖并构建静态页面。

脚本默认使用 PyPI 官方源和 npmmirror。如果你的网络环境有可用的 pip 镜像，可以先设置 `PIP_INDEX_URL`，再运行安装脚本。

## 配置百炼

本地配置位于 `.env.local`，该文件已被 `.gitignore` 排除。

```dotenv
AI_MODE=bailian
BAILIAN_API_KEY=你的_API_KEY
BAILIAN_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
BAILIAN_NATIVE_BASE_URL=https://dashscope.aliyuncs.com/api/v1
BAILIAN_CHAT_MODEL=deepseek-v4.1-flash
BAILIAN_EMBEDDING_MODEL=text-embedding-v4
BAILIAN_RERANK_MODEL=gte-rerank-v2
```

如果只想查看页面或运行自动化测试，不产生云端费用，可以设置：

```dotenv
AI_MODE=mock
```

`mock` 模式使用确定性向量和简单的本地回答，仅适合测试，不代表真实大模型效果。

## 启动

```powershell
.\start.ps1
```

也可以直接双击 `start.bat`。

浏览器访问：

```text
http://127.0.0.1:8000
```

## 停止

直接双击项目根目录的 `stop.bat`，或在 PowerShell 中运行：

```powershell
.\stop.ps1
```

停止脚本只关闭占用 8000 端口且确认属于本项目的服务，不会关闭其他 Python 程序。

初始管理员：

```text
用户名：admin
密码：123456
```

首次登录后建议修改管理员密码。

登录 Cookie 不使用长期 Expires 或 Max-Age，因此刷新页面会保持登录，关闭浏览器后会话 Cookie 会自动失效，下次打开浏览器再进入系统时需要重新登录。

## 知识库操作

1. 使用管理员账号登录。
2. 进入“知识库管理”。
3. 新建知识库分类并上传 PDF、DOCX、TXT、Markdown、CSV 或 XLSX。
4. 等待文档状态变为“可用”。
5. 返回问答页面，选择知识库后提问。
6. 展开回答下方的引用卡片查看原文片段。

也可以在首次启动前运行演示数据脚本。下一次启动应用时，后台会自动建立索引：

```powershell
$env:PYTHONPATH="backend"
.\.venv\Scripts\python.exe scripts\seed_demo.py
```

扫描 PDF 和图片不做 OCR，需要先转换为可复制文字的 PDF 或文档。

## 本地数据

运行数据不会被提交到代码仓库：

```text
data/db/app.db       SQLite 业务数据
data/chroma/         Chroma 向量数据
data/uploads/        管理员上传的原始文件
```

备份和迁移时应同时复制这三个目录，并让应用处于停止状态，避免数据库正在写入。

## 开发模式

启动后端：

```powershell
$env:PYTHONPATH="backend"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

另开一个终端启动前端：

```powershell
cd frontend
npm.cmd run dev
```

访问 `http://127.0.0.1:5173`。

## 测试

```powershell
$env:PYTHONPATH="backend"
$env:AI_MODE="mock"
$env:APP_ENV="test"
.\.venv\Scripts\python.exe -m pytest backend\tests -q
```

前端类型检查：

```powershell
cd frontend
npm.cmd run typecheck
```

## 安全说明

- API Key 只存在后端 `.env.local`，不会被发送到浏览器。
- 密码使用 Argon2id 哈希保存。
- 登录使用 HttpOnly Cookie 和 CSRF 校验。
- 管理员不能通过业务接口查看普通用户聊天正文。
- 普通用户无法读取其他用户会话。
- 聊天和嵌入请求会发送到阿里云百炼，请勿上传禁止外发的数据。
