import argparse
import csv
import json
import shutil
import subprocess
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np
import pdfplumber
import pymupdf
from PIL import Image
from tqdm import tqdm

import preprocess as core


# ============================================================
# IMAGE PDF CONFIG
# ============================================================

IMAGE_SCORE_MIN_ROW_INK_RATIO = 0.03
IMAGE_SCORE_MIN_LINE_KERNEL_RATIO = 0.025
IMAGE_SCORE_MIN_BAND_HEIGHT = 28
IMAGE_SCORE_MIN_BAND_WIDTH_RATIO = 0.26
IMAGE_SCORE_BAND_MERGE_GAP = 105
IMAGE_SCORE_PADDING_X = 55
IMAGE_SCORE_PADDING_Y = 16
IMAGE_SCORE_MAX_DARK_RATIO = 0.45
IMAGE_OMR_DARK_THRESHOLD = 175
IMAGE_OMR_MIN_COMPONENT_AREA = 8

OCR_MIN_CONFIDENCE = 35
OCR_LANG = "eng"
OCR_PSM = "6"


# ============================================================
# BASIC HELPERS
# ============================================================

def clamp(value, lower, upper):

    return max(
        lower,
        min(
            upper,
            value
        )
    )


def merge_vertical_runs(
    runs,
    max_gap
):

    if not runs:
        return []

    merged = [
        list(
            runs[0]
        )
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


def boxes_are_close(
    a,
    b,
    margin=18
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


def merge_close_boxes(
    boxes,
    margin=18
):

    boxes = [
        list(
            map(
                int,
                box
            )
        )
        for box in boxes
    ]

    changed = True

    while changed:

        changed = False
        merged = []

        while boxes:

            current = boxes.pop(0)
            index = 0

            while index < len(boxes):

                if boxes_are_close(
                    current,
                    boxes[index],
                    margin=margin
                ):
                    current = core.union_boxes(
                        current,
                        boxes.pop(index)
                    )
                    changed = True
                else:
                    index += 1

            merged.append(
                current
            )

        boxes = merged

    boxes.sort(
        key=lambda box:
        (
            box[1],
            box[0]
        )
    )

    return boxes


# ============================================================
# IMAGE PDF SCORE DETECTION
# ============================================================

def region_is_probably_scan_border(
    gray,
    box
):

    image_h, image_w = gray.shape[:2]
    x0, y0, x1, y1 = [
        int(
            value
        )
        for value in box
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
        return True

    crop = gray[
        y0:y1,
        x0:x1
    ]

    dark_ratio = float(
        (
            crop
            <
            90
        ).mean()
    )

    return (
        dark_ratio
        >
        IMAGE_SCORE_MAX_DARK_RATIO
    )


def prepare_clean_scan_omr_image(
    input_path,
    output_path
):

    gray = cv2.imread(
        str(input_path),
        cv2.IMREAD_GRAYSCALE
    )

    if gray is None:
        return None

    binary = np.where(
        gray
        <
        IMAGE_OMR_DARK_THRESHOLD,
        0,
        255
    ).astype(
        np.uint8
    )

    inverted = (
        255
        -
        binary
    )

    component_count, labels, stats, _ = cv2.connectedComponentsWithStats(
        inverted,
        8
    )

    cleaned = np.full_like(
        binary,
        255
    )

    for label in range(
        1,
        component_count
    ):

        area = stats[
            label,
            cv2.CC_STAT_AREA
        ]

        if area < IMAGE_OMR_MIN_COMPONENT_AREA:
            continue

        cleaned[
            labels
            ==
            label
        ] = 0

    cleaned_rgb = cv2.cvtColor(
        cleaned,
        cv2.COLOR_GRAY2RGB
    )

    cv2.imwrite(
        str(output_path),
        cleaned_rgb
    )

    return output_path

def build_horizontal_staff_image(
    page_image_path
):

    gray = cv2.imread(
        str(page_image_path),
        cv2.IMREAD_GRAYSCALE
    )

    if gray is None:
        return None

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

    height, width = binary.shape[:2]

    kernel_width = max(
        45,
        int(
            width
            *
            IMAGE_SCORE_MIN_LINE_KERNEL_RATIO
        )
    )

    kernel = cv2.getStructuringElement(
        cv2.MORPH_RECT,
        (
            kernel_width,
            1
        )
    )

    horizontal = cv2.morphologyEx(
        binary,
        cv2.MORPH_OPEN,
        kernel
    )

    return horizontal


def detect_image_score_regions(
    page_image_path
):

    gray = cv2.imread(
        str(page_image_path),
        cv2.IMREAD_GRAYSCALE
    )

    if gray is None:
        return []

    horizontal = build_horizontal_staff_image(
        page_image_path
    )

    if horizontal is None:
        return []

    image_h, image_w = horizontal.shape[:2]

    row_ink = (
        horizontal > 0
    ).sum(
        axis=1
    )

    min_row_ink = max(
        45,
        int(
            image_w
            *
            IMAGE_SCORE_MIN_ROW_INK_RATIO
        )
    )

    active_rows = (
        row_ink
        >=
        min_row_ink
    )

    runs = []
    start = None

    for index, active in enumerate(
        active_rows
    ):

        if active and start is None:
            start = index

        elif (
            not active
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
                image_h
            )
        )

    runs = merge_vertical_runs(
        runs,
        IMAGE_SCORE_BAND_MERGE_GAP
    )

    boxes = []

    for y0, y1 in runs:

        if (
            y1
            -
            y0
            <
            IMAGE_SCORE_MIN_BAND_HEIGHT
        ):
            continue

        band = horizontal[
            y0:y1,
            :
        ]

        active_columns = np.where(
            band.max(
                axis=0
            )
            >
            0
        )[0]

        if active_columns.size == 0:
            continue

        x0 = int(
            active_columns.min()
        )
        x1 = int(
            active_columns.max()
        )

        band_width = (
            x1
            -
            x0
        )

        if (
            band_width
            <
            image_w
            *
            IMAGE_SCORE_MIN_BAND_WIDTH_RATIO
        ):
            continue

        candidate = [
            int(
                clamp(
                    x0 - IMAGE_SCORE_PADDING_X,
                    0,
                    image_w
                )
            ),
            int(
                clamp(
                    y0 - IMAGE_SCORE_PADDING_Y,
                    0,
                    image_h
                )
            ),
            int(
                clamp(
                    x1 + IMAGE_SCORE_PADDING_X,
                    0,
                    image_w
                )
            ),
            int(
                clamp(
                    y1 + IMAGE_SCORE_PADDING_Y,
                    0,
                    image_h
                )
            ),
        ]

        if region_is_probably_scan_border(
            gray,
            candidate
        ):
            continue

        boxes.append(
            candidate
        )

    boxes = merge_close_boxes(
        boxes,
        margin=12
    )

    boxes.sort(
        key=lambda box:
        (
            box[1],
            box[0]
        )
    )

    return boxes


# ============================================================
# OCR
# ============================================================

def tesseract_available():

    return shutil.which(
        "tesseract"
    ) is not None


def parse_tesseract_conf(value):

    try:
        return float(
            value
        )
    except Exception:
        return -1.0


def extract_ocr_text_blocks(
    page,
    page_image_path,
    min_confidence=OCR_MIN_CONFIDENCE
):

    if not tesseract_available():
        return [], "tesseract_not_available"

    command = [
        "tesseract",
        str(page_image_path),
        "stdout",
        "-l",
        OCR_LANG,
        "--psm",
        OCR_PSM,
        "tsv",
    ]

    try:
        result = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=180
        )
    except subprocess.TimeoutExpired:
        return [], "tesseract_timeout"
    except Exception as error:
        return [], f"tesseract_error:{error}"

    if result.returncode != 0:
        return [], "tesseract_failed"

    rows = csv.DictReader(
        result.stdout.splitlines(),
        delimiter="\t"
    )

    grouped = defaultdict(
        list
    )

    for row in rows:

        text = (
            row.get(
                "text",
                ""
            )
            or
            ""
        ).strip()

        if not text:
            continue

        confidence = parse_tesseract_conf(
            row.get(
                "conf",
                "-1"
            )
        )

        if confidence < min_confidence:
            continue

        try:
            left = int(
                row.get(
                    "left",
                    "0"
                )
            )
            top = int(
                row.get(
                    "top",
                    "0"
                )
            )
            width = int(
                row.get(
                    "width",
                    "0"
                )
            )
            height = int(
                row.get(
                    "height",
                    "0"
                )
            )
        except ValueError:
            continue

        if (
            width <= 0
            or
            height <= 0
        ):
            continue

        key = (
            row.get(
                "block_num",
                "0"
            ),
            row.get(
                "par_num",
                "0"
            ),
            row.get(
                "line_num",
                "0"
            ),
        )

        grouped[key].append({
            "text":
                text,
            "bbox_pixel": [
                left,
                top,
                left + width,
                top + height,
            ],
            "confidence":
                confidence,
        })

    blocks = []

    for words in grouped.values():

        words.sort(
            key=lambda word:
            word["bbox_pixel"][0]
        )

        text = core.normalize_text(
            " ".join(
                word["text"]
                for word in words
            )
        )

        if not text:
            continue

        if core.looks_like_music_noise(
            text
        ):
            continue

        x0 = min(
            word["bbox_pixel"][0]
            for word in words
        )
        y0 = min(
            word["bbox_pixel"][1]
            for word in words
        )
        x1 = max(
            word["bbox_pixel"][2]
            for word in words
        )
        y1 = max(
            word["bbox_pixel"][3]
            for word in words
        )

        bbox_pdf = core.pixel_bbox_to_pdf(
            page,
            page_image_path,
            [
                x0,
                y0,
                x1,
                y1,
            ]
        )

        blocks.append({
            "bbox_pdf":
                bbox_pdf,
            "text":
                text,
            "ocr_confidence":
                round(
                    sum(
                        word["confidence"]
                        for word in words
                    )
                    /
                    max(
                        1,
                        len(words)
                    ),
                    2
                ),
            "source":
                "tesseract_ocr",
        })

    blocks.sort(
        key=lambda block:
        (
            block["bbox_pdf"][1],
            block["bbox_pdf"][0]
        )
    )

    return blocks, "tesseract_ocr"


def extract_image_pdf_raw_text_blocks(
    page,
    page_image_path,
    use_ocr=True
):

    embedded_blocks = core.extract_raw_text_blocks(
        page
    )

    if embedded_blocks:
        return embedded_blocks, "pdf_text_layer"

    if not use_ocr:
        return [], "ocr_disabled"

    return extract_ocr_text_blocks(
        page,
        page_image_path
    )


def clean_text_blocks_from_ocr(
    page,
    raw_text_blocks,
    excluded_boxes
):

    text_blocks = []

    for block in raw_text_blocks:

        bbox = block.get(
            "bbox_pdf"
        )

        if not bbox:
            continue

        if core.overlaps_any(
            bbox,
            excluded_boxes,
            0.45
        ):
            continue

        text = core.normalize_text(
            block.get(
                "text",
                ""
            )
        )

        if not text:
            continue

        if core.looks_like_music_noise(
            text
        ):
            continue

        if core.is_page_number_noise(
            text,
            bbox,
            page
        ):
            continue

        text_blocks.append({
            "type":
                "text",
            "bbox_pdf":
                bbox,
            "text":
                text,
            "source":
                block.get(
                    "source",
                    "ocr_or_pdf_text"
                ),
        })

    text_blocks.sort(
        key=lambda block:
        (
            block["bbox_pdf"][1],
            block["bbox_pdf"][0]
        )
    )

    return text_blocks


# ============================================================
# SCORE PROCESSING
# ============================================================

def process_image_pdf_scores(
    page,
    page_image_path,
    page_number,
    run_omr=False
):

    pixel_regions = detect_image_score_regions(
        page_image_path
    )

    core.save_score_debug_image(
        page_image_path,
        pixel_regions,
        page_number
    )

    page_image = Image.open(
        page_image_path
    )

    image_w, image_h = page_image.size

    results = []

    for index, pixel_bbox in enumerate(
        pixel_regions
    ):

        score_id = (
            f"page_{page_number:04d}"
            f"_score_{index:03d}"
        )

        normal_crop_path = (
            core.SCORE_DIR /
            f"{score_id}.png"
        )

        omr_input_path = (
            core.OMR_INPUT_DIR /
            f"{score_id}.png"
        )

        abc_path = (
            core.ABC_DIR /
            f"{score_id}.abc"
        )

        if abc_path.exists():
            abc_path.unlink()

        core.crop_pixel_bbox(
            page_image_path,
            pixel_bbox,
            normal_crop_path
        )

        core.crop_pixel_bbox(
            page_image_path,
            pixel_bbox,
            omr_input_path
        )

        clean_omr_input_path = (
            core.OMR_INPUT_DIR /
            f"{score_id}_omr_clean.png"
        )

        prepared_clean_path = prepare_clean_scan_omr_image(
            omr_input_path,
            clean_omr_input_path
        )

        if prepared_clean_path is not None:
            omr_input_path = prepared_clean_path

        pdf_bbox = core.pixel_bbox_to_pdf(
            page,
            page_image_path,
            pixel_bbox
        )

        result = {
            "type":
                "music_score",
            "id":
                score_id,
            "image":
                str(
                    normal_crop_path
                ),
            "score_image":
                str(
                    normal_crop_path
                ),
            "omr_input_image":
                str(
                    omr_input_path
                ),
            "bbox_pdf":
                pdf_bbox,
            "omr_backend":
                (
                    core.OMR_BACKEND.name
                    if run_omr
                    else
                    None
                ),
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
                True,
            "abc_status":
                (
                    "omr_unverified_image_pdf_scan"
                    if run_omr
                    else
                    "omr_skipped_image_pdf_requires_source_match"
                ),
            "caption":
                "",
            "caption_bbox":
                None,
            "detector":
                "image_pdf_staff_band",
        }

        if not run_omr:

            results.append(
                result
            )

            continue

        omr_dir = (
            core.OMR_DIR /
            score_id /
            "attempt_1"
        )

        xml_path = core.run_omr(
            omr_input_path,
            omr_dir
        )

        used_crop = omr_input_path

        if xml_path is None:

            result[
                "omr_retry_attempted"
            ] = True

            x0, y0, x1, y1 = pixel_bbox

            retry_bbox = [
                max(
                    0,
                    x0 - core.OMR_RETRY_HORIZONTAL_PADDING
                ),
                max(
                    0,
                    y0 - core.OMR_RETRY_VERTICAL_PADDING
                ),
                min(
                    image_w,
                    x1 + core.OMR_RETRY_HORIZONTAL_PADDING
                ),
                min(
                    image_h,
                    y1 + core.OMR_RETRY_VERTICAL_PADDING
                ),
            ]

            retry_path = (
                core.OMR_INPUT_DIR /
                f"{score_id}_retry.png"
            )

            core.crop_pixel_bbox(
                page_image_path,
                retry_bbox,
                retry_path
            )

            clean_retry_path = (
                core.OMR_INPUT_DIR /
                f"{score_id}_retry_omr_clean.png"
            )

            prepared_retry_path = prepare_clean_scan_omr_image(
                retry_path,
                clean_retry_path
            )

            if prepared_retry_path is not None:
                retry_path = prepared_retry_path

            retry_dir = (
                core.OMR_DIR /
                score_id /
                "attempt_2"
            )

            retry_xml = core.run_omr(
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

        if xml_path is None:

            result[
                "omr_normalized_attempted"
            ] = True

            normalized_path = (
                core.OMR_INPUT_DIR /
                f"{score_id}_omr_normalized.png"
            )

            core.prepare_normalized_omr_image(
                omr_input_path,
                normalized_path
            )

            normalized_dir = (
                core.OMR_DIR /
                score_id /
                "attempt_3_normalized"
            )

            normalized_xml = core.run_omr(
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

        if xml_path is not None:

            result.update({
                "omr_success":
                    True,
                "musicxml":
                    str(
                        xml_path
                    ),
                "omr_used_image":
                    str(
                        used_crop
                    ),
            })

            abc_text = core.musicxml_to_abc(
                xml_path,
                abc_path,
                score_id
            )

            if abc_text is not None:
                result.update({
                    "abc_success":
                        True,
                    "abc_file":
                        str(
                            abc_path
                        ),
                    "abc":
                        abc_text,
                    "abc_source":
                        (
                            core.ABC_CONVERSION_SOURCE
                            or
                            "omr_musicxml_to_abc"
                        ),
                })

        results.append(
            result
        )

    return results


# ============================================================
# IMAGE PDF MAIN
# ============================================================

def selected_pages_for_document(
    total_pages,
    page_numbers
):

    if page_numbers is None:
        return list(
            range(
                1,
                total_pages + 1
            )
        )

    selected = []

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

        selected.append(
            page_number
        )

    return selected


def process_image_pdf(
    page_numbers=None,
    reset_outputs=True,
    use_ocr=True,
    run_omr=False
):

    if not core.PDF_PATH.exists():
        raise FileNotFoundError(
            f"PDF 없음: {core.PDF_PATH.resolve()}"
        )

    if (
        run_omr
        and
        not core.OMR_BACKEND.is_available()
    ):
        raise FileNotFoundError(
            "OMR 실행 파일 없음:\n"
            +
            str(
                core.OMR_BACKEND.executable_path
            )
        )

    if reset_outputs:
        core.reset_output_dir()

    doc = pymupdf.open(
        core.PDF_PATH
    )

    total_pages = len(
        doc
    )

    selected_page_numbers = selected_pages_for_document(
        total_pages,
        page_numbers
    )

    processing_label = ", ".join(
        str(
            page_number
        )
        for page_number in selected_page_numbers
    )

    dataset = []

    print()
    print("=" * 80)
    print("IMAGE MUSIC PDF PREPROCESSOR ABC")
    print("=" * 80)
    print(f"PDF        : {core.PDF_PATH}")
    print(f"Pages      : {total_pages}")
    print(f"Processing : {processing_label}")
    print(f"Output     : {core.OUTPUT_DIR}")
    print(f"OCR        : {'ON' if use_ocr else 'OFF'}")
    print(
        "OMR        : "
        +
        (
            core.OMR_BACKEND.name
            if run_omr
            else
            "OFF"
        )
    )
    print("=" * 80)

    with pdfplumber.open(
        core.PDF_PATH
    ) as plumber_pdf:

        for page_number in tqdm(
            selected_page_numbers,
            desc="Pages"
        ):

            page_index = page_number - 1

            print(f"\n[PAGE {page_number}]")

            page = doc[
                page_index
            ]

            plumber_page = plumber_pdf.pages[
                page_index
            ]

            page_image_path = core.render_page(
                page,
                page_number
            )

            raw_text_blocks, text_source = (
                extract_image_pdf_raw_text_blocks(
                    page,
                    page_image_path,
                    use_ocr=use_ocr
                )
            )

            scores = process_image_pdf_scores(
                page,
                page_image_path,
                page_number,
                run_omr=run_omr
            )

            if run_omr:

                core.attach_score_captions(
                    scores,
                    raw_text_blocks
                )

                core.update_score_visual_contexts(
                    page,
                    page_image_path,
                    scores,
                    raw_text_blocks
                )

                core.dedupe_score_annotations(
                    scores
                )

                core.finalize_score_context_crops(
                    page,
                    page_image_path,
                    scores,
                    raw_text_blocks
                )

                core.mark_exercise_scores_for_review(
                    scores,
                    raw_text_blocks
                )

                core.apply_short_score_abc_fallbacks(
                    scores
                )

                core.apply_part_labels_to_abc(
                    scores
                )

                core.mark_unresolved_scores(
                    scores
                )

            output_scores = list(
                scores
            )

            score_boxes = [
                score["bbox_pdf"]
                for score in output_scores
            ]

            score_caption_boxes = core.get_score_caption_boxes(
                output_scores
            )

            try:
                tables = core.extract_tables(
                    plumber_page,
                    page,
                    page_number,
                    score_boxes
                )
            except Exception:
                tables = []

            table_boxes = [
                table["bbox_pdf"]
                for table in tables
            ]

            diagrams = []

            excluded_boxes = (
                score_boxes
                +
                score_caption_boxes
                +
                table_boxes
            )

            text_blocks = clean_text_blocks_from_ocr(
                page,
                raw_text_blocks,
                excluded_boxes
            )

            text = "\n\n".join(
                block["text"]
                for block in text_blocks
            )

            text_path = (
                core.TEXT_DIR /
                f"page_{page_number:04d}.txt"
            )

            with open(
                text_path,
                "w",
                encoding="utf-8"
            ) as file:
                file.write(
                    text
                )

            content_order = core.build_content_order(
                text_blocks,
                tables,
                output_scores,
                diagrams
            )

            page_result = {
                "document":
                    core.PDF_PATH.name,
                "page":
                    page_number,
                "text":
                    text,
                "text_source":
                    text_source,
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

            core.save_json(
                page_result,
                core.META_DIR /
                f"page_{page_number:04d}.json"
            )

            dataset.append(
                page_result
            )

            print(
                f"  Text source : {text_source}"
            )
            print(
                f"  Text blocks : {len(text_blocks)}"
            )
            print(
                f"  Score bands : {len(scores)}"
            )
            print(
                f"  Output scores : {len(output_scores)}"
            )
            print(
                "  OMR success : "
                f"{sum(1 for score in scores if score['omr_success'])}"
            )
            print(
                "  ABC success : "
                f"{sum(1 for score in scores if score.get('abc_success', False))}"
            )
            print(
                f"  Tables      : {len(tables)}"
            )

    doc.close()

    core.save_json(
        dataset,
        core.OUTPUT_DIR /
        "dataset.json"
    )

    with open(
        core.OUTPUT_DIR /
        "dataset.jsonl",
        "w",
        encoding="utf-8"
    ) as file:

        for page in dataset:
            file.write(
                json.dumps(
                    page,
                    ensure_ascii=False
                )
                +
                "\n"
            )

    final_text = core.build_final_text(
        dataset
    )

    final_path = (
        core.OUTPUT_DIR /
        f"{core.PDF_PATH.stem}_full_preprocessed.md"
    )

    with open(
        final_path,
        "w",
        encoding="utf-8"
    ) as file:
        file.write(
            final_text
        )

    special_tokens_path = (
        core.OUTPUT_DIR /
        "special_tokens.json"
    )

    core.save_json(
        core.SPECIAL_TOKENS,
        special_tokens_path
    )

    score_count = sum(
        len(
            page["scores"]
        )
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

    print()
    print("=" * 80)
    print("IMAGE PREPROCESSING COMPLETE")
    print("=" * 80)
    print(f"Pages       : {len(dataset)}")
    print(f"Output scores : {score_count}")
    print(f"OMR success : {omr_count}/{score_count}")
    print(f"ABC success : {abc_count}/{score_count}")
    print()
    print("FINAL FILE:")
    print(final_path)
    print()
    print("SPECIAL TOKENS:")
    print(special_tokens_path)
    print()
    print("DEBUG:")
    print(core.DEBUG_DIR)
    print("=" * 80)

    return dataset


# ============================================================
# RUN
# ============================================================

if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description=(
            "Image/scanned music PDF preprocessing pipeline: "
            "PDF image -> OCR -> staff band crop -> OMR -> MusicXML -> ABC"
        )
    )

    parser.add_argument(
        "--pdf",
        required=True,
        help="Input image/scanned PDF path.",
    )

    parser.add_argument(
        "--output",
        default=None,
        help="Output directory. Default: <pdf_stem>_preprocessed.abc",
    )

    parser.add_argument(
        "--pages",
        default=None,
        help="Pages to process. Examples: 17-20 or 17,19,25",
    )

    parser.add_argument(
        "--no-reset",
        action="store_true",
        help="Do not clear the output directory before processing.",
    )

    parser.add_argument(
        "--no-ocr",
        action="store_true",
        help="Disable Tesseract OCR text extraction.",
    )

    parser.add_argument(
        "--run-omr",
        action="store_true",
        help=(
            "Run Audiveris OMR and generate ABC. "
            "Default is OFF for scanned/image PDFs."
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

    core.configure_paths(
        pdf_path=pdf_path,
        output_dir=output_dir
    )

    process_image_pdf(
        page_numbers=core.parse_page_numbers(
            args.pages
        ),
        reset_outputs=not args.no_reset,
        use_ocr=not args.no_ocr,
        run_omr=args.run_omr
    )
