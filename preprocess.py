import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import zipfile
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

import cv2
import pymupdf
import pdfplumber
from PIL import Image
from tqdm import tqdm

from music21 import (
    converter,
    note,
    chord,
    meter,
    key,
    tempo,
    stream,
    clef,
)


# ============================================================
# 0. CONFIG
# ============================================================

PDF_PATH = Path("input.pdf")
OUTPUT_DIR = Path("input_preprocessed.abc")

DPI = 300

# ------------------------------------------------------------
# 테스트 범위
# ------------------------------------------------------------

START_PAGE = 1
END_PAGE = None

# 전체 실행 시:
# START_PAGE = 1
# END_PAGE = None


# ------------------------------------------------------------
# Audiveris
# ------------------------------------------------------------

AUDIVERIS_PATH = (
    "/Applications/Audiveris.app/"
    "Contents/MacOS/Audiveris"
)


# ============================================================
# 1. SCORE 설정
# ============================================================

MIN_STAFF_WIDTH_RATIO = 0.16
STAFF_SPACING_TOLERANCE = 0.45

STAFF_VERTICAL_PADDING_MULTIPLIER = 5.5
STAFF_HORIZONTAL_PADDING = 45

SYSTEM_VERTICAL_GAP = 110

# 두 staff 사이에 이 정도 텍스트가 있으면
# 서로 다른 악보로 판단
TEXT_BETWEEN_STAFF_MIN_CHARS = 8

SCORE_CAPTION_MAX_GAP = 70
SCORE_CAPTION_EXTENDED_MAX_GAP = 180
SCORE_CAPTION_MIN_OVERLAP_RATIO = 0.15
SCORE_CAPTION_MAX_HORIZONTAL_GAP = 90
COPY_SCORE_CAPTION_TEXT = True

MUSIC_GLYPH_SCORE_PADDING_X = 28
MUSIC_GLYPH_SCORE_PADDING_Y = 18
MUSIC_GLYPH_SCORE_MERGE_MARGIN = 120

SHORT_SCORE_FALLBACK_SOURCE = "source_caption_explicit_middle_c"
ABC_CONVERSION_SOURCE = None

SCORE_SPLIT_MIN_WIDTH = 80
SCORE_SPLIT_MIN_GAP = 70
SCORE_SPLIT_MERGE_GAP = 35
SCORE_SPLIT_PADDING_X = 24

OMR_NORMALIZED_PADDING = 180
OMR_NORMALIZED_MIN_HEIGHT = 900


# ------------------------------------------------------------
# OMR 실패 시 crop 확장 후 재시도
# ------------------------------------------------------------

OMR_RETRY_HORIZONTAL_PADDING = 40
OMR_RETRY_VERTICAL_PADDING = 70


# ============================================================
# 2. TABLE 설정
# ============================================================

MIN_TABLE_ROWS = 2
MIN_TABLE_COLS = 2
MAX_TABLE_COLUMNS = 8

MIN_MEANINGFUL_CELL_RATIO = 0.35
MIN_AVG_CELL_TEXT_LENGTH = 1.5

MAX_TABLE_PAGE_RATIO = 0.25
TABLE_SCORE_OVERLAP_THRESHOLD = 0.10

# 최소 두 개의 실제 column이 사용되어야 함
MIN_ACTIVE_COLUMNS = 2
MIN_NONEMPTY_PER_ACTIVE_COLUMN = 2


# ============================================================
# 3. DIAGRAM 설정
# ============================================================

VISUAL_MERGE_MARGIN = 14

MIN_DIAGRAM_WIDTH = 50
MIN_DIAGRAM_HEIGHT = 30

MAX_DIAGRAM_PAGE_RATIO = 0.65

# caption에서 위쪽으로 얼마나 그림을 찾을지
FIGURE_LOOKUP_HEIGHT = 380

# caption 자체에 키워드가 없어도
# 이전 본문에서 diagram 문맥 검색
FIGURE_CONTEXT_LOOKBACK = 500

FIGURE_CONTEXT_LOOKAHEAD = 130


DIAGRAM_KEYWORDS = (
    "circle",
    "circle of fifths",
    "keyboard",
    "piano keyboard",
    "diagram",
    "graph",
    "flowchart",
    "rotation",
    "rotating",
    "no static image provided",
    "@preview attribute",
    "video",
    "qr",
)

FIGURE_CONTEXT_TRIGGERS = (
    "example below",
    "keyboard in the example below",
    "following website",
    "smaller range at the following website",
    "diagram below",
    "figure below",
)


# ============================================================
# 4. OUTPUT DIR
# ============================================================

PAGE_DIR = OUTPUT_DIR / "pages"
TEXT_DIR = OUTPUT_DIR / "text"

SCORE_DIR = OUTPUT_DIR / "scores"
OMR_INPUT_DIR = OUTPUT_DIR / "omr_inputs"
OMR_DIR = OUTPUT_DIR / "omr"
ABC_DIR = OUTPUT_DIR / "abc"

TABLE_DIR = OUTPUT_DIR / "tables"
DIAGRAM_DIR = OUTPUT_DIR / "diagrams"

META_DIR = OUTPUT_DIR / "metadata"
DEBUG_DIR = OUTPUT_DIR / "debug"


for directory in [
    OUTPUT_DIR,
    PAGE_DIR,
    TEXT_DIR,
    SCORE_DIR,
    OMR_INPUT_DIR,
    OMR_DIR,
    ABC_DIR,
    TABLE_DIR,
    DIAGRAM_DIR,
    META_DIR,
    DEBUG_DIR,
]:
    directory.mkdir(
        parents=True,
        exist_ok=True
    )


OUTPUT_SUBDIRS = [
    PAGE_DIR,
    TEXT_DIR,
    SCORE_DIR,
    OMR_INPUT_DIR,
    OMR_DIR,
    ABC_DIR,
    TABLE_DIR,
    DIAGRAM_DIR,
    META_DIR,
    DEBUG_DIR,
]

OUTPUT_FILES = [
    OUTPUT_DIR / "02paper_full_preprocessed.md",
    OUTPUT_DIR / "dataset.json",
    OUTPUT_DIR / "dataset.jsonl",
    OUTPUT_DIR / "special_tokens.json",
]


def configure_paths(
    pdf_path=None,
    output_dir=None
):

    global PDF_PATH
    global OUTPUT_DIR
    global PAGE_DIR
    global TEXT_DIR
    global SCORE_DIR
    global OMR_INPUT_DIR
    global OMR_DIR
    global ABC_DIR
    global TABLE_DIR
    global DIAGRAM_DIR
    global META_DIR
    global DEBUG_DIR
    global OUTPUT_SUBDIRS
    global OUTPUT_FILES

    if pdf_path is not None:
        PDF_PATH = Path(
            pdf_path
        )

    if output_dir is not None:
        OUTPUT_DIR = Path(
            output_dir
        )

    PAGE_DIR = OUTPUT_DIR / "pages"
    TEXT_DIR = OUTPUT_DIR / "text"

    SCORE_DIR = OUTPUT_DIR / "scores"
    OMR_INPUT_DIR = OUTPUT_DIR / "omr_inputs"
    OMR_DIR = OUTPUT_DIR / "omr"
    ABC_DIR = OUTPUT_DIR / "abc"

    TABLE_DIR = OUTPUT_DIR / "tables"
    DIAGRAM_DIR = OUTPUT_DIR / "diagrams"

    META_DIR = OUTPUT_DIR / "metadata"
    DEBUG_DIR = OUTPUT_DIR / "debug"

    OUTPUT_SUBDIRS = [
        PAGE_DIR,
        TEXT_DIR,
        SCORE_DIR,
        OMR_INPUT_DIR,
        OMR_DIR,
        ABC_DIR,
        TABLE_DIR,
        DIAGRAM_DIR,
        META_DIR,
        DEBUG_DIR,
    ]

    OUTPUT_FILES = [
        OUTPUT_DIR /
        f"{PDF_PATH.stem}_full_preprocessed.md",
        OUTPUT_DIR / "dataset.json",
        OUTPUT_DIR / "dataset.jsonl",
        OUTPUT_DIR / "special_tokens.json",
    ]

    for directory in [
        OUTPUT_DIR,
        *OUTPUT_SUBDIRS,
    ]:
        directory.mkdir(
            parents=True,
            exist_ok=True
        )


def reset_output_dir():

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    for directory in OUTPUT_SUBDIRS:

        if directory.exists():
            shutil.rmtree(
                directory
            )

        directory.mkdir(
            parents=True,
            exist_ok=True
        )

    for file_path in OUTPUT_FILES:

        if file_path.exists():
            file_path.unlink()


def parse_page_numbers(page_spec):

    if page_spec is None:
        return None

    page_spec = page_spec.strip()

    if not page_spec:
        return None

    pages = []

    for part in page_spec.split(","):

        part = part.strip()

        if not part:
            continue

        if "-" in part:

            start_text, end_text = part.split(
                "-",
                1
            )

            start_page = int(
                start_text.strip()
            )

            end_page = int(
                end_text.strip()
            )

            if end_page < start_page:
                raise ValueError(
                    f"Invalid page range: {part}"
                )

            pages.extend(
                range(
                    start_page,
                    end_page + 1
                )
            )

        else:

            pages.append(
                int(
                    part
                )
            )

    seen = set()
    unique_pages = []

    for page in pages:

        if page in seen:
            continue

        seen.add(
            page
        )

        unique_pages.append(
            page
        )

    return unique_pages


SPECIAL_TOKENS = [
    "<DOC>",
    "</DOC>",
    "<PAGE>",
    "</PAGE>",
    "<TITLE>",
    "</TITLE>",
    "<TEXT>",
    "</TEXT>",
    "<FIGURE_BLOCK>",
    "</FIGURE_BLOCK>",
    "<FIGURE>",
    "</FIGURE>",
    "<CAPTION>",
    "</CAPTION>",
    "<TABLE>",
    "</TABLE>",
    "<FORMULA>",
    "</FORMULA>",
    "<SCORE_BLOCK>",
    "</SCORE_BLOCK>",
    "<SCORE_IMAGE>",
    "</SCORE_IMAGE>",
    "<SCORE>",
    "</SCORE>",
    "<SCORE_SOURCE>",
    "</SCORE_SOURCE>",
    "<SCORE_REVIEW>",
    "</SCORE_REVIEW>",
    "<EMBEDDED_TEXT>",
    "</EMBEDDED_TEXT>",
    "<SCORE_ANNOTATIONS>",
    "</SCORE_ANNOTATIONS>",
    "<ANNOTATION>",
    "</ANNOTATION>",
]


# ============================================================
# 5. BASIC UTIL
# ============================================================

def save_json(data, path):

    with open(
        path,
        "w",
        encoding="utf-8"
    ) as f:

        json.dump(
            data,
            f,
            ensure_ascii=False,
            indent=2
        )


def clamp(value, low, high):

    return max(
        low,
        min(value, high)
    )


def clean_number(value):

    value = float(value)

    if value.is_integer():
        return str(int(value))

    return str(
        round(value, 4)
    )


# ============================================================
# 6. BBOX UTIL
# ============================================================

def bbox_area(box):

    x0, y0, x1, y1 = box

    return (
        max(0, x1 - x0)
        *
        max(0, y1 - y0)
    )


def bbox_intersection(a, b):

    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b

    x0 = max(ax0, bx0)
    y0 = max(ay0, by0)

    x1 = min(ax1, bx1)
    y1 = min(ay1, by1)

    if (
        x1 <= x0
        or
        y1 <= y0
    ):
        return 0.0

    return (
        (x1 - x0)
        *
        (y1 - y0)
    )


def bbox_overlap_ratio(box, other):

    area = bbox_area(box)

    if area <= 0:
        return 0.0

    return (
        bbox_intersection(
            box,
            other
        )
        /
        area
    )


def bbox_vertical_overlap_ratio(box, other):

    y0 = max(
        box[1],
        other[1]
    )

    y1 = min(
        box[3],
        other[3]
    )

    overlap = max(
        0,
        y1 - y0
    )

    height = max(
        1,
        box[3] - box[1]
    )

    return (
        overlap
        /
        height
    )


def overlaps_any(
    box,
    regions,
    threshold
):

    for region in regions:

        if (
            bbox_overlap_ratio(
                box,
                region
            )
            >= threshold
        ):
            return True

    return False


def union_boxes(a, b):

    return [
        min(a[0], b[0]),
        min(a[1], b[1]),
        max(a[2], b[2]),
        max(a[3], b[3]),
    ]


# ============================================================
# 7. PAGE RENDER
# ============================================================

def render_page(
    page,
    page_number
):

    scale = DPI / 72.0

    matrix = pymupdf.Matrix(
        scale,
        scale
    )

    pix = page.get_pixmap(
        matrix=matrix,
        alpha=False
    )

    path = (
        PAGE_DIR /
        f"page_{page_number:04d}.png"
    )

    pix.save(
        str(path)
    )

    return path


# ============================================================
# 8. COORDINATE CONVERSION
# ============================================================

def pixel_bbox_to_pdf(
    page,
    image_path,
    bbox
):

    image = Image.open(
        image_path
    )

    image_w, image_h = image.size

    pdf_w = float(
        page.rect.width
    )

    pdf_h = float(
        page.rect.height
    )

    sx = pdf_w / image_w
    sy = pdf_h / image_h

    x0, y0, x1, y1 = bbox

    return [
        float(x0 * sx),
        float(y0 * sy),
        float(x1 * sx),
        float(y1 * sy),
    ]


def pdf_bbox_to_pixel(
    page,
    image_path,
    bbox
):

    image = Image.open(
        image_path
    )

    image_w, image_h = image.size

    pdf_w = float(
        page.rect.width
    )

    pdf_h = float(
        page.rect.height
    )

    sx = image_w / pdf_w
    sy = image_h / pdf_h

    x0, y0, x1, y1 = bbox

    return [
        int(x0 * sx),
        int(y0 * sy),
        int(x1 * sx),
        int(y1 * sy),
    ]


# ============================================================
# 9. CROP
# ============================================================

def crop_pixel_bbox(
    image_path,
    bbox,
    output_path
):

    image = (
        Image.open(
            image_path
        )
        .convert("RGB")
    )

    width, height = image.size

    x0, y0, x1, y1 = bbox

    x0 = int(
        clamp(
            x0,
            0,
            width
        )
    )

    y0 = int(
        clamp(
            y0,
            0,
            height
        )
    )

    x1 = int(
        clamp(
            x1,
            0,
            width
        )
    )

    y1 = int(
        clamp(
            y1,
            0,
            height
        )
    )

    if (
        x1 <= x0
        or
        y1 <= y0
    ):
        return None

    crop = image.crop(
        (
            x0,
            y0,
            x1,
            y1
        )
    )

    crop.save(
        output_path
    )

    return output_path


def crop_pdf_bbox(
    page,
    image_path,
    pdf_bbox,
    output_path,
    padding=15
):

    x0, y0, x1, y1 = (
        pdf_bbox_to_pixel(
            page,
            image_path,
            pdf_bbox
        )
    )

    return crop_pixel_bbox(
        image_path,
        [
            x0 - padding,
            y0 - padding,
            x1 + padding,
            y1 + padding,
        ],
        output_path
    )


# ============================================================
# 10. TEXT NORMALIZATION
# ============================================================

def normalize_text(text):

    text = text.strip()

    ligatures = {
        "ﬁ": "fi",
        "ﬂ": "fl",
        "ﬀ": "ff",
        "ﬃ": "ffi",
        "ﬄ": "ffl",
    }

    for source, target in ligatures.items():

        text = text.replace(
            source,
            target
        )

    # line-break hyphen 복원
    text = re.sub(
        r"([A-Za-z])-\n([A-Za-z])",
        r"\1\2",
        text
    )

    # 줄바꿈 → 공백
    text = re.sub(
        r"(?<!\n)\n(?!\n)",
        " ",
        text
    )

    text = re.sub(
        r"\s+",
        " ",
        text
    )

    # PDF text extraction sometimes drops spaces around inline music labels.
    text = re.sub(
        r"\bnote([A-G])\b",
        r"note \1",
        text
    )

    text = re.sub(
        r"\bstaff(and|is|with|that|in|above|below)\b",
        r"staff \1",
        text
    )

    return text.strip()


# ============================================================
# 11. RAW TEXT BLOCKS
# ============================================================

def extract_raw_text_blocks(page):

    results = []

    blocks = page.get_text(
        "blocks"
    )

    for block in blocks:

        if len(block) < 5:
            continue

        x0, y0, x1, y1 = block[:4]

        text = normalize_text(
            block[4]
        )

        if not text:
            continue

        results.append({

            "bbox_pdf": [
                float(x0),
                float(y0),
                float(x1),
                float(y1),
            ],

            "text":
                text,
        })

    return results


# ============================================================
# 12. MUSIC TEXT NOISE
# ============================================================

def looks_like_music_noise(text):

    if not text:
        return True

    stripped = text.strip()

    known_noise = {
        "œ",
        "& œ",
        "? œ",
        "&",
        "?",
        "& bbb",
        "bbb",
        "w",
        "bw",
        "#w",
        "b w",
        "? w",
        "& w",
    }

    if stripped in known_noise:
        return True

    music_symbols = (
        "œ♭♯♮𝄞𝄢∑˙𝅘𝅥𝅘𝅥𝅮𝅗𝅥"
    )

    symbol_count = sum(
        stripped.count(c)
        for c in music_symbols
    )

    alpha_count = sum(
        c.isalpha()
        for c in stripped
    )

    if (
        symbol_count >= 1
        and
        alpha_count < 8
    ):
        return True

    if (
        stripped.startswith("&")
        and
        len(stripped) <= 18
    ):
        return True

    if (
        stripped.startswith("?")
        and
        len(stripped) <= 18
    ):
        return True

    return False


# ============================================================
# 13. PAGE NUMBER NOISE
# ============================================================

def is_page_number_noise(
    text,
    bbox,
    page
):

    stripped = text.strip()
    page_height = float(
        page.rect.height
    )

    if (
        bbox[1]
        <
        page_height * 0.08
        and
        re.match(
            r"^CHAPTER\s+\d+\.\s+.+\s*\d+$",
            stripped,
            re.IGNORECASE
        )
    ):
        return True

    if not stripped.isdigit():
        return False

    if len(stripped) > 3:
        return False

    # 페이지 아래쪽 18%
    if (
        bbox[1]
        >
        page_height * 0.82
    ):
        return True

    return False


# ============================================================
# 14. STAFF LINE DETECTION
# ============================================================

