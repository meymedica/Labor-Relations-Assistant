"""Editable document bodies and local PDF export. No service is contacted here."""
from __future__ import annotations

import io
import re
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer

ASSETS = Path(__file__).resolve().parents[1] / "assets"
for name, font in (("LaborText", "DejaVuSans"), ("LaborBold", "DejaVuSans-Bold")):
    pdfmetrics.registerFont(TTFont(name, str(ASSETS / (font + ".ttf"))))

KINDS = {
    "answer": "Консультация",
    "claim": "Исковое заявление",
    "motion": "Ходатайство",
    "objection": "Возражения на иск",
    "employer": "Заявление работодателю",
    "decision": "Учебный проект решения суда",
    "review": "Разбор материалов",
}

GPK = {
    "131": "69470b15e4eb033f5bfa691094e1d083f32238e9",
    "132": "c04bddd90fe8dd05299705ec675c65ecd0f668dc",
    "194": "11f1c455d8402bd846c5d9808879c6c9e8e68a86",
    "198": "f41a70ae962751e59590a59aec560789f40a6d31",
}


def requested_kind(query):
    if re.search(r"судебн\w* акт|решени\w* суд|судебн\w* решени", query, re.I):
        return "decision"
    if re.search(r"возражени\w* (?:на|по)", query, re.I):
        return "objection"
    if re.search(r"ходатайств", query, re.I):
        return "motion"
    if re.search(r"\bиск(?:а|ом|овое|ового|овому|у|е)?\b|заявлени\w* в суд", query, re.I):
        return "claim"
    if re.search(r"заявлени\w* (?:работодател|директор|начальник)", query, re.I):
        return "employer"
    if re.search(r"\bpdf\b|пдф|разбор материал|сводк[ауи]|отч[её]т", query, re.I):
        return "review"
    return "answer"


def draft(kind, facts="", request="", evidence="", explanation=""):
    """Deliberately leave party identifiers and the disposition for human review."""
    facts = facts.strip() or "[Изложите события в хронологическом порядке, укажите даты и действия сторон.]"
    request = request.strip() or "[Укажите точную просьбу или требования и их обоснование.]"
    evidence = evidence.strip() or "[Назовите документы и поясните, что подтверждает каждый из них.]"
    explanation = explanation.strip() or "[Укажите аргументы и проверьте применимые нормы на дату спора.]"
    signed = "\n\nДата [дд.мм.гггг]                 Подпись ____________________"
    if kind == "claim":
        return f"""В [полное наименование суда]

Истец — [ФИО, дата и место рождения, адрес проживания или пребывания, один идентификатор, контакты].
Представитель — [если участвует, укажите данные, адрес для извещений, идентификатор и полномочия].
Ответчик — [работодатель, адрес, ИНН и ОГРН организации либо сведения об ответчике-гражданине].
Цена иска — [если применимо, сумма и подробный расчёт].

Обстоятельства и нарушение права
{facts}

Доказательства
{evidence}

Обоснование требований
{explanation}

Досудебное урегулирование и примирение
[Укажите предпринятые действия, результаты и соблюдение обязательного порядка, если он предусмотрен.]

Прошу суд
{request}

Приложения
[Перечислите фактические приложения. Проверьте подтверждение отправки копий участникам, доказательства, подписанный расчёт с копиями, документы о пошлине или льготе, полномочиях и досудебных действиях, если применимо.]""" + signed
    if kind == "decision":
        return f"""Учебный материал. Судебное решение не принято.

Вводная часть
[Номер дела, дата и место, суд и состав, участники, предмет спора. Заполняйте только по учебному условию.]

Позиции сторон
{facts}

Заявленные требования и возражения
{request}

Материалы для оценки
{evidence}

Мотивировочная часть
{explanation}
[Разграничьте доводы, установленные обстоятельства и недоказанные утверждения.]

Резолютивная часть
[Оставлено для учебного разбора. Изложите гипотетический результат по каждому требованию, вопрос расходов и порядок обжалования.]"""
    if kind in ("motion", "objection"):
        heading = "Доводы и возражения" if kind == "objection" else "Основания ходатайства"
        return f"""В [наименование суда]
По делу № [номер], стороны [истец и ответчик]
От [ФИО, процессуальное положение, адрес для связи]

{heading}
{facts}

Обоснование
{explanation}

Прошу суд
{request}

Приложения
{evidence}""" + signed
    if kind == "employer":
        return f"""Кому [наименование работодателя, должность и ФИО адресата]
От [ФИО, должность, контакты]

Обстоятельства
{facts}

Прошу
{request}

Приложения
{evidence}""" + signed
    return f"Обстоятельства\n{facts}\n\nМатериалы\n{evidence}\n\nВыводы для проверки\n{explanation}"


