# 笔记导入器 · JSON 转 Markdown

把已有的 JSON 笔记按月份整理成 Markdown，生成中文词频表和可在 Obsidian 打开的文件夹。随附 3 条虚构笔记，涵盖 6 月和 7 月。运行一次，就能看到它们分进两个文件。

这是独立开发的本地工具，与腾讯、微信及 Obsidian 无隶属或合作关系。文中产品名称仅用于说明笔记来源或兼容格式。程序不连接微信、不登录账号、不读取客户端或数据库，也不提供导出功能。

This independent tool organizes existing JSON notes into monthly Markdown files and word-frequency reports. It does not connect to WeChat or export data from it.

## 能做什么

- 统一笔记数据：生成 `unified_notes.jsonl` 和 `unified_notes.csv`
- 中文词频分析：生成词频、TF-IDF 重要度、类目汇总、未分类词
- Obsidian 导入包：按来源和月份拆分成 Markdown 文件
- 增量导入按记录逐条去重，能补回同日新增和更早日期的记录。

## 使用边界

- 只处理已合法取得、自己有权使用的本地文件。请自行确认资料来源、相关许可、平台规则及他人隐私。
- 示例全部虚构。请勿把真实聊天、账号、状态文件、导出文件或生成的统计结果提交到 Git、公开的 Issue 或截图里。
- 工具处理文本和链接，不还原图片、语音或附件。可选的主题聚类可能需要另行下载模型，下面的示例用 `--skip-topics` 跳过此步骤。

## 安装

```powershell
python -m pip install -r requirements.txt
```

仅在需要可选的主题聚类时安装额外依赖。

```powershell
python -m pip install -r requirements-topic.txt
```

## 试用虚构样例

在仓库根目录打开 PowerShell，依次执行下列命令。

```powershell
python scripts\wetrace_to_unified.py --wetrace-json "微信笔记" "examples\sample_wechat.json" --out-dir "outputs\unified_notes"
python scripts\analyze_notes.py --input "outputs\unified_notes\unified_notes.jsonl" --out-dir "outputs\note_analysis" --skip-topics
python scripts\make_obsidian_pack.py --input "outputs\unified_notes\unified_notes.jsonl" --analysis-dir "outputs\note_analysis" --out-dir "outputs\sample-pack" --state "outputs\sample-state.json" --full --update-state
```

完成后可以打开 `outputs/sample-pack/00_入口/笔记库总览.md`。再次运行时请把最后一步的 `sample-pack` 改成新的目录名，程序会拒绝覆盖已有笔记。

### 增量导入

日常使用请用固定来源名重新转换完整的累计导出，基于新输入重跑分析，再执行下面的打包命令。第一次自动建立状态。每次用新目录存放本批新增笔记，保留上一个包。生成导入包后才记入状态，实际合并到自己的库需要自行确认。

```powershell
$batch = "outputs\batch-" + [guid]::NewGuid()
python scripts\make_obsidian_pack.py --input "outputs\unified_notes\unified_notes.jsonl" --analysis-dir "outputs\note_analysis" --out-dir $batch --state "references\import_state.json" --update-state
```

请单独保管 `references/import_state.json`。它记录私有摘要和路径，同一份状态请串行使用。旧版只有日期的状态无法推断哪些笔记已经入库。升级时保留旧状态，用完整导出、全新的状态路径和独立目录重建，核对后自行决定是否合并。避免覆盖旧库里的同名月文件。

没有消息 ID 时，按来源、时间、作者、类型、内容及相同内容的出现次数区分。两次独立导出的同一时刻、同一作者、相同内容无法可靠区分，尽量使用累计导出。修改笔记内容会生成新记录。分析材料覆盖传入的统计范围。

运行 `python -m unittest discover -s tests` 可用虚构资料复核增量逻辑。

## 支持的输入

若已有可使用的微信笔记 JSON，可替换示例文件路径。支持直接放置记录数组，也支持把数组放在 `data`、`messages`、`records` 或 `list` 字段中。参数 `--wetrace-json` 只指定来源名和本地文件路径。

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
- `outputs/sample-pack/`

## AI Collaboration Note

This project was built as an AI-assisted workflow tool: the goal is not to train a model, but to turn a real personal knowledge-management need into a reusable local tool with privacy-aware defaults.

## 许可

本项目代码沿用 [MIT 许可](LICENSE)。这份许可不授予第三方商标、软件或所导入内容的使用权。