def detect_horizontal_lines(
    page_image_path
):

    gray = cv2.imread(
        str(page_image_path),
        cv2.IMREAD_GRAYSCALE
    )

    if gray is None:
        return []

    binary = cv2.threshold(
        gray,
        0,
        255,
        (
            cv2.THRESH_BINARY_INV
            +
            cv2.THRESH_OTSU
        )
    )[1]

    height, width = binary.shape

    kernel_width = max(
        40,
        int(
            width
            *
            MIN_STAFF_WIDTH_RATIO
        )
    )

    kernel = (
        cv2.getStructuringElement(
            cv2.MORPH_RECT,
            (
                kernel_width,
                1
            )
        )
    )

    horizontal = (
        cv2.morphologyEx(
            binary,
            cv2.MORPH_OPEN,
            kernel
        )
    )

    contours, _ = (
        cv2.findContours(
            horizontal,
            cv2.RETR_EXTERNAL,
            cv2.CHAIN_APPROX_SIMPLE
        )
    )

    results = []

    for contour in contours:

        x, y, w, h = (
            cv2.boundingRect(
                contour
            )
        )

        if (
            w
            <
            width
            *
            MIN_STAFF_WIDTH_RATIO
        ):
            continue

        if h > 10:
            continue

        results.append({

            "x0":
                int(x),

            "x1":
                int(x + w),

            "y":
                int(y + h / 2),

            "width":
                int(w),
        })

    results.sort(
        key=lambda item:
        item["y"]
    )

    return results


# ============================================================
# 15. STAFF GROUP
# ============================================================

def find_staff_groups(
    horizontal_lines
):

    if len(horizontal_lines) < 5:
        return []

    groups = []

    for i in range(
        len(horizontal_lines) - 4
    ):

        candidate = (
            horizontal_lines[
                i:i + 5
            ]
        )

        ys = [
            item["y"]
            for item in candidate
        ]

        diffs = [
            ys[j + 1]
            -
            ys[j]
            for j in range(4)
        ]

        mean_spacing = (
            sum(diffs) / 4.0
        )

        if mean_spacing < 2:
            continue

        tolerance = max(
            2.5,
            mean_spacing
            *
            STAFF_SPACING_TOLERANCE
        )

        if not all(
            abs(
                diff
                -
                mean_spacing
            )
            <= tolerance
            for diff in diffs
        ):
            continue

        left = max(
            item["x0"]
            for item in candidate
        )

        right = min(
            item["x1"]
            for item in candidate
        )

        if right <= left:
            continue

        groups.append({

            "spacing":
                mean_spacing,

            "x0":
                min(
                    item["x0"]
                    for item in candidate
                ),

            "x1":
                max(
                    item["x1"]
                    for item in candidate
                ),

            "y0":
                ys[0],

            "y1":
                ys[-1],
        })

    # 중복 staff 제거
    unique = []

    for group in groups:

        duplicate = False

        for existing in unique:

            if (
                abs(
                    group["y0"]
                    -
                    existing["y0"]
                )
                <
                group["spacing"]
            ):
                duplicate = True
                break

        if not duplicate:
            unique.append(group)

    return unique


# ============================================================
# 16. RAW SCORE REGIONS
# ============================================================

def build_raw_score_regions(
    page_image_path
):

    image = Image.open(
        page_image_path
    )

    image_w, image_h = image.size

    lines = detect_horizontal_lines(
        page_image_path
    )

    staffs = find_staff_groups(
        lines
    )

    regions = []

    for staff in staffs:

        spacing = staff["spacing"]

        vertical_padding = int(
            spacing
            *
            STAFF_VERTICAL_PADDING_MULTIPLIER
        )

        regions.append([

            clamp(
                staff["x0"]
                -
                STAFF_HORIZONTAL_PADDING,
                0,
                image_w
            ),

            clamp(
                staff["y0"]
                -
                vertical_padding,
                0,
                image_h
            ),

            clamp(
                staff["x1"]
                +
                STAFF_HORIZONTAL_PADDING,
                0,
                image_w
            ),

            clamp(
                staff["y1"]
                +
                vertical_padding,
                0,
                image_h
            ),
        ])

    return regions


# ============================================================
# 17. TEXT BETWEEN STAFFS
# ============================================================

def get_text_between_boxes(
    upper_pdf_box,
    lower_pdf_box,
    text_blocks
):

    y_top = upper_pdf_box[3]
    y_bottom = lower_pdf_box[1]

    if y_bottom <= y_top:
        return ""

    pieces = []

    for block in text_blocks:

        _, by0, _, by1 = (
            block["bbox_pdf"]
        )

        if (
            by0 >= y_top
            and
            by1 <= y_bottom
        ):

            text = (
                block["text"]
                .strip()
            )

            if text:
                pieces.append(text)

    return " ".join(pieces)


def is_score_separator_text(text):

    compact_text = re.sub(
        r"\s+",
        " ",
        text.strip()
    )

    lower_text = compact_text.lower()

    if (
        "time signature" in lower_text
        and
        "meter" in lower_text
    ):
        return True

    if re.match(
        r"^[a-z]\.\s+time signature\b",
        lower_text
    ):
        return True

    return False


def is_score_source_label_text(text):

    compact_text = re.sub(
        r"\s+",
        " ",
        text.strip()
    )

    if not compact_text:
        return False

    lower_text = compact_text.lower()

    source_markers = (
        "op.",
        "mm.",
        "m.",
        "no.",
        "k.",
        "bwv",
        "hwv",
        "rv ",
    )

    if any(
        marker in lower_text
        for marker in source_markers
    ):
        return True

    return False


def has_separator_between_score_regions(
    upper_pdf_box,
    lower_pdf_box,
    text_blocks,
    tolerance=12
):

    y_top = upper_pdf_box[3]
    y_bottom = lower_pdf_box[1]

    if y_bottom <= y_top:
        return False

    for block in text_blocks:

        text = block.get(
            "text",
            ""
        )

        if not is_score_separator_text(
            text
        ):
            continue

        bx0, by0, bx1, by1 = (
            block["bbox_pdf"]
        )

        block_center_y = (
            by0
            +
            by1
        ) / 2

        if (
            block_center_y
            <
            y_top - tolerance
            or
            block_center_y
            >
            y_bottom + tolerance
        ):
            continue

        overlap_width = max(
            0,
            min(
                upper_pdf_box[2],
                lower_pdf_box[2],
                bx1
            )
            -
            max(
                upper_pdf_box[0],
                lower_pdf_box[0],
                bx0
            )
        )

        if overlap_width <= 0:
            continue

        return True

    return False


def has_caption_between_score_regions(
    upper_pdf_box,
    lower_pdf_box,
    text_blocks
):

    upper_y0, upper_y1 = (
        upper_pdf_box[1],
        upper_pdf_box[3],
    )

    lower_y0 = lower_pdf_box[1]
    upper_height = upper_y1 - upper_y0

    if upper_height <= 0:
        return False

    for block in text_blocks:

        text = block.get(
            "text",
            ""
        )

        if not looks_like_caption(text):
            continue

        _, by0, _, by1 = (
            block["bbox_pdf"]
        )

        if by0 < upper_y0 + upper_height * 0.55:
            continue

        if by1 > lower_y0:
            continue

        return True

    return False


# ============================================================
# 18. SCORE MERGE
# ============================================================

def merge_score_regions(
    page,
    page_image_path,
    raw_regions,
    raw_text_blocks
):

    if not raw_regions:
        return []

    raw_regions = sorted(
        raw_regions,
        key=lambda b:
        (
            b[1],
            b[0]
        )
    )

    merged = []

    i = 0

    while i < len(raw_regions):

        current = raw_regions[i]

        while (
            i + 1
            <
            len(raw_regions)
        ):

            other = (
                raw_regions[
                    i + 1
                ]
            )

            x_overlap = max(
                0,
                min(
                    current[2],
                    other[2]
                )
                -
                max(
                    current[0],
                    other[0]
                )
            )

            min_width = min(
                current[2]
                -
                current[0],

                other[2]
                -
                other[0]
            )

            x_ratio = (
                x_overlap / min_width
                if min_width > 0
                else 0
            )

            vertical_gap = max(
                0,
                other[1]
                -
                current[3]
            )

            if (
                x_ratio < 0.35
                or
                vertical_gap
                >
                SYSTEM_VERTICAL_GAP
            ):
                break

            current_pdf = (
                pixel_bbox_to_pdf(
                    page,
                    page_image_path,
                    current
                )
            )

            other_pdf = (
                pixel_bbox_to_pdf(
                    page,
                    page_image_path,
                    other
                )
            )

            if has_caption_between_score_regions(
                current_pdf,
                other_pdf,
                raw_text_blocks
            ):
                break

            if has_separator_between_score_regions(
                current_pdf,
                other_pdf,
                raw_text_blocks
            ):
                break

            between_text = (
                get_text_between_boxes(
                    current_pdf,
                    other_pdf,
                    raw_text_blocks
                )
            )

            normalized_between = (
                re.sub(
                    r"\s+",
                    "",
                    between_text
                )
            )

            if (
                len(normalized_between)
                >=
                TEXT_BETWEEN_STAFF_MIN_CHARS
            ):
                break

            current = union_boxes(
                current,
                other
            )

            i += 1

        merged.append(current)

        i += 1

    return merged


def is_music_glyph_score_block(text):

    stripped = text.strip()

    if not stripped:
        return False

    if looks_like_music_noise(
        stripped
    ):
        return True

    music_markers = (
        "œ",
        "𝄞",
        "𝄢",
        "♭",
        "♯",
        "♮",
        "&",
        "?",
    )

    marker_count = sum(
        stripped.count(marker)
        for marker
        in music_markers
    )

    alpha_count = sum(
        c.isalpha()
        for c
        in stripped
    )

    if (
        "œ" in stripped
        and
        marker_count >= 2
    ):
        return True

    return (
        marker_count > 0
        and
        alpha_count <= 8
    )


def pdf_boxes_close(
    a,
    b,
    margin=MUSIC_GLYPH_SCORE_MERGE_MARGIN
):

    horizontal_gap = max(
        0,
        max(a[0], b[0])
        -
        min(a[2], b[2])
    )

    vertical_overlap = max(
        0,
        min(a[3], b[3])
        -
        max(a[1], b[1])
    )

    min_height = min(
        a[3] - a[1],
        b[3] - b[1]
    )

    center_gap = abs(
        ((a[1] + a[3]) / 2)
        -
        ((b[1] + b[3]) / 2)
    )

    same_staff_band = (
        vertical_overlap
        >=
        min_height * 0.25
        or
        center_gap <= 35
    )

    return (
        horizontal_gap <= margin
        and
        same_staff_band
    )


def merge_pdf_boxes(
    boxes,
    margin=MUSIC_GLYPH_SCORE_MERGE_MARGIN
):

    boxes = [
        list(map(float, box))
        for box
        in boxes
    ]

    changed = True

    while changed:

        changed = False
        result = []

        while boxes:

            current = boxes.pop(0)
            i = 0

            while i < len(boxes):

                if pdf_boxes_close(
                    current,
                    boxes[i],
                    margin=margin
                ):

                    current = union_boxes(
                        current,
                        boxes.pop(i)
                    )
                    changed = True

                else:
                    i += 1

            result.append(current)

        boxes = result

    return boxes


def build_music_glyph_score_regions(
    page,
    page_image_path,
    raw_text_blocks
):

    pdf_regions = []

    page_width = float(
        page.rect.width
    )

    page_height = float(
        page.rect.height
    )

    for block in raw_text_blocks:

        text = block.get(
            "text",
            ""
        )

        if not is_music_glyph_score_block(
            text
        ):
            continue

        x0, y0, x1, y1 = (
            block["bbox_pdf"]
        )

        pdf_regions.append([
            clamp(
                x0 - MUSIC_GLYPH_SCORE_PADDING_X,
                0,
                page_width
            ),
            clamp(
                y0 - MUSIC_GLYPH_SCORE_PADDING_Y,
                0,
                page_height
            ),
            clamp(
                x1 + MUSIC_GLYPH_SCORE_PADDING_X,
                0,
                page_width
            ),
            clamp(
                y1 + MUSIC_GLYPH_SCORE_PADDING_Y,
                0,
                page_height
            ),
        ])

    merged_pdf_regions = merge_pdf_boxes(
        pdf_regions
    )

    return [
        pdf_bbox_to_pixel(
            page,
            page_image_path,
            box
        )
        for box
        in merged_pdf_regions
    ]


def trim_score_region_before_caption(
    page,
    page_image_path,
    pixel_bbox,
    raw_text_blocks,
    max_caption_overlap=35
):

    score_pdf = pixel_bbox_to_pdf(
        page,
        page_image_path,
        pixel_bbox
    )

    sx0, sy0, sx1, sy1 = score_pdf
    best_caption_y0 = None

    for block in raw_text_blocks:

        text = block.get(
            "text",
            ""
        )

        if not looks_like_caption(text):
            continue

        cx0, cy0, cx1, _ = (
            block["bbox_pdf"]
        )

        if cy0 < sy0:
            continue

        if cy0 > sy1 + max_caption_overlap:
            continue

        overlap_width = max(
            0,
            min(sx1, cx1)
            -
            max(sx0, cx0)
        )

        min_width = min(
            sx1 - sx0,
            cx1 - cx0
        )

        if min_width <= 0:
            continue

        if (
            overlap_width / min_width
            <
            0.20
        ):
            continue

        if (
            best_caption_y0 is None
            or
            cy0 < best_caption_y0
        ):
            best_caption_y0 = cy0

    if best_caption_y0 is None:
        return pixel_bbox

    trimmed_pdf = [
        sx0,
        sy0,
        sx1,
        max(
            sy0 + 10,
            best_caption_y0 - 4
        ),
    ]

    return pdf_bbox_to_pixel(
        page,
        page_image_path,
        trimmed_pdf
    )


def trim_score_region_after_preceding_text(
    page,
    page_image_path,
    pixel_bbox,
    raw_text_blocks
):

    score_pdf = pixel_bbox_to_pdf(
        page,
        page_image_path,
        pixel_bbox
    )

    sx0, sy0, sx1, sy1 = score_pdf
    score_height = sy1 - sy0

    if score_height <= 0:
        return pixel_bbox

    best_text_y1 = None

    for block in raw_text_blocks:

        text = block.get(
            "text",
            ""
        )

        if looks_like_caption(text):
            continue

        if is_music_glyph_score_block(text):
            continue

        if (
            not block_is_substantial_text(
                block
            )
            and
            not is_score_source_label_text(
                text
            )
        ):
            continue

        bx0, by0, bx1, by1 = (
            block["bbox_pdf"]
        )

        if (
            by1 <= sy0
            or
            by0 >= sy1
        ):
            continue

        # 악보 아래/중앙부의 설명 문장까지 잘라내지 않도록
        # score 후보의 윗부분에 들어온 본문만 제거한다.
        if (
            by1
            >
            sy0 + score_height * 0.18
        ):
            continue

        overlap_width = max(
            0,
            min(sx1, bx1)
            -
            max(sx0, bx0)
        )

        min_width = min(
            sx1 - sx0,
            bx1 - bx0
        )

        if min_width <= 0:
            continue

        if (
            overlap_width / min_width
            <
            0.20
        ):
            continue

        if (
            best_text_y1 is None
            or
            by1 > best_text_y1
        ):
            best_text_y1 = by1

    if best_text_y1 is None:
        return pixel_bbox

    trimmed_pdf = [
        sx0,
        min(
            sy1 - 10,
            best_text_y1 + 4
        ),
        sx1,
        sy1,
    ]

    return pdf_bbox_to_pixel(
        page,
        page_image_path,
        trimmed_pdf
    )


def merge_active_runs(
    runs,
    max_gap
):

    if not runs:
        return []

    merged = [
        list(runs[0])
    ]

    for start, end in runs[1:]:

        current = merged[-1]

        if start - current[1] <= max_gap:
            current[1] = end
        else:
            merged.append([
                start,
                end
            ])

    return merged


def split_score_region_on_vertical_gaps(
    page_image_path,
    pixel_bbox
):

    image = cv2.imread(
        str(page_image_path),
        cv2.IMREAD_GRAYSCALE
    )

    if image is None:
        return [
            pixel_bbox
        ]

    image_h, image_w = image.shape[:2]
    x0, y0, x1, y1 = [
        int(value)
        for value
        in pixel_bbox
    ]

    x0 = int(
        clamp(
            x0,
            0,
            image_w
        )
    )
    x1 = int(
        clamp(
            x1,
            0,
            image_w
        )
    )
    y0 = int(
        clamp(
            y0,
            0,
            image_h
        )
    )
    y1 = int(
        clamp(
            y1,
            0,
            image_h
        )
    )

    if (
        x1 <= x0
        or
        y1 <= y0
    ):
        return [
            pixel_bbox
        ]

    crop = image[
        y0:y1,
        x0:x1
    ]

    height, width = crop.shape[:2]

    if width < SCORE_SPLIT_MIN_WIDTH * 2:
        return [
            pixel_bbox
        ]

    dark = crop < 210

    column_ink = dark.sum(
        axis=0
    )

    min_column_ink = max(
        3,
        int(height * 0.015)
    )

    active = (
        column_ink
        >=
        min_column_ink
    )

    runs = []
    start = None

    for index, is_active in enumerate(
        active
    ):

        if is_active and start is None:
            start = index

        elif (
            not is_active
            and
            start is not None
        ):

            runs.append(
                (
                    start,
                    index
                )
            )
            start = None

    if start is not None:
        runs.append(
            (
                start,
                width
            )
        )

    runs = merge_active_runs(
        runs,
        SCORE_SPLIT_MERGE_GAP
    )

    runs = [
        run
        for run
        in runs
        if run[1] - run[0]
        >=
        SCORE_SPLIT_MIN_WIDTH
    ]

    if len(runs) <= 1:
        return [
            [
                x0,
                y0,
                x1,
                y1
            ]
        ]

    # 실제로 큰 공백으로 분리된 경우만 split한다.
    large_gap_found = any(
        runs[index + 1][0] - runs[index][1]
        >=
        SCORE_SPLIT_MIN_GAP
        for index
        in range(len(runs) - 1)
    )

    if not large_gap_found:
        return [
            [
                x0,
                y0,
                x1,
                y1
            ]
        ]

    split_boxes = []

    for start, end in runs:

        split_boxes.append([
            int(
                clamp(
                    x0
                    +
                    start
                    -
                    SCORE_SPLIT_PADDING_X,
                    0,
                    image_w
                )
            ),
            y0,
            int(
                clamp(
                    x0
                    +
                    end
                    +
                    SCORE_SPLIT_PADDING_X,
                    0,
                    image_w
                )
            ),
            y1,
        ])

    return split_boxes


def box_area(box):

    return max(
        0,
        box[2] - box[0]
    ) * max(
        0,
        box[3] - box[1]
    )


