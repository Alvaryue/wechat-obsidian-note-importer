# WeChat Obsidian Note Importer

把已经导出的微信 JSON 笔记整理成统一数据、中文词频分析和 Obsidian Markdown 导入包。

This tool converts exported WeChat note JSON into unified records, Chinese word-frequency analysis, and an Obsidian import pack.

## What It Does

- 统一笔记数据：生成 `unified_notes.jsonl` 和 `unified_notes.csv`
- 中文词频分析：生成词频、TF-IDF 重要度、类目汇总、未分类词
- Obsidian 导入包：按来源和月份拆分成 Markdown 文件
- 增量导入：用 `last_imported_through_date` 记录上次处理到哪一天

## Privacy Boundary

This repository does not contain private WeChat data.

- 不包含聊天正文
- 不包含微信 ID 或群聊 ID
- 不包含微信数据库路径或数据库密钥
- 不读取微信数据库
- 不提供数据库密钥提取流程
- 只处理用户已经在本地拥有的 JSON 导出文件

Please keep raw exports, real state files, and generated outputs out of Git.

## Install

```powershell
pip install -r requirements.txt
```

Optional topic clustering dependencies:

```powershell
pip install -r requirements-topic.txt
```

## Quick Start

Run the full basic workflow with the included fictional example:

```powershell
python scripts\wetrace_to_unified.py --wetrace-json "微信笔记" "examples\sample_wechat.json" --out-dir "outputs\unified_notes"
python scripts\analyze_notes.py --input "outputs\unified_notes\unified_notes.jsonl" --out-dir "outputs\note_analysis" --skip-topics
python scripts\make_obsidian_pack.py --input "outputs\unified_notes\unified_notes.jsonl" --analysis-dir "outputs\note_analysis" --out-dir "outputs\obsidian_import_pack" --state "references\import_state.json" --full --update-state
```

Before using real incremental imports, copy the example state file:

```powershell
Copy-Item references\import_state.example.json references\import_state.json
```

Do not commit the real `references/import_state.json`.

## Real Data Usage

Replace the example JSON path with your own exported WeChat JSON:

```powershell
python scripts\wetrace_to_unified.py --wetrace-json "微信笔记" "path\to\wechat_export.json" --out-dir "outputs\unified_notes"
```

The converter accepts common message fields:

- time: `time`, `create_time`, `CreateTime`, `datetime`
- sender: `sender`, `talker`, `from`, `is_sender`
- content: `content`, `msg`, `text`, `message`
- rich text fields: `title`, `desc`, `displayname`, `url`

## Outputs

- `outputs/unified_notes/unified_notes.jsonl`
- `outputs/unified_notes/unified_notes.csv`
- `outputs/note_analysis/word_frequency.xlsx`
- `outputs/note_analysis/word_frequency.csv`
- `outputs/note_analysis/category_summary.csv`
- `outputs/note_analysis/unknown_words.csv`
- `outputs/note_analysis/topic_clusters.csv`
- `outputs/obsidian_import_pack/`

## AI Collaboration Note

This project was built as an AI-assisted workflow tool: the goal is not to train a model, but to turn a real personal knowledge-management need into a reusable local tool with privacy-aware defaults.

## License

MIT
