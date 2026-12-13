---
name: wechat-obsidian-note-importer
description: Convert existing local JSON notes, including compatible WeChat note records, into monthly Markdown files, a Chinese word-frequency report and an Obsidian import pack. Use for incremental imports of files the user is authorized to process.
---

# Local JSON to Markdown Note Importer

Use only files the user has lawfully obtained and may process. This independent tool does not connect to WeChat, access its database or retrieve messages. Do not upload private data. Keep keys, account IDs, chatroom IDs, raw exports, generated reports and machine-specific paths out of public repositories.

## Workflow

1. Convert an existing JSON file into unified records:

```powershell
python scripts\wetrace_to_unified.py --wetrace-json "来源名称" "wechat_export.json" --out-dir "outputs\unified_notes"
```

2. Analyze word frequency and categories:

```powershell
python scripts\analyze_notes.py --input "outputs\unified_notes\unified_notes.jsonl" --out-dir "outputs\note_analysis" --skip-topics
```

3. Build an Obsidian import pack:

```powershell
$batch = "outputs\batch-" + [guid]::NewGuid()
python scripts\make_obsidian_pack.py --input "outputs\unified_notes\unified_notes.jsonl" --analysis-dir "outputs\note_analysis" --out-dir $batch --state "references\import_state.json" --update-state
```

## Incremental Import Rule

Keep the same source labels, use cumulative exports, and build a fresh pack for each batch. Compare v2 record keys across batches. The last date is informational.

- Keep old date-only state files intact. Rebuild from a complete export with a separate new state path and review before merging.
- Store each pack separately. Never overwrite or merge monthly files automatically. The ledger tracks generated packs, not changes to a live vault.
- Use one writer per state file. Identical records without source IDs depend on their occurrence count within each cumulative export.
- For a public repository, commit only `references/import_state.example.json`; keep the real `import_state.json` private.

## Expected Input

Use a JSON array or an object with a list under `messages`, `data`, `records` or `list`. The converter reads text fields and does not restore attachments.

Supported message fields are intentionally tolerant because different exporters use slightly different names:

- time: `time`, `create_time`, `CreateTime`, `datetime`
- sender: `sender`, `talker`, `from`, `is_sender`
- text/content: `content`, `msg`, `text`, `message`
- rich message readable fields: `title`, `desc`, `displayname`, `url`

## Privacy Rules

- Keep raw exports out of Git.
- Keep `import_state.json` out of Git.
- Replace real source names and IDs with neutral labels before sharing examples.
- Run a sensitive-string scan before publishing.
