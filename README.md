# zlib-to-gdrive-md

一个可复用的 AI Agent Skill：从 Z-Library 搜索并下载电子书，自动将其转换为结构化 Markdown（支持 EPUB、文字版 PDF、扫描版 PDF 自动多进程离线 OCR、DOCX、TXT），并上传归档至 Google Drive。

## 功能特性

- **多格式支持**：支持 `EPUB`、`PDF`（文字版 & 扫描版）、`DOCX`、`TXT`。
- **智能扫描版识别与离线 OCR**：自动采样检测 PDF 文本层覆盖率；对扫描版 PDF 自动启用 `rapidocr_onnxruntime` 多进程离线 OCR，支持断点续传（`.ocr_cache.jsonl`），并保留 PDF 书签目录结构。
- **中文段落优化**：自动过滤孤立页码行，按中英文标点规则将 OCR/PDF 碎行合并为自然段落。
- **端到端工作流**：配合 `zlib`（MCP / CLI）与 `gdrive` CLI，实现搜书 → 下载 → 转 Markdown → 上传 Google Drive 的自动化流水线。

## 目录结构

```text
zlib-to-gdrive-md/
├── SKILL.md                 # Agent Skill 定义与执行指南
├── scripts/
│   └── ebook_to_md.py       # 通用电子书转 Markdown 脚本
├── requirements.txt         # Python 依赖
├── .gitignore
├── LICENSE
└── README.md
```

## 快速安装

### 1. 安装 Skill 到你的 Agent 目录

将本仓库克隆到你的全局 Skills 目录（例如 `~/.agents/skills/zlib-to-gdrive-md`）：

```bash
git clone https://github.com/PeanutLiu/zlib-to-gdrive-md.git ~/.agents/skills/zlib-to-gdrive-md
```

### 2. 安装 Python 依赖

```bash
pip install -r requirements.txt
```

> 若只需要转换 `EPUB`、`DOCX`、`TXT` 与文字版 `PDF`，`rapidocr-onnxruntime` 为可选依赖；处理扫描版 PDF 时需要安装。

### 3. 配置前置工具

- 配置可用的 `zlib` MCP 服务或 `zlib` CLI（用于 Z-Library 检索与下载）。
- 配置并授权 `gdrive` CLI（用于上传 Markdown 到 Google Drive）。

## 单独使用转换脚本

你也可以脱离 Agent 直接在命令行运行 `scripts/ebook_to_md.py`：

```bash
# 转换电子书（默认在同目录生成同名 .md）
python scripts/ebook_to_md.py "/path/to/book.epub"

# 指定输出路径
python scripts/ebook_to_md.py "/path/to/book.pdf" --out "/path/to/output.md"

# 仅检测 PDF 是否为扫描版及目录信息
python scripts/ebook_to_md.py "/path/to/book.pdf" --inspect

# 扫描版 PDF 自定义 OCR 渲染 DPI 与并行进程数
python scripts/ebook_to_md.py "/path/to/scanned.pdf" --dpi 200 --workers 4
```

脚本执行完毕后会在 `stdout` 输出结构化 JSON 报告（包含 `ok`、`output`、`chars`、`bytes`、`format`、`method` 等字段）。

## 使用示例（对话触发）

安装并启用本 Skill 后，可以直接向你的 AI Agent 发送指令：

- 「去 Z-Library 找《xxx》转成 Markdown 存到 Google Drive」
- 「下载《xxx》并转为 md 上传云盘的 Reading Notes 文件夹」

## 开源协议

本项目基于 [MIT License](./LICENSE) 开源。
