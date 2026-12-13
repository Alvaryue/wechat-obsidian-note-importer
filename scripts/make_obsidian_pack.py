#!/usr/bin/env python
import argparse
import csv
import json
import re
import shutil
import tempfile
from datetime import datetime
from pathlib import Path


def safe_name(value):
    value = str(value or "未知")
    return re.sub(r'[<>:"/\\|?*\r\n]+', "_", value).strip()[:80] or "未知"


def parse_record_date(value):
    text = str(value or "").strip()
    match = re.match(r"(\d{4}-\d{2}-\d{2})", text)
    return match.group(1) if match else ""


def read_state(path):
    if not path or not Path(path).exists():
        return {}
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_state(path, state):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".import-", suffix=".tmp",
                                     delete=False, mode="w", encoding="utf-8") as handle:
        temp = Path(handle.name)
        json.dump(state, handle, ensure_ascii=False, indent=2)
    temp.replace(target)


def select_records(rows, state, full=False, since=None):
    """Keep previously unseen messages, regardless of timestamp or export order."""
    if state and (state.get("schema_version") != 2 or "record_keys" not in state):
        raise ValueError("旧状态缺少逐条记录。请用完整导出生成新包和新状态，保留旧文件。")
    keys = state.get("record_keys", [])
    if not isinstance(keys, list) or not all(isinstance(key, str) and re.fullmatch("[a-f0-9]{64}", key) for key in keys):
        raise ValueError("记录清单格式错误。请从备份恢复状态文件。")
    previous = set(keys)
    batch = set()
    selected = []
    for row in rows:
        key = row.get("id")
        if row.get("id_version") != 2 or not re.fullmatch("[a-f0-9]{64}", str(key)):
            raise ValueError("请使用同版本的 wetrace_to_unified.py 重新生成输入。")
        if since and parse_record_date(row.get("time")) <= since:
            continue
        if key in batch or (not full and key in previous):
            continue
        batch.add(key)
        selected.append(row)
    return selected, sorted(previous | batch)


def read_jsonl(path):
    records = []
    with Path(path).open("r", encoding="utf-8-sig") as f:
        for line in f:
            if line.strip():
                records.append(json.loads(line))
    return records


def read_csv(path):
    if not Path(path).exists():
        return []
    with Path(path).open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def read_first_csv(analysis_dir, names):
    for name in names:
        rows = read_csv(analysis_dir / name)
        if rows:
            return rows
    return []


def pick(row, *names):
    for name in names:
        if name in row:
            return row.get(name, "")
    return ""


def normalize_word_rows(rows):
    return [
        {
            "词语": pick(row, "词语", "word"),
            "出现次数": pick(row, "出现次数", "frequency"),
            "出现过的记录数": pick(row, "出现过的记录数", "doc_count", "doc_frequency"),
            "重要度分数": pick(row, "重要度分数", "tfidf_score"),
            "主类目": pick(row, "主类目", "primary_category"),
            "副类目": pick(row, "副类目", "secondary_categories"),
        }
        for row in rows
    ]


def normalize_category_rows(rows):
    return [
        {
            "类目": pick(row, "类目", "category"),
            "词语数量": pick(row, "词语数量", "word_count"),
            "总出现次数": pick(row, "总出现次数", "total_frequency"),
            "高频词": pick(row, "高频词", "top_words"),
        }
        for row in rows
    ]


def normalize_source_rows(rows):
    return [
        {
            "来源": pick(row, "来源", "source_name"),
            "记录数": pick(row, "记录数", "records"),
            "字符数": pick(row, "字符数", "characters"),
            "分词数": pick(row, "分词数", "token_count"),
            "最早时间": pick(row, "最早时间", "first_time"),
            "最晚时间": pick(row, "最晚时间", "last_time"),
        }
        for row in rows
    ]


def normalize_topic_rows(rows):
    return [
        {
            "主题编号": pick(row, "主题编号", "topic_id", "topic"),
            "主题关键词": pick(row, "主题关键词", "keywords", "topic_label"),
            "记录数": pick(row, "记录数", "document_count"),
            "来源分布": pick(row, "来源分布", "source_distribution"),
            "代表来源": pick(row, "代表来源", "representative_source"),
            "代表时间": pick(row, "代表时间", "representative_time"),
        }
        for row in rows
    ]


def table(rows, columns, limit=None):
    rows = rows[:limit] if limit else rows
    if not rows:
        return "暂无数据\n"
    out = [
        "| " + " | ".join(columns) + " |",
        "| " + " | ".join(["---"] * len(columns)) + " |",
    ]
    for row in rows:
        values = []
        for column in columns:
            value = str(row.get(column, "")).replace("\n", "<br>").replace("|", "｜")
            values.append(value)
        out.append("| " + " | ".join(values) + " |")
    return "\n".join(out) + "\n"


