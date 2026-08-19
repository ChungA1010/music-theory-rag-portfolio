#!/usr/bin/env python3
"""Lightweight RAG retrieval baseline for the preprocessed music-theory corpus.

The baseline intentionally starts with cheap, inspectable retrieval paths:

1. deterministic label lookup through label_index.json
2. BM25 over retrieval_text_normalized plus light music-symbol normalization
3. hybrid ranking where label hits are boosted above BM25 hits

Vector search can be added after this baseline has a measured score.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


LABEL_RE = re.compile(
    r"\b(Figure|Table|Definition|Principle|Example)\s+\d+(?:\.\d+)*",
    re.IGNORECASE,
)

STOPWORDS = {
    "a",
    "an",
    "and",
    "as",
    "by",
    "for",
    "from",
    "in",
    "into",
    "is",
    "of",
    "on",
    "or",
    "the",
    "to",
    "with",
}

SCORE_INTENT_TERMS = {
    "adagio",
    "bach",
    "beethoven",
    "clef",
    "concerto",
    "figure",
    "invention",
    "ledger",
    "mozart",
    "notation",
    "pathétique",
    "quartet",
    "row",
    "score",
    "sonata",
    "staff",
    "string",
    "symphony",
}

CLEF_TERMS = {"clef", "ledger", "middle", "treble", "bass", "alto", "tenor"}
COUNTERPOINT_TERMS = {"counterpoint", "species"}
ROMAN_TERMS = {"ii", "iii", "iv", "vi", "vii"}
THEORY_CAPTION_TERMS = {
    "augmented",
    "chord",
    "chords",
    "diminished",
    "dominant",
    "fifth",
    "flat",
    "fourth",
    "french",
    "german",
    "half",
    "italian",
    "major",
    "minor",
    "seventh",
    "sharp",
    "sixth",
    "third",
}

KOREAN_QUERY_EXPANSIONS = (
    (r"가락\s*단음계|선율\s*단음계|가락단음계", " melodic minor scale "),
    (r"화성\s*단음계|화성단음계", " harmonic minor scale "),
    (r"자연\s*단음계|자연단음계", " natural minor scale "),
    (r"멜로디|선율|가락", " melody melodic "),
    (r"동기|모티브", " motive motif "),
    (r"프래그먼트|fragment|단편", " fragment germ "),
    (r"확대|augmentation", " augmentation augmented "),
    (r"축소|diminution", " diminution "),
    (r"역행|retrograde", " retrograde "),
    (r"전위", " inversion inverted "),
    (r"프레이즈|악구", " phrase "),
    (r"종지", " cadence "),
    (
        r"네\s*가지\s*기본\s*유형|네\s*가지\s*유형|기본\s*유형",
        " four basic types four basic cadences authentic cadence plagal cadence deceptive cadence half cadence ",
    ),
    (r"정격\s*종지|정격", " authentic cadence "),
    (r"반\s*종지|반종지", " half cadence "),
    (r"허위\s*종지|위종지|허위", " deceptive cadence "),
    (r"플라갈|변격", " plagal cadence "),
    (r"화성", " harmony harmonic "),
    (r"화음", " chord chords "),
    (r"로마\s*숫자", " roman numerals "),
    (r"증\s*6\s*화음|증6화음|증\s*6", " augmented sixth chord "),
    (r"독일", " german ger+6 "),
    (r"프랑스", " french fr+6 "),
    (r"이탈리아", " italian it+6 "),
    (r"감\s*7|감7|완전감7", " fully diminished seventh "),
    (r"피벗", " pivot "),
    (r"전조", " modulation "),
    (r"딸림", " dominant "),
    (r"부속", " secondary "),
    (r"비화성음", " non-chord tone "),
    (r"서스펜션", " suspension "),
    (r"당김|싱코페이션", " syncopation suspension "),
    (r"대위법", " counterpoint "),
    (r"종\s*대위법", " species counterpoint "),
    (r"병행\s*5도|연속\s*5도", " parallel fifths consecutive fifths "),
    (r"병행\s*8도|연속\s*8도", " parallel octaves consecutive octaves "),
    (r"음정", " interval intervals "),
    (r"장\s*6도|장6도", " major sixth "),
    (r"단\s*6도|단6도", " minor sixth "),
    (r"트라이톤|삼온음", " tritone "),
    (r"조표", " key signature "),
    (r"장조", " major key "),
    (r"단조", " minor key "),
    (r"중간\s*C|가온\s*다", " middle c "),
    (r"높은음자리표", " treble clef "),
    (r"낮은음자리표", " bass clef "),
    (r"리디안", " lydian "),
    (r"모드|선법", " mode "),
    (r"삼온음\s*대리|트라이톤\s*대리", " tritone substitution "),
    (r"12\s*음|열두\s*음|음렬", " twelve-tone row series "),
    (r"집합\s*이론", " set theory "),
    (r"정규형", " normal form "),
    (r"기본형", " prime form "),
    (r"현악\s*사중주", " string quartet "),
    (r"오보에\s*협주곡", " oboe concerto "),
    (r"예시|사례", " example "),
    (r"악보", " score notation "),
)

TEXT_INTENT_RE = re.compile(
    r"무엇|뭐|왜|어떻게|설명|원리|뜻|의미|정의|차이|다른가|what|why|how|explain|mean|definition",
    re.IGNORECASE,
)
EXAMPLE_INTENT_RE = re.compile(r"예시|사례|찾아|보여|where|example", re.IGNORECASE)
ROW_FORM_RE = re.compile(r"row\s+forms?|p,\s*r,\s*i,\s*ri|p\s+r\s+i\s+ri", re.IGNORECASE)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def clean_space(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def normalize_music_text(text: str) -> str:
    """Normalize common music-theory spelling variants for lexical search."""
    text = unicodedata.normalize("NFKC", text or "")
    for pattern, expansion in KOREAN_QUERY_EXPANSIONS:
        text = re.sub(pattern, lambda m: f"{m.group(0)} {expansion}", text, flags=re.IGNORECASE)
    replacements = {
        "♭": " flat ",
        "𝄫": " double flat ",
        "¯": " flat ",
        "♯": " sharp ",
        "˜": " sharp ",
        "ø": " half diminished ",
        "º": " diminished ",
        "°": " diminished ",
        "∆": " major seventh ",
        "Δ": " major seventh ",
        "–": "-",
        "—": "-",
        "−": "-",
        "“": '"',
        "”": '"',
        "’": "'",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)

    # OCR/PDF conventions in this corpus frequently use Z for flats in symbols.
    text = re.sub(r"\b([A-Ga-g])Z\b", r"\1 flat", text)
    text = re.sub(r"\b([ivIV]+)Z\b", r"\1 flat", text)

    # User-facing aliases for common harmonic symbols.
    text = re.sub(r"\b([bB])([IViv]+)\b", r" flat \2", text)
    text = re.sub(r"#([IViv]+)\b", r" sharp \1", text)
    text = re.sub(r"\bviio\b", "vii diminished ", text, flags=re.IGNORECASE)
    text = re.sub(r"\bvii\s*o\b", "vii diminished ", text, flags=re.IGNORECASE)
    text = re.sub(r"\bger\s*\+?\s*6\b", "german augmented sixth ger+6 ", text, flags=re.IGNORECASE)
    text = re.sub(r"\bit\s*\+?\s*6\b", "italian augmented sixth it+6 ", text, flags=re.IGNORECASE)
    text = re.sub(r"\bfr\s*\+?\s*6\b", "french augmented sixth fr+6 ", text, flags=re.IGNORECASE)
    text = re.sub(r"\b([A-Ga-g])\s*(?:b|flat)\b", r"\1 flat ", text)
    text = re.sub(r"\b([A-Ga-g])\s*(?:#|sharp)\b", r"\1 sharp ", text)
    return clean_space(text.lower())


def tokenize(text: str) -> list[str]:
    normalized = normalize_music_text(text)
    return re.findall(r"[a-z0-9]+(?:\+[0-9]+)?", normalized)


def content_tokens(text: str) -> set[str]:
    return {token for token in tokenize(text) if len(token) > 1 and token not in STOPWORDS}


def score_query_intent(query: str) -> bool:
    tokens = content_tokens(query)
    return bool(tokens & SCORE_INTENT_TERMS) or bool(EXAMPLE_INTENT_RE.search(query or ""))


def text_query_intent(query: str) -> bool:
    return bool(TEXT_INTENT_RE.search(query or "")) and not bool(EXAMPLE_INTENT_RE.search(query or ""))


class BM25Index:
    def __init__(self, chunks: list[dict[str, Any]], *, include_toc_index: bool = False) -> None:
        self.docs = [
            chunk
            for chunk in chunks
            if include_toc_index or chunk.get("section_type") not in {"toc", "index"}
        ]
        self.doc_tokens: list[list[str]] = []
        self.doc_len: list[int] = []
        self.df: Counter[str] = Counter()
        for chunk in self.docs:
            text = " ".join(
                str(part or "")
                for part in (
                    chunk.get("retrieval_text_normalized"),
                    chunk.get("caption_clean"),
                    chunk.get("label"),
                    chunk.get("topic_domain"),
                    chunk.get("block_type"),
                )
            )
            tokens = tokenize(text)
            self.doc_tokens.append(tokens)
            self.doc_len.append(len(tokens))
            self.df.update(set(tokens))
        self.avgdl = sum(self.doc_len) / len(self.doc_len) if self.doc_len else 0.0
        self.n_docs = len(self.docs)

    def search(
        self,
        query: str,
        *,
        top_k: int = 10,
        filters: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        filters = filters or {}
        q_tokens = tokenize(query)
        if not q_tokens:
            return []
        q_counts = Counter(q_tokens)
        scores: list[tuple[float, int]] = []
        k1 = 1.4
        b = 0.75
        for i, tokens in enumerate(self.doc_tokens):
            doc = self.docs[i]
            if any(str(doc.get(key)) != str(value) for key, value in filters.items()):
                continue
            tf = Counter(tokens)
            score = 0.0
            for token, q_weight in q_counts.items():
                freq = tf.get(token, 0)
                if not freq:
                    continue
                df = self.df.get(token, 0)
                idf = math.log(1 + (self.n_docs - df + 0.5) / (df + 0.5))
                denom = freq + k1 * (1 - b + b * self.doc_len[i] / (self.avgdl or 1))
                score += q_weight * idf * (freq * (k1 + 1) / denom)
            if score > 0:
                scores.append((score, i))
        scores.sort(reverse=True)
        return [
            {
                "rank": rank,
                "score": round(score, 4),
                "source": "bm25",
                **self.docs[i],
            }
            for rank, (score, i) in enumerate(scores[:top_k], start=1)
        ]


class RagSearcher:
    def __init__(self, rag_dir: Path) -> None:
        self.rag_dir = rag_dir
        self.chunks = read_jsonl(rag_dir / "rag_chunks.jsonl")
        self.blocks = {row["block_id"]: row for row in read_jsonl(rag_dir / "rag_blocks.jsonl")}
        self.blocks_by_global_id = {
            row.get("global_block_id"): row
            for row in self.blocks.values()
            if row.get("global_block_id")
        }
        self.score_meta = {
            row["block_id"]: row for row in read_jsonl(rag_dir / "score_block_meta.jsonl")
        }
        self.score_meta_by_global_id = {
            row.get("global_block_id"): row
            for row in self.score_meta.values()
            if row.get("global_block_id")
        }
        self.label_index = json.loads((rag_dir / "label_index.json").read_text(encoding="utf-8"))
        self.chunk_by_block_id = {chunk["block_id"]: chunk for chunk in self.chunks}
        self.bm25 = BM25Index(self.chunks)

    def score_duplicate_key(self, block_id: str) -> str | None:
        meta = self.score_meta.get(block_id, {}).get("score_block_meta") or {}
        dup_group_id = meta.get("dup_group_id")
        return f"score_dup:{dup_group_id}" if dup_group_id else None

    def duplicate_location(self, hit: dict[str, Any]) -> dict[str, Any]:
        return {
            "doc_id": hit.get("doc_id"),
            "block_id": hit.get("block_id"),
            "global_block_id": hit.get("global_block_id"),
            "block_type": hit.get("block_type"),
            "pdf_page": hit.get("pdf_page"),
            "printed_page": hit.get("printed_page"),
            "caption_clean": hit.get("caption_clean"),
        }

    def dedupe_hits(self, hits: list[dict[str, Any]], *, top_k: int | None = None) -> list[dict[str, Any]]:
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
                duplicate_representatives[dup_key].setdefault("duplicate_locations", []).append(
                    self.duplicate_location(hit)
                )
                continue
            hit = dict(hit)
            if dup_key:
                hit.setdefault("duplicate_locations", [])
                duplicate_representatives[dup_key] = hit
            deduped.append(hit)
            if top_k is not None and len(deduped) >= top_k:
                break
        for rank, hit in enumerate(deduped, start=1):
            hit["rank"] = rank
        return deduped

    def rerank_boost(self, query: str, hit: dict[str, Any]) -> float:
        """Small, inspectable boosts for the hybrid ranker.

        These are intentionally conservative: exact Figure/Table lookup still
        dominates through label_lookup, while BM25 remains the main lexical
        signal for ordinary queries.
        """
        query_tokens = content_tokens(query)
        if not query_tokens:
            return 0.0

        boost = 0.0
        caption_tokens = content_tokens(hit.get("caption_clean") or "")
        label_tokens = content_tokens(hit.get("label") or "")
        section_tokens = content_tokens(
            " ".join(
                str(part or "")
                for part in (
                    hit.get("section"),
                    hit.get("subsection"),
                    hit.get("topic_domain"),
                )
            )
        )

        caption_overlap = len(query_tokens & caption_tokens)
        label_overlap = len(query_tokens & label_tokens)
        section_overlap = len(query_tokens & section_tokens)
        boost += min(caption_overlap, 8) * 0.0018
        boost += min(label_overlap, 3) * 0.0015
        boost += min(section_overlap, 4) * 0.0008

        retrieval_tokens = content_tokens(hit.get("retrieval_text") or "")
        if text_query_intent(query) and hit.get("block_type") == "text":
            boost += 0.006
        if hit.get("block_type") == "text" and len(retrieval_tokens) <= 6:
            boost -= 0.006

        if score_query_intent(query) and hit.get("block_type") == "score":
            boost += 0.004
        if hit.get("block_type") == "score" and caption_overlap >= 3:
            boost += 0.004
        named_caption_overlap = (query_tokens & caption_tokens) - THEORY_CAPTION_TERMS
        if hit.get("block_type") == "score" and len(named_caption_overlap) >= 2:
            boost += 0.004
        if (
            hit.get("block_type") == "score"
            and len(named_caption_overlap) >= 1
            and (query_tokens & ROMAN_TERMS)
        ):
            boost += 0.004
        if hit.get("topic_domain") == "counterpoint" and (query_tokens & COUNTERPOINT_TERMS):
            boost += 0.006
        if ROW_FORM_RE.search(normalize_music_text(query)) and ROW_FORM_RE.search(
            normalize_music_text(hit.get("retrieval_text") or "")
        ):
            boost += 0.006

        meta = self.score_meta.get(hit.get("block_id"), {}).get("score_block_meta", {})
        focus = meta.get("pedagogical_focus")
        if focus == "clef_register" and (query_tokens & CLEF_TERMS):
            boost += 0.008
        if focus == "interval" and (query_tokens & {"interval", "intervals"}):
            boost += 0.003

        return boost

    def label_lookup(self, query: str, top_k: int = 10) -> list[dict[str, Any]]:
        hits: list[dict[str, Any]] = []
        seen: set[str] = set()
        for match in LABEL_RE.finditer(query):
            label = clean_space(match.group(0))
            canonical = f"{match.group(1).title()} {label.split(maxsplit=1)[1]}"
            for key in (label, canonical):
                for item in self.label_index.get(key, []):
                    block_id = item["block_id"]
                    if block_id in seen:
                        continue
                    seen.add(block_id)
                    chunk = self.chunk_by_block_id.get(block_id, {})
                    hits.append(
                        {
                            "rank": len(hits) + 1,
                            "score": 1000.0 - len(hits),
                            "source": "label",
                            **chunk,
                            "doc_id": item.get("doc_id") or chunk.get("doc_id"),
                            "block_id": block_id,
                            "global_block_id": item.get("global_block_id") or chunk.get("global_block_id"),
                            "block_type": item.get("block_type") or chunk.get("block_type"),
                            "pdf_page": item.get("pdf_page") or chunk.get("pdf_page"),
                            "printed_page": item.get("printed_page") or chunk.get("printed_page"),
                            "caption_clean": item.get("caption_clean") or chunk.get("caption_clean"),
                        }
                    )
                    if len(hits) >= top_k:
                        return hits
        return hits

    def search(
        self,
        query: str,
        *,
        top_k: int = 10,
        filters: dict[str, str] | None = None,
        mode: str = "hybrid",
    ) -> list[dict[str, Any]]:
        if mode == "label":
            return self.dedupe_hits(self.label_lookup(query, top_k * 4), top_k=top_k)
        if mode == "bm25":
            return self.dedupe_hits(
                self.bm25.search(query, top_k=top_k * 8, filters=filters),
                top_k=top_k,
            )

        label_hits = self.label_lookup(query, top_k=top_k)
        bm25_hits = self.bm25.search(query, top_k=top_k * 8, filters=filters)
        combined: dict[str, dict[str, Any]] = {}
        scores: defaultdict[str, float] = defaultdict(float)
        for hit in label_hits:
            block_id = hit["block_id"]
            combined[block_id] = hit
            scores[block_id] += 1.0 / (1 + hit["rank"])
        for hit in bm25_hits:
            block_id = hit["block_id"]
            combined.setdefault(block_id, hit)
            scores[block_id] += 1.0 / (60 + hit["rank"])
        for block_id, hit in combined.items():
            scores[block_id] += self.rerank_boost(query, hit)
        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
        out = []
        for rank, (block_id, score) in enumerate(ranked, start=1):
            hit = dict(combined[block_id])
            hit["rank"] = rank
            hit["score"] = round(score, 6)
            hit["source"] = hit.get("source", "hybrid")
            out.append(hit)
        return self.dedupe_hits(out, top_k=top_k)

    def hydrate(self, hit: dict[str, Any]) -> dict[str, Any]:
        block_id = hit["block_id"]
        payload = {
            "rank": hit.get("rank"),
            "score": hit.get("score"),
            "source": hit.get("source"),
            "doc_id": hit.get("doc_id"),
            "block_id": block_id,
            "global_block_id": hit.get("global_block_id"),
            "block_type": hit.get("block_type"),
            "pdf_page": hit.get("pdf_page"),
            "printed_page": hit.get("printed_page"),
            "chapter": hit.get("chapter"),
            "section": hit.get("section"),
            "subsection": hit.get("subsection"),
            "topic_domain": hit.get("topic_domain"),
            "caption_clean": hit.get("caption_clean"),
            "retrieval_text": hit.get("retrieval_text"),
            "payload_ref": hit.get("payload_ref"),
        }
        if block_id in self.score_meta:
            meta = self.score_meta[block_id]
            payload["score_image"] = meta.get("score_image")
            payload["abc"] = meta.get("abc")
            payload["annotations"] = meta.get("annotations")
            payload["score_block_meta"] = meta.get("score_block_meta")
        return payload


def evaluate(searcher: RagSearcher, eval_path: Path, *, mode: str, top_k: int) -> dict[str, Any]:
    questions = read_jsonl(eval_path)
    results = []
    hit_at = {1: 0, 5: 0, 10: 0}
    reciprocal_sum = 0.0
    for q in questions:
        hits = searcher.search(q["query"], top_k=max(top_k, 10), mode=mode)
        gold = set(q["gold_block_ids"])
        first_rank = None
        for hit in hits:
            if hit["block_id"] in gold:
                first_rank = hit["rank"]
                break
        for k in hit_at:
            if first_rank is not None and first_rank <= k:
                hit_at[k] += 1
        if first_rank:
            reciprocal_sum += 1 / first_rank
        results.append(
            {
                "id": q["id"],
                "query": q["query"],
                "category": q.get("category"),
                "gold_block_ids": q["gold_block_ids"],
                "first_hit_rank": first_rank,
                "top_hits": [
                    {
                        "rank": h["rank"],
                        "doc_id": h.get("doc_id"),
                        "block_id": h["block_id"],
                        "global_block_id": h.get("global_block_id"),
                        "block_type": h.get("block_type"),
                        "pdf_page": h.get("pdf_page"),
                        "caption_clean": h.get("caption_clean"),
                        "score": h.get("score"),
                        "source": h.get("source"),
                    }
                    for h in hits[:top_k]
                ],
            }
        )
    n = len(questions)
    return {
        "mode": mode,
        "questions": n,
        "recall_at_1": round(hit_at[1] / n, 4) if n else None,
        "recall_at_5": round(hit_at[5] / n, 4) if n else None,
        "recall_at_10": round(hit_at[10] / n, 4) if n else None,
        "mrr": round(reciprocal_sum / n, 4) if n else None,
        "results": results,
    }


def parse_filters(values: list[str]) -> dict[str, str]:
    filters = {}
    for value in values:
        if "=" not in value:
            raise SystemExit(f"Invalid filter {value!r}; expected key=value")
        key, raw = value.split("=", 1)
        filters[key] = raw
    return filters


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rag-dir", default="02paper_preprocessed.abc/rag")
    parser.add_argument("--query")
    parser.add_argument("--eval", dest="eval_path")
    parser.add_argument("--output")
    parser.add_argument("--mode", choices=["label", "bm25", "hybrid"], default="hybrid")
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--filter", action="append", default=[])
    args = parser.parse_args()

    searcher = RagSearcher(Path(args.rag_dir))
    if args.eval_path:
        report = evaluate(searcher, Path(args.eval_path), mode=args.mode, top_k=args.top_k)
        if args.output:
            Path(args.output).write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        print(json.dumps({k: v for k, v in report.items() if k != "results"}, ensure_ascii=False, indent=2))
        return

    if not args.query:
        raise SystemExit("Provide --query or --eval")
    hits = searcher.search(
        args.query,
        top_k=args.top_k,
        filters=parse_filters(args.filter),
        mode=args.mode,
    )
    hydrated = [searcher.hydrate(hit) for hit in hits]
    print(json.dumps(hydrated, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
