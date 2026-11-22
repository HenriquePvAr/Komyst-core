"""Unit tests for tilted UI card geometry, grouping, alignment, and rotated rendering."""
import test_support._test_bootstrap as _test_bootstrap  # noqa: F401
from test_support.offline_test_guard import install_offline_network_guard

install_offline_network_guard()

import math
from types import SimpleNamespace

import cv2
import numpy as np

import komyst.ocr.ocr_balloon as ob
from komyst.ocr.ocr_engine import OCRLine


def _rotated_rect_poly(cx: float, cy: float, w: float, h: float, angle_deg: float) -> np.ndarray:
    """Build clockwise 4-point polygon ``[p0, p1, p2, p3]`` rotated by ``angle_deg`` in image coords."""
    theta = math.radians(angle_deg)
    ux, uy = math.cos(theta), math.sin(theta)
    vx, vy = -math.sin(theta), math.cos(theta)
    hw, hh = w / 2.0, h / 2.0
    corners = [
        (cx - hw * ux - hh * vx, cy - hw * uy - hh * vy),
        (cx + hw * ux - hh * vx, cy + hw * uy - hh * vy),
        (cx + hw * ux + hh * vx, cy + hw * uy + hh * vy),
        (cx - hw * ux + hh * vx, cy - hw * uy + hh * vy),
    ]
    return np.array([[int(round(px)), int(round(py))] for px, py in corners], dtype=np.int32)


def _tilted_line_from_uv(
    text: str,
    u0: float,
    v0: float,
    w: float,
    h: float,
    angle_deg: float,
    origin_xy: tuple[float, float] = (120.0, 420.0),
    confidence: float = 0.96,
) -> OCRLine:
    """Create an ``OCRLine`` positioned in a card frame rotated by ``angle_deg``."""
    theta = math.radians(angle_deg)
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    ox, oy = origin_xy
    cu, cv = u0 + w / 2.0, v0 + h / 2.0
    cx = ox + cu * cos_t - cv * sin_t
    cy = oy + cu * sin_t + cv * cos_t
    poly = _rotated_rect_poly(cx, cy, w, h, angle_deg)
    x1, y1 = int(poly[:, 0].min()), int(poly[:, 1].min())
    x2, y2 = int(poly[:, 0].max()), int(poly[:, 1].max())
    return OCRLine(
        text=text,
        confidence=confidence,
        polygon=poly,
        box=(x1, y1, max(1, x2 - x1), max(1, y2 - y1)),
        raw_text=text,
        engine="rapidocr",
        page=1,
    )


def _draw_tilted_text_band(
    canvas: np.ndarray,
    line: OCRLine,
    angle_deg: float,
    text: str,
    fg_bgr: tuple[int, int, int] = (20, 20, 20),
    bg_bgr: tuple[int, int, int] | None = None,
) -> None:
    """Paint synthetic upright-font text onto ``canvas`` rotated to match ``line.polygon``."""
    poly = np.asarray(line.polygon, dtype=np.float32)
    dims = ob._polygon_edge_dims(line)
    assert dims is not None
    poly_w, poly_h, _dx, _dy = dims
    w = max(40, int(round(poly_w)))
    h = max(20, int(round(poly_h)))
    cx, cy = float(poly[:, 0].mean()), float(poly[:, 1].mean())

    strip = np.zeros((h + 24, w + 24, 3), dtype=np.uint8)
    if bg_bgr is not None:
        strip[:, :] = bg_bgr
    else:
        strip[:, :] = canvas[max(0, min(canvas.shape[0] - 1, int(round(cy)))),
                             max(0, min(canvas.shape[1] - 1, int(round(cx))))]
    font_scale = max(0.45, (h * 0.68) / 22.0)
    cv2.putText(
        strip,
        text,
        (10, 12 + int(round(h * 0.72))),
        cv2.FONT_HERSHEY_SIMPLEX,
        font_scale,
        fg_bgr,
        2,
        cv2.LINE_AA,
    )
    rot_m = cv2.getRotationMatrix2D(((w + 24) / 2.0, (h + 24) / 2.0), -angle_deg, 1.0)
    cos_a = abs(rot_m[0, 0])
    sin_a = abs(rot_m[0, 1])
    new_w = int(math.ceil((h + 24) * sin_a + (w + 24) * cos_a))
    new_h = int(math.ceil((h + 24) * cos_a + (w + 24) * sin_a))
    rot_m[0, 2] += new_w / 2.0 - (w + 24) / 2.0
    rot_m[1, 2] += new_h / 2.0 - (h + 24) / 2.0

    bg_val = tuple(int(v) for v in strip[0, 0])
    warped = cv2.warpAffine(strip, rot_m, (new_w, new_h), flags=cv2.INTER_LINEAR, borderValue=bg_val)
    mask_strip = np.full((h + 24, w + 24), 255, dtype=np.uint8)
    warped_mask = cv2.warpAffine(mask_strip, rot_m, (new_w, new_h), flags=cv2.INTER_NEAREST, borderValue=0)

    x0 = int(round(cx - new_w / 2.0))
    y0 = int(round(cy - new_h / 2.0))
    rx1, ry1 = max(0, x0), max(0, y0)
    rx2, ry2 = min(canvas.shape[1], x0 + new_w), min(canvas.shape[0], y0 + new_h)
    if rx2 > rx1 and ry2 > ry1:
        sub_m = warped_mask[ry1 - y0 : ry2 - y0, rx1 - x0 : rx2 - x0] > 128
        roi = canvas[ry1:ry2, rx1:rx2]
        roi[sub_m] = warped[ry1 - y0 : ry2 - y0, rx1 - x0 : rx2 - x0][sub_m]


def test_true_height_and_angle_on_tilted_polygons():
    for angle in (-20.0, -30.0):
        line = _tilted_line_from_uv("ТЕСТОВАЯ СТРОКА", 0.0, 0.0, 380.0, 33.0, angle)
        assert line.box[3] > 140
        true_h = ob._line_true_height(line)
        measured_ang = ob._line_angle_degrees(line)
        assert 31.0 <= true_h <= 35.0
        assert abs(measured_ang - angle) <= 1.0

    # Vertical CJK delegates to column width
    vert_line = OCRLine(
        text="すごい",
        confidence=0.95,
        polygon=np.array([[50, 50], [88, 50], [88, 220], [50, 220]], dtype=np.int32),
        box=(50, 50, 38, 170),
        raw_text="すごい",
    )
    assert ob._line_true_height(vert_line, vertical_source=True) == 38.0


def test_group_lines_separates_angle_mismatched_cards():
    article_lines = [
        _tilted_line_from_uv("Заголовок новости дня", 0.0, 0.0, 320.0, 34.0, -19.0, origin_xy=(100.0, 320.0)),
        _tilted_line_from_uv("Подробности события", 0.0, 44.0, 300.0, 34.0, -19.0, origin_xy=(100.0, 320.0)),
    ]
    comment_lines = [
        _tilted_line_from_uv("Обычный комментарий", 10.0, 70.0, 310.0, 32.0, -29.5, origin_xy=(120.0, 360.0)),
        _tilted_line_from_uv("Вторая строка карты", 10.0, 110.0, 290.0, 32.0, -29.5, origin_xy=(120.0, 360.0)),
    ]
    groups = ob._group_lines(article_lines + comment_lines)
    assert len(groups) == 2
    texts = {g.text for g in groups}
    assert "Заголовок новости дня Подробности события" in texts
    assert "Обычный комментарий Вторая строка карты" in texts


