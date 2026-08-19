#!/usr/bin/env python3
"""Assemble retrieval results into grounded RAG context without generation.

This stage intentionally does not call an LLM. It packages retrieved blocks,
neighboring context, images, annotations, and optional ABC payloads so retrieval
quality can be inspected before answer generation is added.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from rag_search import RagSearcher, clean_space, parse_filters


ABC_QUERY_RE = re.compile(r"\babc\b|abc notation", re.IGNORECASE)

FOCUS_HINTS = {
    "pitch_rhythm": "이 악보는 음고와 리듬 전사가 모두 중요한 일반 악보 예시입니다.",
    "harmony_only": "이 악보는 선율 전사보다 화음, 로마숫자, 코드 구조가 교육 대상입니다.",
    "rhythm_only": "이 악보는 음고보다 음가와 리듬 패턴이 교육 대상입니다.",
    "key_signature": "이 악보는 조표 자체가 교육 대상이며, 음표가 없거나 단순한 것이 정상일 수 있습니다.",
    "clef_register": "이 악보는 음자리표와 보표 위치, register 관계가 교육 대상입니다.",
    "rest_notation": "이 악보는 쉼표 기호와 쉼표 길이가 교육 대상입니다.",
    "interval": "이 악보는 음정의 크기와 성질, 또는 음정 관계가 교육 대상입니다.",
    "unknown": "이 악보의 교육 초점은 자동 규칙으로 확정되지 않았습니다.",
}


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def absolute_payload_path(rag_dir: Path, payload_path: str | None) -> str | None:
    if not payload_path:
        return None
    path = Path(payload_path)
    if path.is_absolute():
        return str(path)
    return str((rag_dir.parent.parent / path).resolve())


def page_reference(block: dict[str, Any]) -> str:
    printed = block.get("printed_page")
    pdf = block.get("pdf_page")
    if printed and pdf:
        return f"인쇄 페이지 {printed} (PDF {pdf})"
    if pdf:
        return f"PDF {pdf}"
    return ""


def should_include_abc(query: str, policy: str) -> bool:
    if policy == "always":
        return True
    if policy == "never":
        return False
    return bool(ABC_QUERY_RE.search(query or ""))


class RagContextAssembler:
    def __init__(self, rag_dir: Path) -> None:
        self.rag_dir = rag_dir
        self.searcher = RagSearcher(rag_dir)
        self.blocks = {row["block_id"]: row for row in read_jsonl(rag_dir / "rag_blocks.jsonl")}
        self.score_meta = {
            row["block_id"]: row for row in read_jsonl(rag_dir / "score_block_meta.jsonl")
        }

    def score_duplicate_key(self, block_id: str) -> str | None:
        meta = self.score_meta.get(block_id, {}).get("score_block_meta") or {}
        dup_group_id = meta.get("dup_group_id")
        return f"score_dup:{dup_group_id}" if dup_group_id else None

    def duplicate_location(self, hit: dict[str, Any]) -> dict[str, Any]:
        block_id = hit["block_id"]
        block = self.blocks.get(block_id, {})
        return {
            "doc_id": hit.get("doc_id") or block.get("doc_id"),
            "block_id": block_id,
            "global_block_id": hit.get("global_block_id") or block.get("global_block_id"),
            "page": {
                "printed_page": hit.get("printed_page") or block.get("printed_page"),
                "pdf_page": hit.get("pdf_page") or block.get("pdf_page"),
                "display": page_reference(hit or block),
            },
            "caption_clean": hit.get("caption_clean") or block.get("caption_clean"),
        }

    def dedupe_hits(self, hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
        deduped: list[dict[str, Any]] = []
        seen_block_ids: set[str] = set()
        duplicate_representatives: dict[str, dict[str, Any]] = {}
        for hit in hits:
            block_id = hit["block_id"]
            if block_id in seen_block_ids:
                continue
            seen_block_ids.add(block_id)
            dup_key = self.score_duplicate_key(block_id)
            if dup_key and dup_key in duplicate_representatives:
                representative = duplicate_representatives[dup_key]
                representative.setdefault("duplicate_locations", []).append(
                    self.duplicate_location(hit)
                )
                continue
            hit = dict(hit)
            if dup_key:
                duplicate_representatives[dup_key] = hit
                hit.setdefault("duplicate_locations", [])
            deduped.append(hit)
        for rank, hit in enumerate(deduped, start=1):
            hit["rank"] = rank
        return deduped

    def neighboring_text(self, block: dict[str, Any], direction: str) -> str | None:
        key = "prev_block_id" if direction == "prev" else "next_block_id"
        neighbor_id = block.get(key)
        neighbor = self.blocks.get(neighbor_id)
        if neighbor and neighbor.get("block_type") == "text":
            return clean_space(neighbor.get("text") or "")
        return None

    def assemble_hit(self, query: str, hit: dict[str, Any], *, abc_policy: str) -> dict[str, Any]:
        block_id = hit["block_id"]
        block = self.blocks.get(block_id, {})
        block_type = hit.get("block_type") or block.get("block_type")
        item: dict[str, Any] = {
            "rank": hit.get("rank"),
            "score": hit.get("score"),
            "source": hit.get("source"),
            "doc_id": hit.get("doc_id") or block.get("doc_id"),
            "block_id": block_id,
            "global_block_id": hit.get("global_block_id") or block.get("global_block_id"),
            "block_type": block_type,
            "page": {
                "printed_page": hit.get("printed_page") or block.get("printed_page"),
                "pdf_page": hit.get("pdf_page") or block.get("pdf_page"),
                "display": page_reference(hit or block),
            },
            "section": {
                "chapter": hit.get("chapter") or block.get("chapter"),
                "section": hit.get("section") or block.get("section"),
                "subsection": hit.get("subsection") or block.get("subsection"),
                "topic_domain": hit.get("topic_domain") or block.get("topic_domain"),
            },
            "label": hit.get("label") or block.get("label"),
            "caption_clean": hit.get("caption_clean") or block.get("caption_clean"),
            "context": {},
            "payload": {},
        }
        if hit.get("duplicate_locations"):
            item["duplicate_locations"] = [
                self.normalize_duplicate_location(location)
                for location in hit["duplicate_locations"]
            ]

        if block_type == "text":
            item["payload"]["text"] = clean_space(block.get("text") or hit.get("retrieval_text") or "")
        elif block_type == "table":
            item["payload"]["table"] = clean_space(block.get("text") or "")
            item["context"]["before_text"] = self.neighboring_text(block, "prev")
            item["context"]["after_text"] = self.neighboring_text(block, "next")
        elif block_type == "figure":
            payload = block.get("payload") or {}
            image = payload.get("image") or hit.get("payload_ref", {}).get("figure_image")
            item["payload"]["figure_image"] = image
            item["payload"]["figure_image_abs"] = absolute_payload_path(self.rag_dir, image)
            item["context"]["before_text"] = self.neighboring_text(block, "prev")
            item["context"]["after_text"] = self.neighboring_text(block, "next")
        elif block_type == "score":
            meta_row = self.score_meta.get(block_id, {})
            score_meta = meta_row.get("score_block_meta") or {}
            score_image = meta_row.get("score_image") or hit.get("payload_ref", {}).get("score_image")
            item["payload"]["score_image"] = score_image
            item["payload"]["score_image_abs"] = absolute_payload_path(self.rag_dir, score_image)
            item["payload"]["annotations"] = meta_row.get("annotations") or []
            item["context"]["before_text"] = clean_space(meta_row.get("before_text") or "")
            item["context"]["after_text"] = clean_space(meta_row.get("after_text") or "")
            item["score_meta"] = {
                "pedagogical_focus": score_meta.get("pedagogical_focus"),
                "pedagogical_focus_hint": FOCUS_HINTS.get(
                    score_meta.get("pedagogical_focus"),
                    "이 악보의 교육 초점은 자동 규칙으로 확정되지 않았습니다.",
                ),
                "focus_confidence": score_meta.get("focus_confidence"),
                "topic_domain": meta_row.get("topic_domain") or score_meta.get("topic_domain"),
                "provenance": score_meta.get("provenance"),
                "review_flag": score_meta.get("review_flag"),
                "transcription_pair_ok": score_meta.get("transcription_pair_ok"),
                "concept_pair_ok": score_meta.get("concept_pair_ok"),
                "is_staff_image": score_meta.get("is_staff_image"),
                "rhythm_is_pedagogically_relevant": score_meta.get("rhythm_is_pedagogically_relevant"),
                "key": score_meta.get("key"),
                "meter": score_meta.get("meter"),
                "dup_group_id": score_meta.get("dup_group_id"),
            }
            include_abc = should_include_abc(query, abc_policy)
            abc = meta_row.get("abc") or ""
            item["payload"]["abc_available"] = bool(clean_space(abc))
            item["payload"]["abc_included"] = include_abc and bool(clean_space(abc))
            item["payload"]["abc_policy_note"] = (
                "ABC included because policy/query requested it."
                if item["payload"]["abc_included"]
                else "ABC omitted by policy; request ABC explicitly or use --abc-policy always."
            )
            if item["payload"]["abc_included"]:
                item["payload"]["abc"] = abc
        return item

    def normalize_duplicate_location(self, location: dict[str, Any]) -> dict[str, Any]:
        if location.get("page"):
            return location
        normalized = dict(location)
        printed = normalized.get("printed_page")
        pdf = normalized.get("pdf_page")
        if printed and pdf:
            display = f"인쇄 페이지 {printed} (PDF {pdf})"
        elif pdf:
            display = f"PDF {pdf}"
        else:
            display = ""
        normalized["page"] = {
            "printed_page": printed,
            "pdf_page": pdf,
            "display": display,
        }
        return normalized

    def assemble(
        self,
        query: str,
        *,
        top_k: int,
        mode: str,
        filters: dict[str, str] | None = None,
        abc_policy: str = "auto",
    ) -> dict[str, Any]:
        hits = self.searcher.search(query, top_k=top_k, mode=mode, filters=filters)
        hits = self.dedupe_hits(hits)
        contexts = [self.assemble_hit(query, hit, abc_policy=abc_policy) for hit in hits]
        self.remove_repeated_neighbor_text(contexts)
        return {
            "query": query,
            "mode": mode,
            "top_k": top_k,
            "abc_policy": abc_policy,
            "contexts": contexts,
            "generation_guardrails": [
                "Use only page numbers present in retrieved contexts.",
                "Use only image paths present in retrieved payloads.",
                "If discussing ABC content, require payload.abc_included=true and cite its provenance.",
                "Do not treat synthesized_from_caption ABC as image-derived OMR evidence.",
            ],
        }

    def remove_repeated_neighbor_text(self, contexts: list[dict[str, Any]]) -> None:
        primary_texts = {
            clean_space((item.get("payload") or {}).get("text") or "")
            for item in contexts
            if item.get("block_type") == "text"
        }
        seen_neighbor_texts: set[str] = set()
        for item in contexts:
            context = item.get("context") or {}
            for key in ("before_text", "after_text"):
                text = clean_space(context.get(key) or "")
                if not text:
                    continue
                if text in primary_texts or text in seen_neighbor_texts:
                    context[key] = ""
                    context[f"{key}_omitted_reason"] = "duplicate_context_text"
                else:
                    seen_neighbor_texts.add(text)


def context_to_markdown(context: dict[str, Any]) -> str:
    lines = [
        f"# RAG Context",
        "",
        f"Query: `{context['query']}`",
        f"Mode: `{context['mode']}`, top_k={context['top_k']}, abc_policy=`{context['abc_policy']}`",
        "",
    ]
    for item in context["contexts"]:
        title = item.get("caption_clean") or item.get("label") or item["block_id"]
        lines.extend(
            [
                f"## {item['rank']}. {title}",
                "",
                f"- id: `{item.get('global_block_id') or item['block_id']}`",
                f"- type: `{item['block_type']}`",
                f"- page: {item['page']['display']}",
            ]
        )
        section = item.get("section") or {}
        if section.get("section"):
            lines.append(f"- section: {section['section']}")
        if section.get("topic_domain"):
            lines.append(f"- topic_domain: `{section['topic_domain']}`")
        payload = item.get("payload") or {}
        if payload.get("score_image"):
            lines.append(f"- score_image: `{payload['score_image']}`")
        if payload.get("figure_image"):
            lines.append(f"- figure_image: `{payload['figure_image']}`")
        duplicate_locations = item.get("duplicate_locations") or []
        if duplicate_locations:
            rendered_locations = []
            for duplicate in duplicate_locations[:5]:
                label = duplicate.get("caption_clean") or duplicate.get("global_block_id")
                page = duplicate.get("page", {}).get("display")
                rendered_locations.append(f"{label} ({page})")
            lines.append(f"- duplicate_locations: {'; '.join(rendered_locations)}")
        if item.get("score_meta"):
            meta = item["score_meta"]
            lines.append(
                "- score_meta: "
                f"focus=`{meta.get('pedagogical_focus')}`, "
                f"provenance=`{meta.get('provenance')}`, "
                f"review_flag=`{meta.get('review_flag')}`"
            )
            if meta.get("pedagogical_focus_hint"):
                lines.append(f"- focus_hint: {meta['pedagogical_focus_hint']}")
        if item.get("context", {}).get("before_text"):
            lines.append(f"- before: {item['context']['before_text'][:500]}")
        if item.get("context", {}).get("after_text"):
            lines.append(f"- after: {item['context']['after_text'][:500]}")
        if payload.get("text"):
            lines.append("")
            lines.append(payload["text"][:1200])
        if payload.get("table"):
            lines.append("")
            lines.append(payload["table"][:1200])
        annotations = payload.get("annotations") or []
        if annotations:
            lines.append("")
            lines.append("Annotations:")
            for ann in annotations[:8]:
                text = clean_space(ann.get("text") or "")
                if text:
                    lines.append(f"- `{ann.get('type')}`: {text}")
        if payload.get("abc_included"):
            lines.append("")
            lines.append("```abc")
            lines.append(payload.get("abc", ""))
            lines.append("```")
        elif payload.get("abc_available"):
            lines.append(f"- abc: omitted ({payload.get('abc_policy_note')})")
        lines.append("")
    lines.append("## Guardrails")
    for guardrail in context["generation_guardrails"]:
        lines.append(f"- {guardrail}")
    return "\n".join(lines).rstrip() + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rag-dir", default="02paper_preprocessed.abc/rag")
    parser.add_argument("--query", required=True)
    parser.add_argument("--mode", choices=["label", "bm25", "hybrid"], default="hybrid")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--filter", action="append", default=[])
    parser.add_argument("--abc-policy", choices=["auto", "always", "never"], default="auto")
    parser.add_argument("--format", choices=["json", "md"], default="json")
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
    rendered = (
        context_to_markdown(context)
        if args.format == "md"
        else json.dumps(context, ensure_ascii=False, indent=2) + "\n"
    )
    if args.output:
        Path(args.output).write_text(rendered, encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
