"""Когда боту нужно рассуждение: для брони и расчётов — да, для простых вопросов — нет.

Решает код по тексту сообщения, без обращения к модели: так не тратится лишний запрос.
"""
import re
from typing import Optional

import intake

_BOOKING = re.compile(
    r"\bзапис[ьи]\b|брон|на\s+при[её]м|перенести|прийти|прид[её]м|приехать|"
    r"ваш\w*\s+график|график\s+у\s+вас|часы\s+работы|вы\s+работаете|работаете\s+ли|"
    r"в\s+(?:субботу|воскресенье|выходные)",
    re.I,
)
_CALC = re.compile(r"сколько|посчита|рассчита|подсчита|вычисл|\bитого\b|\bпен[яию]\b|неустойк", re.I)
_NUMBER = re.compile(r"\d+(?:[  ]\d{3})*(?:[.,]\d+)?")


_SERVICES = (r"консультац", r"претензи", r"договор", r"\bиск(?:а|ов\w*)?\b", r"представительств")


def needs_reasoning(text: str) -> Optional[str]:
    """«бронь», «расчёт» или None, если это простой вопрос."""
    if intake.wants_booking(text) or _BOOKING.search(text):
        return "бронь"
    # расчёт: спрашивают о сумме и дали хотя бы два числа (или процент)
    if _CALC.search(text) and (len(_NUMBER.findall(text)) >= 2 or "%" in text):
        return "расчёт"
    # счёт по прайсу: спрашивают сумму сразу за несколько услуг
    if _CALC.search(text) and sum(bool(re.search(s, text, re.I)) for s in _SERVICES) >= 2:
        return "расчёт"
    return None