def score_boxes_should_merge(
    a,
    b
):

    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b

    horizontal_overlap = max(
        0,
        min(ax1, bx1)
        -
        max(ax0, bx0)
    )

    vertical_overlap = max(
        0,
        min(ay1, by1)
        -
        max(ay0, by0)
    )

    min_height = min(
        ay1 - ay0,
        by1 - by0
    )

    min_area = min(
        box_area(a),
        box_area(b)
    )

    if (
        min_height <= 0
        or
        min_area <= 0
    ):
        return False

    overlap_area = (
        horizontal_overlap
        *
        vertical_overlap
    )

    if (
        overlap_area / min_area
        >=
        0.25
    ):
        return True

    horizontal_gap = max(
        0,
        max(ax0, bx0)
        -
        min(ax1, bx1)
    )

    vertical_ratio = (
        vertical_overlap
        /
        min_height
    )

    return (
        horizontal_gap <= 55
        and
        vertical_ratio >= 0.35
    )


def merge_fragmented_score_regions(
    regions
):

    regions = [
        list(map(int, region))
        for region
        in regions
    ]

    changed = True

    while changed:

        changed = False
        merged = []

        while regions:

            current = regions.pop(0)
            index = 0

            while index < len(regions):

                if score_boxes_should_merge(
                    current,
                    regions[index]
                ):

                    current = union_boxes(
                        current,
                        regions.pop(index)
                    )
                    changed = True

                else:
                    index += 1

            merged.append(current)

        regions = merged

    regions.sort(
        key=lambda box:
        (
            box[1],
            box[0]
        )
    )

    return regions


# ============================================================
# 19. SCORE DEBUG
# ============================================================

def save_score_debug_image(
    page_image_path,
    regions,
    page_number
):

    image = cv2.imread(
        str(page_image_path)
    )

    if image is None:
        return

    for index, box in enumerate(
        regions
    ):

        x0, y0, x1, y1 = map(
            int,
            box
        )

        cv2.rectangle(
            image,
            (x0, y0),
            (x1, y1),
            (0, 0, 255),
            3
        )

        cv2.putText(
            image,
            f"SCORE {index}",
            (
                x0,
                max(
                    20,
                    y0 - 5
                )
            ),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0, 0, 255),
            2
        )

    path = (
        DEBUG_DIR /
        f"page_{page_number:04d}_scores.png"
    )

    cv2.imwrite(
        str(path),
        image
    )


def prepare_normalized_omr_image(
    input_path,
    output_path
):

    image = (
        Image.open(
            input_path
        )
        .convert("RGB")
    )

    width, height = image.size

    scale = 1.0

    if height < OMR_NORMALIZED_MIN_HEIGHT:
        scale = (
            OMR_NORMALIZED_MIN_HEIGHT
            /
            max(
                1,
                height
            )
        )

    if scale > 1.0:

        image = image.resize(
            (
                int(width * scale),
                int(height * scale)
            ),
            Image.Resampling.LANCZOS
        )

        width, height = image.size

    canvas = Image.new(
        "RGB",
        (
            width
            +
            OMR_NORMALIZED_PADDING * 2,
            height
            +
            OMR_NORMALIZED_PADDING * 2
        ),
        "white"
    )

    canvas.paste(
        image,
        (
            OMR_NORMALIZED_PADDING,
            OMR_NORMALIZED_PADDING
        )
    )

    canvas.save(
        output_path
    )

    return output_path


# ============================================================
# 20. OMR BACKEND
# ============================================================

class OMRBackend:

    name = "base"

    def is_available(self):
        return False

    def extract_musicxml(
        self,
        score_image_path,
        output_dir
    ):
        raise NotImplementedError


class AudiverisOMRBackend(OMRBackend):

    name = "audiveris"

    def __init__(self, executable_path):
        self.executable_path = Path(
            executable_path
        )

    def is_available(self):
        return self.executable_path.exists()

    def extract_musicxml(
        self,
        score_image_path,
        output_dir
    ):

        output_dir = Path(
            output_dir
        )

        # 이전 실패 결과가 남지 않게 정리
        if output_dir.exists():
            shutil.rmtree(
                output_dir
            )

        output_dir.mkdir(
            parents=True,
            exist_ok=True
        )

        command = [
            str(self.executable_path),
            "-batch",
            "-transcribe",
            "-export",
            "-output",
            str(output_dir),
            str(score_image_path),
        ]

        try:

            result = subprocess.run(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env={
                    **os.environ,
                    "JAVA_TOOL_OPTIONS":
                        (
                            os.environ.get(
                                "JAVA_TOOL_OPTIONS",
                                ""
                            )
                            +
                            " -Djava.awt.headless=true"
                        ).strip(),
                },
                timeout=300
            )

        except subprocess.TimeoutExpired:

            print(
                f"[OMR TIMEOUT] "
                f"{score_image_path}"
            )

            return None

        except Exception as e:

            print(
                f"[OMR ERROR] {e}"
            )

            return None

        if result.returncode != 0:

            print(
                f"[OMR FAILED] "
                f"{score_image_path}"
            )

            return None

        candidates = (
            list(
                output_dir.rglob(
                    "*.mxl"
                )
            )
            +
            list(
                output_dir.rglob(
                    "*.musicxml"
                )
            )
            +
            list(
                output_dir.rglob(
                    "*.xml"
                )
            )
        )

        if not candidates:
            return None

        candidates.sort(
            key=lambda path:
            path.stat().st_mtime,
            reverse=True
        )

        return candidates[0]


OMR_BACKEND = AudiverisOMRBackend(
    AUDIVERIS_PATH
)


def run_omr(
    score_image_path,
    output_dir
):
    return OMR_BACKEND.extract_musicxml(
        score_image_path,
        output_dir
    )


# ============================================================
# 21. MUSICXML -> ABC
# ============================================================

def parse_musicxml(xml_path):

    try:

        return converter.parse(
            str(xml_path)
        )

    except Exception as e:

        print(
            f"[MUSICXML ERROR] {e}"
        )

        return None


def read_musicxml_text(xml_path):

    xml_path = Path(
        xml_path
    )

    if xml_path.suffix.lower() == ".mxl":

        with zipfile.ZipFile(
            xml_path
        ) as archive:

            candidates = [
                name
                for name
                in archive.namelist()
                if (
                    name.endswith(".xml")
                    and
                    "META-INF" not in name
                )
            ]

            if not candidates:
                return None

            return (
                archive
                .read(candidates[0])
                .decode(
                    "utf-8",
                    errors="replace"
                )
            )

    return xml_path.read_text(
        encoding="utf-8",
        errors="replace"
    )


def xml_child_text(
    element,
    path,
    default=None
):

    found = element.find(
        path
    )

    if (
        found is None
        or
        found.text is None
    ):
        return default

    return found.text.strip()


def first_recurse_item(
    score,
    cls
):

    items = list(
        score
        .recurse()
        .getElementsByClass(cls)
    )

    return (
        items[0]
        if items
        else None
    )


def abc_duration(
    quarter_length,
    base_quarter_length=Fraction(1, 2)
):

    value = Fraction(
        float(quarter_length)
    ).limit_denominator(64)

    if value <= 0:
        return ""

    ratio = (
        value
        /
        base_quarter_length
    )

    if ratio == 1:
        return ""

    if ratio.denominator == 1:
        return str(
            ratio.numerator
        )

    if ratio.numerator == 1:
        return (
            "/"
            +
            str(ratio.denominator)
        )

    return (
        str(ratio.numerator)
        +
        "/"
        +
        str(ratio.denominator)
    )


def abc_accidental(pitch):

    accidental = pitch.accidental

    if accidental is None:
        return ""

    name = accidental.name

    if name == "sharp":
        return "^"

    if name == "double-sharp":
        return "^^"

    if name == "flat":
        return "_"

    if name == "double-flat":
        return "__"

    if name == "natural":
        return "="

    return ""


def abc_pitch(pitch):

    step = pitch.step.upper()
    octave = pitch.octave

    if octave is None:
        octave = 4

    if octave >= 5:
        letter = step.lower()
        suffix = "'" * max(
            0,
            octave - 5
        )

    else:
        letter = step
        suffix = "," * max(
            0,
            3 - octave
        )

    return (
        abc_accidental(pitch)
        +
        letter
        +
        suffix
    )


def abc_pitch_from_values(
    step,
    octave,
    alter=None
):

    class SimpleAccidental:

        def __init__(self, name):
            self.name = name

    class SimplePitch:

        def __init__(
            self,
            step,
            octave,
            accidental
        ):
            self.step = step
            self.octave = octave
            self.accidental = accidental

    accidental = None

    if alter is not None:

        try:
            alter_value = int(
                float(alter)
            )

        except ValueError:
            alter_value = 0

        accidental_names = {
            -2:
                "double-flat",
            -1:
                "flat",
            1:
                "sharp",
            2:
                "double-sharp",
        }

        if alter_value in accidental_names:

            accidental = SimpleAccidental(
                accidental_names[
                    alter_value
                ]
            )

    return abc_pitch(
        SimplePitch(
            step,
            int(octave),
            accidental
        )
    )


def abc_key_name(score):

    key_item = first_recurse_item(
        score,
        key.Key
    )

    if key_item is not None:
        return (
            key_item
            .tonic
            .name
            .replace("-", "b")
        )

    key_signature = first_recurse_item(
        score,
        key.KeySignature
    )

    if key_signature is not None:
        try:
            inferred_key = (
                key_signature
                .asKey("major")
            )

            return (
                inferred_key
                .tonic
                .name
                .replace("-", "b")
            )

        except Exception:
            pass

    return "C"


def abc_time_signature(score):

    time_signature = first_recurse_item(
        score,
        meter.TimeSignature
    )

    if time_signature is None:
        return "4/4"

    return time_signature.ratioString


def abc_tempo_line(score):

    tempo_item = first_recurse_item(
        score,
        tempo.MetronomeMark
    )

    if (
        tempo_item is None
        or
        tempo_item.number is None
    ):
        return None

    return (
        "Q:1/4="
        +
        clean_number(
            tempo_item.number
        )
    )


def abc_clef_name(part):

    clef_item = first_recurse_item(
        part,
        clef.Clef
    )

    if clef_item is None:
        return None

    if isinstance(
        clef_item,
        clef.TrebleClef
    ):
        return "treble"

    if isinstance(
        clef_item,
        clef.BassClef
    ):
        return "bass"

    if isinstance(
        clef_item,
        clef.AltoClef
    ):
        return "alto"

    if isinstance(
        clef_item,
        clef.TenorClef
    ):
        return "tenor"

    sign = getattr(
        clef_item,
        "sign",
        None
    )

    line = getattr(
        clef_item,
        "line",
        None
    )

    if sign == "G":
        return "treble"

    if sign == "F":
        return "bass"

    if sign == "C":

        if line == 3:
            return "alto"

        if line == 4:
            return "tenor"

    return None


def abc_voice_declaration(
    voice_id,
    part
):

    return f"V:{voice_id} name=\"none\""


def abc_clef_name_from_xml(
    part_element
):

    clef_element = part_element.find(
        ".//clef"
    )

    if clef_element is None:
        return None

    sign = xml_child_text(
        clef_element,
        "sign"
    )

    line_text = xml_child_text(
        clef_element,
        "line"
    )

    try:
        line = (
            int(line_text)
            if line_text is not None
            else
            None
        )

    except ValueError:
        line = None

    if sign == "G":
        return "treble"

    if sign == "F":
        return "bass"

    if sign == "C":

        if line == 3:
            return "alto"

        if line == 4:
            return "tenor"

    return None


def abc_time_signature_from_xml(root):

    time_element = root.find(
        ".//time"
    )

    if time_element is None:
        return "none"

    beats = xml_child_text(
        time_element,
        "beats"
    )

    beat_type = xml_child_text(
        time_element,
        "beat-type"
    )

    if (
        not beats
        or
        not beat_type
    ):
        return "none"

    return (
        beats
        +
        "/"
        +
        beat_type
    )


def abc_note_duration_from_xml(
    note_element
):

    note_type = xml_child_text(
        note_element,
        "type"
    )

    type_to_quarter_length = {
        "maxima":
            32,
        "long":
            16,
        "breve":
            8,
        "whole":
            4,
        "half":
            2,
        "quarter":
            1,
        "eighth":
            Fraction(1, 2),
        "16th":
            Fraction(1, 4),
        "32nd":
            Fraction(1, 8),
        "64th":
            Fraction(1, 16),
    }

    quarter_length = type_to_quarter_length.get(
        note_type,
        1
    )

    return abc_duration(
        quarter_length
    )


def abc_xml_note_token(
    note_element
):

    duration_text = abc_note_duration_from_xml(
        note_element
    )

    if note_element.find(
        "rest"
    ) is not None:

        return (
            "z"
            +
            duration_text
        )

    pitch_element = note_element.find(
        "pitch"
    )

    if pitch_element is None:
        return None

    step = xml_child_text(
        pitch_element,
        "step"
    )

    octave = xml_child_text(
        pitch_element,
        "octave"
    )

    alter = xml_child_text(
        pitch_element,
        "alter"
    )

    if (
        not step
        or
        not octave
    ):
        return None

    return (
        abc_pitch_from_values(
            step,
            octave,
            alter=alter
        )
        +
        duration_text
    )


def abc_xml_note_components(
    note_element
):

    duration_text = abc_note_duration_from_xml(
        note_element
    )

    if note_element.find(
        "rest"
    ) is not None:

        return {

            "type":
                "rest",

            "duration":
                duration_text,

            "pitch":
                None,

            "is_chord":
                False,
        }

    pitch_element = note_element.find(
        "pitch"
    )

    if pitch_element is None:
        return None

    step = xml_child_text(
        pitch_element,
        "step"
    )

    octave = xml_child_text(
        pitch_element,
        "octave"
    )

    alter = xml_child_text(
        pitch_element,
        "alter"
    )

    if (
        not step
        or
        not octave
    ):
        return None

    return {

        "type":
            "note",

        "duration":
            duration_text,

        "pitch":
            abc_pitch_from_values(
                step,
                octave,
                alter=alter
            ),

        "is_chord":
            note_element.find(
                "chord"
            )
            is not None,
    }


def abc_xml_event_token(event):

    if event["type"] == "rest":
        return (
            "z"
            +
            event["duration"]
        )

    pitches = event.get(
        "pitches",
        []
    )

    if not pitches:
        return None

    if len(pitches) == 1:
        return (
            pitches[0]
            +
            event["duration"]
        )

    return (
        "["
        +
        "".join(
            pitches
        )
        +
        "]"
        +
        event["duration"]
    )


def abc_xml_measure_tokens(
    measure
):

    events = []

    for note_element in measure.findall(
        "note"
    ):

        components = abc_xml_note_components(
            note_element
        )

        if components is None:
            continue

        if components["type"] == "rest":

            events.append({

                "type":
                    "rest",

                "duration":
                    components["duration"],
            })

            continue

        if (
            components["is_chord"]
            and
            events
            and
            events[-1]["type"] == "note"
        ):

            events[-1][
                "pitches"
            ].append(
                components["pitch"]
            )

            continue

        events.append({

            "type":
                "note",

            "duration":
                components["duration"],

            "pitches":
                [
                    components["pitch"]
                ],
        })

    tokens = []

    for event in events:

        token = abc_xml_event_token(
            event
        )

        if token:
            tokens.append(
                token
            )

    return tokens


def fallback_musicxml_to_abc(
    xml_path,
    abc_path,
    title
):

    try:
        xml_text = read_musicxml_text(
            xml_path
        )

        if xml_text is None:
            return None

        root = ET.fromstring(
            xml_text
        )

    except Exception as e:

        print(
            f"[MUSICXML FALLBACK ERROR] {e}"
        )

        return None

    parts = root.findall(
        ".//part"
    )

    if not parts:
        return None

    lines = [
        "X:1",
        f"T:{title}",
        "M:" + abc_time_signature_from_xml(root),
        "L:1/8",
        "K:C",
    ]

    if len(parts) > 1:

        for index, part_element in enumerate(
            parts,
            start=1
        ):

            lines.append(
                f"V:{index}"
            )

    for index, part_element in enumerate(
        parts,
        start=1
    ):

        if len(parts) > 1:
            lines.append(
                f"V:{index} name=\"none\""
            )

        elif abc_clef_name_from_xml(
            part_element
        ):

            # Clef is kept in the score image, not repeated in ABC.
            lines[4] = "K:C"

        for measure in part_element.findall(
            "measure"
        ):

            tokens = abc_xml_measure_tokens(
                measure
            )

            if tokens:
                lines.append(
                    " ".join(tokens)
                    +
                    " |"
                )

    abc_text = "\n".join(
        lines
    ).strip()

    with open(
        abc_path,
        "w",
        encoding="utf-8"
    ) as f:

        f.write(
            abc_text
            +
            "\n"
        )

    return abc_text


def abc_element(element):

    duration_text = abc_duration(
        element.duration.quarterLength
    )

    if isinstance(
        element,
        note.Note
    ):

        return (
            abc_pitch(
                element.pitch
            )
            +
            duration_text
        )

    if isinstance(
        element,
        note.Rest
    ):

        return (
            "z"
            +
            duration_text
        )

    if isinstance(
        element,
        chord.Chord
    ):

        pitches = "".join(
            abc_pitch(pitch)
            for pitch
            in element.pitches
        )

        return (
            "["
            +
            pitches
            +
            "]"
            +
            duration_text
        )

    return None


def abc_measure_tokens(measure):

    tokens = []

    elements = list(
        measure.notesAndRests
    )

    if not elements:
        elements = list(
            measure
            .recurse()
            .notesAndRests
        )

    for element in elements:

        token = abc_element(
            element
        )

        if token:
            tokens.append(token)

    return tokens


def abc_part_lines(
    part,
    voice_id=None
):

    lines = []

    if voice_id is not None:
        lines.append(
            f"V:{voice_id}"
        )

    measures = list(
        part
        .recurse()
        .getElementsByClass(
            stream.Measure
        )
    )

    if not measures:
        measures = [
            part
        ]

    current_line = []

    for measure in measures:

        tokens = abc_measure_tokens(
            measure
        )

        if not tokens:
            continue

        current_line.extend(tokens)
        current_line.append("|")

        if len(current_line) >= 16:
            lines.append(
                " ".join(
                    current_line
                )
            )
            current_line = []

    if current_line:
        lines.append(
            " ".join(
                current_line
            )
        )

    return lines