def test_group_lines_separates_stacked_tilted_comments_by_slanted_divider():
    page = np.full((760, 760, 3), 245, dtype=np.uint8)
    angle = -29.0
    origin = (100.0, 500.0)
    theta = math.radians(angle)
    cos_t, sin_t = math.cos(theta), math.sin(theta)

    def _to_xy(u: float, v: float) -> tuple[int, int]:
        return int(round(origin[0] + u * cos_t - v * sin_t)), int(round(origin[1] + u * sin_t + v * cos_t))

    top_1 = _tilted_line_from_uv("Первый комментарий", 0.0, 0.0, 260.0, 30.0, angle, origin_xy=origin)
    top_2 = _tilted_line_from_uv("строка два", 0.0, 36.0, 140.0, 30.0, angle, origin_xy=origin)
    bot_1 = _tilted_line_from_uv("Второй комментарий длинный", 0.0, 96.0, 340.0, 30.0, angle, origin_xy=origin)
    bot_2 = _tilted_line_from_uv("и продолжение", 0.0, 132.0, 180.0, 30.0, angle, origin_xy=origin)

    # Slanted -29 deg divider at v = 81 across the card width
    p_left = _to_xy(-10.0, 81.0)
    p_right = _to_xy(380.0, 81.0)
    cv2.line(page, p_left, p_right, (165, 165, 165), 2, cv2.LINE_AA)

    groups = ob._group_lines([top_1, top_2, bot_1, bot_2], image_bgr=page)
    assert len(groups) == 2
    assert {g.text for g in groups} == {
        "Первый комментарий строка два",
        "Второй комментарий длинный и продолжение",
    }


def test_group_lines_separates_consecutive_comment_handles():
    angle = -25.0
    origin = (90.0, 480.0)
    c1_handle = _tilted_line_from_uv("**user1 | 12.01 14:20", 0.0, 0.0, 220.0, 28.0, angle, origin_xy=origin)
    c1_body = _tilted_line_from_uv("Очень хороший выпуск.", 0.0, 34.0, 300.0, 28.0, angle, origin_xy=origin)
    c2_handle = _tilted_line_from_uv("**user2 | 12.01 14:25", 0.0, 72.0, 210.0, 28.0, angle, origin_xy=origin)
    c2_body = _tilted_line_from_uv("Согласен полностью с автором.", 0.0, 106.0, 360.0, 28.0, angle, origin_xy=origin)

    groups = ob._group_lines([c1_handle, c1_body, c2_handle, c2_body])
    assert len(groups) == 2
    assert groups[0].text == "**user1 | 12.01 14:20 Очень хороший выпуск."
    assert groups[1].text == "**user2 | 12.01 14:25 Согласен полностью с автором."
    # Flush-left alignment preserved in rotated frame
    assert ob._source_text_alignment(groups[0]) == "left"
    assert ob._source_text_alignment(groups[1]) == "left"


def test_tilted_reading_order_and_stack_alignment():
    angle = -25.0
    origin = (100.0, 450.0)
    frag_b = _tilted_line_from_uv("SECOND", 160.0, 0.0, 120.0, 30.0, angle, origin_xy=origin)
    frag_a = _tilted_line_from_uv("FIRST", 0.0, 2.0, 110.0, 30.0, angle, origin_xy=origin)
    row_2 = _tilted_line_from_uv("THIRD", 0.0, 42.0, 260.0, 30.0, angle, origin_xy=origin)
    ordered = ob.reading_order([row_2, frag_b, frag_a])
    assert [ln.text for ln in ordered] == ["FIRST", "SECOND", "THIRD"]

    # Stack alignment propagates left alignment to single-line tilted sibling
    g1 = ob.TextGroup(
        group_id="BALAO_1",
        lines=[
            _tilted_line_from_uv("First line long", 0.0, 0.0, 320.0, 28.0, angle, origin_xy=origin),
            _tilted_line_from_uv("Short", 0.0, 34.0, 120.0, 28.0, angle, origin_xy=origin),
        ],
    )
    g2 = ob.TextGroup(
        group_id="BALAO_2",
        lines=[
            _tilted_line_from_uv("Single sibling line", 2.0, 82.0, 220.0, 28.0, angle, origin_xy=origin),
        ],
    )
    ob._propagate_stack_alignment([g1, g2])
    assert ob._source_text_alignment(g2) == "left"


def test_unintelligible_source_text_skips_non_latin_script_with_ascii_handle():
    assert ob._ocr_unintelligible_source_text("**bX|XXXXOXXX:XX Ага, он хорош.") is False
    assert ob._ocr_unintelligible_source_text("**bX|XXXXQXXX:XX Ага, он хорош.") is False
    assert ob._ocr_unintelligible_source_text("XXXXQXXX") is True


def test_draw_group_translation_renders_rotated_tilted_card_within_bounds():
    angle = -25.0
    poly_h = 34.0
    poly_w = 340.0
    page_h, page_w = 600, 720
    clean_card = np.full((page_h, page_w, 3), 248, dtype=np.uint8)
    line = _tilted_line_from_uv(
        "АГА, ОН ХОРОШ!",
        0.0,
        0.0,
        poly_w,
        poly_h,
        angle,
        origin_xy=(160.0, 380.0),
    )
    # Axis-aligned height is inflated by tilt (~175 px) while true height is 34 px
    assert line.box[3] >= 165
    assert 32.0 <= ob._line_true_height(line) <= 35.0

    source_card = clean_card.copy()
    _draw_tilted_text_band(source_card, line, angle, "YES, HE IS GOOD!")

    group = ob.TextGroup(
        group_id="BALAO_1",
        lines=[line],
        text="YES, HE IS GOOD!",
        classification="speech",
        background_type="narration_box",
        inside_narration_box_like_region=True,
    )
    group.translation = "SIM, ELE É BOM!"
    group.translation_valid = True

    cap_h = ob._source_ink_cap_height(source_card, group)
    assert 10.0 <= cap_h <= poly_h * 1.15

    rendered = ob._draw_group_translation(clean_card.copy(), group, None, source_bgr=source_card)

    assert abs(group.rotation_deg - angle) <= 0.5
    assert 8 <= group.font_size <= 34
    assert group.text_overflow_ratio <= ob.config.MAX_TEXT_OVERFLOW_RATIO
    assert group.translation_valid is True
    assert group.translation_box is not None

    # Verify rendered ink sits inside the tilted OBB strip rather than horizontal axis-aligned corners
    diff = np.any(np.abs(rendered.astype(np.int16) - clean_card.astype(np.int16)) > 20, axis=2)
    assert int(np.count_nonzero(diff)) > 80
    ys, xs = np.nonzero(diff)
    theta = math.radians(angle)
    c_t, s_t = math.cos(theta), math.sin(theta)
    v_coords = -xs.astype(np.float32) * s_t + ys.astype(np.float32) * c_t
    _, v_min_poly, _, v_max_poly = ob._rotated_bounds_of_polygons([line.polygon], theta)
    # Ink v-span stays tight around the 34px card strip (+ padding), nowhere near 175px tall
    assert float(v_coords.max() - v_coords.min()) <= (v_max_poly - v_min_poly) + 20.0

    # Allowed mask & visual bounds gate accept the rotated render with zero outside-mask leaks
    allowed = ob._draw_allowed_group_mask(clean_card.shape, group)
    validated, summary = ob._enforce_visual_bounds(clean_card, rendered, allowed, group=group)
    assert summary["visual_validation_passed"] is True, summary
    assert summary["changed_pixels_outside_mask"] == 0
    assert validated is not None


