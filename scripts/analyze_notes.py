#!/usr/bin/env python
import argparse
import csv
import json
import math
import re
import sys
import traceback
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import jieba
import pandas as pd
import yaml
from sklearn.feature_extraction.text import TfidfVectorizer


SCRIPT_DIR = Path(__file__).resolve().parent
TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_+#.-]{1,}|[\u4e00-\u9fff]+|\d+[A-Za-z]+[A-Za-z0-9_]*")
PUNCT_RE = re.compile(r"^[\W_]+$", re.UNICODE)
URL_RE = re.compile(r"https?://[^\s<>\"]+|www\.[^\s<>\"]+", re.IGNORECASE)


def load_records(path):
    records = []
    with open(path, "r", encoding="utf-8-sig") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            row["_line_no"] = line_no
            records.append(row)
    return records


def load_stopwords(path):
    if not path.exists():
        return set()
    return {line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}


def load_categories(path):
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    categories = []
    for item in data.get("categories", []):
        name = str(item.get("name", "")).strip()
        if not name:
            continue
        categories.append({
            "name": name,
            "exact": {str(x).strip() for x in item.get("exact", []) if str(x).strip()},
            "keywords": [str(x).strip() for x in item.get("keywords", []) if str(x).strip()],
        })
    if not any(c["name"] == "未分类" for c in categories):
        categories.append({"name": "未分类", "exact": set(), "keywords": []})
    return categories