def musicxml_to_abc(
    xml_path,
    abc_path,
    title
):

    global ABC_CONVERSION_SOURCE

    ABC_CONVERSION_SOURCE = None

    score = parse_musicxml(
        xml_path
    )

    if score is None:

        abc_text = fallback_musicxml_to_abc(
            xml_path,
            abc_path,
            title
        )

        if abc_text is not None:
            ABC_CONVERSION_SOURCE = (
                "omr_musicxml_xml_fallback_to_abc"
            )

        return abc_text

    ABC_CONVERSION_SOURCE = (
        "omr_musicxml_to_abc"
    )

    parts = list(
        score.parts
    )

    if not parts:
        parts = [
            score
        ]

    lines = [
        "X:1",
        f"T:{title}",
        "M:" + abc_time_signature(score),
        "L:1/8",
        "K:" + abc_key_name(score),
    ]

    tempo_line = abc_tempo_line(
        score
    )

    if tempo_line:
        lines.insert(
            4,
            tempo_line
        )

    if len(parts) > 1:

        for index, _part in enumerate(
            parts,
            start=1
        ):

            lines.append(
                abc_voice_declaration(
                    index,
                    _part
                )
            )

        for index, _part in enumerate(
            parts,
            start=1
        ):

            lines.extend(
                abc_part_lines(
                    _part,
                    voice_id=index
                )
            )

    else:

        lines.extend(
            abc_part_lines(
                parts[0]
            )
        )

    abc_text = "\n".join(
        lines
    ).strip()

    with open(
        abc_path,
        "w",
        encoding="utf-8"
    ) as f:
        f.write(
            abc_text
            +
            "\n"
        )

    return abc_text


# ============================================================
# 22. SHORT SCORE FALLBACK -> ABC
# ============================================================

def sanitize_abc_title(text):

    text = normalize_text(
        text
    )

    text = text.replace(
        "\n",
        " "
    )

    return (
        text
        .replace(
            "\\",
            ""
        )
        .replace(
            "\r",
            " "
        )
        .strip()
    )


def ordered_clefs_from_text(text):

    clef_names = [
        "treble",
        "bass",
        "alto",
        "tenor",
    ]

    text_lower = (
        text
        .lower()
    )

    found = []

    for clef in clef_names:

        index = text_lower.find(
            clef
        )

        if index >= 0:
            found.append(
                (
                    index,
                    clef
                )
            )

    found.sort(
        key=lambda item:
        item[0]
    )

    return [
        clef
        for _, clef
        in found
    ]


def build_middle_c_abc(
    title,
    clefs
):

    title = sanitize_abc_title(
        title
    )

    if not title:
        title = "Middle C"

    lines = [
        "X:1",
        f"T:{title}",
        "M:none",
        "L:1/4",
    ]

    if len(clefs) == 1:

        lines.extend([
            "K:C",
            "C",
        ])

        return "\n".join(
            lines
        )

    lines.append(
        "K:C"
    )

    for index, clef in enumerate(
        clefs,
        start=1
    ):

        lines.append(
            f"V:{index} name=\"none\""
        )

    for index, _clef in enumerate(
        clefs,
        start=1
    ):

        lines.append(
            f"[V:{index}] C"
        )

    return "\n".join(
        lines
    )


def infer_short_score_abc_from_caption(score):

    caption = (
        score.get(
            "caption_source_text"
        )
        or
        score.get(
            "caption"
        )
        or
        ""
    )

    caption_lower = (
        caption
        .lower()
    )

    if "middle c" not in caption_lower:
        return None

    clefs = ordered_clefs_from_text(
        caption
    )

    if not clefs:
        return None

    return build_middle_c_abc(
        caption,
        clefs
    )


def apply_short_score_abc_fallbacks(scores):

    caption_groups = {}

    for score in scores:

        caption = (
            score.get(
                "caption_source_text"
            )
            or
            score.get(
                "caption"
            )
            or
            ""
        )

        if not caption:
            continue

        caption_groups.setdefault(
            caption,
            []
        ).append(score)

    handled_ids = set()

    for caption, group in caption_groups.items():

        caption_lower = caption.lower()

        if "middle c" not in caption_lower:
            continue

        clefs = ordered_clefs_from_text(
            caption
        )

        if (
            len(clefs) <= 1
            or
            len(clefs) != len(group)
        ):
            continue

        group = sorted(
            group,
            key=lambda item:
            (
                item["bbox_pdf"][0],
                item["bbox_pdf"][1]
            )
        )

        for score, clef_name in zip(
            group,
            clefs
        ):

            if score.get(
                "abc_success",
                False
            ):
                continue

            abc_text = build_middle_c_abc(
                caption,
                [
                    clef_name
                ]
            )

            write_short_score_abc(
                score,
                abc_text,
                clef_name=clef_name,
                caption_shared=True
            )

            handled_ids.add(
                score["id"]
            )

    for score in scores:

        if score["id"] in handled_ids:
            continue

        if score.get(
            "abc_success",
            False
        ):
            continue

        abc_text = infer_short_score_abc_from_caption(
            score
        )

        if abc_text is None:
            continue

        write_short_score_abc(
            score,
            abc_text
        )

    return scores


def write_short_score_abc(
    score,
    abc_text,
    clef_name=None,
    caption_shared=False,
    pitch_name="C4"
):

    abc_path = (
        ABC_DIR /
        f"{score['id']}.abc"
    )

    with open(
        abc_path,
        "w",
        encoding="utf-8"
    ) as f:

        f.write(
            abc_text
            +
            "\n"
        )

    update = {

        "abc_success":
            True,

        "abc_file":
            str(abc_path),

        "abc":
            abc_text,

        "abc_source":
            SHORT_SCORE_FALLBACK_SOURCE,

        "abc_verified":
            False,

        "needs_review":
            True,

        "caption_shared":
            caption_shared,

        "inferred_pitch":
            pitch_name,

        "pitch_source":
            "explicit_source_caption_middle_c",

        "short_score_warning":
            (
                "Pitch is filled only because the source caption "
                "explicitly identifies this example as Middle C; "
                "this is not image-only OMR."
            ),
    }

    if clef_name is not None:

        update[
            "inferred_clef"
        ] = clef_name

    score.update(
        update
    )


def mark_unresolved_scores(scores):

    for score in scores:

        if score.get(
            "abc_success",
            False
        ):
            continue

        score[
            "needs_review"
        ] = True

        if score.get(
            "musicxml"
        ):

            score[
                "abc_status"
            ] = "unresolved_abc_conversion_failed"

        else:

            score[
                "abc_status"
            ] = "unresolved_omr_failed"

    return scores


def canonical_part_label(text):

    compact_text = re.sub(
        r"\s+",
        " ",
        text.strip()
    )

    lower_text = compact_text.lower()

    lower_text = lower_text.replace(
        ".",
        ""
    )

    lower_text = re.sub(
        r"\s+",
        " ",
        lower_text
    ).strip()

    alias_map = {
        "vln i":
            "Violin I",
        "vln ii":
            "Violin II",
        "vln 1":
            "Violin I",
        "vln 2":
            "Violin II",
        "vla":
            "Viola",
        "vc":
            "Cello",
    }

    if lower_text in alias_map:
        return alias_map[
            lower_text
        ]

    roman_match = re.fullmatch(
        r"(violin)\s+([ivx]+|\d+)",
        lower_text
    )

    if roman_match:
        return (
            "Violin "
            +
            roman_match.group(
                2
            ).upper()
        )

    simple_map = {
        "viola":
            "Viola",
        "cello":
            "Cello",
        "oboe":
            "Oboe",
        "flute":
            "Flute",
        "clarinet":
            "Clarinet",
        "trumpet":
            "Trumpet",
        "horn":
            "Horn",
        "guitar":
            "Guitar",
        "bass":
            "Bass",
        "voice":
            "Voice",
    }

    if lower_text in simple_map:
        return simple_map[
            lower_text
        ]

    return compact_text


def abc_voice_ids(abc_text):

    voice_ids = []
    seen = set()

    for line in abc_text.splitlines():

        match = re.match(
            r"^V:([^\s]+)",
            line.strip()
        )

        if not match:
            continue

        voice_id = match.group(
            1
        )

        if voice_id in seen:
            continue

        seen.add(
            voice_id
        )

        voice_ids.append(
            voice_id
        )

    return voice_ids


def escape_abc_voice_name(text):

    return (
        text
        .replace(
            "\\",
            ""
        )
        .replace(
            "\"",
            "'"
        )
        .strip()
    )


def part_labels_for_score_voices(score, voice_count):

    labels = []
    seen = set()

    annotations = sorted(
        score.get(
            "annotations",
            []
        ),
        key=lambda annotation:
        (
            round(
                annotation.get(
                    "bbox_pdf",
                    [0, 0, 0, 0]
                )[1]
                /
                8
            ),
            annotation.get(
                "bbox_pdf",
                [0, 0, 0, 0]
            )[0],
        )
    )

    for annotation in annotations:

        if (
            annotation.get(
                "type"
            )
            !=
            "part_label"
        ):
            continue

        label = canonical_part_label(
            annotation.get(
                "text",
                ""
            )
        )

        if not label:
            continue

        label_key = label.lower()

        if label_key in seen:
            continue

        seen.add(
            label_key
        )

        labels.append(
            label
        )

        if len(labels) >= voice_count:
            break

    return labels


def apply_voice_names_to_abc_text(
    abc_text,
    voice_labels
):

    if not voice_labels:
        return abc_text

    lines = abc_text.splitlines()
    declaration_seen = set()
    voice_index = 0

    for index, line in enumerate(lines):

        stripped = line.strip()

        match = re.match(
            r"^V:([^\s]+)",
            stripped
        )

        if not match:
            continue

        voice_id = match.group(
            1
        )

        if voice_id in declaration_seen:
            continue

        declaration_seen.add(
            voice_id
        )

        if voice_index >= len(
            voice_labels
        ):
            continue

        label = escape_abc_voice_name(
            voice_labels[
                voice_index
            ]
        )

        voice_index += 1

        if not label:
            continue

        lines[
            index
        ] = (
            f"V:{voice_id} "
            f"name=\"{label}\""
        )

    return "\n".join(
        lines
    ).strip()


def apply_part_labels_to_abc(scores):

    for score in scores:

        abc_text = (
            score.get(
                "abc",
                ""
            )
            or
            ""
        )

        if not abc_text.strip():
            continue

        voice_ids = abc_voice_ids(
            abc_text
        )

        if not voice_ids:
            continue

        voice_labels = part_labels_for_score_voices(
            score,
            len(voice_ids)
        )

        if not voice_labels:
            continue

        updated_abc = apply_voice_names_to_abc_text(
            abc_text,
            voice_labels
        )

        if updated_abc == abc_text:
            continue

        score[
            "abc"
        ] = updated_abc

        score[
            "abc_voice_labels"
        ] = voice_labels

        abc_file = score.get(
            "abc_file"
        )

        if abc_file:

            with open(
                abc_file,
                "w",
                encoding="utf-8"
            ) as f:

                f.write(
                    updated_abc
                    +
                    "\n"
                )

    return scores


def is_output_score(score):

    if (
        score.get(
            "abc",
            ""
        ).strip()
    ):
        return True

    if score.get(
        "annotations"
    ):
        return True

    return False


# ============================================================
# 24. PROCESS SCORE + RETRY
# ============================================================

def process_scores(
    page,
    page_image_path,
    page_number,
    raw_text_blocks
):

    raw_staff_regions = (
        build_raw_score_regions(
            page_image_path
        )
    )

    glyph_regions = (
        build_music_glyph_score_regions(
            page,
            page_image_path,
            raw_text_blocks
        )
    )

    pixel_regions = (
        merge_score_regions(
            page,
            page_image_path,
            raw_staff_regions,
            raw_text_blocks
        )
    )

    for glyph_region in glyph_regions:

        covered_staff_regions = sum(
            1
            for pixel_region in pixel_regions
            if bbox_overlap_ratio(
                pixel_region,
                glyph_region
            )
            >=
            0.50
        )

        if covered_staff_regions:
            continue

        if overlaps_any(
            glyph_region,
            pixel_regions,
            0.55
        ):
            continue

        pixel_regions.append(
            glyph_region
        )

    processed_regions = []

    for pixel_bbox in pixel_regions:

        pixel_bbox = trim_score_region_before_caption(
            page,
            page_image_path,
            pixel_bbox,
            raw_text_blocks
        )

        pixel_bbox = trim_score_region_after_preceding_text(
            page,
            page_image_path,
            pixel_bbox,
            raw_text_blocks
        )

        pixel_bbox = trim_score_region_before_separator(
            page,
            page_image_path,
            pixel_bbox,
            raw_text_blocks
        )

        processed_regions.extend(
            split_score_region_on_vertical_gaps(
                page_image_path,
                pixel_bbox
            )
        )

    pixel_regions = processed_regions

    pixel_regions = merge_fragmented_score_regions(
        pixel_regions
    )

    pixel_regions.sort(
        key=lambda box:
        (
            box[1],
            box[0]
        )
    )

    save_score_debug_image(
        page_image_path,
        pixel_regions,
        page_number
    )

    page_image = Image.open(
        page_image_path
    )

    image_w, image_h = (
        page_image.size
    )

    results = []

    for index, pixel_bbox in enumerate(
        pixel_regions
    ):

        score_id = (
            f"page_{page_number:04d}"
            f"_score_{index:03d}"
        )

        normal_crop_path = (
            SCORE_DIR /
            f"{score_id}.png"
        )

        omr_input_path = (
            OMR_INPUT_DIR /
            f"{score_id}.png"
        )

        abc_path = (
            ABC_DIR /
            f"{score_id}.abc"
        )

        if abc_path.exists():

            abc_path.unlink()

        crop_pixel_bbox(
            page_image_path,
            pixel_bbox,
            normal_crop_path
        )

        crop_pixel_bbox(
            page_image_path,
            pixel_bbox,
            omr_input_path
        )

        pdf_bbox = (
            pixel_bbox_to_pdf(
                page,
                page_image_path,
                pixel_bbox
            )
        )

        result = {

            "type":
                "music_score",

            "id":
                score_id,

            "image":
                str(normal_crop_path),

            "score_image":
                str(normal_crop_path),

            "omr_input_image":
                str(omr_input_path),

            "bbox_pdf":
                pdf_bbox,

            "omr_backend":
                OMR_BACKEND.name,

            "omr_success":
                False,

            "omr_retry_attempted":
                False,

            "omr_retry_success":
                False,

            "omr_normalized_attempted":
                False,

            "omr_normalized_success":
                False,

            "omr_verified":
                False,

            "musicxml":
                None,

            "abc_success":
                False,

            "abc_file":
                None,

            "abc":
                "",

            "abc_source":
                None,

            "abc_verified":
                False,

            "needs_review":
                False,

            "caption":
                "",

            "caption_bbox":
                None,
        }

        # ----------------------------------------------------
        # 1차 OMR
        # ----------------------------------------------------

        omr_dir = (
            OMR_DIR /
            score_id /
            "attempt_1"
        )

        xml_path = run_omr(
            omr_input_path,
            omr_dir
        )

        used_crop = omr_input_path

        # ----------------------------------------------------
        # 실패하면 더 넓게 잘라서 2차 OMR
        # ----------------------------------------------------

        if xml_path is None:

            result[
                "omr_retry_attempted"
            ] = True

            x0, y0, x1, y1 = (
                pixel_bbox
            )

            retry_bbox = [

                max(
                    0,
                    x0
                    -
                    OMR_RETRY_HORIZONTAL_PADDING
                ),

                max(
                    0,
                    y0
                    -
                    OMR_RETRY_VERTICAL_PADDING
                ),

                min(
                    image_w,
                    x1
                    +
                    OMR_RETRY_HORIZONTAL_PADDING
                ),

                min(
                    image_h,
                    y1
                    +
                    OMR_RETRY_VERTICAL_PADDING
                ),
            ]

            retry_path = (
                OMR_INPUT_DIR /
                f"{score_id}_retry.png"
            )

            crop_pixel_bbox(
                page_image_path,
                retry_bbox,
                retry_path
            )

            retry_dir = (
                OMR_DIR /
                score_id /
                "attempt_2"
            )

            retry_xml = run_omr(
                retry_path,
                retry_dir
            )

            if retry_xml is not None:

                xml_path = retry_xml
                used_crop = retry_path

                result[
                    "omr_retry_success"
                ] = True

                result[
                    "omr_input_image"
                ] = str(
                    retry_path
                )

        # ----------------------------------------------------
        # 여백/확대 정규화 이미지로 3차 OMR
        # ----------------------------------------------------

        if xml_path is None:

            result[
                "omr_normalized_attempted"
            ] = True

            normalized_path = (
                OMR_INPUT_DIR /
                f"{score_id}_omr_normalized.png"
            )

            prepare_normalized_omr_image(
                omr_input_path,
                normalized_path
            )

            normalized_dir = (
                OMR_DIR /
                score_id /
                "attempt_3_normalized"
            )

            normalized_xml = run_omr(
                normalized_path,
                normalized_dir
            )

            if normalized_xml is not None:

                xml_path = normalized_xml
                used_crop = normalized_path

                result[
                    "omr_normalized_success"
                ] = True

                result[
                    "omr_input_image"
                ] = str(
                    normalized_path
                )

        # ----------------------------------------------------
        # MusicXML -> ABC 성공
        # ----------------------------------------------------

        if xml_path is not None:

            result.update({

                "omr_success":
                    True,

                "musicxml":
                    str(xml_path),

                "omr_used_image":
                    str(used_crop),
            })

            abc_text = musicxml_to_abc(
                xml_path,
                abc_path,
                score_id
            )

            if abc_text is not None:
                result.update({

                    "abc_success":
                        True,

                    "abc_file":
                        str(abc_path),

                    "abc":
                        abc_text,

                    "abc_source":
                        ABC_CONVERSION_SOURCE
                        or
                        "omr_musicxml_to_abc",
                })

        results.append(result)

    return results


# ============================================================
# 25. TABLE FILTER
# ============================================================

def is_meaningful_cell(cell):

    if cell is None:
        return False

    text = str(cell).strip()

    if not text:
        return False

    alpha_count = sum(
        c.isalpha()
        for c in text
    )

    digit_count = sum(
        c.isdigit()
        for c in text
    )

    return (
        alpha_count >= 2
        or
        digit_count >= 1
    )


def table_active_columns(data):

    if not data:
        return 0

    max_cols = max(
        len(row)
        for row in data
    )

    column_counts = [
        0
    ] * max_cols

    for row in data:

        for i in range(max_cols):

            if i >= len(row):
                continue

            cell = row[i]

            if (
                cell is not None
                and
                str(cell).strip()
            ):
                column_counts[i] += 1

    return sum(
        count
        >=
        MIN_NONEMPTY_PER_ACTIVE_COLUMN
        for count
        in column_counts
    )


def table_has_music_garbage(data):

    combined = " ".join(
        str(cell)
        for row in data
        for cell in row
        if cell is not None
    )

    combined_lower = (
        combined.lower()
    )

    suspicious_patterns = [
        r"\?",
        r"&",
        r"\b(?:bw|#w)\b",
        r"\bw\b",
        r"œ",
        r"𝄞",
        r"𝄢",
    ]

    suspicious_hits = sum(
        len(
            re.findall(
                pattern,
                combined_lower
            )
        )
        for pattern
        in suspicious_patterns
    )

    word_count = max(
        1,
        len(
            combined.split()
        )
    )

    ratio = (
        suspicious_hits
        /
        word_count
    )

    return ratio > 0.12