def copy_analysis_csvs(analysis_dir, out_dir):
    attach_dir = out_dir / "附件_表格数据"
    attach_dir.mkdir(parents=True, exist_ok=True)
    pairs = [
        ("词频明细.csv", ["词频明细.csv", "word_frequency.csv"]),
        ("类目汇总.csv", ["类目汇总.csv", "category_summary.csv"]),
        ("未分类词.csv", ["未分类词.csv", "unknown_words.csv"]),
        ("主题聚类.csv", ["主题聚类.csv", "topic_clusters.csv"]),
        ("来源分布.csv", ["来源分布.csv", "source_summary.csv"]),
    ]
    for target_name, candidates in pairs:
        for name in candidates:
            src = analysis_dir / name
            if src.exists():
                shutil.copy2(src, attach_dir / target_name)
                break


def write_monthly_notes(records, out_dir):
    bucket_dir = out_dir / "01_原始笔记" / "按来源月份"
    bucket_dir.mkdir(parents=True, exist_ok=True)
    buckets = {}
    for record in records:
        source = safe_name(record.get("source_name"))
        date = parse_record_date(record.get("time"))
        month = date[:7] if date else "无日期"
        buckets.setdefault((source, month), []).append(record)

    for (source, month), rows in sorted(buckets.items()):
        path = bucket_dir / f"{source}_{month}.md"
        lines = [
            "---",
            "类型: 原始笔记",
            f"来源: {source}",
            f"月份: {month}",
            f"记录数: {len(rows)}",
            "---",
            "",
            f"# {source} {month}",
            "",
        ]
        for row in rows:
            content = str(row.get("content") or "").strip().replace("\r\n", "\n").replace("\r", "\n")
            lines.extend([
                f"## {row.get('time') or ''}",
                "",
                f"- 来源：{source}",
                f"- 作者：{row.get('author') or ''}",
                "",
                content,
                "",
                "---",
                "",
            ])
        path.write_text("\n".join(lines), encoding="utf-8")
    return buckets


def write_analysis_markdown(analysis_dir, out_dir):
    result_dir = out_dir / "02_分析结果"
    cloud_dir = out_dir / "03_词云数据"
    result_dir.mkdir(parents=True, exist_ok=True)
    cloud_dir.mkdir(parents=True, exist_ok=True)

    word_rows = normalize_word_rows(read_first_csv(analysis_dir, ["词频明细.csv", "word_frequency.csv"]))
    category_rows = normalize_category_rows(read_first_csv(analysis_dir, ["类目汇总.csv", "category_summary.csv"]))
    unknown_rows = normalize_word_rows(read_first_csv(analysis_dir, ["未分类词.csv", "unknown_words.csv"]))
    topic_rows = normalize_topic_rows(read_first_csv(analysis_dir, ["主题聚类.csv", "topic_clusters.csv"]))
    source_rows = normalize_source_rows(read_first_csv(analysis_dir, ["来源分布.csv", "source_summary.csv"]))

    word_rows_by_importance = sorted(
        word_rows,
        key=lambda row: (float(row.get("重要度分数") or 0), int(row.get("出现次数") or 0)),
        reverse=True,
    )
    unknown_top = sorted(unknown_rows, key=lambda row: int(row.get("出现次数") or 0), reverse=True)

    (result_dir / "类目汇总.md").write_text(
        "# 类目汇总\n\n" + table(category_rows, ["类目", "词语数量", "总出现次数", "高频词"]),
        encoding="utf-8",
    )
    (result_dir / "高频词Top300.md").write_text(
        "# 高频词 Top 300\n\n" + table(word_rows[:300], ["词语", "出现次数", "出现过的记录数", "重要度分数", "主类目", "副类目"]),
        encoding="utf-8",
    )
    (result_dir / "重要词Top300.md").write_text(
        "# 重要词 Top 300\n\n按 TF-IDF 重要度排序。\n\n"
        + table(word_rows_by_importance[:300], ["词语", "出现次数", "出现过的记录数", "重要度分数", "主类目", "副类目"]),
        encoding="utf-8",
    )
    (result_dir / "未分类高频词Top300.md").write_text(
        "# 未分类高频词 Top 300\n\n这些词适合下一轮补充到类目词典。\n\n"
        + table(unknown_top[:300], ["词语", "出现次数", "出现过的记录数", "重要度分数"]),
        encoding="utf-8",
    )
    (result_dir / "主题聚类.md").write_text(
        "# 主题聚类\n\n" + table(topic_rows, ["主题编号", "主题关键词", "记录数", "来源分布", "代表来源", "代表时间"]),
        encoding="utf-8",
    )
    (result_dir / "来源分布.md").write_text(
        "# 来源分布\n\n" + table(source_rows, ["来源", "记录数", "字符数", "分词数", "最早时间", "最晚时间"]),
        encoding="utf-8",
    )

    cloud_lines = []
    for row in word_rows[:200]:
        word = row.get("词语", "")
        freq = int(row.get("出现次数") or 0)
        repeat = max(1, min(20, round(freq ** 0.5)))
        cloud_lines.extend([word] * repeat)
    (cloud_dir / "词云_逗号分隔.md").write_text(
        "# 词云数据（逗号分隔）\n\n```text\n" + ", ".join(cloud_lines) + "\n```\n",
        encoding="utf-8",
    )
    (cloud_dir / "词云_权重表.md").write_text(
        "# 词云权重表\n\n" + table(word_rows[:200], ["词语", "出现次数", "主类目"]),
        encoding="utf-8",
    )