HEADINGS = set("""Обстоятельства и нарушение права|Доказательства|Обоснование требований|Досудебное урегулирование и примирение|Прошу суд|Приложения|Вводная часть|Позиции сторон|Заявленные требования и возражения|Материалы для оценки|Мотивировочная часть|Резолютивная часть|Обоснование|Основания ходатайства|Доводы и возражения|Обстоятельства|Прошу|Материалы|Выводы для проверки""".split("|"))


def make_pdf(kind, text):
    if kind not in KINDS or not text.strip() or len(text) > 40000:
        raise ValueError("Укажите вид документа и текст объёмом от 1 до 40 000 знаков.")
    stream = io.BytesIO()
    doc = SimpleDocTemplate(stream, pagesize=A4, leftMargin=24*mm, rightMargin=20*mm,
                            topMargin=26*mm, bottomMargin=24*mm, title=KINDS[kind],
                            author="LaborAI", pageCompression=1)
    main = ParagraphStyle("main", fontName="LaborText", fontSize=10.4,
                          leading=14.9, textColor=colors.HexColor("#30262e"),
                          spaceAfter=3, splitLongWords=True)
    heading = ParagraphStyle("head", parent=main, fontName="LaborBold", fontSize=11.2,
                             leading=15.5, spaceBefore=5, keepWithNext=True)
    title = ParagraphStyle("title", parent=heading, alignment=TA_CENTER, fontSize=16,
                           leading=20, spaceAfter=15, keepWithNext=False)
    label = ("УЧЕБНЫЙ ПРОЕКТ   /   НЕ ИМЕЕТ ЮРИДИЧЕСКОЙ СИЛЫ" if kind == "decision"
             else "ПРОЕКТ   /   ДЛЯ ПРОВЕРКИ")

    def page(canvas, doc):
        w, h = A4
        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor("#DC9DB5"))
        canvas.setLineWidth(0.8)
        canvas.line(doc.leftMargin, h-19*mm, w-doc.rightMargin, h-19*mm)
        canvas.line(doc.leftMargin, 18*mm, w-doc.rightMargin, 18*mm)
        canvas.setFillColor(colors.HexColor("#93375A"))
        canvas.setFont("LaborBold", 10)
        canvas.drawString(doc.leftMargin, h-15*mm, "LaborAI")
        canvas.setFont("LaborBold", 8)
        canvas.drawRightString(w-doc.rightMargin, h-15*mm, label)
        canvas.setFillColor(colors.HexColor("#735965"))
        canvas.setFont("LaborText", 8)
        canvas.drawString(doc.leftMargin, 12*mm, "Учебный проект решения суда" if kind=="decision" else "Проверьте факты, реквизиты и действующую редакцию норм")
        canvas.drawRightString(w-doc.rightMargin, 12*mm, f"Страница {doc.page}")
        canvas.restoreState()

    story = [Paragraph(escape(KINDS[kind]), title)]
    for line in text.splitlines():
        line = "".join(c for c in line if c.isprintable() or c=="\t").strip()
        if not line:
            if not isinstance(story[-1], Spacer):
                story.append(Spacer(1, 5))
            continue
        story.append(Paragraph(escape(line), heading if line in HEADINGS else main))
    if isinstance(story[-1], Spacer):
        story.pop()
    if len(story) > 3 and getattr(story[-1],"text","").startswith("Дата ["):
        # Keep the last paragraph and signature together on multi-page exports.
        n = 3 if isinstance(story[-2], Spacer) else 2
        if len(story)>n and getattr(story[-n-1], "text", "") in HEADINGS:
            n += 1
        story[-n:] = [KeepTogether(story[-n:])]
    doc.build(story, onFirstPage=page, onLaterPages=page)
    return stream.getvalue()