def is_valid_table(data):

    if not data:
        return False

    rows = len(data)

    if rows < MIN_TABLE_ROWS:
        return False

    cols = max(
        (
            len(row)
            for row in data
            if row
        ),
        default=0
    )

    if (
        cols < MIN_TABLE_COLS
        or
        cols > MAX_TABLE_COLUMNS
    ):
        return False

    # 실제로 사용되는 column이 2개 이상이어야 함
    if (
        table_active_columns(data)
        <
        MIN_ACTIVE_COLUMNS
    ):
        return False

    # 악보 glyph가 섞인 table 제거
    if table_has_music_garbage(data):
        return False

    total_cells = 0
    meaningful = 0

    nonempty_rows = 0
    text_lengths = []

    for row in data:

        row_has_content = False

        for cell in row:

            total_cells += 1

            if cell is None:
                continue

            text = str(cell).strip()

            if text:

                row_has_content = True

                text_lengths.append(
                    len(text)
                )

            if is_meaningful_cell(cell):
                meaningful += 1

        if row_has_content:
            nonempty_rows += 1

    if (
        total_cells == 0
        or
        nonempty_rows < 2
    ):
        return False

    meaningful_ratio = (
        meaningful
        /
        total_cells
    )

    if (
        meaningful_ratio
        <
        MIN_MEANINGFUL_CELL_RATIO
    ):
        return False

    if text_lengths:

        avg_len = (
            sum(text_lengths)
            /
            len(text_lengths)
        )

        if (
            avg_len
            <
            MIN_AVG_CELL_TEXT_LENGTH
        ):
            return False

    return True


# ============================================================
# 26. TABLE -> MARKDOWN
# ============================================================

def table_to_markdown(table):

    rows = []

    for row in table:

        rows.append([
            (
                ""
                if cell is None
                else
                str(cell)
                .replace(
                    "\n",
                    " "
                )
                .strip()
            )
            for cell in row
        ])

    max_cols = max(
        len(row)
        for row in rows
    )

    for row in rows:

        row.extend(
            [""] *
            (
                max_cols
                -
                len(row)
            )
        )

    header = rows[0]

    output = [

        "| "
        +
        " | ".join(header)
        +
        " |",

        "| "
        +
        " | ".join(
            ["---"]
            *
            max_cols
        )
        +
        " |",
    ]

    for row in rows[1:]:

        output.append(
            "| "
            +
            " | ".join(row)
            +
            " |"
        )

    return "\n".join(
        output
    )


# ============================================================
# 27. TABLE EXTRACTION
# ============================================================

def extract_tables(
    plumber_page,
    page,
    page_number,
    score_boxes
):

    results = []

    try:

        tables = (
            plumber_page
            .find_tables()
        )

    except Exception as e:

        print(
            f"[TABLE ERROR] {e}"
        )

        return results

    page_area = (
        float(
            page.rect.width
        )
        *
        float(
            page.rect.height
        )
    )

    for index, table in enumerate(
        tables
    ):

        bbox = [
            float(x)
            for x
            in table.bbox
        ]

        if overlaps_any(
            bbox,
            score_boxes,
            TABLE_SCORE_OVERLAP_THRESHOLD
        ):
            continue

        table_area_ratio = (
            bbox_area(bbox)
            /
            page_area
        )

        if (
            table_area_ratio
            >
            MAX_TABLE_PAGE_RATIO
        ):
            continue

        try:
            data = table.extract()

        except Exception:
            continue

        if not is_valid_table(data):
            continue

        table_id = (
            f"page_{page_number:04d}"
            f"_table_{index:03d}"
        )

        markdown = (
            table_to_markdown(data)
        )

        csv_path = (
            TABLE_DIR /
            f"{table_id}.csv"
        )

        md_path = (
            TABLE_DIR /
            f"{table_id}.md"
        )

        json_path = (
            TABLE_DIR /
            f"{table_id}.json"
        )

        with open(
            csv_path,
            "w",
            newline="",
            encoding="utf-8-sig"
        ) as f:

            writer = csv.writer(f)

            writer.writerows(data)

        with open(
            md_path,
            "w",
            encoding="utf-8"
        ) as f:

            f.write(markdown)

        result = {

            "type":
                "table",

            "id":
                table_id,

            "bbox_pdf":
                bbox,

            "rows":
                data,

            "markdown":
                markdown,

            "csv":
                str(csv_path),

            "markdown_file":
                str(md_path),
        }

        save_json(
            result,
            json_path
        )

        results.append(result)

    return results


# ============================================================
# 28. PDF VISUAL BOX
# ============================================================

def get_pdf_visual_boxes(page):

    boxes = []

    # raster images
    try:

        for image_info in (
            page.get_images(
                full=True
            )
        ):

            xref = image_info[0]

            try:

                rects = (
                    page.get_image_rects(
                        xref
                    )
                )

            except Exception:

                rects = []

            for rect in rects:

                boxes.append([
                    float(rect.x0),
                    float(rect.y0),
                    float(rect.x1),
                    float(rect.y1),
                ])

    except Exception:
        pass

    # vector drawing
    try:

        for drawing in (
            page.get_drawings()
        ):

            rect = drawing.get(
                "rect"
            )

            if rect is None:
                continue

            boxes.append([
                float(rect.x0),
                float(rect.y0),
                float(rect.x1),
                float(rect.y1),
            ])

    except Exception:
        pass

    return boxes


def boxes_close(
    a,
    b,
    margin=VISUAL_MERGE_MARGIN
):

    return not (
        a[2] + margin < b[0]
        or
        b[2] + margin < a[0]
        or
        a[3] + margin < b[1]
        or
        b[3] + margin < a[1]
    )


def merge_visual_boxes(boxes):

    boxes = [
        list(map(float, box))
        for box
        in boxes
    ]

    changed = True

    while changed:

        changed = False
        result = []

        while boxes:

            current = boxes.pop(0)

            i = 0

            while i < len(boxes):

                if boxes_close(
                    current,
                    boxes[i]
                ):

                    current = (
                        union_boxes(
                            current,
                            boxes.pop(i)
                        )
                    )

                    changed = True

                else:
                    i += 1

            result.append(current)

        boxes = result

    return boxes


# ============================================================
# 29. FIGURE CAPTION
# ============================================================

def find_figure_captions(
    raw_text_blocks
):

    captions = []

    # Figure 2.3.4 / Figure 3.2.1 등
    pattern = re.compile(
        r"^Figure\s+\d+(?:\.\d+)+",
        re.IGNORECASE
    )

    for block in raw_text_blocks:

        text = (
            block["text"]
            .strip()
        )

        if pattern.match(text):

            captions.append(block)

    return captions


# ============================================================
# 30. FIGURE CONTEXT
# ============================================================

def get_figure_context(
    caption,
    raw_text_blocks
):

    _, caption_y0, _, _ = (
        caption["bbox_pdf"]
    )

    candidates = []

    for block in raw_text_blocks:

        _, by0, _, by1 = (
            block["bbox_pdf"]
        )

        # caption 위쪽에 있는 텍스트
        if (
            by1 <= caption_y0
            and
            caption_y0 - by1
            <=
            FIGURE_CONTEXT_LOOKBACK
        ):

            candidates.append((
                by0,
                block["text"]
            ))

    candidates.sort(
        key=lambda x:
        x[0]
    )

    return " ".join(
        text
        for _, text
        in candidates
    )


# ============================================================
# 31. DIAGRAM CAPTION 판별
# ============================================================

def caption_is_diagram(
    caption,
    raw_text_blocks
):

    caption_text = (
        caption["text"]
        .lower()
    )

    context = (
        get_figure_context(
            caption,
            raw_text_blocks
        )
        .lower()
    )

    combined = (
        caption_text
        +
        " "
        +
        context
    )

    return any(
        keyword in combined
        for keyword
        in DIAGRAM_KEYWORDS
    )


def is_preview_placeholder_text(text):

    text_lower = (
        text
        .lower()
    )

    return (
        "no static image provided"
        in text_lower
        or
        "@preview attribute"
        in text_lower
    )


def caption_has_visual_gap(
    caption,
    raw_text_blocks,
    score_boxes,
    min_gap=70
):

    _, cy0, _, _ = (
        caption["bbox_pdf"]
    )

    previous_bottom = 0.0

    for score_box in score_boxes:

        if score_box[3] < cy0:
            previous_bottom = max(
                previous_bottom,
                score_box[3]
            )

    for block in raw_text_blocks:

        text = block.get(
            "text",
            ""
        )

        _, by0, _, by1 = (
            block["bbox_pdf"]
        )

        if by1 >= cy0:
            continue

        if is_preview_placeholder_text(
            text
        ):
            return True

        if not block_is_substantial_text(
            block
        ):
            continue

        if looks_like_caption(
            text
        ):
            continue

        previous_bottom = max(
            previous_bottom,
            by1
        )

    return (
        cy0 - previous_bottom
        >=
        min_gap
    )


def caption_visual_top(
    caption,
    raw_text_blocks,
    score_boxes,
    default_top
):

    _, cy0, _, _ = (
        caption["bbox_pdf"]
    )

    top = default_top

    for score_box in score_boxes:

        if (
            score_box[3] < cy0
            and
            score_box[3] > top
        ):

            top = score_box[3] + 4.0

    for block in raw_text_blocks:

        text = block.get(
            "text",
            ""
        )

        if is_preview_placeholder_text(
            text
        ):
            continue

        if not block_is_substantial_text(
            block
        ):
            continue

        if looks_like_caption(
            text
        ):
            continue

        _, _, _, by1 = (
            block["bbox_pdf"]
        )

        if (
            by1 < cy0
            and
            by1 > top
        ):

            top = by1 + 2.0

    return top


def block_is_substantial_text(block):

    text = (
        block.get(
            "text",
            ""
        )
        .strip()
    )

    if not text:
        return False

    if looks_like_music_noise(text):
        return False

    alpha_count = sum(
        c.isalpha()
        for c
        in text
    )

    return alpha_count >= 20


def build_context_figure_candidates(
    page,
    raw_text_blocks,
    score_boxes,
    table_boxes
):

    candidates = []
    page_width = float(
        page.rect.width
    )

    blocks = sorted(
        raw_text_blocks,
        key=lambda block:
        (
            block["bbox_pdf"][1],
            block["bbox_pdf"][0]
        )
    )

    for index, block in enumerate(blocks):

        text = (
            block.get(
                "text",
                ""
            )
            .lower()
        )

        if not any(
            trigger in text
            for trigger
            in FIGURE_CONTEXT_TRIGGERS
        ):
            continue

        _, _, _, y_bottom = (
            block["bbox_pdf"]
        )

        next_text_top = None

        for later in blocks[index + 1:]:

            if not block_is_substantial_text(
                later
            ):
                continue

            next_text_top = later[
                "bbox_pdf"
            ][1]
            break

        if next_text_top is None:
            continue

        if (
            next_text_top - y_bottom
            >
            FIGURE_CONTEXT_LOOKAHEAD
        ):
            next_text_top = (
                y_bottom
                +
                FIGURE_CONTEXT_LOOKAHEAD
            )

        candidate = [
            15.0,
            y_bottom + 2.0,
            page_width - 15.0,
            next_text_top - 2.0,
        ]

        if candidate[3] <= candidate[1]:
            continue

        if overlaps_any(
            candidate,
            score_boxes,
            0.25
        ):
            continue

        if overlaps_any(
            candidate,
            table_boxes,
            0.50
        ):
            continue

        candidates.append({
            "bbox_pdf":
                candidate,
            "caption":
                "",
            "caption_bbox":
                None,
            "source":
                "context",
        })

    return candidates

# ============================================================

# SCORE CAPTION 여부 판별

# ============================================================

def caption_belongs_to_score(

    caption,

    score_boxes,

    max_gap=45,

    overlap_tolerance=30

):

    """

    Figure caption 바로 위쪽에 이미 score 영역이 있으면

    해당 Figure는 diagram이 아니라 score와 연결된 caption으로 판단.

    예:

        악보

        Figure 2.2.2 The D major scale in treble clef

    이런 경우 DIAGRAM으로 중복 생성하지 않음.

    """

    cx0, cy0, cx1, cy1 = (

        caption["bbox_pdf"]

    )

    caption_width = (

        cx1 - cx0

    )

    for score_box in score_boxes:

        sx0, sy0, sx1, sy1 = (

            score_box

        )

        # score는 caption과 거의 붙어 있거나 caption 위에 있어야 함

        if sy1 > cy0 + overlap_tolerance:

            continue

        vertical_gap = (

            max(
                0,
                cy0 - sy1
            )

        )

        # 너무 멀리 떨어져 있으면 관계 없음

        if vertical_gap > max_gap:

            continue

        overlap_width = max(

            0,

            min(

                cx1,

                sx1

            )

            -

            max(

                cx0,

                sx0

            )

        )

        score_width = (

            sx1 - sx0

        )

        min_width = min(

            caption_width,

            score_width

        )

        if min_width <= 0:

            continue

        overlap_ratio = (

            overlap_width

            /

            min_width

        )

        if overlap_ratio >= 0.30:

            return True

    return False


def looks_like_caption(text):

    return bool(
        re.match(
            r"^(Figure|Example)\s+\d+(?:\.\d+)*",
            text.strip(),
            re.IGNORECASE
        )
    )


def attach_score_captions(
    scores,
    raw_text_blocks,
    max_gap=SCORE_CAPTION_EXTENDED_MAX_GAP
):

    for score in sorted(
        scores,
        key=lambda item:
        (
            item["bbox_pdf"][1],
            item["bbox_pdf"][0]
        )
    ):

        sx0, sy0, sx1, sy1 = (
            score["bbox_pdf"]
        )

        score_width = sx1 - sx0

        best = None

        for caption_index, block in enumerate(
            raw_text_blocks
        ):

            text = (
                block["text"]
                .strip()
            )

            if not looks_like_caption(text):
                continue

            cx0, cy0, cx1, cy1 = (
                block["bbox_pdf"]
            )

            if (
                cy0
                <
                sy1 - 30
            ):
                continue

            gap = max(
                0,
                cy0 - sy1
            )

            if gap > max_gap:
                continue

            overlap_width = max(
                0,
                min(sx1, cx1)
                -
                max(sx0, cx0)
            )

            min_width = min(
                score_width,
                cx1 - cx0
            )

            if min_width <= 0:
                continue

            horizontal_gap = max(
                0,
                max(sx0, cx0)
                -
                min(sx1, cx1)
            )

            has_horizontal_match = (
                overlap_width / min_width
                >=
                SCORE_CAPTION_MIN_OVERLAP_RATIO
                or
                horizontal_gap
                <=
                SCORE_CAPTION_MAX_HORIZONTAL_GAP
            )

            if not has_horizontal_match:
                continue

            candidate = (
                gap,
                caption_index,
                block
            )

            if (
                best is None
                or
                candidate[0] < best[0]
            ):
                best = candidate

        if best is not None:

            _, caption_index, block = best

            score["caption"] = (
                block["text"].strip()
                if COPY_SCORE_CAPTION_TEXT
                else ""
            )

            score["caption_bbox"] = (
                block["bbox_pdf"]
            )

            score["caption_source_text"] = (
                block["text"]
                .strip()
            )

    return scores


def get_score_caption_boxes(scores):

    boxes = []

    for score in scores:

        caption_bbox = score.get(
            "caption_bbox"
        )

        if caption_bbox:
            boxes.append(
                caption_bbox
            )

        for embedded_bbox in score.get(
            "embedded_text_bboxes",
            []
        ):

            boxes.append(
                embedded_bbox
            )

    return boxes


def is_motive_label_text(text):

    lower_text = re.sub(
        r"\s+",
        " ",
        text.strip().lower()
    )

    motive_unit = (
        r"mot\.?\s*\d+(?:\s+inv\.)?"
    )

    fragment_unit = (
        r"frag\.?\s*[a-z]"
        r"(?:\s+(?:inv\.|aug\.|&\s*ext\.))*"
    )

    return any(
        re.fullmatch(
            pattern,
            lower_text
        )
        for pattern in (
            rf"{motive_unit}(?:\s+{motive_unit})*",
            rf"{fragment_unit}(?:\s+{fragment_unit})*",
        )
    )


def is_embedded_visual_text(block):

    text = (
        block.get(
            "text",
            ""
        )
        .strip()
    )

    if not text:
        return False

    compact_text = re.sub(
        r"\s+",
        " ",
        text
    ).strip()

    lower_text = compact_text.lower()

    dynamics_pattern = (
        r"(?:p|pp|ppp|f|ff|fff|mp|mf|sfz|fp)"
        r"(?:\s+(?:p|pp|ppp|f|ff|fff|mp|mf|sfz|fp))*"
    )

    if re.fullmatch(
        dynamics_pattern,
        compact_text
    ):
        return True

    if len(compact_text) <= 1:
        return False

    if compact_text.upper().startswith(
        "CHAPTER "
    ):
        return False

    if looks_like_caption(
        compact_text
    ):
        return False

    if (
        "time signature" in lower_text
        or
        "meter:" in lower_text
    ):
        return False

    if is_motive_label_text(
        compact_text
    ):
        return True

    if re.fullmatch(
        r"\?(?:\s+\?)*",
        compact_text
    ):
        return True

    if looks_like_music_noise(
        compact_text
    ):
        return False

    if any(
        marker in compact_text
        for marker in (
            "œ",
            "Œ",
            "Ó",
            "&",
            "?",
            "˙",
            "∑",
            "„",
        )
    ):
        return False

    if re.fullmatch(
        r"[wWb#_˜ˆ¯.,\s]+",
        compact_text
    ):
        return False

    if re.fullmatch(
        r"\d+",
        compact_text
    ):
        return False

    if re.fullmatch(
        r"\d(?:\s+\d){2,}",
        compact_text
    ):
        return True

    if re.fullmatch(
        r"(?:\d|tt|\([^)]+\))(?:\s+(?:\d|tt|\([^)]+\))){2,}",
        compact_text
    ):
        return True

    if re.fullmatch(
        r"[+−-]?\d+",
        compact_text
    ):
        return True

    if re.fullmatch(
        r"\?(?:\s+\?)*",
        compact_text
    ):
        return True

    is_body_like_sentence = (
        block_is_substantial_text(
            block
        )
        and
        len(
            compact_text
        )
        >=
        70
        and
        compact_text.endswith(
            "."
        )
    )

    if is_body_like_sentence:
        return False

    if "species type" in lower_text:
        return True

    if lower_text == "(same)":
        return True

    if any(
        re.fullmatch(
            pattern,
            lower_text
        )
        for pattern in (
            r"keyboard(?:\s+\d+)?",
            r"voice",
            r"oboe",
            r"flute",
            r"clarinet",
            r"trumpet",
            r"horn",
            r"violin(?:\s+(?:[ivx]+|\d+))?",
            r"vln\.?\s*(?:[ivx]+|\d+)?",
            r"viola",
            r"vla\.?",
            r"cello",
            r"vc\.?",
            r"elec\.\s*gtr\.?",
            r"elec\.\s*bass\.?",
            r"guitar",
            r"bass",
        )
    ):
        return True

    if any(
        expression in lower_text
        for expression in (
            "lointain",
            "dolce",
            "cantabile",
            "espress",
            "cresc",
            "dim.",
            "rit.",
            "accel.",
        )
    ):
        return True

    if any(
        phrase in lower_text
        for phrase in (
            "unusual",
            "up a",
            "sequenced",
            "same melodic pattern",
            "establishes",
            "destabilizes",
            "affirms",
            "movement away",
            "dominant function",
            "cadence",
            "resolving",
            "leap",
            "outlining triad",
            "consec",
        )
    ):
        return True

    if re.fullmatch(
        rf"{chord_label_pattern()}(?:\s+{chord_label_pattern()}){{1,}}",
        compact_text
    ):
        return True

    if (
        ":" in compact_text
        and
        re.search(
            r"(?:^|[\s:(])(?:[ivIV]+|[A-Ga-g][#b¯]?)",
            compact_text
        )
    ):
        return True

    if block_is_substantial_text(
        block
    ):
        return False

    alpha_count = sum(
        c.isalpha()
        for c
        in text
    )

    digit_count = sum(
        c.isdigit()
        for c
        in text
    )

    analysis_keywords = (
        "app",
        "esc",
        "nt",
        "pt",
        "sync",
        "sus",
        "dom",
        "tonic",
        "pre-dom",
        "leap",
        "step",
        "resolving",
        "outlining triad",
        "consec",
        "c.f",
        "species type",
    )

    if any(
        keyword in lower_text
        for keyword
        in analysis_keywords
    ):
        return True

    return (
        len(compact_text) <= 12
        and
        (
            digit_count > 0
            and
            "-" in compact_text
        )
    )


