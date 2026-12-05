"""Template rendering for fixed phrases.

Renders system templates with display and spoken variants.
See TECH_PLAN §7.9.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.protocol.events import Lang
from app.voice import speak

# All templates per §7.9
TEMPLATES: dict[str, dict[Lang, str]] = {
    "greeting": {
        "yue": "你好，我係示範醫療集團嘅語音助手。可以幫你查診所資料、預約醫生，同埋記住你嘅名同偏好。有咩可以幫你？",
        "en": "Hello, I'm the voice assistant of Demo Medical Group. I can answer clinic questions, book doctors, and remember your name and preferences. How can I help?",
        "zh": "您好，我是示范医疗集团的语音助手。可以帮您查诊所信息、预约医生，也可以记住您的名字和偏好。有什么可以帮您？",
    },
    "readback_book": {
        "yue": "我同你確認一下：幫{patient_label}預約{doctor_name}，{branch_name}，{date}{time}，{service_name}，聯絡電話尾號{phone_last4}。如果冇問題，請按「確認」。",
        "en": "Let me confirm: {service_name} for {patient_label} with {doctor_name} at {branch_name}, {date} at {time}, contact number ending {phone_last4}. If that's right, please press Confirm.",
        "zh": "我跟您确认一下：为{patient_label}预约{doctor_name}，{branch_name}，{date}{time}，{service_name}，联系电话尾号{phone_last4}。如果没问题，请按「确认」。",
    },
    "readback_reschedule": {
        "yue": "我同你確認一下：預約編號{ref}，由{old_date}{old_time}改到{date}{time}，{doctor_name}，{branch_name}。如果冇問題，請按「確認」。",
        "en": "Let me confirm: appointment {ref} moves from {old_date} {old_time} to {date} at {time} with {doctor_name}, {branch_name}. If that's right, please press Confirm.",
        "zh": "我跟您确认一下：预约编号{ref}，从{old_date}{old_time}改到{date}{time}，{doctor_name}，{branch_name}。如果没问题，请按「确认」。",
    },
    "readback_cancel": {
        "yue": "我同你確認一下：取消預約編號{ref}，{date}{time}，{doctor_name}。如果冇問題，請按「確認」。",
        "en": "Let me confirm: cancel appointment {ref}, {date} at {time} with {doctor_name}. If that's right, please press Confirm.",
        "zh": "我跟您确认一下：取消预约编号{ref}，{date}{time}，{doctor_name}。如果没问题，请按「确认」。",
    },
    "readback_profile": {
        "yue": "我同你確認一下：{target_label}係「{name}」，{spelling_note}。{reading_note}如果冇問題，請按「確認」。",
        "en": "Let me confirm: {target_label} is {name}, spelled {spelling_note}. {reading_note}If that's right, please press Confirm.",
        "zh": "我跟您确认一下：{target_label}是「{name}」，{spelling_note}。{reading_note}如果没问题，请按「确认」。",
    },
    "readback_profile_plain": {
        "yue": "我同你確認一下：{target_label}係「{name}」。{reading_note}如果冇問題，請按「確認」。",
        "en": "Let me confirm: {target_label} is {name}. {reading_note}If that's right, please press Confirm.",
        "zh": "我跟您确认一下：{target_label}是「{name}」。{reading_note}如果没问题，请按「确认」。",
    },
    "readback_forget": {
        "yue": "我同你確認一下：之後唔再記住「{item}」。如果冇問題，請按「確認」。",
        "en": "Let me confirm: I'll stop remembering \"{item}\". If that's right, please press Confirm.",
        "zh": "我跟您确认一下：以后不再记住「{item}」。如果没问题，请按「确认」。",
    },
    "result_booked": {
        "yue": "已經預約好。預約編號係{ref}，{date}{time}，{doctor_name}，{branch_name}。",
        "en": "Booked. Your reference is {ref}: {date} at {time} with {doctor_name}, {branch_name}.",
        "zh": "已经预约好了。预约编号是{ref}，{date}{time}，{doctor_name}，{branch_name}。",
    },
    "result_rescheduled": {
        "yue": "已經改好。預約編號{ref}，新時間係{date}{time}，{doctor_name}，{branch_name}。",
        "en": "Done. Appointment {ref} is now {date} at {time} with {doctor_name}, {branch_name}.",
        "zh": "已经改好了。预约编号{ref}，新时间是{date}{time}，{doctor_name}，{branch_name}。",
    },
    "result_cancelled": {
        "yue": "已經取消咗預約編號{ref}。",
        "en": "Appointment {ref} is cancelled.",
        "zh": "预约编号{ref}已经取消了。",
    },
    "result_profile_saved": {
        "yue": "記低咗，{preferred_call}。",
        "en": "Saved. Thank you, {preferred_call}.",
        "zh": "记住了，{preferred_call}。",
    },
    "result_forgotten": {
        "yue": "已經刪除咗。",
        "en": "Done. I've deleted it.",
        "zh": "已经删除了。",
    },
    "result_failed_slot_taken": {
        "yue": "唔好意思，呢個時段啱啱俾人約咗。要唔要我搵其他時間？",
        "en": "Sorry, that slot was just taken. Shall I find another time?",
        "zh": "不好意思，这个时段刚刚被约走了。要不要我找其他时间？",
    },
    "result_failed_too_late": {
        "yue": "唔好意思，預約開始前兩個鐘內唔可以喺度改期或者取消，請直接打電話去分店。",
        "en": "Sorry, appointments can't be changed or cancelled here within 2 hours of the start time. Please call the branch.",
        "zh": "不好意思，预约开始前两小时内不能在这里改期或取消，请直接致电分店。",
    },
    "action_cancelled_by_user": {
        "yue": "好，咁就唔做住。",
        "en": "OK, I won't go ahead with that.",
        "zh": "好的，那就先不做。",
    },
    "action_expired": {
        "yue": "頭先嗰個確認已經過咗時間，要再確認一次。",
        "en": "That confirmation has expired. Let's confirm it again.",
        "zh": "刚才的确认已经过期了，需要再确认一次。",
    },
    "abstain": {
        "yue": "呢樣我喺診所資料入面搵唔到，唔想亂講。你可以直接打電話問分店。",
        "en": "I can't find that in the clinic's information, and I don't want to guess. Please call the branch directly.",
        "zh": "这个我在诊所资料里找不到，不想乱说。您可以直接致电分店询问。",
    },
    "memory_none": {
        "yue": "你之前未同我講過呢樣嘢。",
        "en": "You haven't told me that before.",
        "zh": "您之前没跟我说过这个。",
    },
    "decline_medical_advice": {
        "yue": "我唔可以提供醫療意見。如果你想，我可以幫你約醫生。",
        "en": "I can't give medical advice, but I can book you a doctor if you like.",
        "zh": "我不能提供医疗建议。如果您需要，我可以帮您预约医生。",
    },
    "decline_out_of_scope": {
        "yue": "呢樣我幫唔到你。我可以幫你查診所資料同預約醫生。",
        "en": "I can't help with that. I can answer clinic questions and book doctors.",
        "zh": "这个我帮不上忙。我可以帮您查诊所信息和预约医生。",
    },
    "safety_medical_emergency": {
        "yue": "如果情況緊急，請即刻打 999，或者去最近嘅急症室。我已經通知咗職員。",
        "en": "If this is an emergency, please call 999 now or go to the nearest A&E. I've alerted our staff.",
        "zh": "如果情况紧急，请立即拨打 999，或前往最近的急症室。我已经通知了工作人员。",
    },
    "safety_self_harm": {
        "yue": "聽到你而家好辛苦。如果你有即時危險，請即刻打 999。你亦可以打撒瑪利亞防止自殺會 24 小時熱線 2389 2222。我已經通知咗職員。",
        "en": "I'm sorry you're going through this. If you are in immediate danger, call 999 now. You can also call The Samaritan Befrienders Hong Kong 24-hour hotline on 2389 2222. I've alerted our staff.",
        "zh": "听到您现在很难受。如果您有即时危险，请立即拨打 999。您也可以致电香港撒玛利亚防止自杀会 24 小时热线 2389 2222。我已经通知了工作人员。",
    },
    "asr_empty": {
        "yue": "唔好意思，我聽唔清楚，可唔可以再講一次？",
        "en": "Sorry, I didn't catch that. Could you say it again?",
        "zh": "不好意思，我没听清楚，可以再说一次吗？",
    },
    "error_generic": {
        "yue": "唔好意思，系統暫時有啲問題，請再試一次。",
        "en": "Sorry, something went wrong. Please try again.",
        "zh": "不好意思，系统暂时有点问题，请再试一次。",
    },
    "handoff_requested": {
        "yue": "好，我已經幫你通知職員，佢哋會盡快聯絡你。",
        "en": "OK, I've asked our staff to contact you as soon as possible.",
        "zh": "好的，我已经通知工作人员，他们会尽快联系您。",
    },
    "filler_checking": {
        "yue": "我幫你查一查。",
        "en": "Let me check.",
        "zh": "我帮您查一下。",
    },
}

# Relation labels for family members per §7.9
RELATION_LABELS: dict[Lang, dict[str, str]] = {
    "yue": {
        "mother": "阿媽",
        "father": "阿爸",
        "son": "個仔",
        "daughter": "個女",
        "spouse": "另一半",
        "sibling": "兄弟姊妹",
        "other": "家人",
    },
    "en": {
        "mother": "mother",
        "father": "father",
        "son": "son",
        "daughter": "daughter",
        "spouse": "partner",
        "sibling": "sibling",
        "other": "family member",
    },
    "zh": {
        "mother": "妈妈",
        "father": "爸爸",
        "son": "儿子",
        "daughter": "女儿",
        "spouse": "配偶",
        "sibling": "兄弟姐妹",
        "other": "家人",
    },
}

# Target labels for profile updates (self vs family)
TARGET_LABEL: dict[Lang, tuple[str, str]] = {
    "yue": ("你嘅名", "你{rel}嘅名"),
    "en": ("your name", "your {rel}'s name"),
    "zh": ("您的名字", "您{rel}的名字"),
}

# Patient labels for booking readback (self vs family)
PATIENT_LABEL: dict[Lang, tuple[str, str]] = {
    "yue": ("{name}", "你{rel}{name}"),
    "en": ("{name}", "your {rel} {name}"),
    "zh": ("{name}", "您{rel}{name}"),
}

# Reading note format
READING_NOTE: dict[Lang, str] = {
    "yue": "「{char}」讀「{alias}」。",
    "en": '"{char}" is read as "{alias}". ',
    "zh": "「{char}」读「{alias}」。",
}


def render(
    key: str, lang: Lang, display_vars: dict[str, Any], spoken_vars: dict[str, Any]
) -> tuple[str, str]:
    """Render template with display and spoken variants.

    Args:
        key: Template key
        lang: Target language
        display_vars: Variables for display text
        spoken_vars: Variables for spoken text (with TTS formatting)

    Returns:
        (display_text, spoken_text)

    Both variants use the same template but with different variable values.
    For example, {phone_last4} displays as "6789" but speaks as "六七八九".
    """
    if key not in TEMPLATES:
        raise ValueError(f"Unknown template key: {key}")

    if lang not in TEMPLATES[key]:
        raise ValueError(f"Template {key} missing language: {lang}")

    template = TEMPLATES[key][lang]

    display_text = template.format(**display_vars)
    spoken_text = template.format(**spoken_vars)

    return display_text, spoken_text


def build_patient_label(
    name: str, relation: str | None, lang: Lang, for_display: bool
) -> str:
    """Build patient label for booking readback.

    Args:
        name: Patient name
        relation: Family relation (None for self)
        lang: Target language
        for_display: True for display, False for speech

    Returns:
        Formatted patient label per PATIENT_LABEL spec

    Examples:
        self: "曾美華" / "Tsang Mei Wa"
        family: "你阿媽曾美華" / "your mother Tsang Mei Wa"
    """
    patterns = PATIENT_LABEL[lang]

    if relation is None:
        # Self: just name
        return patterns[0].format(name=name)
    else:
        # Family: "your {rel} {name}"
        rel_label = RELATION_LABELS[lang].get(relation, RELATION_LABELS[lang]["other"])
        return patterns[1].format(rel=rel_label, name=name)


def build_target_label(relation: str | None, lang: Lang) -> str:
    """Build target label for profile readback.

    Args:
        relation: Family relation (None for self)
        lang: Target language

    Returns:
        "your name" or "your mother's name" etc.
    """
    patterns = TARGET_LABEL[lang]

    if relation is None:
        return patterns[0]
    else:
        rel_label = RELATION_LABELS[lang].get(relation, RELATION_LABELS[lang]["other"])
        return patterns[1].format(rel=rel_label)


def build_reading_note(char: str, alias: str, lang: Lang) -> str:
    """Build reading pronunciation note.

    Args:
        char: Character to pronounce
        alias: Homophone for pronunciation
        lang: Target language

    Returns:
        Formatted note: "「曾」讀「增」。"
    """
    return READING_NOTE[lang].format(char=char, alias=alias)


def format_vars_for_display(
    vars: dict[str, Any], lang: Lang
) -> dict[str, str]:
    """Format variables for display text.

    Converts dates, times, money, etc. to display format.
    """
    result = {}
    for key, value in vars.items():
        if key.endswith("_date") and isinstance(value, (date, str)):
            result[key] = speak.format_date(value, lang, spoken=False)
        elif key.endswith("_time") and isinstance(value, str):
            result[key] = speak.format_time(value, lang, spoken=False)
        elif key == "phone_last4" and isinstance(value, str):
            result[key] = speak.format_phone(value, lang, spoken=False)
        elif key == "ref" and isinstance(value, str):
            result[key] = speak.format_ref(value, lang, spoken=False)
        else:
            result[key] = str(value)
    return result


def format_vars_for_speech(
    vars: dict[str, Any], lang: Lang
) -> dict[str, str]:
    """Format variables for spoken text.

    Converts dates, times, money, etc. to spoken format.
    Per §6.6 and §7.9, {phone_last4} is spoken digit-by-digit.
    """
    result = {}
    for key, value in vars.items():
        if key.endswith("_date") and isinstance(value, (date, str)):
            result[key] = speak.format_date(value, lang, spoken=True)
        elif key.endswith("_time") and isinstance(value, str):
            result[key] = speak.format_time(value, lang, spoken=True)
        elif key == "phone_last4" and isinstance(value, str):
            result[key] = speak.format_phone(value, lang, spoken=True)
        elif key == "ref" and isinstance(value, str):
            result[key] = speak.format_ref(value, lang, spoken=True)
        else:
            result[key] = str(value)
    return result
