"""Unit tests for the posting cleaner."""

from tailor.clean import clean, normalize, split_sections


def test_normalize_fixes_unicode_and_whitespace():
    raw = "  We\u00a0build\u2014fast.  \r\n\r\n\r\n\u2022 React\u2019s hooks  "
    text = normalize(raw)
    assert "We build-fast." in text
    assert "\u00a0" not in text
    assert "\u2019" not in text
    assert "\n\n\n" not in text


def test_sections_split_on_headings():
    raw = "Acme is hiring.\n\nResponsibilities:\n- Build things.\n\nRequirements\n- Know React.\n"
    sections = split_sections(normalize(raw))
    assert [section.kind for section in sections] == ["other", "responsibilities", "requirements"]


def test_inline_heading_with_colon_is_split():
    sections = split_sections(normalize("Requirements: 2+ years with React.\n"))
    assert sections[0].kind == "requirements"
    assert "React" in sections[0].text


def test_clean_drops_boilerplate_and_eeo_text():
    raw = (
        "About us\nWe are a small team.\n\n"
        "Requirements\n- React.\n\n"
        "Benefits\n- HMO and 401(k).\n\n"
        "Acme is an equal opportunity employer.\n"
    )
    posting = clean(raw)
    text = " ".join(sentence.text for sentence in posting.sentences)
    assert "small team" not in text
    assert "HMO" not in text
    assert "equal opportunity" not in text
    assert "React" in text


def test_application_process_sections_are_dropped():
    posting = clean("How to apply\nSend your resume to hr@acme.test.\n\nRequirements\n- React.\n")
    text = " ".join(sentence.text for sentence in posting.sentences)
    assert "Send your resume" not in text
    assert "React" in text


def test_shortlisting_and_company_blurb_never_reach_the_matcher():
    raw = (
        "About the company\nWe build logistics software.\n\n"
        "Requirements\n- Docker.\n\n"
        "Only shortlisted candidates will be contacted.\n"
    )
    posting = clean(raw)
    text = " ".join(sentence.text for sentence in posting.sentences)
    assert "logistics" not in text
    assert "shortlisted" not in text
    assert "Docker" in text


def test_sentences_carry_the_section_kind():
    posting = clean("Requirements\n- Docker.\n\nNice to have\n- Kubernetes.\n")
    by_text = {sentence.text: sentence.section for sentence in posting.sentences}
    assert by_text["Docker."] == "requirements"
    assert by_text["Kubernetes."] == "preferred"
