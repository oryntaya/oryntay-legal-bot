"""Сравнение одной бесплатной модели с выключенным и включённым рассуждением.

Берёт system prompt бота и три вопроса из раздела «Трудные вопросы» в test_cases.md,
отправляет каждый дважды (reasoning effort "none" и "high") и пишет таблицу в comparison.md.
Ровно 6 запросов, без повторов. Бота не меняет.

Запуск:  .venv/bin/python compare.py            (--force, если comparison.md уже есть)
"""
import argparse
import json
import os
import re
import time
from datetime import date

import httpx
from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(HERE, ".env"))

import llm  # noqa: E402  (тот же system prompt и та же сборка запроса, что у бота)

MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"  # рассуждение у неё можно выключить
EFFORTS = [("none", "выключено"), ("high", "включено")]
MAX_TOKENS = 8000  # с запасом: при effort "high" рассуждение занимает большую часть лимита


def load_questions():
    with open(os.path.join(HERE, "test_cases.md"), encoding="utf-8") as f:
        text = f.read()
    section = re.search(r"^## Трудные вопросы\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    questions = re.findall(r"^\*\*Вопрос:\*\*\s*(.+)$", section.group(1), re.M) if section else []
    if len(questions) != 3:
        raise SystemExit("В test_cases.md должно быть ровно 3 вопроса в разделе «Трудные вопросы», найдено %d"
                         % len(questions))
    return questions


def ask(client, key, question, effort):
    payload = {
        "model": MODEL,
        "messages": llm.build_messages([{"role": "user", "content": question}]),
        "temperature": 0.3,
        "max_tokens": MAX_TOKENS,
        "reasoning": {"effort": effort},
    }
    result = {"question": question, "effort": effort}
    started = time.time()
    try:
        resp = client.post(llm.API_URL, json=payload, headers={"Authorization": "Bearer " + key}, timeout=300)
        data = resp.json()
        if resp.status_code != 200 or "error" in data:
            error = data.get("error", {})
            result["error"] = "HTTP %s: %s" % (error.get("code", resp.status_code), str(error.get("message", ""))[:200])
        else:
            choice = data["choices"][0]
            message, usage = choice["message"], data.get("usage") or {}
            result.update(
                content=(message.get("content") or "").strip(),
                reasoning=(message.get("reasoning") or "").strip(),
                finish=choice.get("finish_reason"),
                prompt_tokens=usage.get("prompt_tokens"),
                completion_tokens=usage.get("completion_tokens"),
                total_tokens=usage.get("total_tokens"),
                reasoning_tokens=(usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
            )
    except (httpx.HTTPError, ValueError, KeyError, IndexError) as e:
        result["error"] = "%s: %s" % (type(e).__name__, str(e)[:200])
    result["seconds"] = round(time.time() - started, 1)
    return result


def safe(text):
    """Чтобы теги вроде <ответ> не пропадали на GitHub."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def cell(text, limit=None):
    if limit and len(text) > limit:
        text = text[:limit].rstrip() + "… (полностью ниже)"
    return safe(text).replace("|", "\\|").replace("\n", "<br>")


def num(value):
    return "—" if value is None else str(value)


def build_report(results, questions):
    out = ["# Сравнение: рассуждение выключено и включено", "",
           "Дата: %s. Модель: `%s`. Параметр `reasoning: {effort: \"none\"}` и `{effort: \"high\"}`. "
           "Промпт тот же, что у бота (system prompt и напоминание правил)." % (date.today().isoformat(), MODEL), "",
           "Важно: сам system prompt просит модель писать `<размышление>` и `<ответ>`. Это текст внутри ответа, "
           "он не то же самое, что поле `message.reasoning`. В колонке «Ответ» показано только то, что увидел бы клиент.",
           "", "| № | Рассуждение | Время, с | Токены: всего / ответ / из них рассуждение | Ответ | message.reasoning |",
           "|---|---|---|---|---|---|"]
    for r in results:
        n = questions.index(r["question"]) + 1
        label = dict(EFFORTS)[r["effort"]]
        if "error" in r:
            out.append("| %d | %s | %s | — | **Ошибка:** %s | — |" % (n, label, r["seconds"], cell(r["error"])))
            continue
        answer = llm.split_reasoning(r["content"])[1] or "(пустой ответ, finish: %s)" % r["finish"]
        out.append("| %d | %s | %s | %s / %s / %s | %s | %s |" % (
            n, label, r["seconds"], num(r["total_tokens"]), num(r["completion_tokens"]), num(r["reasoning_tokens"]),
            cell(answer), cell(r["reasoning"], 300) if r["reasoning"] else "пусто"))
    out += ["", "## Вопросы", ""] + ["%d. %s" % (i, q) for i, q in enumerate(questions, 1)]
    out += ["", "## Рассуждения полностью", ""]
    for r in results:
        if "error" in r:
            continue
        tags = llm.split_reasoning(r["content"])[0]
        out += ["### Вопрос %d, рассуждение %s" % (questions.index(r["question"]) + 1, dict(EFFORTS)[r["effort"]]), "",
                "**message.reasoning:**", "", safe(r["reasoning"]) or "пусто", "",
                "**Блок &lt;размышление&gt; внутри ответа:**", "", safe(tags) or "нет", ""]
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="перезаписать comparison.md (ещё 6 запросов)")
    ap.add_argument("--raw", help="куда сохранить сырые результаты в JSON")
    args = ap.parse_args()
    report_path = os.path.join(HERE, "comparison.md")
    if os.path.exists(report_path) and not args.force:
        raise SystemExit("comparison.md уже есть. Чтобы потратить ещё 6 запросов, добавьте --force")
    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        raise SystemExit("OPENROUTER_API_KEY не задан в .env")
    questions = load_questions()

    results = []
    with httpx.Client() as client:
        for i, question in enumerate(questions, 1):
            for effort, _ in EFFORTS:
                r = ask(client, key, question, effort)
                results.append(r)
                print("вопрос %d, effort=%s: %s с, %s" % (
                    i, effort, r["seconds"], r.get("error") or "токенов %s, из них рассуждение %s"
                    % (r["total_tokens"], r["reasoning_tokens"])), flush=True)
                if args.raw:
                    with open(args.raw, "w", encoding="utf-8") as f:
                        json.dump(results, f, ensure_ascii=False, indent=1)

    with open(report_path, "w", encoding="utf-8") as f:
        f.write(build_report(results, questions))
    print("готово:", report_path)


if __name__ == "__main__":
    main()
