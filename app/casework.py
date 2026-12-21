"""Case-level orchestration. All tasks pass through the same orchestrator.
Document queries use bounded, source-labelled excerpts and a structured response.
"""

from __future__ import annotations

import re

from app.documents import KINDS, draft, requested_kind
from app.graph import build_graph
from app.rag.search import EDITION, tokens

MAX_CONTEXT = 28000
MAX_FILES = 6


def select_text(text, question, limit):
    if len(text) <= limit:
        return text
    terms = set(tokens(question))
    blocks = [text[i : i + 900] for i in range(0, len(text), 900)]
    scores = [len(set(tokens(b)) & terms) for b in blocks]
    start = [0, len(blocks) - 1]
    ranked = sorted(range(1, len(blocks) - 1), key=lambda i: -scores[i])
    selected = sorted((start + ranked)[: max(2, limit // 930)])
    return "\n[…]\n".join(blocks[i] for i in selected)[:limit]


def excerpts(files, query):
    budget = MAX_CONTEXT // max(1, len(files))
    return [
        {
            "id": f"F{i}",
            "name": item["name"],
            "text": select_text(item["text"], query, budget),
            "partial": len(item["text"]) > budget,
        }
        for i, item in enumerate(files, 1)
    ]


def _snippets(fragments, query):
    query_terms = set(tokens(query))
    out = []
    for item in fragments:
        lines = [
            s.strip()
            for s in re.split(r"\n+|(?<=[.!?])\s+", item["text"])
            if s.strip()
            and not s.startswith(
                (
                    "[Слайд ",
                    "[Страница ",
                    "[…]",
                    "ПРОЕКТ   /",
                    "Проверьте факты, реквизиты",
                    "Учебный проект решения суда",
                )
            )
            and not re.fullmatch(r"LaborAI|Страница \d+|Разбор материалов", s.strip())
        ]
        if not lines:
            continue

        def weight(s):
            return 5 * len(query_terms & set(tokens(s))) + min(3, len(re.findall(r"\d+", s)))

        best = sorted(range(len(lines)), key=lambda i: -weight(lines[i]))[:3]
        chosen = " ".join(lines[i] for i in sorted(best))
        out.append(item["name"] + " — " + chosen[:650] + ("…" if len(chosen) > 650 else ""))
    return "\n\n".join(out)


def _overview(rows, query):
    if not rows:
        return ""
    terms = set(tokens(query))
    paragraphs = []
    for row in rows[:2]:
        body = row["text"]
        sentences = [
            s
            for s in re.split(r"(?<=[.!?])\s+(?=[А-Я])", body)
            if len(s) > 60 and "КонсультантПлюс" not in s and not s.startswith("Примечание")
        ]
        if not sentences:
            continue
        sentence = max(sentences, key=lambda s: len(set(tokens(s)) & terms))
        paragraphs.append(
            "Ст. "
            + row["article"]
            + " — «"
            + sentence[:470].strip()
            + ("…" if len(sentence) > 470 else "")
            + "»"
        )
    return "\n\n".join(paragraphs)


def _offline_fields(kind, recent, query, highlights):
    # Do not put an instruction such as "write a claim" into the allegations.
    sentences = re.split(r"(?<=[.!?])\s+|\n+", "\n".join([*recent, query]))
    factual = [
        s
        for s in sentences
        if s.strip()
        and not s.endswith("?")
        and not re.search(
            r"напиш|состав|сдела|подготов|сформир|оформ|помог|проанализир|разбер|судебный акт|нужен иск",
            s,
            re.I,
        )
    ]
    facts = " ".join(factual)[:3000]
    request = ""
    if kind == "claim" and re.search(
        r"(?:задерж|невыплат|не плат|задолж).{0,45}(?:зарплат|заработн)|зарплат.{0,45}(?:не выпла|задерж)",
        query + " " + facts,
        re.I,
    ):
        request = "Взыскать с [ответчик] в мою пользу задолженность по заработной плате за [период] в размере [сумма по проверенному расчёту] руб."
    return draft(kind, facts, request, highlights)


def assist(query, files=(), history=(), kind="auto", llm=None):
    query = query.strip()
    if not query or len(query) > 5000:
        raise ValueError("Введите вопрос до 5 000 знаков.")
    if len(files) > MAX_FILES:
        raise ValueError("Можно использовать до шести материалов за один раз.")
    if kind == "auto":
        kind = (
            requested_kind(query)
            if re.search(
                r"напиш|напечат|сформир|оформ|состав|сдела|созда|подготов|помог|хочу|нуж|пдф|pdf|^иск$|^ходатайство$",
                query,
                re.I,
            )
            else "answer"
        )
    if kind not in KINDS:
        raise ValueError("Выберите тип документа.")
    history = [
        {"role": m["role"], "content": m["content"][:2000]}
        for m in history[-8:]
        if m.get("role") in ("user", "assistant")
    ]
    warnings = []
    recent = [item["content"] for item in history if item["role"] == "user"][-2:]
    search = "\n".join([*recent, query])
    fragments = excerpts(files, search)
    if any(d["partial"] for d in fragments):
        warnings.append(
            "Материалы длинные. Для анализа отобраны начало, конец и фрагменты по запросу. Сверьте результат с полным текстом."
        )
    from app.agents.consultant import FileAnswer
    from app.giga import GigaError

    failure = []

    def invoke_model(system, user):
        if failure:
            raise RuntimeError("AI connection failed")
        try:
            return llm(system, user)
        except GigaError as exc:
            failure.append(str(exc))
            raise

    state = build_graph(llm_json=invoke_model if llm else None).invoke(
        dict(user_message=query, chat_history=history, materials=fragments, document_kind=kind)
    )
    rows = state["retrieved_documents"]
    result = state["response"]
    steps = state["steps"]
    warnings.extend(state.get("errors", []))
    if llm and state["mode"] == "search_only":
        warnings.extend(
            failure or ["ИИ не смог подтвердить ответ по базе. Показаны локальные результаты."]
        )
    if not fragments and kind == "answer" and state["mode"] == "ai":
        text = result["answer"].replace("**", "")
        return dict(
            answer=text,
            kind=kind,
            body=text,
            sources=result["sources"],
            warnings=warnings,
            steps=steps,
            mode="ИИ · консультация",
        )
    reply = FileAnswer.model_validate(result["case_reply"]) if result.get("case_reply") else None
    if reply:
        mode = "ИИ · анализ материалов" if files else "ИИ · проект документа"
        answer = reply.answer
        if reply.files:
            answer += "\n\nИспользованы файлы — " + ", ".join(
                f"{d['id']} ({d['name']})" for d in fragments if d["id"] in reply.files
            )
        rows = [r for r in rows if r["article"] in reply.articles]
        if rows:
            answer += "\n\nТК РФ, ст. " + ", ".join(r["article"] for r in rows)
        if reply.questions:
            answer += "\n\nДля уточнения\n" + "\n".join("• " + q for q in reply.questions)
        body = draft(kind, reply.facts, reply.request, reply.evidence, reply.explanation)
    else:
        mode = "Локально · поиск и шаблоны"
        highlights = _snippets(fragments, search)
        answer = (
            "В материалах нашёл следующие фрагменты по запросу.\n\n" + highlights
            if highlights
            else ""
        )
        if kind in ("answer", "review"):
            overview = _overview(rows, search)
            if overview:
                answer += "\n\nВозможные нормы для проверки в архиве ТК РФ\n\n" + overview
            if not answer.strip():
                answer = "Не нашёл подходящего фрагмента. Опишите, что произошло, в какие даты и что хотите получить от работодателя."
        else:
            answer = (
                "Подготовил редактируемый шаблон. Проверьте обстоятельства и список доказательств. "
                "Замените поля в квадратных скобках и удалите лишнее.\n\n" + answer
            )
        body = _offline_fields(kind, recent, query, highlights)
    answer = answer.strip()
    if rows or kind in ("answer", "review"):
        answer += f"\n\nАрхив ТК РФ от {rows[0]['edition'] if rows else EDITION}. Проверьте действующую редакцию и применимость к вашему случаю."
    if kind == "decision":
        answer = (
            "Учебный проект не имеет юридической силы. Для обращения от своего имени выберите иск или ходатайство.\n\n"
            + answer
        )
    if kind in ("review", "answer"):
        body = answer
    return dict(
        answer=answer.strip(),
        body=body.strip(),
        sources=rows,
        warnings=warnings,
        kind=kind,
        mode=mode,
        steps=steps,
    )
