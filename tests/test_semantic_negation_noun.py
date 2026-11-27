from komyst.translation.semantic_fidelity import _negation_asymmetry, evaluate_local_fidelity


def test_a_nobody_noun_is_not_a_verbal_negation():
    assert not _negation_asymmetry("IF HE IS A NOBODY, LEAVE.", "Se ele for um qualquer, va embora.")
    assert not _negation_asymmetry("She is an nobody here.", "Ela é uma pessoa comum aqui.")
    assert not _negation_asymmetry("He is some nobody.", "Ele é um qualquer.")


def test_real_negation_still_detected():
    assert _negation_asymmetry("NOBODY CAME.", "Vieram todos.")
    assert _negation_asymmetry("HE IS NOT A NOBODY.", "Ele é um qualquer.")
    assert not _negation_asymmetry("HE IS NOT A NOBODY.", "Ele não é um qualquer.")


def test_number_abbreviation_is_not_negation():
    assert not _negation_asymmetry("You have learned [Technique no. 18].", "Você aprendeu a técnica nº 18.")
    assert not _negation_asymmetry("See case No.18.", "Veja o caso nº 18.")
    assert _negation_asymmetry("No. 18 people came?", "Vieram 18 pessoas?")
    assert _negation_asymmetry("Do not use technique no. 18.", "Use a técnica nº 18.")


def test_number_at_next_sentence_does_not_hide_a_negative_answer():
    for source, correct, wrong in (
        ("He said no. 18 people came.", "Ele disse que não. Vieram 18 pessoas.", "Ele disse que sim. Vieram 18 pessoas."),
        ("The answer is no. 18 people came.", "A resposta é não. Vieram 18 pessoas.", "A resposta é sim. Vieram 18 pessoas."),
    ):
        assert "negation_changed" in evaluate_local_fidelity(source, wrong).reason_codes
        assert "negation_changed" not in evaluate_local_fidelity(source, correct).reason_codes
    assert evaluate_local_fidelity(
        "You have learned [Technique no. 18].", "Você aprendeu a técnica nº 18.",
    ).status == "faithful"