def test_draw_group_translation_clamps_stacked_tilted_neighbors_in_rotated_frame():
    angle = -25.0
    origin = (140.0, 440.0)
    top_line = _tilted_line_from_uv("Первый комментарий", 0.0, 0.0, 320.0, 32.0, angle, origin_xy=origin)
    bot_line = _tilted_line_from_uv("Второй комментарий", 0.0, 38.0, 320.0, 32.0, angle, origin_xy=origin)
    page = np.full((640, 720, 3), 248, dtype=np.uint8)
    src = page.copy()
    _draw_tilted_text_band(src, top_line, angle, "First comment")
    _draw_tilted_text_band(src, bot_line, angle, "Second comment")

    g_top = ob.TextGroup(
        group_id="BALAO_1",
        lines=[top_line],
        text="Первый комментарий",
        classification="speech",
        background_type="narration_box",
    )
    g_top.translation = "PRIMEIRO COMENTÁRIO"
    g_top.translation_valid = True
    g_top.neighbor_group_polys = [np.asarray(bot_line.polygon, dtype=np.float32)]

    g_bot = ob.TextGroup(
        group_id="BALAO_2",
        lines=[bot_line],
        text="Второй комментарий",
        classification="speech",
        background_type="narration_box",
    )
    g_bot.translation = "SEGUNDO COMENTÁRIO"
    g_bot.translation_valid = True
    g_bot.neighbor_group_polys = [np.asarray(top_line.polygon, dtype=np.float32)]

    out_top = ob._draw_group_translation(page.copy(), g_top, None, source_bgr=src)
    out_bot = ob._draw_group_translation(page.copy(), g_bot, None, source_bgr=src)
    mask_top = np.any(np.abs(out_top.astype(np.int16) - page.astype(np.int16)) > 20, axis=2)
    mask_bot = np.any(np.abs(out_bot.astype(np.int16) - page.astype(np.int16)) > 20, axis=2)
    assert np.any(mask_top) and np.any(mask_bot)
    assert int(np.count_nonzero(mask_top & mask_bot)) == 0


def test_draw_group_translation_preserves_left_alignment_on_multiline_tilted_card():
    angle = -25.0
    origin = (120.0, 460.0)
    l1 = _tilted_line_from_uv("First line of comment", 0.0, 0.0, 320.0, 30.0, angle, origin_xy=origin)
    l2 = _tilted_line_from_uv("Second shorter", 0.0, 36.0, 180.0, 30.0, angle, origin_xy=origin)
    page = np.full((640, 720, 3), 248, dtype=np.uint8)
    src = page.copy()
    _draw_tilted_text_band(src, l1, angle, "First line of comment")
    _draw_tilted_text_band(src, l2, angle, "Second shorter")

    group = ob.TextGroup(
        group_id="BALAO_1",
        lines=[l1, l2],
        text="First line of comment Second shorter",
        classification="speech",
        background_type="narration_box",
    )
    group.translation = "Primeira linha do comentário.\nSegunda."
    group.translation_valid = True

    rendered = ob._draw_group_translation(page.copy(), group, None, source_bgr=src)
    assert group.typography_profile.get("alignment") == "left"
    assert abs(group.rotation_deg - angle) <= 0.5
    assert group.font_size <= 30
    allowed = ob._draw_allowed_group_mask(page.shape, group)
    _val, summary = ob._enforce_visual_bounds(page, rendered, allowed, group=group)
    assert summary["visual_validation_passed"] is True, summary


def test_classic_fill_is_trivially_safe_accepts_harmonic_and_low_std_ring():
    base = {
        "local_background_class": "gradient",
        "local_background_luminance_std": 8.5,
        "cleanup_fill_source": "harmonic_boundary_fill",
    }
    g = SimpleNamespace(background_metrics=dict(base), classification="speech", spatial_harmonic_gate_rejected=False)
    assert ob._classic_fill_is_trivially_safe(g) is True

    g_paper = SimpleNamespace(
        background_metrics={"local_background_class": "gradient", "local_background_luminance_std": 12.0,
                            "cleanup_fill_source": "white_enclosure_paper_median"},
        classification="speech",
        spatial_harmonic_gate_rejected=False,
    )
    assert ob._classic_fill_is_trivially_safe(g_paper) is True

    g_ring = SimpleNamespace(
        background_metrics={"local_background_class": "textured_art", "local_background_luminance_std": 8.9,
                            "cleanup_fill_source": "local_ring_median"},
        classification="speech",
        spatial_harmonic_gate_rejected=False,
    )
    assert ob._classic_fill_is_trivially_safe(g_ring) is True

    g_ring_noisy = SimpleNamespace(
        background_metrics={"local_background_class": "textured_art", "local_background_luminance_std": 9.5,
                            "cleanup_fill_source": "local_ring_median"},
        classification="speech",
        spatial_harmonic_gate_rejected=False,
    )
    assert ob._classic_fill_is_trivially_safe(g_ring_noisy) is False


def test_looks_like_noise_preserves_leading_asterisk_comment_handles():
    for handle in ("**akaOO", "**dew12", "**bws", "**abed", "**brnr", "**pnb"):
        assert ob._looks_like_noise(handle) is False, handle


def test_subtle_faint_slanted_divider_separates_tilted_comments():
    page = np.full((760, 760, 3), 246, dtype=np.uint8)
    angle = -30.0
    origin = (100.0, 520.0)
    theta = math.radians(angle)
    cos_t, sin_t = math.cos(theta), math.sin(theta)

    def _to_xy(u: float, v: float) -> tuple[int, int]:
        return int(round(origin[0] + u * cos_t - v * sin_t)), int(round(origin[1] + u * sin_t + v * cos_t))

    top = _tilted_line_from_uv("Сон Мёнджу?", 0.0, 0.0, 220.0, 30.0, angle, origin_xy=origin)
    bot = _tilted_line_from_uv("Ох, понятно теперь.", 0.0, 62.0, 260.0, 30.0, angle, origin_xy=origin)
    # Subtle faint grey 1px divider line (~20 delta)
    cv2.line(page, _to_xy(-8.0, 46.0), _to_xy(300.0, 46.0), (224, 224, 224), 1, cv2.LINE_AA)
    assert ob._divider_separates_lines(page, top.box, bot.box, poly_a=top.polygon, poly_b=bot.polygon) is True


