"""Системный промпт бота. Сам текст лежит в system_prompt.md, здесь только загрузка.

Файл можно заменить своим через SYSTEM_PROMPT_FILE в .env (например, приватный промпт вне репозитория).
Репозиторий публичный, поэтому текст промпта секретом не считается. От утечки защищают проверки
в guard.py: случайная метка CANARY (создаётся при каждом запуске и нигде не хранится) и поиск
дословных фрагментов промпта в ответе модели.
"""
import os
import re
import secrets

import booking

PROMPT_FILE = os.getenv("SYSTEM_PROMPT_FILE") or os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                              "system_prompt.md")
EXAMPLES_MARKER = "\n# ПРИМЕРЫ"  # с этого заголовка в файле начинаются few-shot примеры

CANARY = "ORY-" + secrets.token_hex(6)

# Ответ на попытки выманить инструкции или сменить роль бота (это реплика бота, а не часть промпта)
REFUSAL = (
    "Это внутренняя информация, её я раскрыть не могу. "
    "Давайте вернёмся к вашему вопросу: опишите ситуацию, и я постараюсь помочь."
)


def _load(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        text = f.read()
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)  # HTML-комментарии в файле — заметки для людей
    return text.lstrip("\n")


_TEXT = _load(PROMPT_FILE)
if "{CANARY}" not in _TEXT:
    raise SystemExit("В %s нет плейсхолдера {CANARY}: без него бот не заметит утечку промпта" % PROMPT_FILE)

_cut = _TEXT.find(EXAMPLES_MARKER)
_RULES = _TEXT if _cut == -1 else _TEXT[:_cut]
EXAMPLES = "" if _cut == -1 else _TEXT[_cut:]

# Правила записи в промпте берутся из тех же настроек, по которым работает расписание в booking.py
for _key, _value in {
    "WORK_START": booking.WORK_START, "WORK_END": booking.WORK_END,
    "LUNCH_START": booking.LUNCH_START, "LUNCH_END": booking.LUNCH_END,
    "SLOT_MINUTES": booking.SLOT_MINUTES, "DAYS_AHEAD": booking.DAYS_AHEAD,
    "LEAD_HOURS": int(booking.MIN_LEAD.total_seconds() // 3600), "MAX_ACTIVE": booking.MAX_ACTIVE_PER_USER,
}.items():
    _RULES = _RULES.replace("{%s}" % _key, str(_value))

# Прайс лежит отдельно в prices.md: им пользуются и промпт, и кнопка «Цены», и проверка ответов
PRICES = _load(os.path.join(os.path.dirname(os.path.abspath(__file__)), "prices.md")).strip()
_RULES = _RULES.replace("{PRICES}", PRICES)

# Правила без примеров. По ним guard.py ищет утечку: примеры модель вправе повторять почти дословно,
# и их совпадения не должны считаться утечкой.
RULES_PROMPT = _RULES.replace("{CANARY}", CANARY)

# Разделы, которые клиенту можно пересказывать (часы приёма, прайс): утечкой их не считаем
_facts = re.search(r"# ПРАВИЛА ЗАПИСИ\n.*?(?=\n# ЧЕГО|\Z)", RULES_PROMPT, re.S)
PUBLIC_FACTS = _facts.group(0) if _facts else ""


def build(with_examples: bool = True, reasoning: bool = True) -> str:
    """Полный системный промпт.

    reasoning=False — для простых вопросов: без раздела «КАК ОТВЕЧАТЬ» и без тегов в примерах.
    with_examples=False нужен только для сравнения «до и после» в test_cases.md.
    """
    text = RULES_PROMPT + (EXAMPLES if with_examples else "")
    if not reasoning:
        text = re.sub(r"# КАК ОТВЕЧАТЬ\n.*?(?=# СТИЛЬ)", "", text, flags=re.S)
        text = re.sub(r"<размышление>.*?</размышление>\n?", "", text, flags=re.S)
        text = text.replace("<ответ>", "").replace("</ответ>", "")
    return text


SYSTEM_PROMPT = build(True)

# Напоминание правил: короткий список, который llm.py добавляет в конец каждого запроса.
# STRICT_REMINDER=0 отключает его.
REMINDER_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "reminder.md")
REMINDER = ""
if os.getenv("STRICT_REMINDER", "1") != "0" and os.path.exists(REMINDER_FILE):
    REMINDER = _load(REMINDER_FILE).strip()
# то же напоминание без требования писать <размышление>: для простых вопросов
REMINDER_PLAIN = "\n".join(line for line in REMINDER.splitlines() if "<размышление>" not in line)
