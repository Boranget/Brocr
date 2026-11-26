# pdf2book

把**纯扫描版 PDF**（图片型、无文字层）转换成带排版的 **EPUB** 或**可搜索 PDF**：文字可选可搜，插图保留，图文混排。

## 原理

使用 PaddleOCR 的 **PaddleOCR-VL 完整产线**（不是单独的 VLM 模型），产线包含版面检测、阅读顺序恢复、OCR、表格/公式/图表识别、图片裁切。实测输出：

- `<name>.md` —— 结构化 Markdown，图片以 `<img src="imgs/...">` 嵌入
- `<name>_res.json` —— 每个版面块的 `block_bbox` / `block_label` / `block_content` / `block_order`
- `imgs/` —— 从页面中裁出的插图文件

然后：
- Markdown + imgs → **EPUB**（`ebooklib`，图片嵌入 EPUB 内）
- Markdown + imgs → **可搜索 PDF**（`reportlab`，重建文字层 + 插图）

## 环境

- Python 3.9–3.13（本项目用 **3.12.10**，`.python-version` 由 pyenv 管理）
- 首次运行会自动下载 PaddleOCR 产线模型到 `~/.paddlex/`（约 2GB）
- CPU 即可运行（AMD 显卡在 PaddleOCR 硬件矩阵中是实验状态，故走 CPU）

## 安装

```powershell
cd D:\ai\pdf2book
pyenv local 3.12.10
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
```

## 使用

```powershell
# 转 EPUB（默认，适合电子书/手机阅读）
.\.venv\Scripts\python.exe main.py "D:\path\扫描版.pdf" --format epub --title "书名"

# 转可搜索 PDF（保留版面风格，文字可选中搜索）
.\.venv\Scripts\python.exe main.py "D:\path\扫描版.pdf" --format pdf

# 只产出 Markdown + JSON + imgs（不打包成书）
.\.venv\Scripts\python.exe main.py "D:\path\扫描版.pdf" --format md
```

输出目录默认是 `<输入文件名>_converted/`，可用 `--out` 指定。

### 可选：用 llama.cpp 作为 VLM 后端

如果你已经用 llama.cpp 跑着 PaddleOCR-VL 的 GGUF，可以复用它（CPU 更快）：

```powershell
.\.venv\Scripts\python.exe main.py "book.pdf" --format epub --llamacpp http://127.0.0.1:57000
```

## 输出结构

```
book_converted/
├── document.md          # 合并后的 Markdown
├── book.md              # 产线原始 Markdown
├── book_res.json        # 产线原始结构化 JSON（含坐标/阅读顺序）
├── pages.json           # 简化版页信息
├── imgs/                # 提取的插图
└── book.epub            # 最终电子书（--format epub）
```

## 已知限制

- 不是像素级复原：EPUB 是流式重排，复杂版面（多栏、表格、公式密集）可能有错位
- 输出 PDF 是"重建版"而非原扫描页叠加文字层——版面由 Markdown 重新排版
- 首次运行慢（下载模型），后续运行约每页数秒（CPU）
