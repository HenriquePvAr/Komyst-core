"""Unit tests for polygon-aware OCR tiling deduplication and Russian homoglyph normalization."""
from __future__ import annotations

import math

import numpy as np

from komyst.ocr.ocr_engine import (
    OCREngine,
    OCRLine,
    _box_from_poly,
    _boxes_overlap_ratio,
    _dedupe_ocr_lines,
    _deduplicate_tiled_ocr_lines,
    _duplicates_any_line,
    _normalize_russian_ocr_homoglyphs,
)


def _rotated_line(
    text: str,
    cx: float,
    cy: float,
    length: float,
    thickness: float,
    angle_deg: float,
    confidence: float = 0.95,
) -> OCRLine:
    rad = math.radians(angle_deg)
    tx, ty = math.cos(rad), math.sin(rad)
    nx, ny = -math.sin(rad), math.cos(rad)
    hl, ht = length / 2.0, thickness / 2.0
    corners = np.array(
        [
            [cx - hl * tx - ht * nx, cy - hl * ty - ht * ny],
            [cx + hl * tx - ht * nx, cy + hl * ty - ht * ny],
            [cx + hl * tx + ht * nx, cy + hl * ty + ht * ny],
            [cx - hl * tx + ht * nx, cy - hl * ty + ht * ny],
        ],
        dtype=np.float32,
    )
    polygon = np.round(corners).astype(np.int32)
    return OCRLine(
        text=text,
        confidence=confidence,
        polygon=polygon,
        box=_box_from_poly(polygon),
        raw_text=text,
    )


def _box_only_line(text: str, box: tuple[int, int, int, int], confidence: float = 0.95) -> OCRLine:
    return OCRLine(
        text=text,
        confidence=confidence,
        polygon=np.zeros((4, 2), dtype=np.int32),
        box=box,
        raw_text=text,
    )


def test_tilted_stacked_lines_with_high_aabb_overlap_are_preserved():
    angle = -25.0
    rad = math.radians(angle)
    nx, ny = -math.sin(rad), math.cos(rad)

    line_top = _rotated_line(
        "Первая очень длинная строка заголовка",
        cx=320,
        cy=220,
        length=440,
        thickness=28,
        angle_deg=angle,
    )
    line_mid = _rotated_line(
        "Вторая наклонная строка",
        cx=320 + 36 * nx,
        cy=220 + 36 * ny,
        length=360,
        thickness=28,
        angle_deg=angle,
    )
    line_bot = _rotated_line(
        "Третий комментарий",
        cx=320 + 72 * nx,
        cy=220 + 72 * ny,
        length=300,
        thickness=28,
        angle_deg=angle,
    )

    assert _boxes_overlap_ratio(line_mid.box, line_top.box) > 0.85
    assert _boxes_overlap_ratio(line_bot.box, line_mid.box) > 0.80

    kept, dropped = _deduplicate_tiled_ocr_lines([line_top, line_mid, line_bot])
    assert dropped == 0
    assert [ln.text for ln in kept] == [line_top.text, line_mid.text, line_bot.text]


def test_tilted_identical_short_stacked_lines_stay_distinct():
    angle = -28.0
    rad = math.radians(angle)
    nx, ny = -math.sin(rad), math.cos(rad)

    first = _rotated_line("АГА!", cx=300, cy=200, length=240, thickness=28, angle_deg=angle)
    second = _rotated_line(
        "АГА!",
        cx=300 + 38 * nx,
        cy=200 + 38 * ny,
        length=240,
        thickness=28,
        angle_deg=angle,
    )
    assert _boxes_overlap_ratio(first.box, second.box) >= 0.5

    kept, dropped = _deduplicate_tiled_ocr_lines([first, second])
    assert dropped == 0
    assert len(kept) == 2


def test_genuine_polygon_covered_tilted_fragment_is_still_dropped():
    angle = -22.0
    rad = math.radians(angle)
    tx, ty = math.cos(rad), math.sin(rad)

    whole = _rotated_line(
        "Полная наклонная строка текста",
        cx=320,
        cy=240,
        length=420,
        thickness=30,
        angle_deg=angle,
    )
    # A tile seam clipped the left 55% of the same rotated polygon.
    fragment = _rotated_line(
        "Полная наклонная",
        cx=320 - 95 * tx,
        cy=240 - 95 * ty,
        length=220,
        thickness=28,
        angle_deg=angle,
        confidence=0.80,
    )

    kept, dropped = _deduplicate_tiled_ocr_lines([whole, fragment])
    assert dropped == 1
    assert [ln.text for ln in kept] == [whole.text]