def normalize_embedded_visual_text(text):

    compact_text = re.sub(
        r"\s+",
        " ",
        text.strip()
    )

    compact_text = compact_text.replace(
        "\uf0b2",
        ""
    )

    compact_text = compact_text.replace(
        "≤",
        ""
    )

    compact_text = compact_text.replace(
        "π",
        ""
    )

    compact_text = re.sub(
        r"([A-G])¯",
        r"\1b",
        compact_text
    )

    compact_text = re.sub(
        r"([A-G])˜",
        r"\1#",
        compact_text
    )

    compact_text = re.sub(
        r"\b([ivIV]+)J\s*(\d)",
        r"\1ø\2",
        compact_text
    )

    compact_text = re.sub(
        r"\b([ivIV]+)˜",
        r"#\1",
        compact_text
    )

    compact_text = re.sub(
        r"\b(\d+)\s+(not resolving)\s+ˆ\b",
        r"^\1 \2",
        compact_text
    )

    dynamics_pattern = (
        r"(?:p|pp|ppp|f|ff|fff|mp|mf|sfz|fp)"
        r"(?:\s+(?:p|pp|ppp|f|ff|fff|mp|mf|sfz|fp))*"
    )

    if re.fullmatch(
        dynamics_pattern,
        compact_text
    ):
        return compact_text

    compact_text = re.sub(
        r"^(?:[˜ˆ¯]\s*)+",
        "",
        compact_text
    ).strip()

    compact_text = re.sub(
        r"^[^\w#b+\-]+\s*",
        "",
        compact_text
    ).strip()

    compact_text = re.sub(
        r"^(?:[pfmw]\s+)+",
        "",
        compact_text
    ).strip()

    compact_text = re.sub(
        r"^(?:w\s+)+",
        "",
        compact_text
    ).strip()

    compact_text = re.sub(
        r"(?:\s+[pfm])+$",
        "",
        compact_text
    ).strip()

    compact_text = re.sub(
        r"(?:\s+w)+$",
        "",
        compact_text
    ).strip()

    return compact_text


def chord_label_pattern():

    return (
        r"[A-G](?:[#b¯♭♯˜])?"
        r"(?:m|maj|min|dim|aug|º|ø|o|\+|Δ|∆)?"
        r"(?:\d+)?"
        r"(?:/\d+)?"
        r"(?:\((?:add\s*)?[#b¯♭♯˜]?\d+\))*"
        r"(?:(?:sus|add)\d*)?"
        r"(?:\((?:add\s*)?[#b¯♭♯˜]?\d+\))*"
        r"(?:/[A-G](?:[#b¯♭♯˜])?)?"
    )


def normalize_chord_label_text(text):

    compact_text = normalize_embedded_visual_text(
        text
    )

    compact_text = (
        compact_text
        .replace("♭", "b")
        .replace("♯", "#")
        .replace("˜", "#")
        .replace("¯", "b")
    )

    compact_text = re.sub(
        r"\+_([0-9]+)",
        r"(#\1)",
        compact_text
    )

    compact_text = re.sub(
        r"\s+w+[w#b_\s]*$",
        "",
        compact_text
    ).strip()

    compact_text = re.sub(
        r"\b([A-G](?:[#b])?m?)\s*\(\s*add\s+(\d+)\s*\)",
        r"\1(add\2)",
        compact_text
    )

    compact_text = re.sub(
        r"\b([A-G](?:[#b])?m?)\s+6\s+9\b",
        r"\g<1>6/9",
        compact_text
    )

    compact_text = re.sub(
        r"\s+",
        " ",
        compact_text
    ).strip()

    return compact_text


def chord_modifier_fragment(text):

    compact_text = normalize_chord_label_text(
        text
    )

    add_match = re.fullmatch(
        r"\(?add\s*(\d+)\)?",
        compact_text,
        flags=re.IGNORECASE
    )

    if add_match:
        return f"(add{add_match.group(1)})"

    fraction_match = re.fullmatch(
        r"(\d+)\s+(\d+)",
        compact_text
    )

    if fraction_match:
        return (
            f"{fraction_match.group(1)}"
            f"/{fraction_match.group(2)}"
        )

    return None


def split_chord_label_sequence(text):

    compact_text = normalize_chord_label_text(
        text
    )

    pattern = chord_label_pattern()

    if re.fullmatch(
        rf"{pattern}(?:\s+{pattern})*",
        compact_text
    ):
        return re.findall(
            pattern,
            compact_text
        )

    if not re.match(
        r"^[A-G](?:[#b])?",
        compact_text
    ):
        return []

    scrubbed_text = re.sub(
        r"\bor\b",
        " ",
        compact_text,
        flags=re.IGNORECASE
    )

    scrubbed_text = re.sub(
        r"\s+",
        " ",
        scrubbed_text
    ).strip()

    non_chord_remainder = re.sub(
        r"\b(?:add|maj|min|dim|aug)\b",
        "",
        scrubbed_text,
        flags=re.IGNORECASE
    )

    non_chord_remainder = re.sub(
        r"[A-G0-9#b/()Δ∆+\s]",
        "",
        non_chord_remainder
    )

    if re.search(
        r"[a-z]",
        non_chord_remainder
    ):
        return []

    return [
        match.group(0)
        for match
        in re.finditer(
            pattern,
            scrubbed_text
        )
    ]


def chord_label_count(text):

    return len(
        split_chord_label_sequence(
            text
        )
    )


def is_suspicious_plain_note_label_row(text):

    labels = split_chord_label_sequence(
        text
    )

    if len(labels) <= 4:
        return False

    return all(
        re.fullmatch(
            r"[A-G](?:[#b])?",
            label
        )
        is not None
        for label
        in labels
    )


def is_bare_chord_root(text):

    return re.fullmatch(
        r"[A-G](?:[#b])?m?",
        normalize_chord_label_text(
            text
        )
    ) is not None


def is_chord_label_sequence(text, min_count=1):

    compact_text = normalize_chord_label_text(
        text
    )

    pattern = chord_label_pattern()

    return re.fullmatch(
        rf"{pattern}(?:\s+{pattern}){{{min_count - 1},}}",
        compact_text
    ) is not None


def collect_chord_label_rows(
    raw_text_blocks,
    context_box
):

    candidates = []

    for block in raw_text_blocks:

        bbox = block[
            "bbox_pdf"
        ]

        if (
            bbox_overlap_ratio(
                bbox,
                context_box
            )
            < 0.45
        ):
            continue

        raw_text = block.get(
            "text",
            ""
        )

        text = normalize_chord_label_text(
            raw_text
        )

        labels = split_chord_label_sequence(
            text
        )

        fragment = chord_modifier_fragment(
            raw_text
        )

        if labels:
            text = " ".join(
                labels
            )
            item_kind = "label"
        elif fragment:
            text = fragment
            item_kind = "modifier"
        else:
            continue

        candidates.append(
            (
                bbox,
                text,
                item_kind
            )
        )

    rows = []

    for bbox, text, item_kind in sorted(
        candidates,
        key=lambda item:
        (
            item[0][1],
            item[0][0]
        )
    ):

        placed = False

        for row in rows:

            row_y0 = row[
                "bbox"
            ][1]

            row_y1 = row[
                "bbox"
            ][3]

            if abs(
                bbox[1]
                -
                row_y0
            ) <= max(
                8,
                (row_y1 - row_y0) * 0.85
            ):

                row[
                    "items"
                ].append(
                    (
                        bbox,
                        text,
                        item_kind
                    )
                )

                row[
                    "bbox"
                ] = union_boxes(
                    row["bbox"],
                    bbox
                )

                placed = True
                break

        if not placed:

            rows.append({

                "bbox":
                    bbox,

                "items":
                    [
                        (
                            bbox,
                            text,
                            item_kind
                        )
                    ],
            })

    entries = []

    for row in rows:

        row[
            "items"
        ].sort(
            key=lambda item:
            item[0][0]
        )

        merged_items = []

        for bbox, text, item_kind in row["items"]:

            if (
                item_kind == "modifier"
                and
                merged_items
            ):

                prev_bbox, prev_text = merged_items[-1]
                horizontal_gap = bbox[0] - prev_bbox[2]

                if (
                    is_bare_chord_root(
                        prev_text
                    )
                    and
                    horizontal_gap <= 18
                ):

                    merged_items[-1] = (
                        union_boxes(
                            prev_bbox,
                            bbox
                        ),
                        f"{prev_text}{text}",
                    )
                    continue

            if item_kind != "label":
                continue

            merged_items.append(
                (
                    bbox,
                    text
                )
            )

        label_count = sum(
            chord_label_count(
                item_text
            )
            for _, item_text
            in merged_items
        )

        if label_count < 2:
            continue

        text = " ".join(
            item_text
            for _, item_text
            in merged_items
        )

        if is_suspicious_plain_note_label_row(
            text
        ):
            continue

        row_bbox = row["bbox"]

        if merged_items:
            row_bbox = merged_items[0][0]

            for item_bbox, _ in merged_items[1:]:
                row_bbox = union_boxes(
                    row_bbox,
                    item_bbox
                )

        entries.append(
            (
                row_bbox,
                text,
                merged_items
            )
        )

    return entries


def annotation_type_for_text(text):

    compact_text = re.sub(
        r"\s+",
        " ",
        text.strip()
    )

    lower_text = compact_text.lower()

    dynamics_pattern = (
        r"(?:p|pp|ppp|f|ff|fff|mp|mf|sfz|fp)"
        r"(?:\s+(?:p|pp|ppp|f|ff|fff|mp|mf|sfz|fp))*"
    )

    if re.fullmatch(
        dynamics_pattern,
        compact_text
    ):
        return "dynamics"

    if re.fullmatch(
        r"\d(?:\s+\d){2,}",
        compact_text
    ):
        return "intervals"

    if re.fullmatch(
        r"(?:\d|tt|\([^)]+\))(?:\s+(?:\d|tt|\([^)]+\))){2,}",
        compact_text
    ):
        return "intervals"

    if re.fullmatch(
        r"[+−-]?\d+",
        compact_text
    ):
        return "intervals"

    if re.fullmatch(
        r"\?(?:\s+\?)*",
        compact_text
    ):
        return "analysis"

    if "species type" in lower_text:
        return "species"

    if is_motive_label_text(
        compact_text
    ):
        return "motive"

    if lower_text == "(same)":
        return "motive"

    if any(
        re.fullmatch(
            pattern,
            lower_text
        )
        for pattern in (
            r"keyboard(?:\s+\d+)?",
            r"voice",
            r"oboe",
            r"flute",
            r"clarinet",
            r"trumpet",
            r"horn",
            r"violin(?:\s+(?:[ivx]+|\d+))?",
            r"vln\.?\s*(?:[ivx]+|\d+)?",
            r"viola",
            r"vla\.?",
            r"cello",
            r"vc\.?",
            r"elec\.\s*gtr\.?",
            r"elec\.\s*bass\.?",
            r"guitar",
            r"bass",
        )
    ):
        return "part_label"

    if any(
        expression in lower_text
        for expression in (
            "lointain",
            "dolce",
            "cantabile",
            "espress",
            "cresc",
            "dim.",
            "rit.",
            "accel.",
        )
    ):
        return "expression"

    if (
        ":" in compact_text
        and
        re.search(
            r"(?:^|[\s:(])(?:[ivIV]+|[A-Ga-g][#b¯]?)",
            compact_text
        )
    ):
        return "harmony"

    if re.fullmatch(
        rf"{chord_label_pattern()}(?:\s+{chord_label_pattern()}){{1,}}",
        compact_text
    ):
        return "harmony_chords"

    if any(
        keyword in lower_text
        for keyword in (
            "sus",
            "sync",
            "c.f",
            "unusual",
            "up a",
            "sequenced",
            "same melodic pattern",
            "establishes",
            "destabilizes",
            "affirms",
            "movement away",
            "dominant function",
            "cadence",
            "resolving",
            "leap",
            "step",
            "outlining triad",
            "consec",
            "app",
            "esc",
            "nt",
            "pt",
            "dom",
            "tonic",
            "pre-dom",
        )
    ):
        return "analysis"

    return "embedded_text"


def is_contiguous_subsequence(
    shorter,
    longer
):

    if (
        not shorter
        or
        len(shorter)
        >=
        len(longer)
    ):
        return False

    for start in range(
        0,
        len(longer)
        -
        len(shorter)
        +
        1
    ):

        if (
            longer[
                start:start + len(shorter)
            ]
            ==
            shorter
        ):
            return True

    return False


def prune_redundant_harmony_chord_annotations(
    annotations
):

    pruned = []

    for index, annotation in enumerate(
        annotations
    ):

        if (
            annotation.get(
                "type"
            )
            !=
            "harmony_chords"
        ):
            pruned.append(
                annotation
            )
            continue

        labels = split_chord_label_sequence(
            annotation.get(
                "text",
                ""
            )
        )

        bbox = annotation.get(
            "bbox_pdf",
            []
        )

        redundant = False

        for other_index, other in enumerate(
            annotations
        ):

            if other_index == index:
                continue

            if (
                other.get(
                    "type"
                )
                !=
                "harmony_chords"
            ):
                continue

            other_labels = split_chord_label_sequence(
                other.get(
                    "text",
                    ""
                )
            )

            other_bbox = other.get(
                "bbox_pdf",
                []
            )

            if (
                not bbox
                or
                not other_bbox
            ):
                continue

            if not is_contiguous_subsequence(
                labels,
                other_labels
            ):
                continue

            if (
                bbox_overlap_ratio(
                    bbox,
                    other_bbox
                )
                >=
                0.65
                or
                bbox_overlap_ratio(
                    other_bbox,
                    bbox
                )
                >=
                0.65
            ):

                redundant = True
                break

        if not redundant:
            pruned.append(
                annotation
            )

    return pruned


def format_number(value):

    if abs(value - round(value)) < 0.01:
        return str(
            int(
                round(value)
            )
        )

    return f"{value:.2f}".rstrip(
        "0"
    ).rstrip(
        "."
    )


def score_relative_bbox(
    bbox,
    score_bbox,
    scale=1000
):

    sx0, sy0, sx1, sy1 = score_bbox
    bx0, by0, bx1, by1 = bbox

    score_w = sx1 - sx0
    score_h = sy1 - sy0

    if (
        score_w <= 0
        or
        score_h <= 0
    ):
        return None

    return [
        clamp(
            (bx0 - sx0) / score_w * scale,
            0,
            scale
        ),
        clamp(
            (by0 - sy0) / score_h * scale,
            0,
            scale
        ),
        clamp(
            (bx1 - sx0) / score_w * scale,
            0,
            scale
        ),
        clamp(
            (by1 - sy0) / score_h * scale,
            0,
            scale
        ),
    ]


def format_bbox(
    bbox
):

    return ",".join(
        str(
            int(
                round(value)
            )
        )
        for value
        in bbox
    )


def score_caption_context_box(
    score
):

    caption_bbox = score.get(
        "caption_bbox"
    )

    if not caption_bbox:
        return None

    sx0, sy0, sx1, sy1 = (
        score["bbox_pdf"]
    )

    cx0, cy0, cx1, _ = (
        caption_bbox
    )

    if cy0 <= sy1:
        return None

    return [
        min(sx0, cx0),
        sy0,
        max(sx1, cx1),
        cy0 - 3,
    ]


