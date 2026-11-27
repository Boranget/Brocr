# OCR 三方对比报告（MiniCPM-OCR Q4 / Q8 vs PaddleOCR-VL）

测试日期：2026-11-26
样张：`orig_pages/page_3.png`、`page_21.png`、`page_101.png`（同一批扫描小说页）
硬件：本机纯 CPU（Intel UHD 770 + Radeon 550，无可用 CUDA/ROCm）

## 一、测试方法（已纠正）

此前"MiniCPM 只输出纯文本"的结论是错的——当时用整页"提取文字"prompt 直接问模型，绕开了官方结构化流水线。

本次按官方文档（`downloads/docs/README_zh.md` 第 88–146 行）重测：

- **MiniCPM-OCR**：官方 SDK `minicpm-ocr==1.0.5` 两阶段流水线
  1. PP-DocLayoutV3 版面检测 + 阅读顺序 + 区域裁剪（CPU）
  2. 每个裁剪区域按类型配 prompt，经 HTTP 发给 llama.cpp 服务（端口 8080），SDK 按阅读顺序组装 Markdown / JSON
  - 参数：`--backend llamacpp --workers 1 --set engine.max_model_len=8192 --set pipeline.queue_mode=serial --set pipeline.overlap_layout=false`
  - 服务：`llama-server.exe`（build b12774），`--alias minicpm-ocr --ctx-size 8192 --parallel 1 --jinja --reasoning off --threads 6`
- **PaddleOCR-VL**：现有产线 + llama.cpp Q4 后端（端口 57000），关闭方向分类/去扭曲/图表/印章模块

## 二、速度对比（单页端到端，秒）

| 样张 | MiniCPM Q4 | MiniCPM Q8 | PaddleOCR-VL |
| :--- | ---: | ---: | ---: |
| page_3 | 17.35 | 17.97 | **10.10** |
| page_21 | 59.03 | 65.69 | **31.28** |
| page_101 | 62.61 | 73.61 | **35.82** |
| 合计 | 138.99 | 157.27 | **77.20** |

日志内的纯 VLM 推理时间（MiniCPM）：page_3 0.35s / page_21 49.42s / page_101 53.21s。
MiniCPM 每页要对 11–12 个裁剪区域分别调用 VLM（每次独立 prefill），这是它比 Paddle 慢约 1.8 倍的主因。

## 三、质量对比

### Q4 vs Q8（同为官方 SDK）

| 样张 | Q4 字符 | Q8 字符 | 区域块数 | 文本相似度 |
| :--- | ---: | ---: | ---: | ---: |
| page_3 | 76 | 76 | 3 / 3 | 1.0000 |
| page_21 | 402 | 402 | 12 / 12 | 0.9976 |
| page_101 | 650 | 650 | 13 / 13 | 0.9955 |

差异仅为全角/半角逗号（如 `，` vs `,`），Q8 未带来可感知的质量提升。

### MiniCPM Q4 vs PaddleOCR-VL（去标记后纯文字）

| 样张 | Q4 纯文字 | Paddle 纯文字 | 相似度 |
| :--- | ---: | ---: | ---: |
| page_3 | 15 | 15 | 1.0000 |
| page_21 | 358 | 358 | 0.9972 |
| page_101 | 606 | 607 | 0.9992 |

正文识别内容几乎完全一致。page_21 的 0.9972 差异是 Q4 把一处 `，` 输出成半角 `,`。

### 结构化输出能力

两者都具备结构化输出，只是表现形式不同：

- **MiniCPM SDK**：JSON 里每个块带 `order`（阅读顺序）、`label`（`doc_title`/`text`/`image` 等）、`bbox`（坐标）；Markdown 用 `![image]()` 引图。
- **PaddleOCR-VL**：Markdown 带标题层级 `#`，图片用 `<div style="text-align:center"><img ...></div>` 居中标签；同时输出 `_res.json` 与裁切图片目录。
- 两者都识别出标题、正文、图片，本批样张无表格/公式可验证。

## 四、结论与建议

1. **速度**：PaddleOCR-VL 现有方案最快（合计 77s vs MiniCPM Q4 139s），继续作为默认后端。
2. **量化档**：若使用 MiniCPM-OCR，**Q4_K_M 是明确推荐档**——Q8 慢 13% 但零质量收益；官方文档也说 Q4_K_M "表格无损、密集文字略有退化"，仅代码/XML 多的页面才建议 Q8。
3. **质量**：两者在扫描小说正文上等价，结构化输出都可用。Paddle 的 Markdown 图片标签更利于排版，MiniCPM 的 JSON 带坐标和块类型，适合需要版面信息的场景。
4. **下载目录**：`downloads/docs/`（官方文档）、`downloads/tools/`（新版 llama.cpp zip）已归档；所有 `.gguf` 保留根目录，避免破坏脚本硬编码路径。

