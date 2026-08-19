#!/usr/bin/env python3
"""Evaluate reviewed RAG metadata samples.

The review file is expected to come from build_rag_metadata.py. Before human
labels are filled, this script creates a prioritized review queue. After
human_focus is filled, it reports precision by focus/confidence and a confusion
matrix.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


FOCUS_VALUES = [
    "pitch_rhythm",
    "clef_register",
    "key_signature",
    "rhythm_only",
    "rest_notation",
    "interval",
    "harmony_only",
    "unknown",
]
PRECISION_EXCLUDED_FOCI = {"rest_notation"}


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def read_samples(path: Path) -> list[dict[str, Any]]:
    if path.suffix.lower() != ".csv":
        return read_jsonl(path)
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            evidence = row.get("auto_evidence")
            if evidence:
                try:
                    row["auto_evidence"] = json.loads(evidence)
                except json.JSONDecodeError:
                    row["auto_evidence"] = [evidence]
            for field in ("review_priority", "pdf_page"):
                if row.get(field):
                    try:
                        row[field] = int(row[field])
                    except ValueError:
                        pass
            rows.append(row)
    return rows


def write_json(path: Path, payload: Any) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def normalized_human_focus(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in {"null", "none", "todo", "pending", "?"}:
        return None
    return text


def load_population(path: Path | None) -> dict[str, dict[str, int]]:
    if not path:
        return {}
    stats = json.loads(path.read_text(encoding="utf-8"))
    population = stats.get("focus_x_confidence", {})
    return {
        str(focus): {str(conf): int(count) for conf, count in confs.items()}
        for focus, confs in population.items()
    }


def review_priority(row: dict[str, Any]) -> tuple[int, str]:
    focus = row.get("auto_focus")
    confidence = row.get("auto_confidence")
    if focus == "pitch_rhythm" and confidence == "high":
        return 1, "pitch_rhythm/high transcription set precision"
    if focus == "harmony_only" and confidence in {"high", "medium"}:
        return 2, "harmony_only v2 rule precision"
    if focus == "unknown":
        return 3, "unknown pattern discovery"
    if focus == "interval" and confidence in {"high", "medium"}:
        return 4, "interval focus v3 rule precision"
    if confidence == "high":
        return 5, "remaining high confidence precision"
    if confidence == "medium":
        return 6, "medium confidence promotion candidate"
    return 7, "low confidence review"


def make_queue(samples: list[dict[str, Any]]) -> list[dict[str, Any]]:
    queued = []
    for row in samples:
        priority, reason = review_priority(row)
        queued_row = dict(row)
        queued_row["review_priority"] = priority
        queued_row["review_priority_reason"] = reason
        queued.append(queued_row)
    return sorted(
        queued,
        key=lambda r: (
            r["review_priority"],
            r.get("auto_focus") or "",
            r.get("auto_confidence") or "",
            r.get("pdf_page") or 0,
            r.get("block_id") or "",
        ),
    )


def validate_human_focus(samples: list[dict[str, Any]]) -> list[dict[str, Any]]:
    invalid = []
    for row in samples:
        human = normalized_human_focus(row.get("human_focus"))
        if human is None:
            continue
        if human not in FOCUS_VALUES:
            invalid.append(
                {
                    "block_id": row.get("block_id"),
                    "pdf_page": row.get("pdf_page"),
                    "human_focus": human,
                    "auto_focus": row.get("auto_focus"),
                    "auto_confidence": row.get("auto_confidence"),
                }
            )
    return invalid


def evaluate(
    samples: list[dict[str, Any]],
    population: dict[str, dict[str, int]] | None = None,
) -> dict[str, Any]:
    population = population or {}
    invalid_human_focus = validate_human_focus(samples)
    if invalid_human_focus:
        return {
            "error": "invalid_human_focus",
            "message": "human_focus contains values outside the allowed focus list.",
            "invalid_human_focus": invalid_human_focus,
            "valid_human_focus_values": FOCUS_VALUES,
        }

    reviewed = [row for row in samples if normalized_human_focus(row.get("human_focus"))]
    pending = [row for row in samples if not normalized_human_focus(row.get("human_focus"))]

    by_focus: dict[str, dict[str, int | float | None]] = {}
    by_confidence: dict[str, dict[str, int | float | None]] = {}
    by_focus_confidence: dict[str, dict[str, dict[str, int | float | None]]] = defaultdict(dict)
    confusion: dict[str, Counter[str]] = defaultdict(Counter)
    mismatches = []

    def rate(correct: int, total: int) -> float | None:
        return round(correct / total, 4) if total else None

    focus_counter = Counter(row.get("auto_focus") for row in reviewed)
    confidence_counter = Counter(row.get("auto_confidence") for row in reviewed)
    focus_confidence_counter = Counter(
        (row.get("auto_focus"), row.get("auto_confidence")) for row in reviewed
    )
    correct_by_focus = Counter()
    correct_by_confidence = Counter()
    correct_by_focus_confidence = Counter()

    for row in reviewed:
        auto = row.get("auto_focus")
        confidence = row.get("auto_confidence")
        human = normalized_human_focus(row.get("human_focus"))
        if human is None:
            continue
        is_correct = auto == human
        confusion[str(auto)][str(human)] += 1
        if is_correct:
            correct_by_focus[auto] += 1
            correct_by_confidence[confidence] += 1
            correct_by_focus_confidence[(auto, confidence)] += 1
        else:
            mismatches.append(
                {
                    "block_id": row.get("block_id"),
                    "pdf_page": row.get("pdf_page"),
                    "auto_focus": auto,
                    "auto_confidence": confidence,
                    "human_focus": human,
                    "caption_clean": row.get("caption_clean"),
                    "auto_evidence": row.get("auto_evidence"),
                    "human_note": row.get("human_note"),
                }
            )

    for focus, total in sorted(focus_counter.items()):
        correct = correct_by_focus[focus]
        by_focus[str(focus)] = {
            "reviewed": total,
            "correct": correct,
            "precision": rate(correct, total),
        }

    for confidence, total in sorted(confidence_counter.items()):
        correct = correct_by_confidence[confidence]
        by_confidence[str(confidence)] = {
            "reviewed": total,
            "correct": correct,
            "precision": rate(correct, total),
        }

    for (focus, confidence), total in sorted(focus_confidence_counter.items()):
        correct = correct_by_focus_confidence[(focus, confidence)]
        by_focus_confidence[str(focus)][str(confidence)] = {
            "reviewed": total,
            "correct": correct,
            "precision": rate(correct, total),
        }

    high_rows = [
        row
        for row in reviewed
        if row.get("auto_confidence") == "high"
        and row.get("auto_focus") not in PRECISION_EXCLUDED_FOCI
    ]
    high_correct = sum(
        1
        for row in high_rows
        if row.get("auto_focus") == normalized_human_focus(row.get("human_focus"))
    )
    pooled_high_precision = rate(high_correct, len(high_rows))

    weighted_num = 0.0
    weighted_den = 0.0
    weighted_cells = []
    if population:
        for focus, confs in by_focus_confidence.items():
            if focus in PRECISION_EXCLUDED_FOCI:
                continue
            cell = confs.get("high")
            if not cell or cell["precision"] is None:
                continue
            pop_n = population.get(focus, {}).get("high", 0)
            if pop_n <= 0:
                continue
            weighted_num += pop_n * float(cell["precision"])
            weighted_den += pop_n
            weighted_cells.append(
                {
                    "focus": focus,
                    "population_high": pop_n,
                    "sample_reviewed_high": cell["reviewed"],
                    "sample_precision": cell["precision"],
                }
            )
    weighted_high_precision = (
        round(weighted_num / weighted_den, 4) if weighted_den else None
    )
    target_precision = (
        weighted_high_precision
        if weighted_high_precision is not None
        else pooled_high_precision
    )

    return {
        "reviewed_count": len(reviewed),
        "pending_count": len(pending),
        "target": {
            "metric": "weighted high confidence precision",
            "threshold": 0.95,
            "current": target_precision,
            "passes": target_precision is not None and target_precision >= 0.95,
            "uses_population_weighting": weighted_high_precision is not None,
            "excluded_foci": sorted(PRECISION_EXCLUDED_FOCI),
        },
        "high_precision": {
            "pooled": {
                "reviewed": len(high_rows),
                "correct": high_correct,
                "precision": pooled_high_precision,
            },
            "weighted": {
                "precision": weighted_high_precision,
                "population_weighted_count": int(weighted_den),
                "cells": weighted_cells,
            },
        },
        "by_focus": by_focus,
        "by_confidence": by_confidence,
        "by_focus_confidence": by_focus_confidence,
        "confusion_matrix": {
            auto: dict(human_counts) for auto, human_counts in sorted(confusion.items())
        },
        "mismatches": mismatches,
        "valid_human_focus_values": FOCUS_VALUES,
    }


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = [
        "review_priority",
        "review_priority_reason",
        "block_id",
        "pdf_page",
        "printed_page",
        "score_image",
        "auto_focus",
        "auto_confidence",
        "caption_clean",
        "before_text",
        "after_text",
        "auto_evidence",
        "human_focus",
        "human_note",
        "reviewed_at",
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            out = {field: row.get(field) for field in fields}
            out["auto_evidence"] = json.dumps(out.get("auto_evidence"), ensure_ascii=False)
            writer.writerow(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--review-samples",
        default="02paper_preprocessed.abc/rag/review_samples.jsonl",
        help="Path to review_samples.jsonl",
    )
    parser.add_argument(
        "--output",
        default="02paper_preprocessed.abc/rag/review_evaluation.json",
        help="Path to write evaluation JSON",
    )
    parser.add_argument(
        "--queue-output",
        default="02paper_preprocessed.abc/rag/review_queue.jsonl",
        help="Path to write prioritized review queue JSONL",
    )
    parser.add_argument(
        "--csv-output",
        default="02paper_preprocessed.abc/rag/review_queue.csv",
        help="Path to write prioritized review queue CSV",
    )
    parser.add_argument(
        "--rag-stats",
        default="02paper_preprocessed.abc/rag/rag_stats.json",
        help="Path to rag_stats.json for population-weighted precision",
    )
    args = parser.parse_args()

    samples = read_samples(Path(args.review_samples))
    queue = make_queue(samples)
    rag_stats_path = Path(args.rag_stats) if args.rag_stats else None
    population = load_population(rag_stats_path) if rag_stats_path and rag_stats_path.exists() else {}
    evaluation = evaluate(samples, population)

    write_jsonl(Path(args.queue_output), queue)
    write_csv(Path(args.csv_output), queue)
    write_json(Path(args.output), evaluation)
    print(json.dumps(evaluation, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
