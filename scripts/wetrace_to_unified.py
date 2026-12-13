#!/usr/bin/env python
import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path


FIELDS = [
    "id",
    "source",
    "source_name",
    "time",
    "author",
    "content",
    "content_type",
    "origin_id",
    "origin_index",
]


def stable_id(parts):
    raw = json.dumps(parts, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def normalize_text(value):
    if value is None:
        return ""
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def parse_time(value):
    if value in (None, ""):
        return ""
    if isinstance(value, (int, float)):
        timestamp = float(value)
        if timestamp > 10_000_000_000:
            timestamp = timestamp / 1000
        try:
            return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")
        except (OSError, OverflowError, ValueError):
            return str(value)
    text = str(value).strip()
    return text


def pick_text(item):
    for key in ("content", "msg", "text", "message"):
        if item.get(key):
            text = normalize_text(item.get(key))
            if text:
                return text
    pieces = []
    for key in ("title", "desc", "displayname", "url"):
        if item.get(key):
            pieces.append(str(item[key]))
    return normalize_text("\n".join(pieces))


def pick_time(item):
    for key in ("time", "create_time", "CreateTime", "datetime"):
        if key in item and item[key] not in (None, ""):
            return parse_time(item[key])
    return ""


def pick_author(item):
    for key in ("sender", "from", "talker", "author"):
        if item.get(key):
            return str(item[key])
    if item.get("is_sender") in (1, "1", True):
        return "me"
    return ""


def load_json_records(path):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("data", "messages", "records", "list"):
            if isinstance(data.get(key), list):
                return data[key]
    raise ValueError(f"Cannot find message list in {path}")


def convert_wetrace_json(source_name, path):
    rows = []
    occurrences = Counter()
    for index, item in enumerate(load_json_records(path), 1):
        if not isinstance(item, dict):
            continue
        content = pick_text(item)
        if not content:
            continue
        time_text = pick_time(item)
        origin_id = next((str(item[k]) for k in ("id", "msgid", "MsgSvrID")
                          if item.get(k) not in (None, "", 0, "0")), "")
        author = pick_author(item)
        kind = str(item.get("type") or item.get("msg_type") or "text")
        # The order of unrelated messages can change between cumulative exports.
        signature = stable_id(["wechat-v2", source_name, origin_id, time_text, author, kind, content])
        occurrences[signature] += 1
        key = signature if origin_id else stable_id([signature, occurrences[signature]])
        rows.append({
            "id": key,
            "id_version": 2,
            "source": "wechat",
            "source_name": source_name,
            "time": time_text,
            "author": author,
            "content": content,
            "content_type": kind,
            "origin_id": str(origin_id),
            "origin_index": index,
        })
    return rows


def write_jsonl(rows, path):
    with Path(path).open("w", encoding="utf-8", newline="") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_csv(rows, path):
    with Path(path).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in FIELDS})


def write_summary(rows, path):
    buckets = {}
    for row in rows:
        key = (row["source"], row["source_name"])
        bucket = buckets.setdefault(key, {
            "source": row["source"],
            "source_name": row["source_name"],
            "records": 0,
            "chars": 0,
            "first_time": "",
            "last_time": "",
        })
        bucket["records"] += 1
        bucket["chars"] += len(row.get("content") or "")
        time_text = row.get("time") or ""
        if time_text:
            bucket["first_time"] = min(filter(None, [bucket["first_time"], time_text]))
            bucket["last_time"] = max(bucket["last_time"], time_text)
    with Path(path).open("w", encoding="utf-8-sig", newline="") as f:
        fields = ["source", "source_name", "records", "chars", "first_time", "last_time"]
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in sorted(buckets.values(), key=lambda x: (x["source"], x["source_name"])):
            writer.writerow(row)


def main():
    parser = argparse.ArgumentParser(description="Convert exported WeChat JSON files into unified note records.")
    parser.add_argument("--wetrace-json", nargs=2, action="append", metavar=("SOURCE_NAME", "PATH"), required=True)
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()

    records = []
    for source_name, path in args.wetrace_json:
        records.extend(convert_wetrace_json(source_name, path))

    records.sort(key=lambda row: (row.get("time") or "", row.get("source_name") or "", row.get("origin_index") or 0))
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    write_jsonl(records, out_dir / "unified_notes.jsonl")
    write_csv(records, out_dir / "unified_notes.csv")
    write_summary(records, out_dir / "source_summary.csv")

    manifest = {
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "records": len(records),
        "sources": Counter(row["source_name"] for row in records),
        "outputs": ["unified_notes.jsonl", "unified_notes.csv", "source_summary.csv"],
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
