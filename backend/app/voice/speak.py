"""Display and spoken text formatting for dates, times, numbers.

Converts values to language-appropriate display and read-aloud formats.
See TECH_PLAN §6.6 pronunciation table.
"""
from __future__ import annotations

import re
from datetime import date, datetime

from app.protocol.events import Lang


def format_time(time_str: str, lang: Lang, spoken: bool) -> str:
    """Format time string for display or speech.

    Args:
        time_str: Time in HH:MM format (e.g., "14:30", "09:00")
        lang: Target language
        spoken: True for TTS, False for display

    Returns:
        Formatted time string per §6.6 table
    """
    hour, minute = map(int, time_str.split(":"))

    if not spoken:
        # Display: use original format for all languages
        return time_str

    # Spoken format
    if lang == "yue":
        period = "朝早" if hour < 12 else "下晝"
        hour_12 = hour if hour <= 12 else hour - 12
        hour_12 = 12 if hour_12 == 0 else hour_12
        if minute == 0:
            return f"{period}{_num_yue(hour_12)}點"
        elif minute == 30:
            return f"{period}{_num_yue(hour_12)}點半"
        else:
            return f"{period}{_num_yue(hour_12)}點{_num_yue(minute)}分"

    elif lang == "zh":
        period = "上午" if hour < 12 else "下午"
        hour_12 = hour if hour <= 12 else hour - 12
        hour_12 = 12 if hour_12 == 0 else hour_12
        if minute == 0:
            return f"{period}{_num_zh(hour_12)}点"
        elif minute == 30:
            return f"{period}{_num_zh(hour_12)}点半"
        else:
            return f"{period}{_num_zh(hour_12)}点{_num_zh(minute)}分"

    else:  # en
        period = "am" if hour < 12 else "pm"
        hour_12 = hour if hour <= 12 else hour - 12
        hour_12 = 12 if hour_12 == 0 else hour_12
        if minute == 0:
            return f"{hour_12} {period}"
        else:
            return f"{hour_12}:{minute:02d} {period}"


def format_date(date_obj: date | str, lang: Lang, spoken: bool) -> str:
    """Format date for display or speech.

    Args:
        date_obj: Date object or ISO string (YYYY-MM-DD)
        lang: Target language
        spoken: True for TTS, False for display

    Returns:
        Formatted date string per §6.6 table
    """
    if isinstance(date_obj, str):
        date_obj = datetime.fromisoformat(date_obj).date()

    weekday_names = {
        "yue": ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"],
        "zh": ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"],
        "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    }

    weekday = weekday_names[lang][date_obj.weekday()]

    if not spoken:
        # Display format
        if lang == "en":
            month_names = ["January", "February", "March", "April", "May", "June",
                          "July", "August", "September", "October", "November", "December"]
            return f"{date_obj.day} {month_names[date_obj.month - 1]} {date_obj.year}"
        else:
            return f"{date_obj.year}年{date_obj.month}月{date_obj.day}日"

    # Spoken format
    if lang == "yue":
        return f"{date_obj.month}月{date_obj.day}號，{weekday}"
    elif lang == "zh":
        return f"{date_obj.month}月{date_obj.day}日，{weekday}"
    else:  # en
        month_names = ["January", "February", "March", "April", "May", "June",
                      "July", "August", "September", "October", "November", "December"]
        return f"{weekday} {date_obj.day} {month_names[date_obj.month - 1]}"


def format_phone(phone: str, lang: Lang, spoken: bool) -> str:
    """Format phone number for display or speech.

    Args:
        phone: 8-digit phone number or last 4 digits
        lang: Target language
        spoken: True for TTS (read digit by digit)

    Returns:
        Formatted phone per §6.6 table

    Display: grouped 4-4 or as-is for last 4
    Spoken: digit by digit with pause after 4th digit
    """
    if not spoken:
        if len(phone) == 8:
            return f"{phone[:4]} {phone[4:]}"
        return phone  # Last 4 digits as-is

    # Spoken: digit by digit
    digits = [_digit_spoken(d, lang) for d in phone]

    if lang == "en":
        # English: space-separated digits
        if len(phone) == 8:
            return " ".join(digits[:4]) + "，" + " ".join(digits[4:])
        else:
            return " ".join(digits)
    else:
        # Chinese: no spaces between digits
        if len(phone) == 8:
            return "".join(digits[:4]) + "，" + "".join(digits[4:])
        else:
            return "".join(digits)


def format_ref(ref: str, lang: Lang, spoken: bool) -> str:
    """Format appointment reference for display or speech.

    Args:
        ref: 6-digit reference code
        lang: Target language
        spoken: True for TTS (read digit by digit)

    Returns:
        Formatted reference per §6.6 table

    Display: as-is
    Spoken: grouped 3-3, digit by digit
    """
    if not spoken:
        return ref

    # Spoken: digit by digit, grouped 3-3
    digits = [_digit_spoken(d, lang) for d in ref]
    sep = " " if lang == "en" else ""
    return "，".join([sep.join(digits[:3]), sep.join(digits[3:])])


def format_money(amount: int, lang: Lang, spoken: bool) -> str:
    """Format money amount for display or speech.

    Args:
        amount: Amount in HKD
        lang: Target language
        spoken: True for TTS

    Returns:
        Formatted amount per §6.6 table
    """
    if lang == "yue":
        if spoken:
            return f"港幣{_money_yue(amount)}元"
        return f"HK${amount}"
    elif lang == "zh":
        if spoken:
            return f"港币{_money_zh(amount)}元"
        return f"HK${amount}"
    else:  # en
        if spoken:
            return f"{amount} Hong Kong dollars"
        return f"HK${amount}"


def normalize_for_tts(text: str, lang: Lang) -> str:
    """Normalize LLM-generated text for TTS.

    - Remove markdown symbols: * # `
    - Remove URLs
    - Keep content intact otherwise

    Args:
        text: LLM output text
        lang: Target language

    Returns:
        Cleaned text safe for TTS
    """
    # Remove markdown symbols
    text = text.replace("*", "").replace("#", "").replace("`", "")

    # Remove URLs
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"www\.\S+", "", text)

    return text.strip()