def normalize_text(text):
    text = "" if text is None else str(text)
    domains = []

    def replace_url(match):
        raw = match.group(0)
        try:
            parsed = urlparse(raw if raw.startswith(("http://", "https://")) else "http://" + raw)
            host = parsed.netloc.lower().strip()
            if host:
                host = host[4:] if host.startswith("www.") else host
                domains.append(host)
        except ValueError:
            pass
        return " "

    text = URL_RE.sub(replace_url, text)
    text = re.sub(r"[\r\n\t]+", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip(), domains


def token_is_useful(token, stopwords):
    token = token.strip()
    if not token:
        return False
    if token in stopwords or token.lower() in stopwords:
        return False
    if len(token) == 1:
        return False
    if token.isdigit():
        return False
    if PUNCT_RE.match(token):
        return False
    return True


def tokenize(text, stopwords):
    text, domains = normalize_text(text)
    raw_tokens = []

    for part in jieba.cut(text, cut_all=False):
        part = part.strip()
        if not part:
            continue
        # Keep useful mixed English tokens that jieba may split around punctuation.
        matches = TOKEN_RE.findall(part)
        raw_tokens.extend(matches if matches else [part])

    for domain in domains:
        raw_tokens.extend([piece for piece in re.split(r"[.\-/]", domain) if piece])

    tokens = []
    for token in raw_tokens:
        token = token.strip()
        if re.fullmatch(r"[A-Za-z0-9_+#.-]+", token):
            token = token.lower()
        if token_is_useful(token, stopwords):
            tokens.append(token)
    return tokens


def classify_word(word, categories):
    matched = []
    lower = word.lower()
    for category in categories:
        name = category["name"]
        if name == "未分类":
            continue
        exact_lower = {x.lower() for x in category["exact"]}
        keyword_lower = [x.lower() for x in category["keywords"]]
        if word in category["exact"] or lower in exact_lower:
            matched.append(name)
            continue
        if any(k and (k in word or k in lower) for k in category["keywords"]):
            matched.append(name)
            continue
        if any(k and k in lower for k in keyword_lower):
            matched.append(name)

    if not matched:
        return "未分类", ""
    return matched[0], ";".join(matched[1:])


def safe_sheet_name(name):
    name = re.sub(r"[\[\]:*?/\\]", "_", name)
    return name[:31] or "Sheet"


def build_analysis(records, stopwords, categories):
    source_names = sorted({r.get("source_name") or "未知来源" for r in records})
    doc_tokens = []
    doc_meta = []
    total_counter = Counter()
    source_counters = defaultdict(Counter)

    for row in records:
        content = row.get("content") or ""
        tokens = tokenize(content, stopwords)
        doc_tokens.append(tokens)
        doc_meta.append({
            "id": row.get("id", ""),
            "source": row.get("source", ""),
            "source_name": row.get("source_name") or "未知来源",
            "time": row.get("time", ""),
            "author": row.get("author", ""),
            "token_count": len(tokens),
        })
        total_counter.update(tokens)
        source_counters[row.get("source_name") or "未知来源"].update(tokens)

    docs_for_tfidf = [" ".join(tokens) for tokens in doc_tokens]
    tfidf_scores = {}
    doc_freq = Counter()
    if any(docs_for_tfidf):
        nonempty_doc_count = sum(1 for doc in docs_for_tfidf if doc.strip())
        vectorizer = TfidfVectorizer(
            tokenizer=str.split,
            token_pattern=None,
            lowercase=False,
            min_df=1 if nonempty_doc_count < 3 else 2,
            max_df=1.0 if nonempty_doc_count < 3 else 0.95,
        )
        matrix = vectorizer.fit_transform(docs_for_tfidf)
        terms = vectorizer.get_feature_names_out()
        sums = matrix.sum(axis=0).A1
        nonzero = (matrix > 0).sum(axis=0).A1
        tfidf_scores = {term: float(score) for term, score in zip(terms, sums)}
        doc_freq = Counter({term: int(df) for term, df in zip(terms, nonzero)})

    tfidf_rank_map = {
        word: rank
        for rank, (word, _) in enumerate(sorted(tfidf_scores.items(), key=lambda kv: (-kv[1], kv[0])), 1)
    }
    frequency_rank_map = {
        word: rank
        for rank, (word, _) in enumerate(sorted(total_counter.items(), key=lambda kv: (-kv[1], kv[0])), 1)
    }

    word_rows = []
    for word, frequency in sorted(total_counter.items(), key=lambda kv: (-kv[1], kv[0])):
        primary, secondary = classify_word(word, categories)
        row = {
            "word": word,
            "frequency": int(frequency),
            "doc_frequency": int(doc_freq.get(word, 0)),
            "tfidf_score": round(float(tfidf_scores.get(word, 0.0)), 6),
            "frequency_rank": frequency_rank_map[word],
            "tfidf_rank": tfidf_rank_map.get(word, ""),
            "primary_category": primary,
            "secondary_categories": secondary,
        }
        for source in source_names:
            row[f"source:{source}"] = int(source_counters[source].get(word, 0))
        word_rows.append(row)

    return word_rows, doc_tokens, doc_meta, source_names


def build_category_summary(word_rows):
    grouped = defaultdict(lambda: {"word_count": 0, "total_frequency": 0, "top_words": []})
    for row in word_rows:
        key = row["primary_category"]
        grouped[key]["word_count"] += 1
        grouped[key]["total_frequency"] += row["frequency"]
        grouped[key]["top_words"].append((row["word"], row["frequency"]))

    rows = []
    for category, item in grouped.items():
        top_words = sorted(item["top_words"], key=lambda kv: (-kv[1], kv[0]))[:30]
        rows.append({
            "category": category,
            "word_count": item["word_count"],
            "total_frequency": item["total_frequency"],
            "top_words": "、".join(f"{word}({freq})" for word, freq in top_words),
        })
    return sorted(rows, key=lambda r: (-r["total_frequency"], r["category"]))


def build_source_summary(records, doc_meta):
    meta_by_id = {m["id"]: m for m in doc_meta}
    grouped = defaultdict(lambda: {
        "records": 0,
        "characters": 0,
        "token_count": 0,
        "first_time": "",
        "last_time": "",
    })
    for row in records:
        source = row.get("source_name") or "未知来源"
        item = grouped[source]
        item["records"] += 1
        item["characters"] += len(row.get("content") or "")
        item["token_count"] += meta_by_id.get(row.get("id", ""), {}).get("token_count", 0)
        time = row.get("time") or ""
        if time:
            item["first_time"] = min(item["first_time"], time) if item["first_time"] else time
            item["last_time"] = max(item["last_time"], time) if item["last_time"] else time

    return [
        {
            "source_name": source,
            **values,
        }
        for source, values in sorted(grouped.items())
    ]


def run_topics(records, out_dir, max_docs, random_state):
    topic_path = out_dir / "topic_clusters.csv"
    status = {"topic_status": "not_run", "topic_error": ""}

    candidates = [
        r for r in records
        if len((r.get("content") or "").strip()) >= 20
    ]
    candidates = sorted(candidates, key=lambda r: len(r.get("content") or ""), reverse=True)[:max_docs]
    if len(candidates) < 20:
        pd.DataFrame([{
            "status": "skipped",
            "reason": "Not enough long records for topic clustering.",
        }]).to_csv(topic_path, index=False, encoding="utf-8-sig")
        status["topic_status"] = "skipped"
        status["topic_error"] = "Not enough long records."
        return status

    docs = [r.get("content") or "" for r in candidates]
    try:
        from bertopic import BERTopic
        from sklearn.feature_extraction.text import CountVectorizer

        vectorizer_model = CountVectorizer(
            tokenizer=lambda text: tokenize(text, set()),
            token_pattern=None,
            lowercase=False,
            min_df=2,
        )
        model = BERTopic(
            language="multilingual",
            vectorizer_model=vectorizer_model,
            calculate_probabilities=False,
            verbose=False,
        )
        topics, _ = model.fit_transform(docs)
        info = model.get_topic_info()
        topic_words = {}
        for topic in sorted(set(topics)):
            words = model.get_topic(topic)
            topic_words[topic] = "、".join(w for w, _ in words[:12]) if words else ""

        rows = []
        for topic in sorted(set(topics)):
            selected = [r for r, t in zip(candidates, topics) if t == topic]
            source_counts = Counter(r.get("source_name") or "未知来源" for r in selected)
            representative = selected[0] if selected else {}
            rows.append({
                "topic": topic,
                "topic_label": topic_words.get(topic, ""),
                "record_count": len(selected),
                "source_distribution": json.dumps(source_counts, ensure_ascii=False),
                "representative_id": representative.get("id", ""),
                "representative_source": representative.get("source_name", ""),
                "representative_time": representative.get("time", ""),
            })

        pd.DataFrame(rows).to_csv(topic_path, index=False, encoding="utf-8-sig")
        status["topic_status"] = "success"
        return status
    except Exception as exc:
        fallback_rows = build_sklearn_topic_fallback(candidates, docs, random_state)
        pd.DataFrame(fallback_rows).to_csv(topic_path, index=False, encoding="utf-8-sig")
        status["topic_status"] = "fallback"
        status["topic_error"] = f"{type(exc).__name__}: {exc}"
        (out_dir / "topic_error.log").write_text(traceback.format_exc(), encoding="utf-8")
        return status


def build_sklearn_topic_fallback(records, docs, random_state):
    from sklearn.cluster import MiniBatchKMeans

    vectorizer = TfidfVectorizer(
        tokenizer=lambda text: tokenize(text, set()),
        token_pattern=None,
        lowercase=False,
        min_df=2,
        max_df=0.9,
        max_features=5000,
    )
    matrix = vectorizer.fit_transform(docs)
    n_clusters = max(2, min(20, int(math.sqrt(len(docs)))))
    model = MiniBatchKMeans(n_clusters=n_clusters, random_state=random_state, n_init=10)
    labels = model.fit_predict(matrix)
    terms = vectorizer.get_feature_names_out()
    centers = model.cluster_centers_

    rows = []
    for label in sorted(set(labels)):
        selected = [r for r, t in zip(records, labels) if t == label]
        source_counts = Counter(r.get("source_name") or "未知来源" for r in selected)
        top_indices = centers[label].argsort()[::-1][:12]
        topic_words = "、".join(terms[i] for i in top_indices if centers[label][i] > 0)
        representative = selected[0] if selected else {}
        rows.append({
            "topic": f"fallback-{label}",
            "topic_label": topic_words,
            "record_count": len(selected),
            "source_distribution": json.dumps(source_counts, ensure_ascii=False),
            "representative_id": representative.get("id", ""),
            "representative_source": representative.get("source_name", ""),
            "representative_time": representative.get("time", ""),
        })
    return rows


def write_outputs(records, word_rows, category_rows, source_rows, topic_status, out_dir, args):
    out_dir.mkdir(parents=True, exist_ok=True)

    word_df = pd.DataFrame(word_rows)
    important_df = word_df.sort_values(
        by=["tfidf_score", "frequency"],
        ascending=[False, False],
    ).head(1000)
    unknown_df = word_df[word_df["primary_category"] == "未分类"].copy()
    category_df = pd.DataFrame(category_rows)
    source_df = pd.DataFrame(source_rows)

    word_df.to_csv(out_dir / "word_frequency.csv", index=False, encoding="utf-8-sig")
    category_df.to_csv(out_dir / "category_summary.csv", index=False, encoding="utf-8-sig")
    unknown_df.to_csv(out_dir / "unknown_words.csv", index=False, encoding="utf-8-sig")
    source_df.to_csv(out_dir / "source_summary.csv", index=False, encoding="utf-8-sig")

    xlsx_path = out_dir / "word_frequency.xlsx"
    with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
        word_df.to_excel(writer, sheet_name="总词频", index=False)
        important_df.to_excel(writer, sheet_name="重要词", index=False)
        source_df.to_excel(writer, sheet_name="来源分布", index=False)
        category_df.to_excel(writer, sheet_name="类目汇总", index=False)
        unknown_df.to_excel(writer, sheet_name="未分类词", index=False)

    report = [
        "# 笔记词频与分类分析报告",
        "",
        f"- 生成时间: {datetime.now(timezone.utc).isoformat()}",
        f"- 输入文件: {args.input}",
        f"- 输入记录数: {len(records)}",
        f"- 总词数去重: {len(word_rows)}",
        f"- 词频总量: {int(sum(r['frequency'] for r in word_rows))}",
        f"- 主题聚类状态: {topic_status.get('topic_status', '')}",
    ]
    if topic_status.get("topic_error"):
        report.append(f"- 主题聚类说明: BERTopic 未完成，已写入 fallback 结果。错误: `{topic_status['topic_error']}`")
    report.extend([
        "",
        "## 来源统计",
        "",
        "| 来源 | 记录数 | 字符数 | 分词数 | 时间范围 |",
        "|---|---:|---:|---:|---|",
    ])
    for row in source_rows:
        report.append(
            f"| {row['source_name']} | {row['records']} | {row['characters']} | "
            f"{row['token_count']} | {row['first_time']} ~ {row['last_time']} |"
        )
    report.extend([
        "",
        "## 输出文件",
        "",
        "- `word_frequency.xlsx`: Excel 总表，含总词频、重要词、来源分布、类目汇总、未分类词。",
        "- `word_frequency.csv`: 完整词频表。",
        "- `category_summary.csv`: 类目汇总。",
        "- `unknown_words.csv`: 未分类词，供后续补充词典。",
        "- `topic_clusters.csv`: BERTopic 或 fallback 主题聚类结果。",
        "",
        "报告只包含统计摘要，不包含原始长篇笔记内容。",
    ])
    (out_dir / "analysis_report.md").write_text("\n".join(report), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Analyze unified note records for word frequency and categories.")
    parser.add_argument("--input", required=True, help="Path to unified_notes.jsonl")
    parser.add_argument("--out-dir", required=True, help="Output directory")
    parser.add_argument("--categories", default=str(SCRIPT_DIR / "categories.yaml"))
    parser.add_argument("--stopwords", default=str(SCRIPT_DIR / "stopwords.txt"))
    parser.add_argument("--userdict", default=str(SCRIPT_DIR / "userdict.txt"))
    parser.add_argument("--topic-max-docs", type=int, default=3000)
    parser.add_argument("--skip-topics", action="store_true")
    parser.add_argument("--random-state", type=int, default=42)
    args = parser.parse_args()

    input_path = Path(args.input)
    out_dir = Path(args.out_dir)
    stopwords = load_stopwords(Path(args.stopwords))
    categories = load_categories(Path(args.categories))

    userdict_path = Path(args.userdict)
    if userdict_path.exists():
        jieba.load_userdict(str(userdict_path))

    records = load_records(input_path)
    word_rows, doc_tokens, doc_meta, _ = build_analysis(records, stopwords, categories)
    category_rows = build_category_summary(word_rows)
    source_rows = build_source_summary(records, doc_meta)

    out_dir.mkdir(parents=True, exist_ok=True)
    if args.skip_topics:
        topic_status = {"topic_status": "skipped", "topic_error": "Skipped by CLI flag."}
        pd.DataFrame([topic_status]).to_csv(out_dir / "topic_clusters.csv", index=False, encoding="utf-8-sig")
    else:
        topic_status = run_topics(records, out_dir, args.topic_max_docs, args.random_state)

    write_outputs(records, word_rows, category_rows, source_rows, topic_status, out_dir, args)
    print(json.dumps({
        "records": len(records),
        "unique_words": len(word_rows),
        "topic_status": topic_status.get("topic_status"),
        "out_dir": str(out_dir),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
