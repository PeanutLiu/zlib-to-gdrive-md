---
name: zlib-to-gdrive-md
description: >-
  从 Z-Library 搜索并下载电子书，自动将其转换为结构化 Markdown（支持 EPUB、文字版 PDF、扫描版 PDF 自动离线 OCR、DOCX、TXT），
  并上传保存到用户的 Google Drive（默认存入 Z-Library Markdown 文件夹，也可按用户要求存到指定文件夹）。
  当用户说"下载某本书并转成 Markdown 存到 Google Drive"、"去 Z-Library 找书转 md 上传云盘"、"把《xxx》存到 Drive"时使用此技能。
---

# Z-Library 下载 → Markdown 化 → 上传 Google Drive

将 Z-Library 电子书一站式转为可检索、适合 AI 阅读的 Markdown 文档并归档到 Google Drive。

## 前置依赖

- **Z-Library 工具**：已配置 `zlib` MCP 服务及/或 `zlib` CLI（用于大文件后台下载）。
- **Google Drive 工具**：已安装并授权 `gdrive` CLI。
- **Python 3.10+**：已安装 `requirements.txt` 中的依赖（`beautifulsoup4`、`pymupdf`、`rapidocr-onnxruntime`）。

## 执行流程

### 1. 在 Z-Library 搜书（优先 EPUB）
- 调用 `zlib` MCP 的 `search_books` 搜索书名/作者。
- 若存在多个格式，**优先选择 `epub`**（结构最干净、秒级转换）；其次选择文字版 `pdf`、`docx`、`txt`；若只有扫描版 `pdf`，脚本会自动走离线 OCR。
- 若同名书籍存在明显不同版本/作者，先列出候选让用户选择；唯一或高度匹配时直接继续。

### 2. 下载到本地目录
- 下载目标目录默认为 `<DOWNLOAD_DIR>`（如 `./downloads/zlib`，可按环境自行指定）。
- **小文件（< 20 MB）**：可直接调用 `zlib` MCP 的 `download_book`（传入 `id` 与目标目录 `dir`）。
- **大文件（≥ 20 MB）**：改用命令行后台下载，避免 MCP 调用超时：
  ```bash
  zlib download "<id:hash>" -d "<DOWNLOAD_DIR>" --json
  ```

### 3. 转换为 Markdown
运行本 Skill 附带的转换脚本 [ebook_to_md.py](./scripts/ebook_to_md.py)：

```bash
python "<SKILL_DIR>/scripts/ebook_to_md.py" "<下载的文件路径>"
```

- **EPUB / DOCX / TXT / 文字版 PDF**：直接提取文本与目录结构，数秒内完成。
- **扫描版 PDF**：脚本自动检测文本层为空，并自动启用 `rapidocr_onnxruntime` 多进程离线 OCR（默认 `--dpi 160 --workers 8`，支持断点续传），同时按 PDF 书签目录自动插入多级 Markdown 标题。大部头扫描书（数百页）会耗时数分钟，请使用后台任务并耐心等待完成。
- 默认在同目录生成同名 `.md` 文件，stdout 输出 JSON 报告（含 `output`、`chars`、`method` 等字段）。

### 4. 上传到 Google Drive
1. 确认 `gdrive` CLI 已就绪：
   ```bash
   gdrive --version
   ```
2. 获取目标文件夹 ID：
   - **默认文件夹**（如 `Z-Library Markdown`）或用户指定的其他文件夹（如 `Reading Notes`），先搜索获取其 `<FOLDER_ID>`：
     ```bash
     gdrive readonly search --name-contains "Z-Library Markdown" --type folder
     ```
   - 如目标文件夹尚不存在，可先创建后再上传。
3. 上传 Markdown 文件并获取访问链接：
   ```bash
   gdrive mutate upload "<本地.md路径>" --parent <FOLDER_ID>
   gdrive readonly url <新文件FILE_ID>
   ```
   > 若遇到 Google Drive API 瞬时限流（`403 rateLimitExceeded`），等待数秒后重试即可。

### 5. 交付汇报
向用户简明汇报：
- 书名、作者、原始格式与转换方式（直转 / 离线 OCR）
- 生成的 Markdown 字数与本地保存路径
- Google Drive 存放目录与在线访问链接