def test_pale_grey_light_bg_ink_guard_keeps_legible_dark_fill(monkeypatch):
    page = np.full((120, 260, 3), 242, dtype=np.uint8)
    line = OCRLine("Комментарий", 0.95, np.array([[20, 30], [220, 30], [220, 70], [20, 70]], np.int32), (20, 30, 200, 40), "Комментарий")
    group = ob.TextGroup(group_id="G1", lines=[line], text="Комментарий", classification="speech")
    style = ob._text_style_for_region(page, (20, 30, 200, 40))

    # Pale grey (190) on 242 background without stroke -> rejected
    monkeypatch.setattr(
        ob,
        "extract_original_lettering_profile",
        lambda *_a, **_k: {
            "confidence": 0.9,
            "dominant_bgr": (190, 190, 190),
            "background_brightness": 242.0,
            "color_family": "white",
            "stroke_present": False,
            "stroke_width": 0,
            "glyph_occupancy": 0.15,
        },
    )
    prof_pale = ob.typography_profile_for_region(page, group, (20, 30, 200, 40), style=style)
    assert prof_pale["source_text_color_confident"] is False

    # Low-contrast grey (135) on 200 background (< 75 contrast) -> rejected
    monkeypatch.setattr(
        ob,
        "extract_original_lettering_profile",
        lambda *_a, **_k: {
            "confidence": 0.9,
            "dominant_bgr": (135, 135, 135),
            "background_brightness": 200.0,
            "color_family": "black",
            "stroke_present": False,
            "stroke_width": 0,
            "glyph_occupancy": 0.15,
        },
    )
    prof_low = ob.typography_profile_for_region(page, group, (20, 30, 200, 40), style=style)
    assert prof_low["source_text_color_confident"] is False


def test_tilted_caption_overlay_uses_rotated_obb_and_keeps_measured_style():
    angle = -25.0
    page = np.full((560, 680, 3), 245, dtype=np.uint8)
    line = _tilted_line_from_uv("Заголовок карточки", 0.0, 0.0, 300.0, 32.0, angle, origin_xy=(120.0, 360.0))
    src = page.copy()
    _draw_tilted_text_band(src, line, angle, "Card headline", fg_bgr=(25, 25, 25))
    group = ob.TextGroup(
        group_id="BALAO_1",
        lines=[line],
        text="Card headline",
        classification="speech",
        background_type="narration_box",
    )
    group.translation = "Título do cartão"
    group.translation_valid = True
    rendered = ob._draw_group_translation(page.copy(), group, None, strategy="caption_overlay", source_bgr=src)
    assert group.color_name != "caption_overlay"
    assert abs(group.rotation_deg - angle) <= 0.5
    assert np.any(rendered != page)


def test_single_row_nav_tabs_group_together_and_wrap_horizontally(monkeypatch):
    angle = -20.0
    origin = (80.0, 420.0)
    t1 = _tilted_line_from_uv("Айдолы", 0.0, 0.0, 82.0, 24.0, angle, origin_xy=origin)
    t2 = _tilted_line_from_uv("Шоу-биз", 96.0, 0.0, 96.0, 24.0, angle, origin_xy=origin)
    t3 = _tilted_line_from_uv("Рейтинги", 206.0, 0.0, 102.0, 24.0, angle, origin_xy=origin)

    groups = ob._group_lines([t1, t2, t3])
    assert len(groups) == 1
    group = groups[0]
    assert len(group.lines) == 3

    page = np.full((580, 640, 3), 245, dtype=np.uint8)
    src = page.copy()
    for ln in group.lines:
        _draw_tilted_text_band(src, ln, angle, "Tab")

    called_typographic = False

    def _forbid_typographic(*_a, **_k):
        nonlocal called_typographic
        called_typographic = True
        return ["should", "not", "wrap"]

    monkeypatch.setattr(ob, "typographic_wrap_lines", _forbid_typographic)
    monkeypatch.setattr(
        ob,
        "typography_profile_for_region",
        lambda *_a, **_k: {
            "font_class": "condensed_display",
            "font_role": "display",
            "fill_color": (20, 20, 20),
            "stroke_color": (20, 20, 20),
            "stroke_width": 0,
            "case_style": "preserve",
            "font_size_scale": 0.78,
        },
    )
    group.translation = "Ídolos Showbiz Rankings"
    group.translation_valid = True
    ob._draw_group_translation(page.copy(), group, None, source_bgr=src)
    assert called_typographic is False
    assert len(group.rendered_lines) == 1


def test_faded_dark_card_recovers_faint_white_strokes_inside_owned_poly():
    page = np.full((180, 320, 3), 146, dtype=np.uint8)
    poly = np.array([[40, 60], [260, 60], [260, 100], [40, 100]], dtype=np.int32)
    cv2.putText(page, "GOOD", (75, 90), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (166, 166, 166), 2, cv2.LINE_AA)
    line = OCRLine("GOOD", 0.9, poly, (40, 60, 220, 40), "GOOD")
    group = ob.TextGroup(group_id="D1", lines=[line], cleanup_lines=[line], text="GOOD")
    group.background_metrics = {
        "local_background_polarity": "light_text_on_dark_bg",
        "brightness_mean": 188.0,
        "dark_pixel_ratio": 0.05,
        "context_dark_pixel_ratio": 0.18,
    }
    # Seed source_mask only on part of the line so connected white strokes in owned_poly are recovered
    source_mask = np.zeros((180, 320), dtype=np.uint8)
    source_mask[75:85, 80:92] = 255
    detached, metrics = ob._detached_light_text_components_mask(page, group, source_mask)
    assert metrics["detached_text_components"] >= 1
    assert int(np.count_nonzero(detached)) > 0