def test_fragment_filter_falls_back_to_aabb_when_polygons_are_degenerate():
    whole = _box_only_line("Длинная строка текста", (100, 100, 300, 40))
    fragment = _box_only_line("Длинная", (100, 100, 130, 40))
    other = _box_only_line("Другая строка", (100, 160, 260, 40))

    kept, dropped = _deduplicate_tiled_ocr_lines([whole, fragment, other])
    assert dropped == 1
    assert [ln.text for ln in kept] == ["Длинная строка текста", "Другая строка"]


def test_dedupe_ocr_lines_does_not_collapse_distinct_tilted_cyrillic_lines():
    angle = -24.0
    rad = math.radians(angle)
    nx, ny = -math.sin(rad), math.cos(rad)

    top = _rotated_line("Привет", cx=260, cy=180, length=240, thickness=28, angle_deg=angle)
    bottom = _rotated_line(
        "Пока",
        cx=260 + 36 * nx,
        cy=180 + 36 * ny,
        length=220,
        thickness=28,
        angle_deg=angle,
    )
    assert _boxes_overlap_ratio(top.box, bottom.box) >= 0.5
    assert not _duplicates_any_line(bottom, [top])

    deduped = _dedupe_ocr_lines([top, bottom])
    assert [ln.text for ln in deduped] == ["Привет", "Пока"]

    duplicate_top = _rotated_line("Привет!", cx=262, cy=181, length=238, thickness=28, angle_deg=angle)
    assert _duplicates_any_line(duplicate_top, [top])


def test_normalize_russian_ocr_homoglyphs_follows_each_words_unambiguous_letters():
    f = _normalize_russian_ocr_homoglyphs
    assert f("Шоу-6и3") == "Шоу-биз"  # и only exists in Cyrillic
    assert f("ΥΔЖУ") == "УДЖУ"
    assert f("Bcё") == "Всё"
    assert f("3ВУКИ") == "ЗВУКИ"
    assert f("Ну, не надо cpa3y так!") == "Ну, не надо сразу так!"
    assert f("Уджу из «Nеw Вlаск»") == "Уджу из «New Black»"  # N, w, l only exist in Latin
    assert f("«SТRЕЕТ ВОYS» №1") == "«STREET BOYS» №1"
    # Words drawn only in shared glyphs follow a Cyrillic line, or a Russian chapter.
    assert f("BAY, УДЖУ") == "ВАУ, УДЖУ"
    assert f("AX.") == "AX."
    assert f("AX.", assume_cyrillic=True) == "АХ."


def test_normalize_russian_ocr_homoglyphs_preserves_latin_brands_usernames_and_codes():
    preserved = [
        "New Black",
        "Current Life News",
        "news ME",
        "You Raise Me Up",
        "XOOX",
        "**dew12",
        "**aka00",
        "**bX",
        "**bX|XXXXOXXX:XX Ага, он хорош.",
        "XX",
        "OO",
        "O",
        "A",
        "3-й класс",
        "глава 6-го",
        "Т-34",
        "С-300",
        "формат MP3",
        "формат А3 и В6",
        "P.S. 3",
    ]
    for sample in preserved:
        assert _normalize_russian_ocr_homoglyphs(sample) == sample, f"altered {sample!r}"


def test_annotate_lines_normalizes_russian_homoglyphs_and_preserves_original_text():
    raw_samples = ["Шоу-6и3", "BE3ΔA", "ΥΔЖУ", "3ВУКИ", "AA?", "AX."]
    expected = ["Шоу-биз", "ВЕЗДА", "УДЖУ", "ЗВУКИ", "АА?", "АХ."]
    preserved = ["New Black", "Current Life News", "**dew12", "**bX"]

    ru_lines = [
        OCRLine(
            text=text,
            confidence=0.95,
            polygon=np.array([[0, 0], [100, 0], [100, 30], [0, 30]], dtype=np.int32),
            box=(0, 0, 100, 30),
            raw_text=text,
            original_text="",
            repaired_text=text,
        )
        for text in raw_samples + preserved
    ]
    annotated = OCREngine("ru", engine="rapidocr")._annotate_lines(ru_lines, page=1, engine="rapidocr")

    assert [ln.text for ln in annotated] == expected + preserved
    assert [ln.repaired_text for ln in annotated] == expected + preserved
    assert [ln.original_text for ln in annotated] == raw_samples + preserved

    en_lines = [
        OCRLine(
            text="BE3ΔA",
            confidence=0.95,
            polygon=np.array([[0, 0], [100, 0], [100, 30], [0, 30]], dtype=np.int32),
            box=(0, 0, 100, 30),
            raw_text="BE3ΔA",
        )
    ]
    OCREngine("en", engine="rapidocr")._annotate_lines(en_lines, page=1, engine="rapidocr")
    assert en_lines[0].text == "BE3ΔA"