def update_score_visual_contexts(
    page,
    page_image_path,
    scores,
    raw_text_blocks
):

    for score in scores:

        original_score_bbox = list(
            score.get(
                "bbox_pdf",
                []
            )
        )

        score[
            "music_bbox_pdf"
        ] = original_score_bbox

        context_box = score_caption_context_box(
            score
        )

        if context_box is None:
            context_box = score.get(
                "bbox_pdf"
            )

        if (
            context_box is not None
            and
            original_score_bbox
        ):

            score_height = max(
                1,
                original_score_bbox[3]
                -
                original_score_bbox[1]
            )

            upward_padding = max(
                40,
                score_height * 0.9
            )

            context_box = [
                context_box[0],
                max(
                    0,
                    context_box[1]
                    -
                    upward_padding
                ),
                context_box[2],
                context_box[3],
            ]

        if context_box is None:
            score[
                "embedded_text"
            ] = []
            score[
                "embedded_text_bboxes"
            ] = []
            continue

        embedded_entries = []
        annotation_context_box = (
            original_score_bbox
            if original_score_bbox
            else context_box
        )
        seen_entries = set()

        for block in raw_text_blocks:

            if not is_embedded_visual_text(
                block
            ):
                continue

            bbox = block[
                "bbox_pdf"
            ]

            embedded_text = normalize_embedded_visual_text(
                block["text"]
            )

            if not embedded_text:
                continue

            overlap_ratio = bbox_overlap_ratio(
                bbox,
                context_box
            )

            is_left_part_label = (
                annotation_type_for_text(
                    embedded_text
                )
                ==
                "part_label"
                and
                bbox[2]
                >=
                context_box[0] - 90
                and
                bbox[0]
                <=
                context_box[0] + 18
                and
                bbox_vertical_overlap_ratio(
                    bbox,
                    context_box
                )
                >=
                0.45
            )

            if (
                overlap_ratio
                < 0.50
                and
                not is_left_part_label
            ):
                continue

            entry_key = (
                tuple(
                    round(
                        value,
                        2
                    )
                    for value
                    in bbox
                ),
                embedded_text,
            )

            if entry_key in seen_entries:
                continue

            seen_entries.add(
                entry_key
            )

            embedded_entries.append(
                (
                    bbox,
                    embedded_text
                )
            )

            annotation_context_box = union_boxes(
                annotation_context_box,
                bbox
            )

            context_box = union_boxes(
                context_box,
                bbox
            )

        chord_row_entries = collect_chord_label_rows(
            raw_text_blocks,
            context_box
        )

        chord_row_item_keys = set()
        chord_row_boxes = []

        for row_bbox, row_text, row_items in chord_row_entries:

            chord_row_boxes.append(
                row_bbox
            )

            for item_bbox, item_text in row_items:

                chord_row_boxes.append(
                    item_bbox
                )

                chord_row_item_keys.add(
                    (
                        tuple(
                            round(
                                value,
                                2
                            )
                            for value
                            in item_bbox
                        ),
                        item_text,
                    )
                )

        if chord_row_item_keys:

            embedded_entries = [
                entry
                for entry
                in embedded_entries
                if not (
                    (
                        tuple(
                            round(
                                value,
                                2
                            )
                            for value
                            in entry[0]
                        ),
                        entry[1],
                    )
                    in chord_row_item_keys
                    or
                    (
                        chord_label_count(
                            entry[1]
                        )
                        >=
                        2
                        and
                        any(
                            bbox_overlap_ratio(
                                entry[0],
                                chord_box
                            )
                            >=
                            0.65
                            or
                            bbox_overlap_ratio(
                                chord_box,
                                entry[0]
                            )
                            >=
                            0.65
                            for chord_box
                            in chord_row_boxes
                        )
                    )
                )
            ]

            seen_entries = {
                key
                for key
                in seen_entries
                if key not in chord_row_item_keys
            }

        for bbox, embedded_text, _ in chord_row_entries:

            entry_key = (
                tuple(
                    round(
                        value,
                        2
                    )
                    for value
                    in bbox
                ),
                embedded_text,
            )

            if entry_key in seen_entries:
                continue

            seen_entries.add(
                entry_key
            )

            embedded_entries.append(
                (
                    bbox,
                    embedded_text
                )
            )

            annotation_context_box = union_boxes(
                annotation_context_box,
                bbox
            )

        embedded_entries.sort(
            key=lambda item:
            (
                round(
                    item[0][1] / 8
                ),
                item[0][0]
            )
        )

        annotation_reference_bbox = score[
            "bbox_pdf"
        ]

        if embedded_entries:

            score[
                "annotation_context_bbox_pdf"
            ] = annotation_context_box

            annotation_reference_bbox = (
                annotation_context_box
            )

        score[
            "embedded_text"
        ] = [
            text
            for _, text
            in embedded_entries
        ]

        score[
            "embedded_text_bboxes"
        ] = [
            bbox
            for bbox, _
            in embedded_entries
        ]

        annotations = []

        for bbox, text in embedded_entries:

            relative_bbox = score_relative_bbox(
                bbox,
                annotation_reference_bbox
            )

            if relative_bbox is None:
                continue

            annotations.append({

                "type":
                    annotation_type_for_text(
                        text
                    ),

                "bbox":
                    relative_bbox,

                "bbox_pdf":
                    bbox,

                "text":
                    text,
            })

        score[
            "annotations"
        ] = prune_redundant_harmony_chord_annotations(
            annotations
        )

        score[
            "visual_context_bbox"
        ] = context_box

    return scores


def annotation_score_rank(
    annotation,
    score
):

    bbox = annotation.get(
        "bbox_pdf",
        []
    )

    music_bbox = (
        score.get(
            "music_bbox_pdf"
        )
        or
        score.get(
            "bbox_pdf"
        )
        or
        []
    )

    if not bbox or not music_bbox:
        return None

    ax0, ay0, ax1, ay1 = bbox
    sx0, sy0, sx1, sy1 = music_bbox

    annotation_width = max(
        1,
        ax1 - ax0
    )

    horizontal_overlap = max(
        0,
        min(
            ax1,
            sx1
        )
        -
        max(
            ax0,
            sx0
        )
    )

    horizontal_gap = max(
        0,
        max(
            ax0,
            sx0
        )
        -
        min(
            ax1,
            sx1
        )
    )

    if (
        horizontal_overlap / annotation_width
        <
        0.08
        and
        horizontal_gap
        >
        95
    ):
        return None

    text = normalize_embedded_visual_text(
        annotation.get(
            "text",
            ""
        )
    )

    lower_text = text.lower()

    annotation_center_y = (
        ay0
        +
        ay1
    ) / 2

    music_center_y = (
        sy0
        +
        sy1
    ) / 2

    vertical_overlap = max(
        0,
        min(
            ay1,
            sy1
        )
        -
        max(
            ay0,
            sy0
        )
    )

    annotation_height = max(
        1,
        ay1 - ay0
    )

    if (
        vertical_overlap / annotation_height
        >=
        0.20
    ):
        return (
            0,
            abs(
                annotation_center_y
                -
                music_center_y
            )
        )

    if ay1 <= sy0 + 3:

        gap = max(
            0,
            sy0 - ay1
        )

        if (
            "same melodic pattern" in lower_text
            or
            annotation.get(
                "type"
            )
            in (
                "harmony_chords",
                "harmony",
                "intervals",
                "part_label",
            )
        ):
            return (
                5,
                gap
            )

        if gap <= 36:
            return (
                55,
                gap
            )

        return None

    if ay0 >= sy1 - 3:

        gap = max(
            0,
            ay0 - sy1
        )

        if gap > 68:
            return None

        if "same melodic pattern" in lower_text:
            return (
                80,
                gap
            )

        if (
            annotation.get(
                "type"
            )
            in (
                "harmony",
                "intervals",
            )
            and
            gap <= 24
        ):
            return (
                4,
                gap
            )

        return (
            8,
            gap
        )

    return (
        120,
        abs(
            annotation_center_y
            -
            music_center_y
        )
    )


def dedupe_score_annotations(
    scores
):

    unique_annotations = {}

    for score in scores:

        for annotation in score.get(
            "annotations",
            []
        ):

            bbox = annotation.get(
                "bbox_pdf",
                []
            )

            text = annotation.get(
                "text",
                ""
            )

            if not bbox or not text:
                continue

            key = (
                tuple(
                    round(
                        value,
                        1
                    )
                    for value
                    in bbox
                ),
                normalize_embedded_visual_text(
                    text
                ),
            )

            if key not in unique_annotations:
                unique_annotations[
                    key
                ] = annotation

    reassigned = [
        []
        for _ in scores
    ]

    for annotation in unique_annotations.values():

        best = None

        for score_index, score in enumerate(
            scores
        ):

            rank = annotation_score_rank(
                annotation,
                score
            )

            if rank is None:
                continue

            candidate = (
                rank,
                score_index
            )

            if (
                best is None
                or
                candidate < best
            ):
                best = candidate

        if best is None:
            continue

        _, score_index = best

        reassigned[
            score_index
        ].append(
            annotation
        )

    for score_index, score in enumerate(
        scores
    ):

        annotations = sorted(
            reassigned[
                score_index
            ],
            key=lambda annotation:
            (
                round(
                    annotation.get(
                        "bbox_pdf",
                        [0, 0, 0, 0]
                    )[1]
                    /
                    8
                ),
                annotation.get(
                    "bbox_pdf",
                    [0, 0, 0, 0]
                )[0],
            )
        )

        annotations = prune_redundant_harmony_chord_annotations(
            annotations
        )

        score[
            "annotations"
        ] = annotations

        score[
            "embedded_text"
        ] = [
            annotation.get(
                "text",
                ""
            )
            for annotation in annotations
        ]

        score[
            "embedded_text_bboxes"
        ] = [
            annotation.get(
                "bbox_pdf"
            )
            for annotation in annotations
            if annotation.get(
                "bbox_pdf"
            )
        ]

    return scores


def trim_pdf_bbox_before_separator(
    bbox,
    raw_text_blocks
):

    x0, y0, x1, y1 = bbox
    height = y1 - y0

    if height <= 0:
        return bbox

    best_separator_y0 = None

    for block in raw_text_blocks:

        text = block.get(
            "text",
            ""
        )

        if not is_score_separator_text(
            text
        ):
            continue

        bx0, by0, bx1, by1 = (
            block["bbox_pdf"]
        )

        if (
            by0
            <
            y0 + height * 0.55
            or
            by0
            >
            y1 + 6
        ):
            continue

        overlap_width = max(
            0,
            min(
                x1,
                bx1
            )
            -
            max(
                x0,
                bx0
            )
        )

        if overlap_width <= 0:
            continue

        if (
            best_separator_y0 is None
            or
            by0 < best_separator_y0
        ):
            best_separator_y0 = by0

    if best_separator_y0 is None:
        return bbox

    return [
        x0,
        y0,
        x1,
        max(
            y0 + 10,
            best_separator_y0 - 3
        ),
    ]


def trim_score_region_before_separator(
    page,
    page_image_path,
    pixel_bbox,
    raw_text_blocks
):

    pdf_bbox = pixel_bbox_to_pdf(
        page,
        page_image_path,
        pixel_bbox
    )

    trimmed_pdf = trim_pdf_bbox_before_separator(
        pdf_bbox,
        raw_text_blocks
    )

    if trimmed_pdf == pdf_bbox:
        return pixel_bbox

    return pdf_bbox_to_pixel(
        page,
        page_image_path,
        trimmed_pdf
    )


def finalize_score_context_crops(
    page,
    page_image_path,
    scores,
    raw_text_blocks
):

    page_width = float(
        page.rect.width
    )

    page_height = float(
        page.rect.height
    )

    sorted_scores = sorted(
        scores,
        key=lambda score:
        (
            (
                score.get(
                    "music_bbox_pdf"
                )
                or
                score.get(
                    "bbox_pdf",
                    [0, 0, 0, 0]
                )
            )[1],
            (
                score.get(
                    "music_bbox_pdf"
                )
                or
                score.get(
                    "bbox_pdf",
                    [0, 0, 0, 0]
                )
            )[0],
        )
    )

    music_boxes = [
        score.get(
            "music_bbox_pdf"
        )
        or
        score.get(
            "bbox_pdf"
        )
        for score in sorted_scores
    ]

    for index, score in enumerate(
        sorted_scores
    ):

        music_bbox = (
            score.get(
                "music_bbox_pdf"
            )
            or
            score.get(
                "bbox_pdf"
            )
            or
            []
        )

        if not music_bbox:
            continue

        context_bbox = list(
            music_bbox
        )

        for annotation in score.get(
            "annotations",
            []
        ):

            bbox = annotation.get(
                "bbox_pdf"
            )

            if bbox:
                context_bbox = union_boxes(
                    context_bbox,
                    bbox
                )

        upper_limit = 0
        lower_limit = page_height

        if index > 0:

            previous_music = music_boxes[
                index - 1
            ]

            if previous_music:
                upper_limit = min(
                    music_bbox[1],
                    previous_music[3] + 3
                )

        if (
            index + 1
            <
            len(music_boxes)
        ):

            next_music = music_boxes[
                index + 1
            ]

            if next_music:
                lower_limit = max(
                    music_bbox[3],
                    next_music[1] - 3
                )

        context_bbox = [
            clamp(
                context_bbox[0],
                0,
                page_width
            ),
            clamp(
                context_bbox[1],
                upper_limit,
                music_bbox[1]
            ),
            clamp(
                context_bbox[2],
                0,
                page_width
            ),
            clamp(
                context_bbox[3],
                music_bbox[3],
                lower_limit
            ),
        ]

        if (
            context_bbox[2]
            <=
            context_bbox[0]
            or
            context_bbox[3]
            <=
            context_bbox[1]
        ):
            context_bbox = list(
                music_bbox
            )

        context_bbox = trim_pdf_bbox_before_separator(
            context_bbox,
            raw_text_blocks
        )

        score[
            "bbox_pdf"
        ] = context_bbox

        score[
            "visual_context_bbox"
        ] = context_bbox

        score_image = score.get(
            "score_image"
        )

        if score_image:

            crop_pdf_bbox(
                page,
                page_image_path,
                context_bbox,
                Path(score_image),
                padding=0
            )

        for annotation in score.get(
            "annotations",
            []
        ):

            bbox = annotation.get(
                "bbox_pdf"
            )

            if not bbox:
                continue

            relative_bbox = score_relative_bbox(
                bbox,
                context_bbox
            )

            if relative_bbox is not None:
                annotation[
                    "bbox"
                ] = relative_bbox

    return scores


def mark_exercise_scores_for_review(
    scores,
    raw_text_blocks
):

    for score in scores:

        score_bbox = (
            score.get(
                "bbox_pdf"
            )
            or
            []
        )

        if not score_bbox:
            continue

        sx0, sy0, sx1, sy1 = score_bbox

        for block in raw_text_blocks:

            text = block.get(
                "text",
                ""
            )

            if not is_score_separator_text(
                text
            ):
                continue

            bx0, by0, bx1, by1 = (
                block["bbox_pdf"]
            )

            overlap_width = max(
                0,
                min(
                    sx1,
                    bx1
                )
                -
                max(
                    sx0,
                    bx0
                )
            )

            if overlap_width <= 0:
                continue

            gap_after_score = abs(
                by0 - sy1
            )

            gap_before_score = abs(
                sy0 - by1
            )

            if (
                gap_after_score <= 24
                or
                gap_before_score <= 32
            ):

                score[
                    "needs_review"
                ] = True

                score[
                    "abc_status"
                ] = (
                    "omr_unverified_exercise_score"
                )

                score[
                    "review_reason"
                ] = (
                    "Score belongs to an exercise/worksheet region; "
                    "OMR output should be manually verified before "
                    "using ABC as ground truth."
                )

                break

    return scores


# ============================================================

# CAPTION BASED DIAGRAM

# ============================================================

def build_caption_diagram_candidates(

    page,

    raw_text_blocks,

    score_boxes,

    table_boxes,

    score_caption_boxes=None

):

    if score_caption_boxes is None:
        score_caption_boxes = []

    captions = (

        find_figure_captions(

            raw_text_blocks

        )

    )

    page_width = float(

        page.rect.width

    )

    candidates = []

    for caption in captions:

        if overlaps_any(
            caption["bbox_pdf"],
            score_caption_boxes,
            0.80
        ):
            continue

        # ----------------------------------------------------

        # 이미 SCORE 바로 아래에 있는 caption이면

        # DIAGRAM으로 중복 생성하지 않음

        # ----------------------------------------------------

        if caption_belongs_to_score(

            caption,

            score_boxes

        ):

            continue

        # ----------------------------------------------------

        # diagram 관련 문맥인지 확인

        # ----------------------------------------------------

        if (
            not caption_is_diagram(
                caption,
                raw_text_blocks
            )
            and
            not caption_has_visual_gap(
                caption,
                raw_text_blocks,
                score_boxes
            )
        ):

            continue

        cx0, cy0, cx1, cy1 = (

            caption["bbox_pdf"]

        )

        candidate = [

            15.0,

            caption_visual_top(
                caption,
                raw_text_blocks,
                score_boxes,
                max(

                    0.0,

                    cy0

                    -

                    FIGURE_LOOKUP_HEIGHT

                )

            ),

            page_width - 15.0,

            cy0 - 2.0,

        ]

        if (

            candidate[3]

            <=

            candidate[1]

        ):

            continue

        # ----------------------------------------------------

        # score와 너무 많이 겹치면 diagram이 아님

        # ----------------------------------------------------

        if overlaps_any(

            candidate,

            score_boxes,

            0.45

        ):

            continue

        if overlaps_any(

            candidate,

            table_boxes,
            0.60
        ):
            continue
        candidates.append({
            "bbox_pdf":
                candidate,
            "caption":
                caption["text"],
            "caption_bbox":
                caption["bbox_pdf"],
        })
    return candidates


# ============================================================
# 33. DIAGRAM EXTRACTION
# ============================================================

def extract_diagrams(
    page,
    page_image_path,
    page_number,
    score_boxes,
    table_boxes,
    raw_text_blocks,
    score_caption_boxes=None
):

    if score_caption_boxes is None:
        score_caption_boxes = []

    results = []
    used_boxes = []

    # --------------------------------------------------------
    # A. 본문 context 기반 figure
    # 본문은 caption으로 복사하지 않고 원래 TEXT 위치에 둔다.
    # --------------------------------------------------------

    context_candidates = (
        build_context_figure_candidates(
            page,
            raw_text_blocks,
            score_boxes,
            table_boxes
        )
    )

    for index, candidate in enumerate(
        context_candidates
    ):

        bbox = candidate[
            "bbox_pdf"
        ]

        diagram_id = (
            f"page_{page_number:04d}"
            f"_figure_context_{index:03d}"
        )

        path = (
            DIAGRAM_DIR /
            f"{diagram_id}.png"
        )

        crop_pdf_bbox(
            page,
            page_image_path,
            bbox,
            path,
            padding=10
        )

        results.append({

            "type":
                "diagram",

            "id":
                diagram_id,

            "image":
                str(path),

            "bbox_pdf":
                bbox,

            "caption":
                "",

            "caption_bbox":
                None,

            "source":
                "context",
        })

        used_boxes.append(bbox)

    # --------------------------------------------------------
    # B. 실제 caption 기반 figure
    # --------------------------------------------------------

    caption_candidates = (
        build_caption_diagram_candidates(
            page,
            raw_text_blocks,
            score_boxes,
            table_boxes,
            score_caption_boxes
        )
    )

    for index, candidate in enumerate(
        caption_candidates
    ):

        bbox = candidate[
            "bbox_pdf"
        ]

        diagram_id = (
            f"page_{page_number:04d}"
            f"_diagram_caption_{index:03d}"
        )

        path = (
            DIAGRAM_DIR /
            f"{diagram_id}.png"
        )

        crop_pdf_bbox(
            page,
            page_image_path,
            bbox,
            path,
            padding=10
        )

        results.append({

            "type":
                "diagram",

            "id":
                diagram_id,

            "image":
                str(path),

            "bbox_pdf":
                bbox,

            "caption":
                candidate["caption"] or "",

            "caption_bbox":
                candidate["caption_bbox"],

            "source":
                candidate.get(
                    "source",
                    "caption"
                ),
        })

        used_boxes.append(bbox)

    # --------------------------------------------------------
    # B. 일반 vector/raster visual
    # --------------------------------------------------------

    raw_boxes = (
        get_pdf_visual_boxes(
            page
        )
    )

    boxes = (
        merge_visual_boxes(
            raw_boxes
        )
    )

    page_area = (
        float(
            page.rect.width
        )
        *
        float(
            page.rect.height
        )
    )

    generic_index = 0

    for bbox in boxes:

        width = (
            bbox[2]
            -
            bbox[0]
        )

        height = (
            bbox[3]
            -
            bbox[1]
        )

        if (
            width < MIN_DIAGRAM_WIDTH
            or
            height < MIN_DIAGRAM_HEIGHT
        ):
            continue

        ratio = (
            bbox_area(bbox)
            /
            page_area
        )

        if (
            ratio
            >
            MAX_DIAGRAM_PAGE_RATIO
        ):
            continue

        if overlaps_any(
            bbox,
            score_boxes,
            0.20
        ):
            continue

        if overlaps_any(
            bbox,
            table_boxes,
            0.50
        ):
            continue

        if overlaps_any(
            bbox,
            used_boxes,
            0.50
        ):
            continue

        diagram_id = (
            f"page_{page_number:04d}"
            f"_diagram_{generic_index:03d}"
        )

        path = (
            DIAGRAM_DIR /
            f"{diagram_id}.png"
        )

        crop_pdf_bbox(
            page,
            page_image_path,
            bbox,
            path,
            padding=15
        )

        results.append({

            "type":
                "diagram",

            "id":
                diagram_id,

            "image":
                str(path),

            "bbox_pdf":
                bbox,

            "caption":
                None,

            "caption_bbox":
                None,

            "source":
                "vector",
        })

        generic_index += 1

    return results


