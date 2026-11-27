"""P19 10F safety RED: rejected recovery evidence must eventually route to review.

The test intentionally remains RED until the later 10G safety patch.  It only
asserts the safety outcome; it does not require the recovery text to win.
"""
import test_support._test_bootstrap as _test_bootstrap  # noqa: F401

import unittest
from unittest.mock import patch
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import komyst.config.settings as config
import komyst.ocr.ocr_balloon as ocr_balloon
from komyst.ocr.ocr_balloon import (
    TextGroup,
    apply_rapidocr_region_recovery,
    enforce_rapidocr_quality_gate,
    score_group_ocr_quality,
)
from komyst.ocr.ocr_engine import OCRLine


def _line(text, confidence, box=(20, 20, 300, 40)):
    x, y, w, h = box
    polygon = np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], dtype=np.int32)
    return OCRLine(text=text, confidence=confidence, polygon=polygon, box=box,
                   raw_text=text, engine="rapidocr", page=19)


class _RejectedRecoveryEngine:
    def __init__(self, result):
        self.result = result

    def __call__(self, *args, **kwargs):
        return self

    def detect_lines(self, crop, **kwargs):
        return [self.result]


class P19UnresolvedRecoverySafetyRedTests(unittest.TestCase):
    def test_new_ambiguity_from_real_variant_vote_preserves_source_and_requires_review(self):
        text = "DID YOU juST SAY SHE CAN DO IT?"
        compact = "DID YOU JUST SAYSHE CAN DO IT?"
        line = _line(text, 0.95)
        line.metadata = {"ocr_line_id": "original", "ocr_lang": "eng"}
        primary = TextGroup(group_id="original", lines=[line], text=text, classification="speech", source_engine="rapidocr")
        primary.canonical_source_text = text
        primary.source_repairs = ("previous_repair",)
        previous_recovery = {"trusted": True, "canonical_source": text}
        primary.source_recovery = previous_recovery.copy()
        primary.quality_score, primary.quality_reasons = score_group_ocr_quality(primary)
        self.assertIn("short_malformed_case_ocr_artifact", primary.quality_reasons)
        self.assertNotIn("ambiguous_word_boundaries", primary.quality_reasons)
        candidate = TextGroup(group_id="candidate", lines=[_line(compact, 0.95)], text=compact,
                              classification="speech", source_engine="rapidocr")
        candidate.quality_score, candidate.quality_reasons = score_group_ocr_quality(candidate)
        page = Image.new("RGB", (420, 160), "white")
        font = ImageFont.truetype(str(Path(__file__).resolve().parents[1] / "assets/fonts/patrickhand-regular.ttf"), 18)
        ImageDraw.Draw(page).text((20, 26), text, font=font, fill="black")
        image = np.asarray(page)
        x, y, w, _ = ocr_balloon._fallback_crop_box(primary, image.shape)

        def read(pixels, **_kwargs):
            scale = pixels.shape[1] // w
            lx, ly, lw, lh = line.box
            return [_line(compact, 0.95, tuple(value * scale for value in (lx - x, ly - y, lw, lh)))]

        class StubRapidOCR:
            def __init__(self, *_args, **_kwargs):
                pass

            detect_lines = staticmethod(read)
            _detect_with_rapidocr = staticmethod(read)

        with (
            patch.object(config, "OCR_ENGINE", "rapidocr"),
            patch.object(config, "RAPIDOCR_REGION_RECOVERY", True),
            patch.object(ocr_balloon, "OCREngine", StubRapidOCR),
            patch.object(ocr_balloon, "_candidate_groups_for_fallback", return_value=[candidate]),
        ):
            lines, [record] = apply_rapidocr_region_recovery(image, [line], [primary], "eng", 1)
            enforce_rapidocr_quality_gate([primary])
            rebuilt = TextGroup(group_id="regrouped", lines=[line], text=text, classification="speech", source_engine="rapidocr")
            rebuilt.quality_score, rebuilt.quality_reasons = score_group_ocr_quality(rebuilt)
            ocr_balloon.carry_source_variant_review([primary], [rebuilt])
            ocr_balloon.apply_variant_votes([rebuilt])
            enforce_rapidocr_quality_gate([rebuilt])

        self.assertEqual(record["reason"], "ambiguous_word_boundaries")
        self.assertFalse(record["variant_vote"]["trusted"])
        self.assertEqual((primary.text, primary.canonical_source_text), (text, text))
        self.assertEqual(primary.source_repairs, ("previous_repair",))
        self.assertEqual(primary.source_recovery, previous_recovery)
        self.assertIs(lines[0], line)
        self.assertEqual(line.metadata, {"ocr_line_id": "original", "ocr_lang": "eng"})
        self.assertTrue(primary.manual_review_required)
        self.assertEqual(primary.quality_evidence["source_recovery_reason"], "ambiguous_word_boundaries")
        self.assertTrue(rebuilt.manual_review_required)
        self.assertEqual(rebuilt.quality_evidence["source_recovery_reason"], "ambiguous_word_boundaries")

    def test_repeated_line_confidence_conflict_requires_new_detailed_evidence(self):
        for voted, accepted in [("SHE WAS ABOLT TO LEAVE.", False), ("SHE WAS ABOUT TO LEAVE.", True)]:
            with self.subTest(voted=voted):
                reading = "SHE WAS A BOLT TO LEAVE."
                primary_line = _line(reading, 0.9)
                candidate_line = _line(reading, 0.91)
                groups = [TextGroup(group_id=name, lines=[line], text=reading, classification="speech",
                                    inside_balloon_like_region=True, source_engine="rapidocr")
                          for name, line in [("PRIMARY", primary_line), ("CANDIDATE", candidate_line)]]
                for group in groups:
                    group.quality_score = 0.58
                    group.quality_reasons = ["cross_line_lexical_confidence_disagreement"]
                primary, candidate = groups
                with (
                    patch.object(config, "OCR_ENGINE", "rapidocr"),
                    patch.object(config, "RAPIDOCR_REGION_RECOVERY", True),
                    patch.object(ocr_balloon, "OCREngine", _RejectedRecoveryEngine(candidate_line)),
                    patch.object(ocr_balloon, "_candidate_groups_for_fallback", return_value=[candidate]),
                    patch.object(ocr_balloon, "recover_source_with_rapidocr_variants", return_value={
                        "trusted": True, "canonical_source": voted, "agreement_count": 2,
                        "reason": "variant_agreement",
                    }) as vote,
                ):
                    _, records = apply_rapidocr_region_recovery(
                        np.full((160, 420, 3), 255, dtype=np.uint8), [primary_line], [primary], "eng", 1,
                    )
                self.assertTrue(vote.call_args.kwargs["prefer_detail"])
                self.assertEqual(records[0]["variant_vote"]["trusted"], accepted)
                self.assertEqual(primary.text, voted if accepted else reading)

    def test_rejected_credible_variant_is_not_silently_accepted(self):
        primary_text = "INTIME,THE AWAKENEDBECAME HUMANITY'SHOPE,"
        recovery_text = "IN TimE, ThE AWAKENED BECAME HuMANITY'S HOPE,"
        primary_line = _line(primary_text, 0.90)
        primary = TextGroup(
            group_id="P19",
            region_id="REGION_002",
            lines=[primary_line],
            text=primary_text,
            classification="speech",
            inside_balloon_like_region=True,
            source_engine="rapidocr",
        )
        primary.quality_score = 0.55
        primary.quality_reasons = ["long_token_without_spaces"]
        candidate_line = _line(recovery_text, 0.91, (20, 20, 300, 40))
        candidate = TextGroup(
            group_id="P19-recovery",
            lines=[candidate_line],
            text=recovery_text,
            classification="speech",
            inside_balloon_like_region=True,
            source_engine="rapidocr",
        )
        candidate.quality_score = 0.58
        candidate.quality_reasons = ["cross_line_lexical_confidence_disagreement"]
        image = np.zeros((160, 420, 3), dtype=np.uint8)
        image[20:60, 20:320] = 255

        with (
            patch.object(config, "OCR_ENGINE", "rapidocr"),
            patch.object(config, "RAPIDOCR_REGION_RECOVERY", True),
            patch.object(ocr_balloon, "OCREngine", _RejectedRecoveryEngine(candidate_line)),
            patch.object(ocr_balloon, "_candidate_groups_for_fallback", return_value=[candidate]),
        ):
            lines, records = apply_rapidocr_region_recovery(
                image, [primary_line], [primary], "eng", 19
            )

        self.assertEqual([line.text for line in lines], [primary_text])
        observation = records[0]["rejected_recovery_observation"]
        self.assertFalse(observation["accepted"])
        self.assertNotEqual(
            observation["primary"]["word_signature"],
            observation["recovery"]["word_signature"],
        )
        self.assertEqual(observation["agreement"]["reason"], "insufficient_variant_agreement")

        enforce_rapidocr_quality_gate([primary])
        self.assertTrue(primary.manual_review_required)


if __name__ == "__main__":
    unittest.main()
