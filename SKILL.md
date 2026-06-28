---
name: wechat-obsidian-note-importer
description: Convert exported WeChat note JSON into unified local notes, Chinese word-frequency analysis, and an Obsidian Markdown import pack. Use when the user has already exported WeChat messages and wants an incremental local note workflow.
---

# WeChat Obsidian Note Importer

This skill only works with files that the user already has on their own computer. Do not upload private data. Do not include database keys, account IDs, chatroom IDs, raw message exports, or machine-specific paths in a public repository.

## Workflow

1. Convert exported WeChat JSON into unified records:

```powershell
python scripts\wetrace_to_unified.py --wetrace-json "来源名称" "wechat_export.json" --out-dir "outputs\unified_notes"
```

2. Analyze word frequency and categories:

```powershell
python scripts\analyze_notes.py --input "outputs\unified_notes\unified_notes.jsonl" --out-dir "outputs\note_analysis" --skip-topics
```

3. Build an Obsidian import pack:

```powershell
python scripts\make_obsidian_pack.py --input "outputs\unified_notes\unified_notes.jsonl" --analysis-dir "outputs\note_analysis" --out-dir "outputs\obsidian_import_pack" --state "references\import_state.json" --update-state
```

## Incremental Import Rule

The state file records `last_imported_through_date`.

- The cutoff is exclusive.
- If the state date is `2026-06-28`, the next run imports notes dated after `2026-06-28`.
- For a public repository, commit only `references/import_state.example.json`; keep the real `import_state.json` private.

## Expected Input

The converter expects exported WeChat messages in JSON form. It does not extract WeChat database keys and does not include raw WeChat database access code.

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