# ============================================================
# 34. CLEAN TEXT
# ============================================================

def extract_text_blocks(
    page,
    excluded_boxes
):

    results = []

    blocks = page.get_text(
        "blocks"
    )

    for block in blocks:

        if len(block) < 5:
            continue

        x0, y0, x1, y1 = block[:4]

        bbox = [
            float(x0),
            float(y0),
            float(x1),
            float(y1),
        ]

        if overlaps_any(
            bbox,
            excluded_boxes,
            0.45
        ):
            continue

        text = normalize_text(
            block[4]
        )

        if not text:
            continue

        if looks_like_music_noise(
            text
        ):
            continue

        if is_page_number_noise(
            text,
            bbox,
            page
        ):
            continue

        # PDF 내부 placeholder 제거
        if (
            "No static image provided"
            in text
        ):
            continue

        results.append({

            "type":
                "text",

            "bbox_pdf":
                bbox,

            "text":
                text,
        })

    results.sort(
        key=lambda item:
        (
            item["bbox_pdf"][1],
            item["bbox_pdf"][0]
        )
    )

    return results


# ============================================================
# 35. DIAGRAM EXCLUSION BOX
# ============================================================

def get_diagram_exclusion_boxes(
    diagrams
):

    boxes = []

    for diagram in diagrams:

        bbox = diagram.get(
            "bbox_pdf"
        )

        if bbox:
            boxes.append(bbox)

        # caption은 DIAGRAM에 이미 저장하므로
        # 일반 TEXT에서는 제거
        caption_bbox = diagram.get(
            "caption_bbox"
        )

        if caption_bbox:
            boxes.append(
                caption_bbox
            )

    return boxes


# ============================================================
# 36. CONTENT ORDER
# ============================================================

def build_content_order(
    texts,
    tables,
    scores,
    diagrams
):

    content = []

    for text in texts:

        content.append({

            "type":
                "text",

            "bbox_pdf":
                text["bbox_pdf"],

            "data":
                text,
        })


    for table in tables:

        content.append({

            "type":
                "table",

            "bbox_pdf":
                table["bbox_pdf"],

            "data":
                table,
        })


    for score in scores:

        content.append({

            "type":
                "music_score",

            "bbox_pdf":
                score["bbox_pdf"],

            "data":
                score,
        })


    for diagram in diagrams:

        content.append({

            "type":
                "diagram",

            "bbox_pdf":
                diagram["bbox_pdf"],

            "data":
                diagram,
        })

    content.sort(
        key=lambda item:
        (
            item["bbox_pdf"][1],
            item["bbox_pdf"][0]
        )
    )

    return content


# ============================================================
# 37. FINAL TXT
# ============================================================

def build_final_text(dataset):

    lines = []

    lines.append(
        "<DOC>"
    )

    for page in dataset:

        lines.append(
            f"<PAGE id=\"{page['page']}\">"
        )

        for item in (
            page["content_order"]
        ):

            item_type = item[
                "type"
            ]

            data = item[
                "data"
            ]

            # =================================================
            # TEXT
            # =================================================

            if item_type == "text":

                lines.append(
                    "<TEXT>"
                )

                lines.append(
                    data["text"]
                )

                lines.append(
                    "</TEXT>"
                )


            # =================================================
            # TABLE
            # =================================================

            elif item_type == "table":

                lines.append(
                    "<TABLE>"
                )

                lines.append(
                    data["markdown"]
                )

                lines.append(
                    "</TABLE>"
                )


            # =================================================
            # SCORE
            # =================================================

            elif (
                item_type
                ==
                "music_score"
            ):

                lines.append(
                    "<SCORE_BLOCK>"
                )

                lines.append(
                    "<SCORE_IMAGE>"
                )

                lines.append(
                    data.get(
                        "score_image",
                        data.get(
                            "image",
                            ""
                        )
                    )
                )

                lines.append(
                    "</SCORE_IMAGE>"
                )

                annotations = data.get(
                    "annotations",
                    []
                )

                if annotations:

                    lines.append(
                        "<SCORE_ANNOTATIONS>"
                    )

                    for annotation in annotations:

                        bbox = annotation.get(
                            "bbox",
                            []
                        )

                        if not bbox:
                            continue

                        annotation_type = (
                            annotation.get(
                                "type",
                                "embedded_text"
                            )
                            or
                            "embedded_text"
                        )

                        lines.append(
                            (
                                f"<ANNOTATION "
                                f"type=\"{annotation_type}\" "
                                f"bbox=\"{format_bbox(bbox)}\">"
                            )
                        )

                        lines.append(
                            annotation.get(
                                "text",
                                ""
                            )
                            or
                            ""
                        )

                        lines.append(
                            "</ANNOTATION>"
                        )

                    lines.append(
                        "</SCORE_ANNOTATIONS>"
                    )

                lines.append(
                    "<SCORE>"
                )

                lines.append(
                    data.get(
                        "abc",
                        ""
                    )
                )

                lines.append(
                    "</SCORE>"
                )

                lines.append(
                    "<SCORE_SOURCE>"
                )

                lines.append(
                    data.get(
                        "abc_source",
                        ""
                    )
                    or
                    ""
                )

                lines.append(
                    "</SCORE_SOURCE>"
                )

                if data.get(
                    "needs_review"
                ):

                    lines.append(
                        "<SCORE_REVIEW>"
                    )

                    lines.append(
                        data.get(
                            "abc_status",
                            "needs_review"
                        )
                        or
                        "needs_review"
                    )

                    lines.append(
                        "</SCORE_REVIEW>"
                    )

                lines.append(
                    "<CAPTION>"
                )

                lines.append(
                    data.get(
                        "caption",
                        ""
                    )
                    or
                    ""
                )

                lines.append(
                    "</CAPTION>"
                )

                lines.append(
                    "</SCORE_BLOCK>"
                )


            # =================================================
            # FIGURE / DIAGRAM
            # =================================================

            elif (
                item_type
                ==
                "diagram"
            ):

                lines.append(
                    "<FIGURE_BLOCK>"
                )

                lines.append(
                    "<FIGURE>"
                )

                lines.append(
                    data["image"]
                )

                lines.append(
                    "</FIGURE>"
                )

                lines.append(
                    "<CAPTION>"
                )

                lines.append(
                    data.get(
                        "caption",
                        ""
                    )
                    or
                    ""
                )

                lines.append(
                    "</CAPTION>"
                )

                lines.append(
                    "</FIGURE_BLOCK>"
                )

        lines.append(
            "</PAGE>"
        )

    lines.append(
        "</DOC>"
    )

    return "\n".join(lines)


# ============================================================
# 38. MAIN
# ============================================================

def process_pdf(
    page_numbers=None,
    reset_outputs=True
):

    if not PDF_PATH.exists():

        raise FileNotFoundError(
            f"PDF 없음: "
            f"{PDF_PATH.resolve()}"
        )

    if not OMR_BACKEND.is_available():

        raise FileNotFoundError(
            "OMR 실행 파일 없음:\n"
            +
            str(OMR_BACKEND.executable_path)
        )

    if reset_outputs:

        reset_output_dir()

    doc = pymupdf.open(
        PDF_PATH
    )

    total_pages = len(doc)

    end_page = (
        END_PAGE
        if END_PAGE is not None
        else total_pages
    )

    end_page = min(
        end_page,
        total_pages
    )

    if page_numbers is None:

        selected_page_numbers = list(
            range(
                START_PAGE,
                end_page + 1
            )
        )

        processing_label = (
            f"{START_PAGE} ~ {end_page}"
        )

    else:

        selected_page_numbers = []

        for page_number in page_numbers:

            page_number = int(
                page_number
            )

            if (
                page_number < 1
                or
                page_number > total_pages
            ):
                raise ValueError(
                    f"Invalid page number: {page_number}"
                )

            selected_page_numbers.append(
                page_number
            )

        processing_label = (
            ", ".join(
                str(page_number)
                for page_number in selected_page_numbers
            )
        )

    dataset = []

    print()
    print("=" * 80)
    print("MUSIC PDF PREPROCESSOR ABC")
    print("=" * 80)

    print(
        f"PDF        : {PDF_PATH}"
    )

    print(
        f"Pages      : {total_pages}"
    )

    print(
        f"Processing : "
        f"{processing_label}"
    )

    print(
        f"Output     : {OUTPUT_DIR}"
    )

    print(
        "API        : NONE"
    )

    print("=" * 80)

    with pdfplumber.open(
        PDF_PATH
    ) as plumber_pdf:

        for page_number in tqdm(
            selected_page_numbers,
            desc="Pages"
        ):

            page_index = (
                page_number - 1
            )

            print(
                f"\n[PAGE {page_number}]"
            )

            page = doc[
                page_index
            ]

            plumber_page = (
                plumber_pdf.pages[
                    page_index
                ]
            )

            # =================================================
            # 1. PAGE IMAGE
            # =================================================

            page_image_path = (
                render_page(
                    page,
                    page_number
                )
            )

            # =================================================
            # 2. RAW TEXT
            # =================================================

            raw_text_blocks = (
                extract_raw_text_blocks(
                    page
                )
            )

            # =================================================
            # 3. SCORES
            # =================================================

            scores = (
                process_scores(
                    page,
                    page_image_path,
                    page_number,
                    raw_text_blocks
                )
            )

            attach_score_captions(
                scores,
                raw_text_blocks
            )

            update_score_visual_contexts(
                page,
                page_image_path,
                scores,
                raw_text_blocks
            )

            dedupe_score_annotations(
                scores
            )

            finalize_score_context_crops(
                page,
                page_image_path,
                scores,
                raw_text_blocks
            )

            mark_exercise_scores_for_review(
                scores,
                raw_text_blocks
            )

            apply_short_score_abc_fallbacks(
                scores
            )

            apply_part_labels_to_abc(
                scores
            )

            mark_unresolved_scores(
                scores
            )

            output_scores = [
                score
                for score
                in scores
                if is_output_score(
                    score
                )
            ]

            score_boxes = [
                score["bbox_pdf"]
                for score
                in output_scores
            ]

            score_caption_boxes = (
                get_score_caption_boxes(
                    output_scores
                )
            )

            # =================================================
            # 4. TABLES
            # =================================================

            tables = (
                extract_tables(
                    plumber_page,
                    page,
                    page_number,
                    score_boxes
                )
            )

            table_boxes = [
                table["bbox_pdf"]
                for table
                in tables
            ]

            # =================================================
            # 5. DIAGRAMS
            # =================================================

            diagrams = (
                extract_diagrams(
                    page,
                    page_image_path,
                    page_number,
                    score_boxes,
                    table_boxes,
                    raw_text_blocks,
                    score_caption_boxes
                )
            )

            diagram_exclusion_boxes = (
                get_diagram_exclusion_boxes(
                    diagrams
                )
            )

            # =================================================
            # 6. CLEAN TEXT
            # =================================================

            excluded_boxes = (
                score_boxes
                +
                score_caption_boxes
                +
                table_boxes
                +
                diagram_exclusion_boxes
            )

            text_blocks = (
                extract_text_blocks(
                    page,
                    excluded_boxes
                )
            )

            text = "\n\n".join(
                block["text"]
                for block
                in text_blocks
            )

            text_path = (
                TEXT_DIR /
                f"page_{page_number:04d}.txt"
            )

            with open(
                text_path,
                "w",
                encoding="utf-8"
            ) as f:

                f.write(text)

            # =================================================
            # 7. ORIGINAL ORDER
            # =================================================

            content_order = (
                build_content_order(
                    text_blocks,
                    tables,
                    output_scores,
                    diagrams
                )
            )

            # =================================================
            # 8. PAGE RESULT
            # =================================================

            page_result = {

                "document":
                    PDF_PATH.name,

                "page":
                    page_number,

                "text":
                    text,

                "text_blocks":
                    text_blocks,

                "scores":
                    output_scores,

                "tables":
                    tables,

                "diagrams":
                    diagrams,

                "content_order":
                    content_order,

                "source_page_image":
                    str(
                        page_image_path
                    ),
            }

            save_json(
                page_result,
                META_DIR /
                f"page_{page_number:04d}.json"
            )

            dataset.append(
                page_result
            )

            print(
                f"  Text blocks : "
                f"{len(text_blocks)}"
            )

            print(
                f"  Scores      : "
                f"{len(scores)}"
            )

            print(
                f"  OMR success : "
                f"{sum(1 for x in scores if x['omr_success'])}"
            )

            print(
                f"  ABC success : "
                f"{sum(1 for x in scores if x.get('abc_success', False))}"
            )

            print(
                f"  ABC fallback: "
                f"{sum(1 for x in scores if x.get('abc_source') == SHORT_SCORE_FALLBACK_SOURCE)}"
            )

            print(
                f"  OMR retry attempted : "
                f"{sum(1 for x in scores if x.get('omr_retry_attempted', False))}"
            )

            print(
                f"  OMR retry success   : "
                f"{sum(1 for x in scores if x.get('omr_retry_success', False))}"
            )

            print(
                f"  Tables      : "
                f"{len(tables)}"
            )

            print(
                f"  Diagrams    : "
                f"{len(diagrams)}"
            )

    doc.close()


    # ========================================================
    # DATASET.JSON
    # ========================================================

    save_json(
        dataset,
        OUTPUT_DIR /
        "dataset.json"
    )


    # ========================================================
    # DATASET.JSONL
    # ========================================================

    with open(
        OUTPUT_DIR /
        "dataset.jsonl",
        "w",
        encoding="utf-8"
    ) as f:

        for page in dataset:

            f.write(
                json.dumps(
                    page,
                    ensure_ascii=False
                )
                +
                "\n"
            )


    # ========================================================
    # FINAL MERGED TEXT
    # ========================================================

    final_text = (
        build_final_text(
            dataset
        )
    )

    final_path = (
        OUTPUT_DIR /
        f"{PDF_PATH.stem}_full_preprocessed.md"
    )

    with open(
        final_path,
        "w",
        encoding="utf-8"
    ) as f:

        f.write(
            final_text
        )


    # ========================================================
    # SPECIAL TOKENS
    # ========================================================

    special_tokens_path = (
        OUTPUT_DIR /
        "special_tokens.json"
    )

    save_json(
        SPECIAL_TOKENS,
        special_tokens_path
    )


    # ========================================================
    # SUMMARY
    # ========================================================

    score_count = sum(
        len(page["scores"])
        for page in dataset
    )

    omr_count = sum(
        1
        for page in dataset
        for score in page["scores"]
        if score["omr_success"]
    )

    abc_count = sum(
        1
        for page in dataset
        for score in page["scores"]
        if score.get(
            "abc_success",
            False
        )
    )

    retry_attempted_count = sum(
        1
        for page in dataset
        for score in page["scores"]
        if score.get(
            "omr_retry_attempted",
            False
        )
    )

    retry_success_count = sum(
        1
        for page in dataset
        for score in page["scores"]
        if score.get(
            "omr_retry_success",
            False
        )
    )

    table_count = sum(
        len(page["tables"])
        for page in dataset
    )

    diagram_count = sum(
        len(page["diagrams"])
        for page in dataset
    )

    print()
    print("=" * 80)
    print("PREPROCESSING COMPLETE")
    print("=" * 80)

    print(
        f"Pages       : "
        f"{len(dataset)}"
    )

    print(
        f"Scores      : "
        f"{score_count}"
    )

    print(
        f"OMR success : "
        f"{omr_count}/{score_count}"
    )

    print(
        f"ABC success : "
        f"{abc_count}/{score_count}"
    )

    print(

        f"OMR retry attempted : "

        f"{retry_attempted_count}"

    )

    print(

        f"OMR retry success   : "

        f"{retry_success_count}"

    )

    print(
        f"Tables      : "
        f"{table_count}"
    )

    print(
        f"Diagrams    : "
        f"{diagram_count}"
    )

    print()

    print("FINAL FILE:")
    print(final_path)

    print()

    print("SPECIAL TOKENS:")
    print(special_tokens_path)

    print()

    print("DEBUG:")
    print(DEBUG_DIR)

    print("=" * 80)

    return dataset


# ============================================================
# RUN
# ============================================================

if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description=(
            "PDF music preprocessing pipeline: "
            "PDF -> OMR -> MusicXML -> ABC -> serialized text"
        )
    )

    parser.add_argument(
        "--pdf",
        default=str(
            PDF_PATH
        ),
        help=(
            "Input PDF path. "
            "Default: input.pdf"
        ),
    )

    parser.add_argument(
        "--output",
        default=None,
        help=(
            "Output directory. "
            "Default: <pdf_stem>_preprocessed.abc"
        ),
    )

    parser.add_argument(
        "--pages",
        default=None,
        help=(
            "Pages to process. "
            "Examples: 15 or 15,16,20 or 100-125 or 82,109,448"
        ),
    )

    parser.add_argument(
        "--no-reset",
        action="store_true",
        help=(
            "Do not clear the output directory before processing."
        ),
    )

    args = parser.parse_args()

    pdf_path = Path(
        args.pdf
    )

    output_dir = (
        Path(
            args.output
        )
        if args.output
        else
        Path(
            f"{pdf_path.stem}_preprocessed.abc"
        )
    )

    configure_paths(
        pdf_path=pdf_path,
        output_dir=output_dir
    )

    process_pdf(
        page_numbers=parse_page_numbers(
            args.pages
        ),
        reset_outputs=not args.no_reset
    )