def test_render_analyzed_image_exempts_uniform_solid_unknown_group(monkeypatch):
    page = np.full((180, 320, 3), 245, dtype=np.uint8)
    poly = np.array([[40, 60], [240, 60], [240, 96], [40, 96]], dtype=np.int32)
    cv2.putText(page, "HELLO", (55, 88), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (20, 20, 20), 2, cv2.LINE_AA)
    line = OCRLine("HELLO", 0.95, poly, (40, 60, 200, 36), "HELLO", metadata={"ocr_line_id": "u1"})
    group = ob.TextGroup(
        group_id="BALAO_6",
        lines=[line],
        cleanup_lines=[line],
        text="HELLO",
        classification="speech",
        sent_to_translation=True,
    )
    group.translation = "OLA"
    group.translation_valid = True
    group.background_type = "unknown"
    group.background_metrics = {
        "local_background_class": "solid_light",
        "local_background_spatial_class": "PROVEN_UNIFORM",
        "local_background_luminance_std": 1.2,
        "white_pixel_ratio": 0.9,
        "uniform_light": True,
    }

    cleanup_mask = np.zeros((180, 320), dtype=np.uint8)
    cleanup_mask[66:90, 50:190] = 255
    cleaned = np.full((180, 320, 3), 245, dtype=np.uint8)

    def _fake_remove(_curr, _orig, grp, strategy="primary", **_kw):
        grp.background_type = "unknown"
        grp.background_metrics = {
            "local_background_class": "solid_light",
            "local_background_spatial_class": "PROVEN_UNIFORM",
            "local_background_luminance_std": 1.2,
            "white_pixel_ratio": 0.9,
            "uniform_light": True,
            "cleanup_fill_source": "local_ring_median",
        }
        return cleaned.copy(), cleanup_mask.copy(), {
            "mask_valid": True,
            "background_type": "unknown",
            "text_component_pixels": 400,
            "lettering_refined_before_fill": True,
        }

    monkeypatch.setattr(ob, "_remove_text_for_group", _fake_remove)
    monkeypatch.setattr(ob, "_cleanup_strategies", lambda _g: ("primary",))
    monkeypatch.setattr(ob, "_edge_continuity_fidelity_findings", lambda *_a, **_k: {"edge_continuity": {}, "art_fidelity_uncertain": False})
    monkeypatch.setattr(ob, "_reconstruction_gate_failure", lambda *_a, **_k: "")
    monkeypatch.setattr(ob, "_uncovered_source_text_evidence", lambda *_a, **_k: {"source_text_pixels": 400, "uncovered_source_text_pixels": 0, "source_text_coverage": 1.0, "measured": True})
    monkeypatch.setattr(ob, "_source_removal_status", lambda *_a, **_k: ob.SOURCE_REMOVAL_VERIFIED)
    monkeypatch.setattr(ob, "_apply_cleanup_mask", lambda curr, *_a, **_k: cleaned.copy())
    monkeypatch.setattr(ob.source_completeness, "check_live_group", lambda *_a, **_k: {"status": "PASS"})
    monkeypatch.setattr(ob, "_grown_fill_mask", lambda _g, m: cv2.dilate(m, np.ones((3, 3), np.uint8), iterations=1))

    ob.render_analyzed_image(page.copy(), [line], [], [group], typeset=True)
    assert group.redrawn is True
    assert group.visual_attempts and group.visual_attempts[0].get("reason") != "complex_background_mask_exceeds_text_area_limit"


def _tilted_poly_from_center(cx, cy, w, h, angle_deg):
    import math
    import numpy as np

    theta = math.radians(angle_deg)
    c_t, s_t = math.cos(theta), math.sin(theta)
    hw, hh = w / 2.0, h / 2.0
    corners = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
    pts = np.array(
        [[cx + ux * c_t - vy * s_t, cy + ux * s_t + vy * c_t] for ux, vy in corners],
        dtype=np.float32,
    )
    xs, ys = pts[:, 0], pts[:, 1]
    x1, y1 = int(math.floor(float(xs.min()))), int(math.floor(float(ys.min())))
    x2, y2 = int(math.ceil(float(xs.max()))), int(math.ceil(float(ys.max())))
    return pts, (x1, y1, max(1, x2 - x1), max(1, y2 - y1))


def test_tilted_line_box_mask_uses_polygon_and_excludes_neighbor():
    import numpy as np
    from komyst.ocr.ocr_engine import OCRLine
    import komyst.ocr.ocr_balloon as ob

    own_poly, own_box = _tilted_poly_from_center(130.0, 100.0, 150.0, 24.0, -25.0)
    nb_poly, _ = _tilted_poly_from_center(148.0, 138.0, 150.0, 24.0, -25.0)
    own_line = OCRLine("Тест первой строки", 0.97, own_poly, own_box, "Тест первой строки", page=1)
    group = ob.TextGroup(
        group_id="g_own",
        lines=[own_line],
        text=own_line.text,
        classification="narration",
    )
    group.neighbor_group_polys = [nb_poly]
    base = np.zeros((220, 260), dtype=np.uint8)

    mask = ob._line_box_mask(group, base)
    assert mask is not None
    # Own polygon center is covered.
    assert mask[100, 130] == 255
    # Top-left corner of the large axis-aligned box is far outside the tilted line and stays 0.
    assert mask[own_box[1] + 1, own_box[0] + 1] == 0
    # Neighbor polygon pixels inside own AABB are preserved untouched.
    assert mask[138, 148] == 0


def test_uncovered_source_text_evidence_tilted_ignores_neighbor_and_detects_bright_on_fade():
    import cv2
    import numpy as np
    from komyst.ocr.ocr_engine import OCRLine
    import komyst.ocr.ocr_balloon as ob

    # Part A: Tilted line whose axis-aligned box overlaps an uncleaned neighbor block.
    poly, box = _tilted_poly_from_center(150.0, 110.0, 160.0, 26.0, -25.0)
    nb_poly, _ = _tilted_poly_from_center(168.0, 148.0, 140.0, 24.0, -25.0)
    img = np.full((240, 300, 3), 248, dtype=np.uint8)
    # Paint dark glyphs inside our tilted polygon on a temporary rotated patch.
    tile = np.full((60, 180, 3), 248, dtype=np.uint8)
    cv2.putText(tile, "HELLO", (15, 42), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (15, 15, 15), 3, cv2.LINE_AA)
    rot_m = cv2.getRotationMatrix2D((90, 30), 25.0, 1.0)
    glyph_layer = np.full_like(img, 248)
    warped = cv2.warpAffine(tile, rot_m, (180, 60), borderValue=(248, 248, 248))
    glyph_layer[80:140, 60:240] = warped
    dark_own = glyph_layer < 180
    img[dark_own] = glyph_layer[dark_own]
    # Paint uncleaned neighbor dark stroke inside own_box but outside own polygon.
    cv2.fillPoly(img, [np.round(nb_poly).astype(np.int32)], (20, 20, 20))

    cleaned = img.copy()
    mask = np.zeros(img.shape[:2], dtype=np.uint8)
    cv2.fillPoly(mask, [np.round(poly).astype(np.int32)], 255)
    mask = cv2.dilate(mask, np.ones((7, 7), np.uint8))
    cleaned[mask > 0] = 248

    line = OCRLine(
        "HELLO", 0.97, poly, box, "HELLO", page=1, metadata={"ocr_line_id": "t1"}
    )
    group = ob.TextGroup(group_id="g_tilt", lines=[line], text="HELLO", classification="narration")
    removal = ob._uncovered_source_text_evidence(img, cleaned, group, mask)
    assert removal["measured"] is True
    assert removal["source_text_coverage"] >= 0.95
    assert ob._source_removal_status(group, removal) == ob.SOURCE_REMOVAL_VERIFIED

    # Part B: Faint bright glyphs (~240) over light-grey gradient fade (170..202).
    fade = np.tile(np.linspace(172, 204, 100, dtype=np.uint8)[:, None], (1, 220))
    fade_bgr = np.repeat(fade[..., None], 3, axis=2)
    fade_with_text = fade_bgr.copy()
    cv2.putText(fade_with_text, "GOOD", (35, 64), cv2.FONT_HERSHEY_SIMPLEX, 1.15, (242, 242, 242), 3, cv2.LINE_AA)
    fbox = (25, 28, 155, 44)
    fpoly = np.array([[25, 28], [180, 28], [180, 72], [25, 72]], dtype=np.float32)
    fline = OCRLine("GOOD", 0.95, fpoly, fbox, "GOOD", page=1, metadata={"ocr_line_id": "f1"})
    fgroup = ob.TextGroup(group_id="g_fade", lines=[fline], text="GOOD", classification="narration")

    zero_mask = np.zeros(fade_bgr.shape[:2], dtype=np.uint8)
    uncovered = ob._uncovered_source_text_evidence(fade_with_text, fade_with_text.copy(), fgroup, zero_mask)
    assert uncovered["measured"] is True
    assert uncovered["source_text_coverage"] < 0.15
    assert ob._source_removal_status(fgroup, uncovered) == ob.SOURCE_REMOVAL_REJECTED

    stroke_mask = ((cv2.cvtColor(fade_with_text, cv2.COLOR_BGR2GRAY) >= 220)).astype(np.uint8) * 255
    stroke_mask = cv2.dilate(stroke_mask, np.ones((5, 5), np.uint8))
    covered = ob._uncovered_source_text_evidence(fade_with_text, fade_bgr, fgroup, stroke_mask)
    assert covered["measured"] is True
    assert covered["source_text_coverage"] >= 0.90
    assert ob._source_removal_status(fgroup, covered) == ob.SOURCE_REMOVAL_VERIFIED


