#!/usr/bin/env python3
"""Generate a grounded RAG answer draft from assembled retrieval context.

This v1 answer layer is intentionally extractive and deterministic. It does not
call an LLM yet. The goal is to prove that retrieval, context assembly, source
selection, and citation guardrails work before adding a generative model.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from rag_context import RagContextAssembler
from rag_search import LABEL_RE, clean_space, parse_filters, score_query_intent, text_query_intent


IMAGE_PATH_RE = re.compile(r"[\w./\-\u3131-\ud7a3]+(?:scores|figures|diagrams)/[\w./\-\u3131-\ud7a3]+\.png")
PAGE_RE = re.compile(r"(?:PDF\s*(\d+)|인쇄\s*페이지\s*([A-Za-z0-9]+))")


def truncate(text: str, limit: int = 900) -> str:
    text = clean_space(text)
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "..."


def context_title(item: dict[str, Any]) -> str:
    return (
        item.get("caption_clean")
        or item.get("label")
        or item.get("section", {}).get("subsection")
        or item.get("section", {}).get("section")
        or item.get("global_block_id")
        or item.get("block_id")
    )


def page_display(item: dict[str, Any]) -> str:
    return item.get("page", {}).get("display") or ""


def item_snippet(item: dict[str, Any], *, include_abc: bool) -> str:
    payload = item.get("payload") or {}
    context = item.get("context") or {}
    block_type = item.get("block_type")

    parts: list[str] = []
    if block_type == "text":
        parts.append(payload.get("text") or "")
    elif block_type == "table":
        parts.append(payload.get("table") or "")
    elif block_type == "figure":
        if item.get("caption_clean"):
            parts.append(item["caption_clean"])
        if context.get("before_text"):
            parts.append(context["before_text"])
        if context.get("after_text"):
            parts.append(context["after_text"])
    elif block_type == "score":
        if item.get("caption_clean"):
            parts.append(item["caption_clean"])
        annotations = payload.get("annotations") or []
        annotation_text = "; ".join(
            clean_space(ann.get("text") or "") for ann in annotations[:8] if clean_space(ann.get("text") or "")
        )
        if annotation_text:
            parts.append(f"악보 내부 주석: {annotation_text}")
        if context.get("before_text"):
            parts.append(context["before_text"])
        if context.get("after_text"):
            parts.append(context["after_text"])
        if include_abc and payload.get("abc_included"):
            parts.append("ABC notation is available in the retrieved payload.")
    return truncate(" ".join(part for part in parts if part), 1000)


def choose_primary_contexts(query: str, contexts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not contexts:
        return []

    if text_query_intent(query):
        preferred = [item for item in contexts if item.get("block_type") == "text"]
        return (preferred or contexts)[:2]

    if score_query_intent(query):
        preferred = [item for item in contexts if item.get("block_type") == "score"]
        return (preferred or contexts)[:2]

    return contexts[:2]


def safe_abc_context(item: dict[str, Any]) -> bool:
    if item.get("block_type") != "score":
        return False
    payload = item.get("payload") or {}
    meta = item.get("score_meta") or {}
    if not payload.get("abc_included"):
        return False
    if meta.get("provenance") == "synthesized_from_caption":
        return False
    if meta.get("review_flag") == "unresolved_omr_failed":
        return False
    return True


def collect_allowed_values(context: dict[str, Any]) -> dict[str, set[str]]:
    pages: set[str] = set()
    image_paths: set[str] = set()
    labels: set[str] = set()
    for item in context.get("contexts", []):
        page = item.get("page") or {}
        for key in ("pdf_page", "printed_page"):
            if page.get(key) is not None:
                pages.add(str(page[key]))
        payload = item.get("payload") or {}
        for key in ("score_image", "score_image_abs", "figure_image", "figure_image_abs"):
            if payload.get(key):
                image_paths.add(str(payload[key]))
        label_text = " ".join(
            str(value or "")
            for value in (item.get("label"), item.get("caption_clean"), context_title(item))
        )
        labels.update(match.group(0) for match in LABEL_RE.finditer(label_text))
        for duplicate in item.get("duplicate_locations") or []:
            page = duplicate.get("page") or {}
            for key in ("pdf_page", "printed_page"):
                if page.get(key) is not None:
                    pages.add(str(page[key]))
            duplicate_label_text = " ".join(
                str(value or "")
                for value in (
                    duplicate.get("caption_clean"),
                    duplicate.get("global_block_id"),
                    duplicate.get("block_id"),
                )
            )
            labels.update(match.group(0) for match in LABEL_RE.finditer(duplicate_label_text))
    return {"pages": pages, "image_paths": image_paths, "labels": labels}


def validate_answer(answer_md: str, context: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    allowed = collect_allowed_values(context)

    for match in PAGE_RE.finditer(answer_md):
        page = match.group(1) or match.group(2)
        if page and page not in allowed["pages"]:
            warnings.append(f"answer_page_not_in_retrieved_context:{page}")

    for image_path in IMAGE_PATH_RE.findall(answer_md):
        if image_path not in allowed["image_paths"]:
            warnings.append(f"answer_image_not_in_retrieved_context:{image_path}")

    for match in LABEL_RE.finditer(answer_md):
        label = match.group(0)
        if label not in allowed["labels"]:
            warnings.append(f"answer_label_not_in_retrieved_context:{label}")

    if "```abc" in answer_md:
        has_safe_abc = any(safe_abc_context(item) for item in context.get("contexts", []))
        if not has_safe_abc:
            warnings.append("abc_discussion_without_safe_omr_source")

    label_query_matches = [match.group(0) for match in LABEL_RE.finditer(context.get("query", ""))]
    if label_query_matches:
        labels_in_context = allowed["labels"]
        for label in label_query_matches:
            if label not in labels_in_context:
                warnings.append(f"query_label_not_found_in_retrieved_context:{label}")

    return sorted(set(warnings))


def build_answer(context: dict[str, Any]) -> dict[str, Any]:
    query = context["query"]
    contexts = context.get("contexts") or []
    primary = choose_primary_contexts(query, contexts)
    warnings: list[str] = []

    if not contexts:
        answer_md = (
            "# 답변\n\n"
            "검색된 근거가 없습니다. 질의를 더 구체적으로 바꾸거나, 다른 검색 모드를 시도해야 합니다.\n"
        )
        warnings.append("no_retrieved_context")
        return {"answer_markdown": answer_md, "warnings": warnings, "context": context}

    lines = ["# 답변", ""]
    lines.append("검색된 근거를 기준으로 보면, 핵심 근거는 아래 블록입니다.")
    lines.append("")

    for index, item in enumerate(primary, start=1):
        lines.append(f"{index}. **{context_title(item)}**")
        if page_display(item):
            lines.append(f"   - 위치: {page_display(item)}")
        section = item.get("section") or {}
        if section.get("section"):
            lines.append(f"   - 섹션: {section['section']}")
        snippet = item_snippet(item, include_abc=False)
        if snippet:
            lines.append(f"   - 내용: {snippet}")
        lines.append("")

    lines.append("## 근거")
    for item in contexts:
        title = context_title(item)
        block_id = item.get("global_block_id") or item.get("block_id")
        lines.append(f"- `{block_id}`: {title}")
        if page_display(item):
            lines.append(f"  - 위치: {page_display(item)}")
        payload = item.get("payload") or {}
        if payload.get("score_image"):
            lines.append(f"  - score_image: `{payload['score_image']}`")
        if payload.get("figure_image"):
            lines.append(f"  - figure_image: `{payload['figure_image']}`")
        if payload.get("abc_available"):
            meta = item.get("score_meta") or {}
            lines.append(
                "  - ABC: "
                f"{'included' if payload.get('abc_included') else 'available but omitted'}, "
                f"provenance=`{meta.get('provenance')}`, review_flag=`{meta.get('review_flag')}`"
            )
        if item.get("score_meta", {}).get("pedagogical_focus_hint"):
            lines.append(f"  - focus_hint: {item['score_meta']['pedagogical_focus_hint']}")
        duplicates = item.get("duplicate_locations") or []
        if duplicates:
            rendered = []
            for duplicate in duplicates[:5]:
                label = duplicate.get("caption_clean") or duplicate.get("global_block_id")
                page = duplicate.get("page", {}).get("display")
                rendered.append(f"{label} ({page})")
            lines.append(f"  - 같은 ABC 중복 위치: {'; '.join(rendered)}")

    answer_md = "\n".join(lines).rstrip() + "\n"
    warnings.extend(validate_answer(answer_md, context))
    return {
        "query": query,
        "answer_markdown": answer_md,
        "warnings": warnings,
        "retrieved_block_ids": [
            item.get("global_block_id") or item.get("block_id") for item in contexts
        ],
        "context": context,
    }


def append_warning_log(path: Path, answer: dict[str, Any]) -> None:
    warnings = answer.get("warnings") or []
    if not warnings:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "query": answer.get("query"),
        "warnings": warnings,
        "retrieved_block_ids": answer.get("retrieved_block_ids") or [],
    }
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rag-dir", default="02paper_preprocessed.abc/rag")
    parser.add_argument("--query", required=True)
    parser.add_argument("--mode", choices=["label", "bm25", "hybrid"], default="hybrid")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--filter", action="append", default=[])
    parser.add_argument("--abc-policy", choices=["auto", "always", "never"], default="auto")
    parser.add_argument("--format", choices=["json", "md"], default="md")
    parser.add_argument(
        "--warning-log",
        default="",
        help="Optional JSONL path for accumulating validation warnings.",
    )
    parser.add_argument("--output")
    args = parser.parse_args()

    assembler = RagContextAssembler(Path(args.rag_dir))
    context = assembler.assemble(
        args.query,
        top_k=args.top_k,
        mode=args.mode,
        filters=parse_filters(args.filter),
        abc_policy=args.abc_policy,
    )
    answer = build_answer(context)
    if args.warning_log:
        append_warning_log(Path(args.warning_log), answer)
    rendered = (
        answer["answer_markdown"]
        if args.format == "md"
        else json.dumps(answer, ensure_ascii=False, indent=2) + "\n"
    )
    if args.output:
        Path(args.output).write_text(rendered, encoding="utf-8")
    print(rendered)
    if args.format == "md" and answer["warnings"]:
        print("\n## 검증 경고")
        for warning in answer["warnings"]:
            print(f"- `{warning}`")


if __name__ == "__main__":
    main()