def write_index(out_dir, records, bucket_count, cutoff):
    entry_dir = out_dir / "00_入口"
    entry_dir.mkdir(parents=True, exist_ok=True)
    sources = sorted({r.get("source_name") or "未知来源" for r in records})
    dates = [parse_record_date(r.get("time")) for r in records]
    dates = [d for d in dates if d]
    text = f"""# 笔记库总览

这是给 Obsidian 准备的 Markdown 导入包。

## 本次导入

- 笔记逐条去重。手动指定的起始日期（不含当天）为 `{cutoff}`。
- 词频统计对应输入的分析文件，可能包含本批次之前的记录。
- 本次记录数：{len(records)}
- 来源：{'、'.join(sources) if sources else '暂无'}
- 时间范围：{min(dates) if dates else '暂无'} ~ {max(dates) if dates else '暂无'}
- 按来源月份文件数：{bucket_count}
- 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

## 常用入口

- [[02_分析结果/高频词Top300|高频词 Top 300]]
- [[02_分析结果/重要词Top300|重要词 Top 300]]
- [[02_分析结果/类目汇总|类目汇总]]
- [[02_分析结果/未分类高频词Top300|未分类高频词 Top 300]]
- [[02_分析结果/主题聚类|主题聚类]]
- [[02_分析结果/来源分布|来源分布]]
- [[03_词云数据/词云_权重表|词云权重表]]

## 建议流程

先在独立文件夹核对月份和记录数量，再用 Obsidian 打开。请保留原始笔记，避免覆盖旧库中的同名文件。
"""
    (entry_dir / "笔记库总览.md").write_text(text, encoding="utf-8")
    (out_dir / "使用说明.md").write_text(
        "# Obsidian 导入说明\n\n请单独打开本文件夹。将增量包放到已有库时使用全新的子目录，避免覆盖同月文件。分析结果对应传入的分析目录。\n",
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description="Build an incremental Chinese Obsidian import pack from unified notes.")
    parser.add_argument("--input", required=True, help="Path to unified_notes.jsonl")
    parser.add_argument("--analysis-dir", required=True, help="Path to Chinese analysis result directory")
    parser.add_argument("--out-dir", required=True, help="Output Obsidian pack directory")
    parser.add_argument("--state", help="Path to import_state.json")
    parser.add_argument("--since-date", help="Optional exclusive date filter YYYY-MM-DD, in addition to the ledger.")
    parser.add_argument("--full", action="store_true", help="Include all unique records, even if previously exported.")
    parser.add_argument("--update-state", action="store_true", help="Update state after successful generation.")
    args = parser.parse_args()

    if args.update_state and not args.state:
        parser.error("--update-state 需要 --state")
    if args.since_date:
        if args.full:
            parser.error("--since-date 与 --full 不能同时使用")
        try:
            if datetime.strptime(args.since_date, "%Y-%m-%d").date().isoformat() != args.since_date:
                parser.error("请使用 YYYY-MM-DD")
        except ValueError:
            parser.error("日期无效，请使用 YYYY-MM-DD")
    state = read_state(args.state)
    cutoff = args.since_date or ""
    records, keys = select_records(read_jsonl(args.input), state, args.full, cutoff)

    out_dir = Path(args.out_dir)
    analysis_dir = Path(args.analysis_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        parser.error("输出目录已有内容。为防止覆盖同月笔记，请指定新的输出目录。")
    out_dir.mkdir(parents=True, exist_ok=True)

    copy_analysis_csvs(analysis_dir, out_dir)
    buckets = write_monthly_notes(records, out_dir)
    write_analysis_markdown(analysis_dir, out_dir)
    write_index(out_dir, records, len(buckets), cutoff or "无")

    dates = sorted({parse_record_date(r.get("time")) for r in records if parse_record_date(r.get("time"))})
    new_state_date = max([state.get("last_imported_through_date") or ""] + dates)
    if args.update_state and args.state and records:
        state["schema_version"] = 2
        state["record_keys"] = keys
        state["last_imported_through_date"] = new_state_date
        state["last_imported_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        state["cutoff_policy"] = "v2_record_keys"
        state["last_outputs"] = state.get("last_outputs", {})
        state["last_outputs"]["obsidian_pack"] = str(out_dir.resolve())
        write_state(args.state, state)

    print(json.dumps({
        "cutoff": cutoff,
        "records": len(records),
        "monthly_files": len(buckets),
        "new_state_date": new_state_date,
        "out_dir": str(out_dir),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