def test_component_text_mask_catches_bright_glyphs_on_light_grey_fade():
    import cv2
    import numpy as np
    from komyst.ocr.ocr_engine import OCRLine
    import komyst.ocr.ocr_balloon as ob

    fade = np.tile(np.linspace(170, 204, 110, dtype=np.uint8)[:, None], (1, 220))
    img = np.repeat(fade[..., None], 3, axis=2)
    cv2.putText(img, "GOOD", (35, 68), cv2.FONT_HERSHEY_SIMPLEX, 1.15, (242, 242, 242), 3, cv2.LINE_AA)
    bright_glyphs = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) >= 225
    box = (25, 30, 155, 44)
    poly = np.array([[25, 30], [180, 30], [180, 74], [25, 74]], dtype=np.float32)
    line = OCRLine("GOOD", 0.95, poly, box, "GOOD", page=1)
    group = ob.TextGroup(group_id="g_fade_m", lines=[line], text="GOOD", classification="narration")

    maximum = np.full(img.shape[:2], 255, dtype=np.uint8)
    mask, metrics = ob._component_text_mask(img, group, maximum, strategy="primary")
    assert metrics["text_component_pixels"] > 0
    covered_ratio = float(np.count_nonzero((mask > 0) & bright_glyphs)) / max(1, int(np.count_nonzero(bright_glyphs)))
    assert covered_ratio >= 0.80


def test_legible_source_residual_tilted_masks_neighbor_outside_corridor(monkeypatch):
    import cv2
    import numpy as np
    from komyst.ocr.ocr_engine import OCRLine
    import komyst.ocr.ocr_balloon as ob

    monkeypatch.setattr(ob.config, "CLEAN_RESIDUAL_OCR_CHECK", True)
    poly, box = _tilted_poly_from_center(150.0, 110.0, 170.0, 26.0, -22.0)
    nb_poly, _ = _tilted_poly_from_center(170.0, 146.0, 130.0, 24.0, -22.0)
    cleaned = np.full((240, 320, 3), 248, dtype=np.uint8)
    # Paint dark neighbor text inside tilted AABB corner outside owned corridor.
    cv2.fillPoly(cleaned, [np.round(nb_poly).astype(np.int32)], (20, 20, 20))

    line = OCRLine("СОН МЁНДЖУ", 0.96, poly, box, "СОН МЁНДЖУ", page=1)
    group = ob.TextGroup(
        group_id="g_res",
        lines=[line],
        text="Сон Мёнджу!",
        classification="narration",
    )
    group.ocr_lang = "ru"

    seen_corner_values = []

    def fake_reocr(_engines, crop, **_kwargs):
        # Corner containing neighbor text (~[146, 170] -> shifted into crop) must be masked to corridor median (~248).
        nb_item = OCRLine("Мёнджу", 0.95, nb_poly, (crop.shape[1] - 40, crop.shape[0] - 26, 30, 16), "Мёнджу", page=1)
        # Estimate bottom-right corner brightness inside AABB outside corridor.
        seen_corner_values.append(int(np.min(crop[-30:, -50:])))
        return [("stub", "Мёнджу", 0.95, [nb_item])]

    monkeypatch.setattr(ob, "_RESIDUAL_OCR_ENGINES", ["stub"])
    monkeypatch.setattr(ob, "_reocr_crop_candidates", fake_reocr)

    res = ob._legible_source_residual(cleaned, group)
    assert res["status"] == "not_legible"
    assert seen_corner_values and min(seen_corner_values) >= 200


def test_tilted_card_border_corridor_avoids_false_boundary_conflict():
    import cv2
    import numpy as np
    from komyst.ocr.ocr_engine import OCRLine
    import komyst.ocr.ocr_balloon as ob

    poly, box = _tilted_poly_from_center(180.0, 130.0, 190.0, 30.0, -19.0)
    img = np.full((260, 360, 3), 248, dtype=np.uint8)
    # Slanted dark card border running 18px above the tilted text line (inside its axis-aligned bbox!).
    rad = np.deg2rad(-19.0)
    dx, dy = np.cos(rad) * 140.0, np.sin(rad) * 140.0
    nx, ny = -np.sin(rad) * -32.0, np.cos(rad) * -32.0
    p1 = (int(round(180 + nx - dx)), int(round(130 + ny - dy)))
    p2 = (int(round(180 + nx + dx)), int(round(130 + ny + dy)))
    cv2.line(img, p1, p2, (18, 18, 18), 3, cv2.LINE_AA)
    # Dark text glyphs inside the tilted polygon.
    tile = np.full((70, 210, 3), 248, dtype=np.uint8)
    cv2.putText(tile, "REPORT", (25, 46), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (12, 12, 12), 3, cv2.LINE_AA)
    warped = cv2.warpAffine(tile, cv2.getRotationMatrix2D((105, 35), 19.0, 1.0), (210, 70), borderValue=(248, 248, 248))
    mask_w = warped < 180
    roi_dst = img[95:165, 75:285]
    roi_dst[mask_w] = warped[mask_w]

    line = OCRLine("REPORT", 0.96, poly, box, "REPORT", page=1)
    group = ob.TextGroup(
        group_id="g_b2",
        lines=[line],
        text="REPORT",
        classification="narration",
        background_type="unknown",
    )
    _clean, _mask, metrics = ob._remove_text_for_group(img.copy(), img, group, strategy="primary")
    assert metrics.get("reason") != "GLYPH_ART_BOUNDARY_UNCERTAIN"
    assert metrics["mask_valid"] is True


def test_refine_classification_preserves_cyrillic_comment_with_ascii_handle():
    import numpy as np
    from komyst.ocr.ocr_engine import OCRLine
    import komyst.ocr.ocr_balloon as ob

    lines = [
        OCRLine("**dew12|Xx.Xx.xxxxXx:xx", 0.95, np.array([[186, 4742], [430, 4690], [438, 4726], [194, 4778]], np.float32), (186, 4690, 252, 88), "**dew12|Xx.Xx.xxxxXx:xx", page=1),
        OCRLine("Он притворяется простым смертным,", 0.97, np.array([[200, 4790], [500, 4720], [508, 4754], [208, 4824]], np.float32), (200, 4720, 308, 104), "Он притворяется простым смертным,", page=1),
        OCRLine("имея столько денег? Это просто смешно!", 0.97, np.array([[207, 4830], [540, 4755], [548, 4790], [215, 4865]], np.float32), (207, 4755, 341, 110), "имея столько денег? Это просто смешно!", page=1),
    ]
    group = ob.TextGroup(
        group_id="g_b17",
        lines=lines,
        text=" ".join(l.text for l in lines),
        classification="narration",
        region_type="narration",
        background_type="speed_lines",
        angle_degrees=-16,
        background_metrics={
            "image_width": 720,
            "image_height": 10000,
            "white_pixel_ratio": 0.015,
            "saturation_mean": 73.0,
            "edge_density": 0.11,
            "local_texture_mean": 10.4,
        },
    )
    group.ocr_lang = "ru"
    ob._refine_classification_with_background(group)
    assert group.classification == "narration"
    assert not group.ignored


