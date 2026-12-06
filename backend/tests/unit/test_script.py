"""Display script normalization per reply language."""

from app.voice.script import adjust_display_script, transcript_display_text


def test_mandarin_reply_uses_simplified():
    trad = "我們是示範醫療集團的診所前台，可以幫您解答診所問題、安排預約"
    simp = adjust_display_script(trad, "zh")
    assert "预约" in simp
    assert "醫" not in simp
    assert "我们" in simp


def test_cantonese_reply_uses_traditional():
    simp = "你好，我想预约医生"
    trad = adjust_display_script(simp, "yue")
    assert "預約" in trad
    assert "医" not in trad


def test_english_unchanged():
    text = "Hello, book an appointment 预约"
    assert adjust_display_script(text, "en") == text


def test_mandarin_any_traditional_content_becomes_simplified():
    """Dynamic guarantee: whatever the model/RAG writes in Traditional,
    a Mandarin reply is displayed in Simplified — not one canned answer."""
    cases = [
        ("我們是示範醫療集團的診所，提供普通科門診、疫苗接種和身體檢查等預約服務。",
         ["我们是示范医疗集团", "提供普通科门诊", "疫苗接种", "身体检查", "预约服务"]),
        ("請注意我們不是急症服務機構，如需緊急救治請使用急症服務。",
         ["请注意我们不是急症服务机构", "紧急救治"]),
        ("幫您預約陳偉醫生，星期二上午，旺角分店。",
         ["帮您预约", "陈伟医生", "旺角分店"]),
        ("集團創立於一九九八年，服務香港超過二十五年。",
         ["集团创立于", "服务香港超过"]),
    ]
    for trad, expected_fragments in cases:
        simp = adjust_display_script(trad, "zh")
        for fragment in expected_fragments:
            assert fragment in simp, f"{fragment!r} missing in {simp!r}"
        assert not any(c in simp for c in "預約醫療團診們範幫"), simp


def test_cantonese_shared_chars_not_corrupted():
    """Cantonese display: simplified-only chars lifted, shared chars (了/的/我)
    must NOT be rewritten by a naive s2t table."""
    assert adjust_display_script("幫你預約咗醫生了。", "yue") == "幫你預約咗醫生了。"
    assert adjust_display_script("好的，你嘅预约已确认", "yue") == "好的，你嘅預約已確認"


def test_mandarin_idempotent_on_simplified():
    text = "我们是示范医疗集团，预约医生请按确认。"
    assert adjust_display_script(text, "zh") == text


# ====================
# User transcript display
# ====================


def test_transcript_auto_asr_zh_traditional_mandarin_shows_simplified():
    """The zh-HK recognizer transcribes Mandarin speech in Traditional
    characters; with ASR reporting Mandarin the bubble must be Simplified."""
    text = "我想問一下。小朋友可以看病嗎？"
    out = transcript_display_text(text, "auto", "zh", None)
    assert "问" in out and "吗" in out
    assert "問" not in out and "嗎" not in out


def test_transcript_auto_no_asr_label_heuristic_detects_mandarin():
    """Auto ASR without a language label: the character heuristic decides."""
    text = "你們診所是幹什麼的？"
    out = transcript_display_text(text, "auto", None, None)
    assert "你们诊所是干什么的" in out


def test_transcript_auto_asr_yue_keeps_traditional():
    text = "我想睇醫生呀"
    assert transcript_display_text(text, "auto", "yue", None) == text


def test_transcript_auto_asr_yue_lifts_simplified_chars():
    text = "我想睇医生呀"
    out = transcript_display_text(text, "auto", "yue", None)
    assert "睇醫生呀" in out


def test_transcript_explicit_mode_wins():
    assert "什么" in transcript_display_text("你們診所是幹什麼的？", "zh", "yue", None)
    assert "預約" in transcript_display_text("帮我预约医生", "yue", "zh", None)


def test_transcript_english_passthrough():
    assert transcript_display_text("Hello there", "auto", "en", None) == "Hello there"


def test_transcript_falls_back_to_last_user_lang():
    """Short ambiguous clip with no ASR label: stick to the session language."""
    out = transcript_display_text("好啊", "auto", None, "zh")
    assert out == "好啊"  # already simplified, no yue markers → unchanged