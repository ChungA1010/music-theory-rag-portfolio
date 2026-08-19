#!/usr/bin/env python3
"""Build RAG metadata from the preprocessed ABC dataset.

This script does not modify the source dataset or serialized markdown. It adds a
separate metadata layer for retrieval, review sampling, and later RAG indexing.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


RETRIEVAL_ANNOTATION_TYPES = {
    "harmony",
    "harmony_chords",
    "analysis",
    "intervals",
    "motive",
    "species",
}

ALL_FOCI = [
    "pitch_rhythm",
    "clef_register",
    "key_signature",
    "rhythm_only",
    "rest_notation",
    "interval",
    "harmony_only",
    "unknown",
]

LABEL_RE = re.compile(
    r"\b(Figure|Table|Definition|Principle|Example)\s+\d+(?:\.\d+)*",
    re.IGNORECASE,
)
SECTION_RE = re.compile(r"^(\d+\.\d+)(?:\s+(.+))?$")
SUBSECTION_RE = re.compile(r"^(\d+\.\d+\.\d+)(?:\s+(.+))?$")
CHAPTER_RE = re.compile(r"^CHAPTER\s+(\d+)\.?\s*(.*)$", re.IGNORECASE)
TOPIC_DOMAIN_BY_CHAPTER = {
    26: "voice_leading",
    27: "voice_leading",
    28: "voice_leading",
    29: "voice_leading",
    30: "counterpoint",
    31: "jazz_harmony",
    33: "set_theory",
    34: "set_theory",
}
TOPIC_DOMAIN_TITLE_HINTS = (
    ("voice_leading", r"\bvoice leading\b"),
    ("counterpoint", r"\bcounterpoint\b"),
    ("jazz_harmony", r"\bjazz\b"),
    ("set_theory", r"\b(set theory|serialism|twelve[- ]tone)\b"),
)
CAPTION_OVERFLOW_STARTERS = (
    "If",
    "The",
    "For",
    "In",
    "When",
    "Below",
    "Note",
    "This",
    "These",
    "Here",
    "Remember",
)


def clean_space(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: Any) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def infer_doc_id(dataset_path: Path) -> str:
    name = dataset_path.parent.name
    for suffix in ("_image_preprocessed.abc", "_preprocessed.abc", ".abc"):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name or dataset_path.stem


def make_global_block_id(doc_id: str, block_id: str | None) -> str | None:
    if not block_id:
        return None
    return f"{doc_id}/{block_id}"


def sha1_text(text: str) -> str | None:
    if not text:
        return None
    return "sha1:" + hashlib.sha1(text.encode("utf-8")).hexdigest()


def canonicalize_abc_for_hash(abc: str) -> str:
    """Normalize ABC for duplicate detection.

    The generated T: line often contains page/block ids, so raw hashing hides
    reused musical examples. Keep musical headers/body, but drop T: identity.
    """
    lines = []
    for line in (abc or "").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("T:"):
            continue
        lines.append(stripped)
    return "\n".join(lines)


def extract_abc_header(abc: str) -> dict[str, Any]:
    header: dict[str, Any] = {
        "key": None,
        "meter": None,
        "unit_length": None,
        "voice_declarations": [],
        "voice_count": 0,
    }
    seen_voices: set[str] = set()
    for line in (abc or "").splitlines():
        line = line.strip()
        if line.startswith("K:"):
            header["key"] = line[2:].strip() or None
        elif line.startswith("M:"):
            header["meter"] = line[2:].strip() or None
        elif line.startswith("L:"):
            header["unit_length"] = line[2:].strip() or None
        elif line.startswith("V:"):
            header["voice_declarations"].append(line)
            voice_id = line[2:].strip().split()[0] if line[2:].strip() else ""
            if voice_id:
                seen_voices.add(voice_id)
        else:
            m = re.match(r"^\[V:([^\]]+)\]", line)
            if m:
                seen_voices.add(m.group(1).strip())
    header["voice_count"] = len(seen_voices) or len(header["voice_declarations"]) or 1
    return header


def abc_body(abc: str) -> str:
    body_lines = []
    for line in (abc or "").splitlines():
        stripped = line.strip()
        if re.match(r"^[A-Z]:", stripped):
            continue
        body_lines.append(stripped)
    return "\n".join(body_lines)


def abc_stats(abc: str) -> dict[str, Any]:
    body = abc_body(abc)
    pitch_tokens = re.findall(r"[_^=]*[A-Ga-g][,']*", body)
    note_duration_tokens = re.findall(
        r"[_^=]*[A-Ga-g][,']*([0-9]+(?:/[0-9]+)?|/[0-9]+)?",
        body,
    )
    rest_tokens = re.findall(r"\bz[0-9/]*\b|(?<![A-Za-z])z(?![A-Za-z])", body)
    chord_tokens = re.findall(r"\[[^\]]*[A-Ga-g][^\]]*\]", body)
    unique_pitch_classes = {
        re.sub(r"[_^=,']", "", token).upper() for token in pitch_tokens
    }
    header = extract_abc_header(abc)
    total_sound_tokens = len(pitch_tokens) + len(rest_tokens)
    rest_ratio = len(rest_tokens) / total_sound_tokens if total_sound_tokens else 0.0
    single_note_per_voice = (
        header["voice_count"] >= 2
        and len(pitch_tokens) <= header["voice_count"] + 1
        and len(unique_pitch_classes) <= 1
    )
    return {
        **header,
        "abc_hash": sha1_text(canonicalize_abc_for_hash(abc)),
        "note_token_count": len(pitch_tokens),
        "unique_note_duration_count": len(set(note_duration_tokens)),
        "rest_token_count": len(rest_tokens),
        "chord_token_count": len(chord_tokens),
        "unique_pitch_count": len(unique_pitch_classes),
        "rest_ratio": round(rest_ratio, 4),
        "single_note_per_voice": single_note_per_voice,
    }


def clean_caption(caption: str) -> dict[str, str | None]:
    caption = clean_space(caption)
    if not caption:
        return {"label": None, "caption_clean": "", "caption_overflow": None}
    label_match = LABEL_RE.search(caption)
    label = label_match.group(0) if label_match else None

    overflow = None
    clean = caption
    if label_match:
        tail = caption[label_match.end() :].strip()
        sentence_markers = re.search(
            r"(?<=[.!?])\s+(?=(If|The|For|In|When|Below|Note|This|These|Here)\b)",
            tail,
        )
        if sentence_markers:
            clean = (caption[: label_match.end()] + " " + tail[: sentence_markers.start()]).strip()
            overflow = tail[sentence_markers.end() :].strip() or None
        else:
            starter_pattern = "|".join(CAPTION_OVERFLOW_STARTERS)
            for marker in re.finditer(rf"\s+({starter_pattern})\b", tail):
                prefix = tail[: marker.start()].strip()
                suffix = tail[marker.start() :].strip()
                if len(prefix) < 20:
                    continue
                if len(re.findall(r"\b\w+\b", suffix)) < 6:
                    continue
                if not re.search(r"[a-z0-9)”\"']$", prefix):
                    continue
                clean = (caption[: label_match.end()] + " " + prefix).strip()
                overflow = suffix
                break
    clean = re.sub(r"\s+\d+\.$", "", clean).strip()
    return {"label": label, "caption_clean": clean, "caption_overflow": overflow}


def normalize_query_text(text: str) -> str:
    replacements = {
        "º": "o",
        "°": "o",
        "ø": "half-diminished",
        "¯": "b",
        "♭": "b",
        "˜": "#",
        "♯": "#",
        "ˆ": "^",
        "–": "-",
        "—": "-",
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    return clean_space(text).lower()


def has_interval_language(text: str) -> bool:
    return bool(
        re.search(r"\bintervals?\b", text)
        or re.search(r"\binvert(?:ing|ed)?\b|\binversion\b", text)
        or re.search(r"\b(?:major|minor|perfect)\s+\d+(?:rd|th)?\b", text)
        or re.search(r"\b(?:tritone|semitone|whole step|half step)\b", text)
    )


def section_type_for_page(pdf_page: int) -> str:
    if 7 <= pdf_page <= 13:
        return "toc"
    if 505 <= pdf_page <= 537:
        return "answers"
    if 545 <= pdf_page <= 555:
        return "index"
    return "body"


def chapter_number(chapter: str | None) -> int | None:
    if not chapter:
        return None
    match = re.match(r"\s*(\d+)\b", chapter)
    return int(match.group(1)) if match else None


def topic_domain_for_chapter(chapter: str | None) -> str | None:
    number = chapter_number(chapter)
    return TOPIC_DOMAIN_BY_CHAPTER.get(number) if number is not None else None


def topic_domain_for_context(*texts: str | None) -> str | None:
    for text in texts:
        context = normalize_query_text(clean_space(text or ""))
        if not context:
            continue
        chapter_refs = re.findall(r"\b(\d{1,2})\s*(?:·|\.)\s*\d+", context)
        if chapter_refs:
            for number in chapter_refs:
                domain = TOPIC_DOMAIN_BY_CHAPTER.get(int(number))
                if domain:
                    return domain
            return None
        for domain, pattern in TOPIC_DOMAIN_TITLE_HINTS:
            if re.search(pattern, context):
                return domain
    return None


def extract_printed_page(texts: list[str], pdf_page: int) -> str | None:
    if pdf_page >= 14:
        return str(pdf_page - 13)
    candidates = [clean_space(t) for t in (texts[:2] + texts[-2:]) if clean_space(t)]
    roman_re = re.compile(r"^(?=[ivxlcdm]+$)[ivxlcdm]+$", re.IGNORECASE)
    for text in candidates:
        if re.fullmatch(r"\d{1,4}", text):
            return text
        if roman_re.fullmatch(text):
            return text.lower()
    for text in candidates:
        m = re.search(r"\b(\d{1,4})$", text)
        if m:
            value = int(m.group(1))
            if abs(value - pdf_page) > 2 or value <= pdf_page:
                return str(value)
    return None


def update_section_state(text: str, state: dict[str, str | None]) -> None:
    clean = clean_space(text)
    chapter_match = CHAPTER_RE.match(clean)
    if chapter_match:
        number, title = chapter_match.groups()
        state["chapter"] = clean_space(f"{number} {title}") if title else number
        state["section"] = None
        state["subsection"] = None
        return
    if SUBSECTION_RE.match(clean):
        state["subsection"] = clean
        return
    if SECTION_RE.match(clean):
        state["section"] = clean
        state["subsection"] = None


def is_heading(text: str) -> bool:
    clean = clean_space(text)
    return bool(CHAPTER_RE.match(clean) or SECTION_RE.match(clean) or SUBSECTION_RE.match(clean))


def item_text(item: dict[str, Any]) -> str:
    data = item.get("data", item)
    return data.get("text", "") if isinstance(data, dict) else ""


def build_ordered_blocks(pages: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[int, str | None]]:
    blocks: list[dict[str, Any]] = []
    printed_pages: dict[int, str | None] = {}
    section_state: dict[str, str | None] = {
        "chapter": None,
        "section": None,
        "subsection": None,
    }
    text_buffer: list[dict[str, Any]] = []
    text_counter = 0

    def flush_text() -> None:
        nonlocal text_counter, text_buffer
        if not text_buffer:
            return
        text = clean_space(" ".join(piece["text"] for piece in text_buffer))
        if not text:
            text_buffer = []
            return
        first = text_buffer[0]
        last = text_buffer[-1]
        pdf_pages = sorted({piece["pdf_page"] for piece in text_buffer})
        block = {
            "block_id": f"p{first['pdf_page']:04d}_text_{text_counter:04d}",
            "block_type": "text",
            "pdf_page": first["pdf_page"],
            "pdf_page_start": first["pdf_page"],
            "pdf_page_end": last["pdf_page"],
            "printed_page": printed_pages.get(first["pdf_page"]),
            "source_block_ids": [piece["source_block_id"] for piece in text_buffer],
            "source_pdf_pages": pdf_pages,
            "text": text,
            "chapter": section_state["chapter"],
            "section": section_state["section"],
            "subsection": section_state["subsection"],
            "section_type": section_type_for_page(first["pdf_page"]),
        }
        blocks.append(block)
        text_counter += 1
        text_buffer = []

    for page in pages:
        pdf_page = int(page.get("page"))
        texts = [tb.get("text", "") for tb in page.get("text_blocks", [])]
        printed_pages[pdf_page] = extract_printed_page(texts, pdf_page)
        raw_text_index = 0
        for item in page.get("content_order", []):
            item_type = item.get("type")
            data = item.get("data", item)
            if item_type == "text":
                text = item_text(item)
                if not clean_space(text):
                    continue
                if is_heading(text):
                    flush_text()
                    update_section_state(text, section_state)
                    text_buffer.append(
                        {
                            "text": text,
                            "pdf_page": pdf_page,
                            "source_block_id": f"p{pdf_page:04d}_text_raw_{raw_text_index:03d}",
                        }
                    )
                    flush_text()
                else:
                    text_buffer.append(
                        {
                            "text": text,
                            "pdf_page": pdf_page,
                            "source_block_id": f"p{pdf_page:04d}_text_raw_{raw_text_index:03d}",
                        }
                    )
                raw_text_index += 1
                continue

            flush_text()
            if item_type == "music_score":
                block_id = data.get("id") or f"p{pdf_page:04d}_score_{len(blocks):04d}"
                caption_info = clean_caption(data.get("caption", ""))
                block = {
                    "block_id": block_id,
                    "block_type": "score",
                    "pdf_page": pdf_page,
                    "printed_page": printed_pages.get(pdf_page),
                    "chapter": section_state["chapter"],
                    "section": section_state["section"],
                    "subsection": section_state["subsection"],
                    "section_type": section_type_for_page(pdf_page),
                    "label": caption_info["label"],
                    "caption": data.get("caption", ""),
                    "caption_clean": caption_info["caption_clean"],
                    "caption_overflow": caption_info["caption_overflow"],
                    "payload": data,
                }
                blocks.append(block)
            elif item_type == "diagram":
                block_id = data.get("id") or f"p{pdf_page:04d}_figure_{len(blocks):04d}"
                caption_info = clean_caption(data.get("caption", ""))
                blocks.append(
                    {
                        "block_id": block_id,
                        "block_type": "figure",
                        "pdf_page": pdf_page,
                        "printed_page": printed_pages.get(pdf_page),
                        "chapter": section_state["chapter"],
                        "section": section_state["section"],
                        "subsection": section_state["subsection"],
                        "section_type": section_type_for_page(pdf_page),
                        "label": caption_info["label"],
                        "caption": data.get("caption", ""),
                        "caption_clean": caption_info["caption_clean"],
                        "caption_overflow": caption_info["caption_overflow"],
                        "payload": data,
                    }
                )
            elif item_type == "table":
                block_id = data.get("id") or f"p{pdf_page:04d}_table_{len(blocks):04d}"
                table_text = data.get("markdown") or data.get("text") or data.get("table", "")
                caption_info = clean_caption(data.get("caption", ""))
                blocks.append(
                    {
                        "block_id": block_id,
                        "block_type": "table",
                        "pdf_page": pdf_page,
                        "printed_page": printed_pages.get(pdf_page),
                        "chapter": section_state["chapter"],
                        "section": section_state["section"],
                        "subsection": section_state["subsection"],
                        "section_type": section_type_for_page(pdf_page),
                        "label": caption_info["label"],
                        "caption": data.get("caption", ""),
                        "caption_clean": caption_info["caption_clean"],
                        "caption_overflow": caption_info["caption_overflow"],
                        "text": table_text,
                        "payload": data,
                    }
                )
    flush_text()
    for i, block in enumerate(blocks):
        block["prev_block_id"] = blocks[i - 1]["block_id"] if i else None
        block["next_block_id"] = blocks[i + 1]["block_id"] if i + 1 < len(blocks) else None
    return blocks, printed_pages


def nearest_text(blocks: list[dict[str, Any]], index: int, direction: int) -> str:
    i = index + direction
    while 0 <= i < len(blocks):
        if blocks[i]["block_type"] == "text":
            return blocks[i].get("text", "")
        i += direction
    return ""


def evidence_source_kind(focus_evidence: list[str]) -> str:
    sources = sorted(
        {
            evidence.split(":", 1)[0]
            for evidence in focus_evidence
            if ":" in evidence
        }
    )
    if not sources:
        return "no_evidence"
    if len(sources) == 1:
        return f"{sources[0]}_only"
    return "multi_source"


def infer_provenance(score: dict[str, Any]) -> str:
    source = score.get("abc_source") or ""
    if source == "source_caption_explicit_middle_c":
        return "synthesized_from_caption"
    if source == "omr_musicxml_to_abc":
        return "omr"
    if "fallback" in source:
        return "omr_fallback"
    if not clean_space(score.get("abc", "")):
        return "none"
    return source or "unknown"


def score_focus(
    score: dict[str, Any],
    before_text: str,
    after_text: str,
    section_type: str = "body",
) -> dict[str, Any]:
    caption = score.get("caption", "")
    annotations = score.get("annotations", []) or []
    abc = score.get("abc", "") or ""
    stats = abc_stats(abc)
    provenance = infer_provenance(score)
    annotation_text = " ".join(a.get("text", "") for a in annotations)
    annotation_types = {a.get("type") for a in annotations}
    caption_norm = normalize_query_text(caption)
    before_norm = normalize_query_text(before_text)
    after_norm = normalize_query_text(after_text)
    annotation_norm = normalize_query_text(annotation_text)
    context = " | ".join([caption_norm, before_norm, after_norm, annotation_norm])
    work_or_composer = bool(
        re.search(
            r"\b(mozart|bach|beethoven|handel|schubert|chopin|frédéric|frederic|debussy|copland|reich|haydn|brahms|barber|samuel barber|adagio|lennon|mccartney|sonata|symphony|concerto|quartet|chorale|waltz|suite|danses?|song|op\.|k\.|bwv|mm\.)\b",
            caption_norm,
        )
    )
    chord_ratio = (
        stats["chord_token_count"] / stats["note_token_count"]
        if stats["note_token_count"]
        else 0.0
    )
    answer_chord_stack = bool(
        section_type == "answers"
        and (
            stats["chord_token_count"] >= 4
            or any(t in annotation_types for t in ("harmony", "harmony_chords"))
            or re.search(r"\b[a-g][b#]?(?:m|maj|dim|aug|sus|ø|o)?(?:\d|/|$)", context)
        )
    )
    interval_blank_exercise = bool(
        re.search(r"\bintervals?\s*:\s*_", annotation_norm)
        or (
            re.search(r"\b(counterpoint|suspensions?|syncopations?)\b", before_norm)
            and re.search(r"\bintervals?\b", before_norm)
        )
    )
    harmony_context_for_interval = bool(
        stats["chord_token_count"] >= 2
        and re.search(
            r"\b(chord|chords|triad|triads|seventh|ninth|11th|13th|lead-sheet|jazz|voicings?|roots?|figured bass|roman numerals?|tritone substitution)\b",
            " ".join([before_norm, annotation_norm]),
        )
    )
    interval_negative_context = bool(
        harmony_context_for_interval
        or re.search(
            r"\b(chords?|six-four|6/4 chord|figured bass|roman numerals?|lead-sheet|jazz|voicings?|tritone substitution|normal form|prime form|row form|twelve[- ]tone|pitch class|serialism|son clave|3\+3\+2|3-2|fifth species|counterpoint|florid counterpoint|parallel 5ths?|parallel 8ves?|consecutive 5ths?|consecutive 8ves?|consecutive downbeats|dissonant interval numbers?|voice[- ]leading|non-chord tones?|suspensions?|syncopations?)\b",
            context,
        )
    )

    scores: dict[str, int] = defaultdict(int)
    evidence: dict[str, list[str]] = defaultdict(list)

    def add(focus: str, points: int, reason: str) -> None:
        scores[focus] += points
        evidence[focus].append(reason)

    def add_keyword_evidence(focus: str, points: int, pattern: str, label: str) -> None:
        matched = False
        for source, text in (
            ("caption", caption_norm),
            ("before_text", before_norm),
            ("after_text", after_norm),
            ("annotation", annotation_norm),
        ):
            if re.search(pattern, text):
                add(focus, points, f"{source}:{label}")
                matched = True
        if matched:
            return

    if "harmony_chords" in annotation_types:
        add("harmony_only", 2, "annotation:harmony_chords")
    if "harmony" in annotation_types:
        add("harmony_only", 1, "annotation:harmony")
    add_keyword_evidence(
        "harmony_only",
        2,
        r"\b(chord labels?|chord symbols?|triads?|augmented|diminished|seventh chords?|secondary dominant|figured bass|roman numerals?)\b",
        "harmony_keywords",
    )
    if stats["chord_token_count"] >= 3 and stats["unique_pitch_count"] >= 3:
        add("harmony_only", 2, "abc_body:stacked_chords")
    if stats["note_token_count"] <= 40 and chord_ratio >= 0.18 and stats["chord_token_count"] >= 2:
        add("harmony_only", 2, "abc_body:short_chord_catalog")
    if stats["note_token_count"] <= 24 and any(t in annotation_types for t in ("harmony", "harmony_chords")):
        add("harmony_only", 1, "abc_body:short_harmony_example")
    if answer_chord_stack:
        add("harmony_only", 8, "answers:chord_stack_or_harmony_answer")

    if "intervals" in annotation_types and not interval_blank_exercise and not interval_negative_context:
        add("interval", 5, "annotation:intervals")
    for source, text in (
        ("caption", caption_norm),
        ("before_text", before_norm),
        ("annotation", annotation_norm),
    ):
        if has_interval_language(text) and not interval_blank_exercise and not interval_negative_context:
            add("interval", 8, f"{source}:interval_keywords")
    if scores.get("interval", 0) and re.search(r"\b[mpa]?\d+\b|[mpa]\d", " ".join([caption_norm, before_norm, annotation_norm])):
        add("interval", 2, "context:interval_symbols")

    add_keyword_evidence(
        "clef_register",
        4,
        r"\b(clef|middle c|ledger line|register|staff|staves)\b",
        "clef_register_keywords",
    )
    if stats["single_note_per_voice"]:
        add("clef_register", 2, "abc_body:single_note_per_voice")

    key = stats.get("key") or ""
    non_c_key = bool(key and not key.upper().startswith("C"))
    add_keyword_evidence(
        "key_signature",
        4,
        r"\b(key signature|key signatures|major key|minor key|sharps|flats)\b",
        "key_signature_keywords",
    )
    if non_c_key and stats["note_token_count"] <= 1 and stats["rest_ratio"] >= 0.5:
        add("key_signature", 2, "abc_header:non_c_key_with_mostly_rests")

    add_keyword_evidence(
        "rest_notation",
        4,
        r"\b(rest|rests|rest notation)\b",
        "rest_keywords",
    )
    if stats["rest_token_count"] >= 3 and stats["rest_ratio"] >= 0.6:
        add("rest_notation", 2, "abc_body:mostly_rests")

    add_keyword_evidence(
        "rhythm_only",
        3,
        r"\b(duration|durational|rhythm|rhythmic|meter|beat|beats|note values?)\b",
        "rhythm_duration_keywords",
    )
    if stats["note_token_count"] >= 4 and stats["unique_pitch_count"] <= 2:
        add("rhythm_only", 2, "abc_body:single_or_repeated_pitch")

    if stats["note_token_count"] >= 8 and stats["unique_pitch_count"] >= 4:
        add("pitch_rhythm", 3, "abc_body:many_notes_and_pitch_variety")
    if provenance in {"omr", "omr_fallback"} and score.get("abc_success") and stats["note_token_count"] >= 4:
        add("pitch_rhythm", 1, "provenance:omr_with_abc")
    if stats["note_token_count"] >= 48 and stats["unique_pitch_count"] >= 5:
        add("pitch_rhythm", 2, "abc_body:long_pitch_rhythm_excerpt")
    if stats["voice_count"] >= 2 and stats["note_token_count"] >= 32 and stats["unique_pitch_count"] >= 4:
        add("pitch_rhythm", 2, "abc_body:multi_voice_pitch_rhythm")
    if work_or_composer:
        add("pitch_rhythm", 7, "caption:work_or_composer")
    if re.search(r"\b(overtone series|twelve[- ]tone row|pitch integers?|piano phase|phase[- ]shifting|serialism)\b", " ".join([caption_norm, before_norm])):
        add("pitch_rhythm", 4, "context:pitch_material_keywords")

    is_exercise = bool(
        re.search(
            r"\b(write|analyze|label|specify|complete|fill|practice|exercise|exercises|following example)\b|_{3,}",
            context,
        )
    )

    if not scores:
        focus = "unknown"
        confidence = "low"
        focus_evidence: list[str] = []
    else:
        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
        focus, top_score = ranked[0]
        second_score = ranked[1][1] if len(ranked) > 1 else 0
        if top_score >= 5 and top_score - second_score >= 2:
            confidence = "high"
        elif top_score >= 3:
            confidence = "medium"
        else:
            confidence = "low"
        focus_evidence = evidence[focus]

    if stats["note_token_count"] + stats["rest_token_count"] + stats["chord_token_count"] > 0:
        is_staff_image: bool | None = True
        staff_evidence = "abc_body:has_musical_tokens"
    elif (
        not clean_space(abc)
        and annotations
        and re.search(r"\b(table|type|approached|left by|elements of music|tone color|texture|form)\b", context)
    ):
        is_staff_image = False
        staff_evidence = "metadata:text_table_without_abc"
    else:
        is_staff_image = None
        staff_evidence = "unknown"

    if is_staff_image is False:
        focus = "unknown"
        confidence = "low"
        focus_evidence = [staff_evidence]

    transcription_pair_ok = bool(
        is_staff_image is not False
        and score.get("abc_success")
        and clean_space(abc)
        and provenance in {"omr", "omr_fallback"}
        and focus == "pitch_rhythm"
        and confidence in {"high", "medium"}
        and stats["note_token_count"] >= 4
    )
    concept_pair_ok = bool(
        clean_space(caption)
        or clean_space(before_text)
        or clean_space(after_text)
        or annotations
        or clean_space(abc)
    )

    review_flag = score.get("short_score_warning") or None
    if score.get("needs_review") and not review_flag:
        review_flag = "needs_review"
    if not score.get("abc_success"):
        review_flag = "abc_missing_or_failed"

    rhythm_negative_context = bool(
        re.search(
            r"\b(species|counterpoint|rhythm|duration|durational|meter|beat|beats|suspensions?|syncopations?|sus\.|sync\.|cambiata|camb\.|passing tone|pt\.?|son clave|3\+3\+2|3-2)\b",
            context,
        )
    )
    rhythm_is_pedagogically_relevant = True
    rhythm_relevance_evidence = "default:true"
    if (
        is_staff_image is not False
        and stats["note_token_count"] >= 3
        and stats["unique_pitch_count"] >= 3
        and stats["unique_note_duration_count"] <= 1
        and not rhythm_negative_context
        and re.search(
            r"\b(overtone series|twelve[- ]tone row|row forms?|pitch integers?|pitch class|prime form|normal form|serialism|cantus firmus|c\.f\.)\b",
            context,
        )
    ):
        rhythm_is_pedagogically_relevant = False
        rhythm_relevance_evidence = "pitch_material_single_duration_no_rhythm_context"

    return {
        "abc_hash": stats["abc_hash"],
        "provenance": provenance,
        "pedagogical_focus": focus,
        "focus_confidence": confidence,
        "focus_evidence": focus_evidence,
        "is_exercise": is_exercise,
        "note_token_count": stats["note_token_count"],
        "unique_note_duration_count": stats["unique_note_duration_count"],
        "rest_token_count": stats["rest_token_count"],
        "chord_token_count": stats["chord_token_count"],
        "chord_ratio": round(chord_ratio, 4),
        "unique_pitch_count": stats["unique_pitch_count"],
        "voice_count": stats["voice_count"],
        "key": stats["key"],
        "meter": stats["meter"],
        "review_flag": review_flag,
        "transcription_pair_ok": transcription_pair_ok,
        "concept_pair_ok": concept_pair_ok,
        "is_staff_image": is_staff_image,
        "staff_image_evidence": staff_evidence,
        "rhythm_is_pedagogically_relevant": rhythm_is_pedagogically_relevant,
        "rhythm_relevance_evidence": rhythm_relevance_evidence,
        "evidence_source_kind": evidence_source_kind(focus_evidence),
    }


def build_retrieval_text(block: dict[str, Any], meta: dict[str, Any] | None = None) -> str:
    parts = [
        block.get("chapter"),
        block.get("section"),
        block.get("subsection"),
        block.get("label"),
        block.get("caption_clean"),
    ]
    if block["block_type"] == "text":
        parts.append(block.get("text"))
    elif block["block_type"] == "score":
        payload = block["payload"]
        useful_annotations = [
            a.get("text", "")
            for a in payload.get("annotations", []) or []
            if a.get("type") in RETRIEVAL_ANNOTATION_TYPES
        ]
        parts.extend(useful_annotations)
        parts.append(block.get("before_text"))
        parts.append(block.get("after_text"))
        if meta:
            parts.append(meta.get("pedagogical_focus"))
            parts.append(meta.get("topic_domain"))
            key = meta.get("key")
            meter = meta.get("meter")
            if key:
                parts.append(f"key {key}")
            if meter:
                parts.append(f"meter {meter}")
    elif block["block_type"] == "figure":
        parts.append(block.get("caption_clean"))
    elif block["block_type"] == "table":
        parts.append(block.get("caption_clean"))
        parts.append(block.get("text"))
    return clean_space(" | ".join(str(p) for p in parts if p))


def path_exists(root: Path, maybe_path: str | None) -> bool:
    if not maybe_path:
        return False
    path = Path(maybe_path)
    if path.is_absolute():
        return path.exists()
    return (root / path).exists()


def make_label_index(blocks: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    index: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for block in blocks:
        search_text = " ".join(
            clean_space(str(block.get(field, "")))
            for field in ("label", "caption_clean", "text")
        )
        for match in LABEL_RE.finditer(search_text):
            label = clean_space(match.group(0))
            index[label].append(
                {
                    "doc_id": block.get("doc_id"),
                    "block_id": block["block_id"],
                    "global_block_id": block.get("global_block_id"),
                    "block_type": block["block_type"],
                    "pdf_page": block.get("pdf_page"),
                    "printed_page": block.get("printed_page"),
                    "caption_clean": block.get("caption_clean"),
                }
            )
    return dict(sorted(index.items()))


def select_review_samples(score_meta_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rng = random.Random(42)
    by_focus_conf: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    unknown: list[dict[str, Any]] = []
    for row in score_meta_rows:
        key = (row["score_block_meta"]["pedagogical_focus"], row["score_block_meta"]["focus_confidence"])
        by_focus_conf[key].append(row)
        if key[0] == "unknown":
            unknown.append(row)

    selected: dict[str, dict[str, Any]] = {}
    for focus in ALL_FOCI:
        for confidence, limit in (("high", 10), ("medium", 5), ("low", 5)):
            pool = by_focus_conf.get((focus, confidence), [])
            rng.shuffle(pool)
            for row in pool[: min(limit, len(pool))]:
                selected[row["block_id"]] = row

    rng.shuffle(unknown)
    for row in unknown[: min(15, len(unknown))]:
        selected[row["block_id"]] = row

    pitch_pool = [
        row
        for row in score_meta_rows
        if row["score_block_meta"]["pedagogical_focus"] == "pitch_rhythm"
    ]
    rng.shuffle(pitch_pool)
    for row in pitch_pool[: min(20, len(pitch_pool))]:
        selected[row["block_id"]] = row

    samples = []
    for row in sorted(selected.values(), key=lambda r: (r["pdf_page"], r["block_id"])):
        samples.append(
            {
                "block_id": row["block_id"],
                "pdf_page": row["pdf_page"],
                "printed_page": row.get("printed_page"),
                "score_image": row.get("score_image"),
                "caption_clean": row.get("caption_clean"),
                "before_text": row.get("before_text"),
                "after_text": row.get("after_text"),
                "auto_focus": row["score_block_meta"]["pedagogical_focus"],
                "auto_confidence": row["score_block_meta"]["focus_confidence"],
                "auto_evidence": row["score_block_meta"]["focus_evidence"],
                "human_focus": None,
                "human_note": None,
                "reviewed_at": None,
            }
        )
    return samples


def pitch_only_candidate_reasons(row: dict[str, Any]) -> list[str]:
    meta = row["score_block_meta"]
    if meta.get("is_staff_image") is False:
        return []
    if meta.get("pedagogical_focus") not in {"pitch_rhythm", "rhythm_only"}:
        return []

    annotation_text = " ".join(a.get("text", "") for a in row.get("annotations", []) or [])
    context = normalize_query_text(
        " ".join(
            str(part or "")
            for part in (
                row.get("caption_clean"),
                row.get("before_text"),
                row.get("after_text"),
                annotation_text,
            )
        )
    )
    reasons: list[str] = []
    if re.search(
        r"\b(overtone series|twelve[- ]tone row|row forms?|pitch integers?|pitch class|prime form|normal form|serialism|cantus firmus|c\.f\.)\b",
        context,
    ):
        reasons.append("context:pitch_material_or_cantus_firmus")
    if (
        meta.get("note_token_count", 0) >= 3
        and meta.get("unique_pitch_count", 0) >= 4
        and meta.get("unique_note_duration_count", 99) <= 1
    ):
        reasons.append("abc_body:single_duration_with_pitch_variety")
    if meta.get("note_token_count", 0) == 0 and re.search(r"\b(overtone series|pitch class|twelve[- ]tone)\b", context):
        reasons.append("abc_missing:context_still_pitch_material")

    rhythm_negative_context = bool(
        re.search(
            r"\b(species|counterpoint|rhythm|duration|durational|meter|beat|beats|suspensions?|syncopations?|sus\.|sync\.|cambiata|camb\.|passing tone|pt\.?|son clave|3\+3\+2|3-2)\b",
            context,
        )
    )
    if rhythm_negative_context:
        return []
    if "abc_missing:context_still_pitch_material" in reasons:
        return []
    if (
        "context:pitch_material_or_cantus_firmus" in reasons
        and "abc_body:single_duration_with_pitch_variety" in reasons
    ):
        return reasons
    return []


def select_pitch_only_candidates(score_meta_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    candidates = []
    for row in score_meta_rows:
        reasons = pitch_only_candidate_reasons(row)
        if not reasons:
            continue
        meta = row["score_block_meta"]
        candidates.append(
            {
                "block_id": row["block_id"],
                "pdf_page": row["pdf_page"],
                "printed_page": row.get("printed_page"),
                "score_image": row.get("score_image"),
                "caption_clean": row.get("caption_clean"),
                "before_text": row.get("before_text"),
                "after_text": row.get("after_text"),
                "current_focus": meta.get("pedagogical_focus"),
                "current_confidence": meta.get("focus_confidence"),
                "topic_domain": row.get("topic_domain"),
                "note_token_count": meta.get("note_token_count"),
                "unique_pitch_count": meta.get("unique_pitch_count"),
                "unique_note_duration_count": meta.get("unique_note_duration_count"),
                "candidate_reasons": reasons,
                "human_pitch_only": None,
                "human_note": None,
                "reviewed_at": None,
            }
        )
    return sorted(candidates, key=lambda r: (r["pdf_page"], r["block_id"]))


def build_outputs(dataset_path: Path, output_dir: Path, doc_id: str | None = None) -> dict[str, Any]:
    doc_id = doc_id or infer_doc_id(dataset_path)
    root = dataset_path.parent.parent
    pages = read_json(dataset_path)
    blocks, printed_pages = build_ordered_blocks(pages)

    for block in blocks:
        block["doc_id"] = doc_id
        block["global_block_id"] = make_global_block_id(doc_id, block["block_id"])
        block["prev_global_block_id"] = make_global_block_id(doc_id, block.get("prev_block_id"))
        block["next_global_block_id"] = make_global_block_id(doc_id, block.get("next_block_id"))

    for i, block in enumerate(blocks):
        if block["block_type"] == "score":
            block["before_text"] = nearest_text(blocks, i, -1)
            block["after_text"] = nearest_text(blocks, i, 1)

    score_meta_rows: list[dict[str, Any]] = []
    chunks: list[dict[str, Any]] = []
    abc_hash_groups: dict[str, list[str]] = defaultdict(list)

    for block in blocks:
        meta = None
        topic_domain = topic_domain_for_chapter(block.get("chapter"))
        if block.get("section_type") == "answers":
            topic_domain = topic_domain_for_context(
                block.get("before_text"),
                block.get("after_text"),
                block.get("caption_clean"),
            ) or topic_domain
        if block["block_type"] == "score":
            payload = block["payload"]
            meta = score_focus(
                payload,
                block.get("before_text", ""),
                block.get("after_text", ""),
                block.get("section_type", "body"),
            )
            meta["topic_domain"] = topic_domain
            if meta["abc_hash"]:
                abc_hash_groups[meta["abc_hash"]].append(block["block_id"])
            score_meta_rows.append(
                {
                    "doc_id": doc_id,
                    "block_id": block["block_id"],
                    "global_block_id": block["global_block_id"],
                    "pdf_page": block["pdf_page"],
                    "printed_page": block.get("printed_page"),
                    "chapter": block.get("chapter"),
                    "section": block.get("section"),
                    "subsection": block.get("subsection"),
                    "topic_domain": topic_domain,
                    "section_type": block.get("section_type"),
                    "label": block.get("label"),
                    "caption_clean": block.get("caption_clean"),
                    "caption_overflow": block.get("caption_overflow"),
                    "before_text": block.get("before_text"),
                    "after_text": block.get("after_text"),
                    "score_image": payload.get("score_image") or payload.get("image"),
                    "abc": payload.get("abc"),
                    "abc_source": payload.get("abc_source"),
                    "annotations": payload.get("annotations", []),
                    "score_block_meta": meta,
                }
            )
        retrieval_text = build_retrieval_text(block, meta)
        chunks.append(
            {
                "chunk_id": f"chunk_{len(chunks):06d}",
                "doc_id": doc_id,
                "block_id": block["block_id"],
                "global_block_id": block["global_block_id"],
                "block_type": block["block_type"],
                "pdf_page": block.get("pdf_page"),
                "printed_page": block.get("printed_page"),
                "chapter": block.get("chapter"),
                "section": block.get("section"),
                "subsection": block.get("subsection"),
                "topic_domain": topic_domain,
                "section_type": block.get("section_type"),
                "label": block.get("label"),
                "caption_clean": block.get("caption_clean"),
                "retrieval_text": retrieval_text,
                "retrieval_text_normalized": normalize_query_text(retrieval_text),
                "payload_ref": {
                    "doc_id": doc_id,
                    "score_image": block.get("payload", {}).get("score_image") if block["block_type"] == "score" else None,
                    "figure_image": block.get("payload", {}).get("image") if block["block_type"] == "figure" else None,
                    "abc_hash": meta.get("abc_hash") if meta else None,
                },
            }
        )

    dup_map: dict[str, str] = {}
    dup_counter = 0
    for abc_hash, block_ids in sorted(abc_hash_groups.items()):
        if len(block_ids) < 2:
            continue
        dup_id = f"dup_{dup_counter:04d}"
        dup_counter += 1
        for block_id in block_ids:
            dup_map[block_id] = dup_id
    for row in score_meta_rows:
        row["score_block_meta"]["dup_group_id"] = dup_map.get(row["block_id"])

    label_index = make_label_index(blocks)

    focus_distribution = Counter(row["score_block_meta"]["pedagogical_focus"] for row in score_meta_rows)
    confidence_distribution = Counter(row["score_block_meta"]["focus_confidence"] for row in score_meta_rows)
    topic_domain_distribution = Counter(
        row.get("topic_domain") or "none" for row in score_meta_rows
    )
    focus_x_confidence: dict[str, dict[str, int]] = {
        focus: dict(Counter(
            row["score_block_meta"]["focus_confidence"]
            for row in score_meta_rows
            if row["score_block_meta"]["pedagogical_focus"] == focus
        ))
        for focus in ALL_FOCI
    }
    evidence_usage = Counter(row["score_block_meta"]["evidence_source_kind"] for row in score_meta_rows)
    annotation_type_distribution = Counter(
        ann.get("type")
        for row in score_meta_rows
        for ann in (row.get("annotations") or [])
        if ann.get("type")
    )

    png_paths = []
    for row in score_meta_rows:
        if row.get("score_image"):
            png_paths.append(row["score_image"])
    for block in blocks:
        if block["block_type"] == "figure":
            image = block.get("payload", {}).get("image")
            if image:
                png_paths.append(image)
    png_existing = sum(1 for p in png_paths if path_exists(root, p))

    section_attached = sum(1 for block in blocks if block.get("chapter") or block.get("section"))
    pitch_only_candidates = select_pitch_only_candidates(score_meta_rows)

    stats = {
        "source_dataset": str(dataset_path),
        "doc_id": doc_id,
        "score_blocks": len(score_meta_rows),
        "blocks_total": len(blocks),
        "chunks_total": len(chunks),
        "block_type_distribution": dict(Counter(block["block_type"] for block in blocks)),
        "focus_distribution": dict(focus_distribution),
        "confidence_distribution": dict(confidence_distribution),
        "focus_x_confidence": focus_x_confidence,
        "topic_domain_distribution": dict(topic_domain_distribution),
        "evidence_source_usage": dict(evidence_usage),
        "annotation_type_distribution": dict(annotation_type_distribution),
        "needs_review_count": sum(
            1
            for row in score_meta_rows
            if row["score_block_meta"]["focus_confidence"] != "high"
            or row["score_block_meta"]["pedagogical_focus"] == "unknown"
            or row["score_block_meta"]["review_flag"]
        ),
        "caption_empty_count": sum(1 for row in score_meta_rows if not clean_space(row.get("caption_clean", ""))),
        "caption_overflow_count": sum(1 for row in score_meta_rows if row.get("caption_overflow")),
        "rhythm_not_relevant_count": sum(
            1
            for row in score_meta_rows
            if row["score_block_meta"].get("rhythm_is_pedagogically_relevant") is False
        ),
        "printed_page_coverage": {
            "pages_total": len(printed_pages),
            "pages_with_printed_page": sum(1 for value in printed_pages.values() if value),
        },
        "section_coverage": {
            "blocks_total": len(blocks),
            "blocks_with_chapter_or_section": section_attached,
            "unattached_ratio": round(1 - (section_attached / len(blocks)), 4) if blocks else 0,
        },
        "path_existence": {
            "referenced_png_paths": len(png_paths),
            "existing_png_paths": png_existing,
            "missing_png_paths": len(png_paths) - png_existing,
        },
        "duplicate_abc_groups": dup_counter,
        "duplicate_abc_blocks": len(dup_map),
        "pitch_only_candidate_count": len(pitch_only_candidates),
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    blocks_for_jsonl = []
    for block in blocks:
        slim = {k: v for k, v in block.items() if k != "payload"}
        if block["block_type"] in {"score", "figure", "table"}:
            payload = block.get("payload", {})
            slim["payload"] = {
                "image": payload.get("image"),
                "score_image": payload.get("score_image"),
                "abc": payload.get("abc"),
                "abc_source": payload.get("abc_source"),
                "annotations": payload.get("annotations"),
                "caption": payload.get("caption"),
            }
        blocks_for_jsonl.append(slim)

    review_samples = select_review_samples(score_meta_rows)
    write_jsonl(output_dir / "rag_blocks.jsonl", blocks_for_jsonl)
    write_jsonl(output_dir / "rag_chunks.jsonl", chunks)
    write_jsonl(output_dir / "score_block_meta.jsonl", score_meta_rows)
    write_json(output_dir / "label_index.json", label_index)
    write_json(output_dir / "rag_stats.json", stats)
    write_jsonl(output_dir / "review_samples.jsonl", review_samples)
    write_jsonl(output_dir / "pitch_only_candidates.jsonl", pitch_only_candidates)
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset",
        default="02paper_preprocessed.abc/dataset.json",
        help="Path to preprocessed dataset.json",
    )
    parser.add_argument(
        "--output-dir",
        default="02paper_preprocessed.abc/rag",
        help="Directory for RAG metadata outputs",
    )
    parser.add_argument(
        "--doc-id",
        default=None,
        help="Stable document id for multi-document RAG, e.g. 02paper",
    )
    args = parser.parse_args()
    stats = build_outputs(Path(args.dataset), Path(args.output_dir), doc_id=args.doc_id)
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