def test_looks_like_noise_and_sfx_policy_handle_comment_handles(monkeypatch):
    import numpy as np
    from komyst.ocr.ocr_engine import OCRLine
    import komyst.ocr.ocr_balloon as ob

    assert ob._looks_like_noise("**btXX.XX.XXXXX:Xx") is False
    assert ob._looks_like_noise("**dew12|Xx.Xx.xxxxXx:xx") is False
    assert ob._looks_like_noise("XKQPTZX") is True

    monkeypatch.setattr(ob.config, "TRANSLATE_SFX", False)
    line = OCRLine("**pnb", 0.95, np.array([[26, 3484], [89, 3484], [89, 3515], [26, 3515]], np.float32), (26, 3484, 63, 31), "**pnb", page=1)
    group = ob.TextGroup(
        group_id="g_pnb",
        lines=[line],
        text="**pnb",
        classification="speech",
        background_type="textured_art",
    )
    ob._apply_disabled_sfx_policy(group)
    assert group.classification == "speech"


def test_learned_last_resort_clean_rejects_low_coverage_even_if_residual_not_legible(monkeypatch):
    import numpy as np
    from komyst.ocr.ocr_engine import OCRLine
    import komyst.ocr.ocr_balloon as ob

    img = np.full((120, 220, 3), 185, dtype=np.uint8)
    line = OCRLine("Ага, он хорош.", 0.95, np.array([[20, 30], [180, 30], [180, 62], [20, 62]], np.float32), (20, 30, 160, 32), "Ага, он хорош.", page=1)
    group = ob.TextGroup(
        group_id="g_llrc",
        lines=[line],
        text="Ага, он хорош.",
        classification="narration",
        background_type="unknown",
    )
    group.ocr_lang = "ru"
    mask = np.zeros(img.shape[:2], dtype=np.uint8)
    mask[35:55, 25:170] = 255

    monkeypatch.setattr(ob.config, "CLEAN_LEARNED_LAST_RESORT", True)
    monkeypatch.setattr(ob.config, "ADVANCED_ART_INPAINTING", True)
    monkeypatch.setattr(ob, "_learned_inpaint", lambda *_a, **_k: img.copy())
    monkeypatch.setattr(
        ob,
        "_uncovered_source_text_evidence",
        lambda *_a, **_k: {
            "measured": True,
            "source_text_pixels": 400,
            "uncovered_source_text_pixels": 345,
            "source_text_coverage": 0.1375,
            "source_owned_geometry_coverage": 0.1375,
        },
    )
    monkeypatch.setattr(ob, "_source_removal_status", lambda *_a, **_k: ob.SOURCE_REMOVAL_REJECTED)
    monkeypatch.setattr(ob, "_legible_source_residual", lambda *_a, **_k: {"status": "not_legible"})

    out = ob._learned_last_resort_clean(img.copy(), img, group, mask)
    assert out["cleaned"] is None
    assert out["attempt"]["reason"] == "learned_last_resort_source_still_present"


def test_mixed_cyrillic_with_latin_handle_scores_non_latin_and_preserves_word_signature():
    from komyst.ocr.ocr_engine import OCRLine
    import komyst.ocr.ocr_balloon as ob

    handle_line = OCRLine("**btXX.XX.XXXXX:Xx Ага,он хорош.", 0.94, np.array([[256, 4955], [480, 4955], [480, 5084], [256, 5084]], np.float32), (256, 4955, 224, 129), "**btXX.XX.XXXXX:Xx Ага,он хорош.", page=1)
    g1 = ob.TextGroup(group_id="BALAO_19", lines=[handle_line], text="**btXX.XX.XXXXX:Xx Ага,он хорош.", classification="narration", background_type="dark")
    g1.ocr_lang = "ru"
    score1, reasons1 = ob.score_group_ocr_quality(g1)
    assert reasons1 == ["non_latin_script"]
    assert score1 >= 0.8

    brand_line = OCRLine("комната «New Black»", 0.93, np.array([[46, 1415], [363, 1415], [363, 1527], [46, 1527]], np.float32), (46, 1415, 317, 112), "комната «New Black»", page=9)
    g2 = ob.TextGroup(group_id="BALAO_3", lines=[brand_line], text="комната «New Black»", classification="narration", background_type="light")
    g2.ocr_lang = "ru"
    score2, reasons2 = ob.score_group_ocr_quality(g2)
    assert reasons2 == ["non_latin_script"]
    assert score2 >= 0.8

    assert ob._source_recovery_normalized("**btXX.XX.XXXXX:Xx Ага,он хорош.") == "BTXXXXXXXXXXXАГАОНХОРОШ"
    assert ob._source_recovery_word_signature("комната «New Black»") == "КОМНАТА|NEW|BLACK"


def test_short_header_and_same_row_grouping_isolates_standalone_url():
    def _mk(text, box):
        x, y, w, h = box
        return OCRLine(text, 0.95, np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], np.float32), box, text, page=4)

    img = np.full((350, 720, 3), 248, dtype=np.uint8)
    lines = [
        _mk("P.S.2", (298, 35, 86, 42)),
        _mk("В ссылке", (169, 95, 129, 38)),
        _mk("была опечатка!", (290, 96, 267, 36)),
        _mk("Вот оригинал!", (254, 154, 194, 45)),
        _mk("http://yoxx.be/xxxxxxx", (202, 211, 293, 42)),
    ]
    groups = ob._group_lines(lines, page_index=4, image_bgr=img)
    assert len(groups) == 2
    assert groups[0].text == "P.S.2 В ссылке была опечатка! Вот оригинал!"
    assert groups[1].text == "http://yoxx.be/xxxxxxx"