def test_rapidocr_tall_strip_caps_tile_height_and_respects_custom_override(monkeypatch):
    # Outer detect_lines keeps TALL_IMAGE_TILE_MAX_HEIGHT = 4096 contract.
    outer_engine = OCREngine("ru", engine="rapidocr")
    outer_tiles = []

    def record_outer(tile_img, **_kwargs):
        outer_tiles.append(tile_img.shape[:2])
        return []

    monkeypatch.setattr(outer_engine, "_detect_lines_single", record_outer)
    outer_engine.detect_lines(np.zeros((5000, 720, 3), dtype=np.uint8), page=1)

    assert len(outer_tiles) == 2
    assert outer_engine.last_run_metadata["tall_image_tiling"]["tile_height"] == 4096

    # Inner _detect_with_rapidocr sub-tiles tall strips at RAPIDOCR_TALL_TILE_MAX_HEIGHT (1536)
    # and deduplicates overlap readings across sub-slices.
    default_engine = OCREngine("ru", engine="rapidocr")
    default_slices = []

    def record_default_slice(slice_img, upscale=False):
        default_slices.append((slice_img.shape[:2], upscale))
        if len(default_slices) == 1:
            return [_box_only_line("overlap line", (40, 1340, 200, 32), confidence=0.90)]
        if len(default_slices) == 2:
            return [
                _box_only_line("overlap line", (40, 60, 200, 32), confidence=0.95),
                _box_only_line("lower line", (40, 500, 200, 32), confidence=0.92),
            ]
        return []

    monkeypatch.setattr(default_engine, "_detect_with_rapidocr_slice", record_default_slice)
    merged = default_engine._detect_with_rapidocr(np.zeros((4096, 720, 3), dtype=np.uint8), upscale=False)

    assert len(default_slices) == 3
    assert all(
        h <= OCREngine.RAPIDOCR_TALL_TILE_MAX_HEIGHT and not up
        for (h, _w), up in default_slices
    )
    assert [ln.text for ln in merged] == ["overlap line", "lower line"]
    assert merged[0].box == (40, 1340, 200, 32)
    assert merged[0].confidence == 0.95
    assert merged[1].box == (40, 1780, 200, 32)

    # Custom RAPIDOCR_TALL_TILE_MAX_HEIGHT overrides are respected.
    custom_engine = OCREngine("ru", engine="rapidocr")
    custom_engine.RAPIDOCR_TALL_TILE_MAX_HEIGHT = 2400
    custom_slices = []

    def record_custom_slice(slice_img, upscale=False):
        custom_slices.append(slice_img.shape[:2])
        return []

    monkeypatch.setattr(custom_engine, "_detect_with_rapidocr_slice", record_custom_slice)
    custom_engine._detect_with_rapidocr(np.zeros((4096, 720, 3), dtype=np.uint8), upscale=False)

    assert custom_slices == [(2400, 720), (1952, 720)]


def test_deduplicate_tiled_ocr_lines_merges_near_identical_overlap_variants():
    # Near-identical overlap readings with 1-char OCR jitter must collapse to the higher-quality line.
    line_a = _box_only_line("ВАУ, УАЖУ", (220, 2640, 150, 44), confidence=0.678)
    line_b = _box_only_line("ВАУ, УДЖУ", (222, 2643, 147, 39), confidence=0.649)
    line_c = _box_only_line("ВЫЛОЖИЛ ПОСТ!", (184, 2679, 226, 38), confidence=0.946)
    deduped, removed = _deduplicate_tiled_ocr_lines([line_a, line_b, line_c])
    assert removed == 1
    assert [ln.text for ln in deduped] == ["ВАУ, УАЖУ", "ВЫЛОЖИЛ ПОСТ!"]

    # Prefer native Cyrillic reading over ASCII lookalike variant at same footprint.
    cyr = _box_only_line("РАСТЯНУТО", (115, 5313, 130, 29), confidence=0.614)
    lat = _box_only_line("PACTAHYTO", (117, 5316, 126, 24), confidence=0.695)
    deduped2, removed2 = _deduplicate_tiled_ocr_lines([lat, cyr])
    assert removed2 == 1
    assert [ln.text for ln in deduped2] == ["РАСТЯНУТО"]
