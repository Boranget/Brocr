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

服务端需与客户端并发配套：`D:\ai\ollama\scripts\ocr.ps1` 已设为
`-c 8192 --threads 12 --parallel 4`，客户端 `vl_rec_max_concurrency=4`（`src/parse.py`）。
`-c` 必须 >= 8192：若维持 2048，`--parallel 4` 会把 context 切成每 slot 512 tokens，
复杂页会触发 `request (517 tokens) exceeds the available context size (512 tokens)`。

**批量 predict（关键提速）**：默认一次把 8 页传给 `pipeline.predict([...])`，
让产线内部的 CV（版面检测）与 VLM 流水线跨页重叠。实测 24 页正文从串行
17.1 s/页降到 4.3 s/页（约 **4 倍**），OCR 结果相似度 1.0000。
可用 `batch_size` 参数调整（`parse_document(..., batch_size=8)`）。

每页 OCR 后裁切图写入 `imgs/`，结构化数据写入 `raw_pages/{NNN}_res.json`，
每批处理完更新 `document.md` / `pages.json`；重跑时自动跳过已缓存页（断点续跑）。
删掉对应缓存文件即可强制重跑该页。

EPUB 构建前会清洗 OCR 残留的 LaTeX 标记（如 `$\underset{\cdot}{字}$` → `字`），
避免阅读器里显示原始 markup。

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


## 最终产品与目录策略

转换程序定位为**忠实的 OCR 引擎**，输出一套文件：

`
output_dir/
├── <name>.epub       # 人类阅读用；目录仅来自 PDF 自带书签
├── for-llm.md        # 交给大型 AI 完善/补全目录用
│                     #   格式：# 书名 → ## Existing TOC（PDF书签）→ [P页号] 正文
├── document.md       # 完整 Markdown（含图片引用）
├── pages.json        # 每页结构化数据（含版面标题块，供 AI 参考）
├── imgs/             # 裁切出的插图
└── *_res.json        # PaddleOCR 原始输出
`

**目录策略**：程序只提取 PDF 内嵌书签作为目录，不从 OCR 内容推断章节
（实测 OCR 错字严重、页码不可靠）。or-llm.md 带绝对页码 [P11] 和
原始书签，可交给大型 AI 做校验、纠错和补全，再回填到 EPUB。


## 页级回退（整页图片）

封面、竖排目录、纯插图页等 OCR 效果差的页面，程序会自动保留原扫描页为整页图片，
而不是输出乱序的 OCR 文本。回退规则（纯确定性，位于 src/page_fallback.py）：

- doc_title>=2 + 文字<80 + 图片占比>40% → 封面
- 文字数<15 → 纯图片/空白/章节分隔页
- ertical_text>=3 → 竖排排版（目录）
- chart 块 + 图片占比>60% → 版面检测放弃页
- 文字<40 且 图片>40% → 插图为主

命中的页会在 pages.json 里标记 s_image=true 和原因，imgs/full_page_NNN.jpg
保存原页，document.md / EPUB / or-llm.md 都同步使用整页图片表示。