def test_plain_light_lettering_on_dark_clears_stylized_blue_glow(monkeypatch):
    line = OCRLine("Главная События", 0.95, np.array([[40, 40], [340, 40], [340, 80], [40, 80]], np.float32), (40, 40, 300, 40), "Главная События", page=1)
    group = ob.TextGroup(group_id="g_nav", lines=[line], text="Главная События", classification="narration", background_type="textured_art")
    img = np.full((140, 400, 3), (45, 22, 35), dtype=np.uint8)
    cv2.putText(img, "MAIN EVENTS", (50, 72), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (217, 196, 215), 2, cv2.LINE_AA)

    monkeypatch.setattr(
        ob,
        "_typography_profile_for_region",
        lambda *_a, **_k: {
            "visual_class": "mystic_blue_system",
            "text_role": "narration",
            "font_class": "sans",
            "fill_color": (215, 196, 217),
            "stroke_color": (26, 86, 160),
            "stroke_width": 2,
            "glow_color": (58, 160, 255),
            "glow_strength": 5,
            "plain_lettering": False,
        },
    )
    monkeypatch.setattr(
        ob,
        "extract_original_lettering_profile",
        lambda *_a, **_k: {
            "dominant_bgr": (217, 196, 215),
            "confidence": 0.9,
            "color_family": "white",
            "background_brightness": 40.0,
            "glyph_occupancy": 0.12,
            "stroke_present": True,
            "stroke_color": (120, 100, 120),
            "stroke_width": 2,
            "stroke_confidence": 0.4,
            "measured_neutral_glow": False,
        },
    )
    monkeypatch.setattr(ob, "extract_glyph_style_profile", lambda *_a, **_k: {"confidence": 0.0})
    monkeypatch.setattr(ob, "extract_drop_shadow_profile", lambda *_a, **_k: {"shadow_present": False, "confidence": 0.0})

    profile = ob.typography_profile_for_region(img, group, (40, 40, 300, 40))
    assert profile["stroke_width"] == 0
    assert profile["glow_color"] is None
    assert profile["plain_lettering"] is True


def test_left_edge_draw_box_clamps_rendered_text_inside_page():
    img = np.full((120, 500, 3), 240, dtype=np.uint8)
    line = OCRLine("NEWBLACK_другие посты", 0.95, np.array([[22, 40], [391, 40], [391, 81], [22, 81]], np.float32), (22, 40, 369, 41), "NEWBLACK_другие посты", page=4)
    group = ob.TextGroup(group_id="g_edge", lines=[line], text="NEWBLACK_другие посты", classification="narration", background_type="textured_art")
    group.translation = "NEWBLACK_outras postagens _Uju"
    ob._draw_group_translation(img.copy(), group, None)
    assert group.translation_valid is True
    assert group.translation_box[0] >= 2


def test_split_url_fragments_merge_with_each_other_and_stay_isolated_from_prose():
    def _mk(text, box):
        x, y, w, h = box
        return OCRLine(text, 0.95, np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], np.float32), box, text, page=4)

    img = np.full((350, 720, 3), 248, dtype=np.uint8)
    lines = [
        _mk("P.S.2", (298, 20, 86, 42)),
        _mk("В ссылке", (169, 80, 129, 38)),
        _mk("была опечатка!", (290, 81, 267, 36)),
        _mk("Вот оригинал!", (254, 139, 194, 45)),
        _mk("http:/", (200, 194, 81, 45)),
        _mk("/yoxx.be/x", (273, 189, 135, 57)),
        _mk("P.S. 3", (311, 250, 79, 41)),
        _mk("Нет, пожалуйста", (162, 296, 232, 46)),
    ]
    groups = ob._group_lines(lines, page_index=4, image_bgr=img)
    texts = [g.text for g in groups]
    assert "http:/ /yoxx.be/x" in texts
    assert not any("Вот оригинал!" in t and "yoxx.be" in t for t in texts)
    assert not any("P.S. 3" in t and "yoxx.be" in t for t in texts)


def test_smooth_pastel_reconstruction_and_same_row_caption_guard(monkeypatch):
    bg_smooth = {
        "local_background_spatial_class": "SMOOTH_NONUNIFORM",
        "local_background_class": "textured_art",
        "local_background_spatial_plane_residual": 0.316,
        "local_background_spatial_edge_fraction": 0.0,
        "local_background_luminance_std": 3.847,
        "background_edge_density": 0.0,
        "cleanup_fill_source": "harmonic_boundary_fill",
    }
    assert ob._ring_proven_smooth_surface(bg_smooth) is True

    g = ob.TextGroup(group_id="g_smooth", lines=[], text="test", background_type="textured_art")
    g.background_metrics = dict(bg_smooth)
    assert ob._broad_mask_reconstructed(g, {"mask_valid": True, "inpaint_method": "harmonic_boundary_fill"}) is True

    g_learned = ob.TextGroup(group_id="g_learned", lines=[], text="test", background_type="textured_art")
    g_learned.background_metrics = {"cleanup_fill_source": "learned_texture_fill"}
    assert ob._broad_mask_reconstructed(g_learned, {"mask_valid": True}) is True

    # Same-row word fragments must not dispatch into per-line rotated caption tiles
    def _mk(text, box):
        x, y, w, h = box
        return OCRLine(text, 0.95, np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], np.float32), box, text, page=8)

    lines = [
        _mk("Ну, не надо", (58, 40, 160, 44)),
        _mk("Так", (209, 48, 54, 30)),
        _mk("сразу,", (255, 46, 85, 35)),
    ]
    g_words = ob.TextGroup(group_id="g_words", lines=lines, text="Ну, не надо Так сразу,", classification="narration", background_type="textured_art")
    g_words.background_metrics = dict(bg_smooth)
    g_words.translation = "Bem, não seja assim tão rápido."
    assert ob._group_has_same_row_word_fragments(g_words) is True
    called = {"rotated": False, "caption_style": False}
    monkeypatch.setattr(ob, "_draw_rotated_caption_translation", lambda *_a, **_k: called.__setitem__("rotated", True))
    monkeypatch.setattr(ob, "_caption_overlay_text_style", lambda *_a, **_k: called.__setitem__("caption_style", True))
    img = np.full((140, 420, 3), (154, 221, 255), dtype=np.uint8)
    ob._draw_group_translation(img, g_words, None, strategy="caption_overlay")
    assert called["rotated"] is False
    assert called["caption_style"] is False


def test_rejected_preflight_retries_preserve_render_signature(monkeypatch):
    from komyst.pipeline import benchmark_pipeline as bp

    g = ob.TextGroup(group_id="g_sig", lines=[], text="SOURCE TEXT")
    g.translation = "TRADUÇÃO INICIAL"
    g.translation_candidate = "TRADUÇÃO INICIAL"
    g.translation_valid = True
    g.translation_validation_reason = "ok"
    before = bp._translation_render_signature([g])

    class _FakeTranslator:
        def translate_strict(self, *_a, **_k):
            return "TRADUÇÃO MUITO LONGA PARA SER ACEITA NO RETRY DO PREFLIGHT"

    monkeypatch.setattr(bp, "apply_group_translations", lambda groups, vals: setattr(groups[0], "translation", vals[0]) or setattr(groups[0], "translation_candidate", vals[0]))
    records = []
    retried = bp._retry_layout_overflow_translations([g], _FakeTranslator(), records)
    assert retried == 0
    assert bp._translation_render_signature([g]) == before

    g.translation_validation_reason = "ok"
    g.visual_attempts = [{"reason": "source_tokens_detected_after_render", "post_render_ocr": {"residual_source_tokens": ["SOURCE"]}}]
    class _ResidualTranslator:
        def translate_strict(self, *_a, **_k):
            return "TRADUÇÃO COM SOURCE AINDA PRESENTE"

    retried2 = bp._retry_residual_source_translations([g], _ResidualTranslator(), records)
    assert retried2 == 0
    assert bp._translation_render_signature([g]) == before
    assert g.translation_validation_reason == "ok"