## 五、复现脚本

- `start_miniocr.ps1` — MiniCPM 服务启停（`-Quant Q4_K_M|Q8_0 -Action start|stop|restart`）
- `batch_miniocr.ps1` — 官方 SDK 批量解析三张样张
- `bench_paddle_struct.py` — PaddleOCR-VL 同场基准
- `analyze_miniocr.py` / `compare_all.py` / `compare_text.py` — 差异与相似度分析
- 结果目录：`mini_results/`、`paddle_results/`

## 六、MiniCPM Q4 提速空间实测

时间拆解（page_21，6 线程 / ctx 8192）：总 59.03s = 版面检测约 8.4s + 11 次 VLM 串行调用 49.4s + 进程启动约 1.2s。
page_3 纯推理仅 0.35s 却耗时 17.35s，说明单页固定开销（PaddlePaddle 初始化 + 版面模型）占比很高。

| 配置（page_21） | 耗时 | 推理部分 | 结论 |
| :--- | ---: | ---: | :--- |
| 6 线程 / ctx 8192（原始） | 59.03s | 49.42s | 基线 |
| 12 线程 / ctx 8192 | 48.94s | 38.69s | **线程翻倍，提升 17%** |
| 12 线程 / ctx 4096 | 47.38s | — | 小幅再提升 |
| 12 线程 / ctx 2048 | 48.78s | — | 反而变慢，不推荐 |
| 12 线程 + 关闭 upright 方向检测 | 47.07s | — | 几乎无收益 |
| 12 线程 + parallel 2 / workers 2 / concurrent | 46.73s | — | 收益微小，CPU 多槽争抢 |

最优配置三页验证（12 线程 / ctx 4096 / 单槽串行 / workers 1）：

| 样张 | 原始 | 优化后 |
| :--- | ---: | ---: |
| page_3 | 17.35s | 15.34s |
| page_21 | 59.03s | 48.72s |
| page_101 | 62.61s | 50.24s |
| 合计 | 138.99s | **114.30s（-17.7%）** |

**结论**：MiniCPM Q4 还有约 18% 提速空间，主要来自线程数 6→12（i5-12500 是 6 核 12 线程，原配置没吃满）。ctx 降到 4096 有微小收益，关闭方向检测、并行槽、多 workers 基本无效。优化后仍比 PaddleOCR-VL（77s）慢约 48%，瓶颈是官方流水线必须逐区域串行调用 VLM（11–12 次/页），参数层面无法再压缩。

推荐服务参数：
```
llama-server.exe --model MiniCPM-OCR-1_0-Q4_K_M.gguf --mmproj mmproj-model-f16-4x.gguf
  --alias minicpm-ocr --ctx-size 4096 --parallel 1 --threads 12 --jinja --reasoning off
```

## 七、PaddleOCR-VL 提速空间实测

先纠正一个测试假象：此前"Paddle 三页 77s"是基准脚本**每页重启 Python + 重新初始化产线**造成的。真实转换（`main.py` / `src/parse.py`）本来就在同一进程里循环 `pipeline.predict()`，不存在该开销。

干净环境、服务预热后的实测：

| 场景 | 耗时 |
| :--- | ---: |
| 同进程三页 predict（page_3/21/101） | **15.58s**（3.54 / 5.70 / 6.33） |
| 端到端 4 页 PDF → EPUB（含 init + 渲染 + save） | **25.16s** |
| PDF 渲染（4 页，200dpi） | 0.24s（可忽略） |
| 结果保存（JSON + Markdown） | 0.03s（可忽略） |

逐项测试结论：

| 变量 | 结果 |
| :--- | :--- |
| 线程 6 → 12 | 稳定耗时几乎不变（6.85s vs 6.85s），非瓶颈 |
| 旧版 llama-server build 1 → 新版 b12774 | 4 页 predict 17.8s vs 18.55s，无实质差异 |
| ctx 2048（现有值） | 每次 VLM 调用仅 0.4–1.7s，已接近下限 |
| 关闭方向分类/去扭曲/图表/印章 | 已在 `src/parse.py` 中关闭，无额外收益 |

**结论**：Paddle 方案已接近纯 CPU 的实用下限，**没有像 MiniCPM 那样 18% 的廉价提速空间**。真实批量场景约 6s/页，4 页书 25s 完成。首次运行会慢（服务预热 + Paddle 首次编译），属一次性开销。当前配置（llama.cpp 后端 + 单进程批量 + 精简模块）已是推荐配置，无需改动。

若仍需加速，只剩两条路：换更强的 CPU，或接受画质损失降低扫描分辨率（当前 200dpi，每页渲染仅 0.06s，不是瓶颈，收益也有限）。
