"""A full name is a name, not a translation that failed.

the reference English chapter sent eight regions to review as ``untranslated_source_after_retries``.
Five were names the model handed back verbatim after being told to translate every
word: "ALDRIC VANCE" three times, "MERRIK TOLAN BRAY", "CORVIN HALE DRAKE".
Each spent a provider call and a retry first. Only a single token could reach the
question the lone-name path asks, so a name with a surname never got asked.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from komyst.ocr import ocr_balloon  # noqa: E402


def _group(text, classification="speech", names=()):
    group = ocr_balloon.TextGroup(group_id="T")
    group.text = text
    group.classification = classification
    group.detected_proper_names = list(names)
    return group


@pytest.mark.parametrize("name", ["ALDRIC VANCE", "MERRIK TOLAN BRAY",
                                  "CORVIN HALE DRAKE"])
def test_a_name_returned_verbatim_closes_as_a_name(name):
    assert ocr_balloon.group_is_untranslatable_name(_group(name), name) is True


def test_a_lone_name_still_closes_as_before():
    """A lone surname needs the chapter behind it, exactly as it did before: the
    region carried detected_proper_names=['VANCE'] in the measured run."""
    group = _group("VANCE", names=["VANCE"])
    assert ocr_balloon.group_is_untranslatable_name(group, "VANCE") is True


def test_a_lone_ordinary_word_used_as_a_name_is_still_refused():
    """Unchanged behaviour: shape alone never settles a lone word. "MASON" is a
    surname and an ordinary noun, so without the chapter behind it the region waits."""
    assert ocr_balloon.group_is_untranslatable_name(_group("MASON"), "MASON") is False


def test_a_phrase_holding_ordinary_words_stays_for_review():
    """"CAPITAL MANAGEMENT" can be translated, so the region is genuinely unsettled."""
    text = "VELDRIN CAPITAL MANAGEMENT"
    assert ocr_balloon.group_is_untranslatable_name(_group(text), text) is False


def test_a_misread_source_stays_for_review():
    """"5ET IT UP." is OCR damage; the region must not be filed as a name."""
    text = "5ET IT UP."
    assert ocr_balloon.group_is_untranslatable_name(_group(text), text) is False


@pytest.mark.parametrize("word", ["SLIP", "WAAAH"])
def test_a_lone_ordinary_word_or_sound_is_still_refused(word):
    assert ocr_balloon.group_is_untranslatable_name(_group(word), word) is False


def test_a_sentence_addressed_to_a_name_is_not_a_name_plate():
    """"KETHRIN, WAIT!" is a sentence. Every one of its tokens passes the vocabulary
    check, which is narrower than it sounds, so punctuation is what separates them."""
    assert ocr_balloon.group_has_name_only_shape(_group("KETHRIN, WAIT!")) is False


def test_a_lone_token_keeps_its_punctuation_behaviour():
    """The plate rule is for phrases; "KETHRIN..." stayed a name long before it."""
    assert ocr_balloon.group_has_name_only_shape(_group("KETHRIN...")) is True


def test_an_apostrophe_surname_is_a_known_gap():
    """"O'BRIEN" splits into "O" and "BRIEN" on the token regex and the first is too
    short. That predates the phrase rule and is recorded, not fixed, here."""
    assert ocr_balloon.group_has_name_only_shape(_group("MARY-JANE O'BRIEN")) is False


def test_a_sentence_is_never_asked_about():
    text = "TELL HIM NOTHING ABOUT THIS TONIGHT PLEASE"
    assert ocr_balloon.group_has_name_only_shape(_group(text)) is False


def test_a_phrase_longer_than_a_name_plate_is_refused():
    text = " ".join(["ZYRXA", "QVELM", "KRUNTH", "BLIXOR", "TRAVNU"])
    assert ocr_balloon.group_has_name_only_shape(_group(text)) is False


def test_a_translated_candidate_is_not_a_name():
    """The decision rests on the model returning the source, not on shape."""
    assert ocr_balloon.group_is_untranslatable_name(
        _group("ALDRIC VANCE"), "SAMUEL MORFEU"
    ) is False


def test_sfx_classification_is_never_a_name_phrase():
    assert ocr_balloon.group_has_name_only_shape(
        _group("ALDRIC VANCE", classification="sfx")
    ) is False