# Helper functions for number pronunciation

def _digit_spoken(digit: str, lang: Lang) -> str:
    """Pronounce single digit."""
    yue_digits = "零一二三四五六七八九"
    zh_digits = "零一二三四五六七八九"
    en_digits = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]

    d = int(digit)
    if lang == "yue":
        return yue_digits[d]
    elif lang == "zh":
        return zh_digits[d]
    else:
        # English: return with space for readability
        return en_digits[d]


_YUE_TIME_DIGITS = "零一兩三四五六七八九"
_ZH_TIME_DIGITS = "零一两三四五六七八九"


def _num_yue(n: int) -> str:
    """Convert number to Cantonese words (for time). 2 reads as 兩."""
    if n == 0:
        return "零"
    if n < 10:
        return _YUE_TIME_DIGITS[n]
    if n < 20:
        if n == 10:
            return "十"
        return "十" + _YUE_TIME_DIGITS[n - 10]
    tens = n // 10
    ones = n % 10
    result = _YUE_TIME_DIGITS[tens] + "十"
    if ones > 0:
        result += _YUE_TIME_DIGITS[ones]
    return result


def _num_zh(n: int) -> str:
    """Convert number to Mandarin words (for time). 2 reads as 两."""
    if n == 0:
        return "零"
    if n < 10:
        return _ZH_TIME_DIGITS[n]
    if n < 20:
        if n == 10:
            return "十"
        return "十" + _ZH_TIME_DIGITS[n - 10]
    tens = n // 10
    ones = n % 10
    result = _ZH_TIME_DIGITS[tens] + "十"
    if ones > 0:
        result += _ZH_TIME_DIGITS[ones]
    return result


def _money_yue(amount: int) -> str:
    """Convert amount to Cantonese words."""
    if amount == 0:
        return "零"
    if amount < 10:
        return "零一二三四五六七八九"[amount]
    if amount < 100:
        tens = amount // 10
        ones = amount % 10
        result = "零一二三四五六七八九"[tens] + "十"
        if ones > 0:
            result += "零一二三四五六七八九"[ones]
        return result
    if amount < 1000:
        hundreds = amount // 100
        remainder = amount % 100
        result = "零一二三四五六七八九"[hundreds] + "百"
        if remainder > 0:
            if remainder < 10:
                result += "零"
            result += _money_yue(remainder)
        return result
    # Thousands
    thousands = amount // 1000
    remainder = amount % 1000
    result = "零一二三四五六七八九"[thousands] + "千"
    if remainder > 0:
        if remainder < 100:
            result += "零"
        result += _money_yue(remainder)
    return result


def _money_zh(amount: int) -> str:
    """Convert amount to Mandarin words."""
    return _money_yue(amount)  # Same structure for amounts
