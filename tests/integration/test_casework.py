"""Generate small local fixtures. These tests never contact a provider."""

import io
import json
import subprocess
import zipfile
from pathlib import Path

import pytest
from docx import Document
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.util import Inches
from pypdf import PdfReader
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from streamlit.testing.v1 import AppTest

from app import media
from app.casework import MAX_CONTEXT, assist, excerpts
from app.documents import ASSETS, KINDS, draft, make_pdf
from app.media import ReadError, extract


def serialized(obj):
    out = io.BytesIO()
    obj.save(out)
    return out.getvalue()


def photo():
    im = Image.new("RGB", (1150, 210), "white")
    ImageDraw.Draw(im).text(
        (40, 65),
        "Оклад 37500 рублей",
        fill="black",
        font=ImageFont.truetype(str(ASSETS / "DejaVuSans.ttf"), 50),
    )
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def test_docx_table():
    doc = Document()
    doc.add_paragraph("Стаж с 2022 года")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Сумма"
    table.cell(0, 1).text = "37 500"
    s = extract("пример.DOCX", serialized(doc))
    assert "Стаж" in s and "Сумма | 37 500" in s


def test_presentation():
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.shapes.add_textbox(0, 0, Inches(3), Inches(1)).text = "Условия труда"
    shape = slide.shapes.add_table(1, 2, 0, 0, Inches(4), Inches(1))
    shape.table.cell(0, 1).text = "Таблица"
    slide.notes_slide.notes_text_frame.text = "Для проверки"
    s = extract("пример.pptx", serialized(prs))
    for value in ("[Слайд 1]", "Условия труда", "Таблица", "Для проверки"):
        assert value in s


@pytest.mark.parametrize("enc", ["utf-8-sig", "utf-16", "cp1251"])
def test_text(enc):
    assert extract("1.txt", "Оклад 37 500".encode(enc)) == "Оклад 37 500"


@pytest.mark.parametrize(
    "name,data",
    [
        ("пусто.txt", b""),
        ("1.exe", b"unsafe"),
        ("1.docx", b"abc"),
        ("1.png", b"bad"),
        ("file.txt", b"x" * 100001),
        ("1.pdf", b"wrong"),
    ],
)
def test_bad_files(name, data):
    with pytest.raises(ReadError):
        extract(name, data)


def test_archive_limit():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for i in range(2501):
            archive.writestr(str(i), "x")
    with pytest.raises(ReadError, match="Office"):
        extract("doc.docx", buffer.getvalue())


def test_legacy_word(monkeypatch):
    monkeypatch.setenv("ANTIWORD_CMD", "antiword")

    def fake(cmd, **kwargs):
        assert Path(cmd[-1]).name == "document.doc"
        return subprocess.CompletedProcess(cmd, 0, "Трудовой договор".encode())

    monkeypatch.setattr(subprocess, "run", fake)
    assert "договор" in extract("1.doc", bytes.fromhex("D0CF11E0A1B11AE1"))


def test_photo_and_scanned_pdf(monkeypatch):
    monkeypatch.setenv("LABOR_OCR_LANG", "rus+eng")
    data = photo()
    assert "37500" in extract("лист.png", data)
    b = io.BytesIO()
    c = Canvas(b, pagesize=(535, 110))
    c.drawImage(ImageReader(io.BytesIO(data)), 0, 0, 535, 110)
    c.showPage()
    c.setFont("LaborText", 12)
    c.drawString(10, 55, "Текст второй страницы")
    c.save()
    result = extract("смешанный.pdf", b.getvalue())
    assert "37500" in result and "второй" in result and "распознано" in result


def test_remote_media(monkeypatch):
    calls = []

    def fake(path, **kw):
        calls.append(path)
        if path == "/audio/transcriptions":
            assert kw["files"]["file"][0] == "voice.wav"
            return {"text": "Нужна помощь с отпуском."}
        assert kw["json"]["messages"][0]["content"][1]["image_url"]["url"].startswith(
            "data:image/jpeg;base64,"
        )
        return {"choices": [{"message": {"content": "Зарплата"}}]}

    monkeypatch.setattr(media, "_post", fake)
    assert "отпуском" in extract("audio.wav", b"RIFF", remote=True)
    assert "Зарплата" in extract("picture.jpg", photo(), remote=True)
    assert calls == ["/audio/transcriptions", "/chat/completions"]


def test_no_implicit_cloud(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "fake-key")
    monkeypatch.setenv("LABOR_WHISPER_PATH", "/__absent__")
    monkeypatch.setattr(media, "_post", lambda *a, **kw: pytest.fail("Unexpected network request"))
    with pytest.raises(ReadError, match="голоса"):
        extract("recording.mp3", b"123")


@pytest.mark.parametrize("kind", list(KINDS))
def test_export(kind):
    body = draft(kind, "Работник <Иванов> & работодатель", "37 500 руб.", "Трудовой договор")
    content = make_pdf(kind, body)
    text = extract("черновик.pdf", content)
    assert content.startswith(b"%PDF-")
    assert "Иванов" in text and "работодатель" in text
    assert "ПРОЕКТ" in text
    if kind == "decision":
        assert "НЕ ИМЕЕТ ЮРИДИЧЕСКОЙ СИЛЫ" in text


def test_multi_page():
    raw = make_pdf("decision", "Трудовой спор. Рассматриваемые обстоятельства.\n" * 115)
    pages = PdfReader(io.BytesIO(raw)).pages
    assert len(pages) > 1
    assert all("УЧЕБНЫЙ ПРОЕКТ" in page.extract_text() for page in pages)


def test_form_from_question():
    r = assist(
        "Задержали зарплату. Составь иск в суд.", [{"name": "долг.txt", "text": "Долг 27 000 руб."}]
    )
    assert r["kind"] == "claim" and "27 000" in r["body"] and "Составь" not in r["body"]
    assert "Взыскать" in r["body"]
    assert assist("Подготовь судебный акт")["kind"] == "decision"
    assert assist("Что такое иск?")["kind"] == "answer"


def earlier_agent(system, prompt):
    import re

    if "определить категорию" in system:
        return {"candidates": ["salary_delay"]}
    if "Извлеки" in system:
        return {"facts": {}}
    assert "юридического аналитика" in system
    ids = re.findall(r"Статья со следующим айди - (doc_\d+)", prompt)
    return dict(
        case_summary="Проверка периода",
        source_assessments=[
            dict(
                source_id=i,
                relevance_status="relevant" if i == "doc_1" else "irrelevant",
                relevance_reason="Проверено",
            )
            for i in ids
        ],
        fact_assessments=[],
        violation_assessments=[],
        clarification_questions=[],
        additional_search_queries=[],
        legal_reasoning="Архив",
        recommended_next_steps=[],
    )


def test_attachment_context():
    attachments = [{"name": "tab.txt", "text": "Период с января по март."}]

    def model(system, prompt):
        if "помощник по трудовому" not in system:
            return earlier_agent(system, prompt)
        data = json.loads(prompt)
        assert len(data["archive_TK_RF"]) == 1
        assert data["analysis"]["applicable_sources"] == ["doc_1"]
        assert data["materials"][0]["text"] == attachments[0]["text"]
        assert "зарплат" in data["history"][0]["content"]
        return {
            "answer": "Есть сведения о периоде.",
            "files": ["F1"],
            "articles": [data["archive_TK_RF"][0]["article"]],
            "facts": "С января по март",
            "request": "Проверить расчёт.",
            "questions": ["Какая дата выплаты?"],
        }

    result = assist(
        "Составь иск", attachments, [{"role": "user", "content": "Задержка зарплаты"}], llm=model
    )
    assert "января" in result["body"] and "Проверить расчёт" in result["body"]
    assert "tab.txt" in result["answer"] and result["mode"].startswith("ИИ")


@pytest.mark.parametrize(
    "bad", [{"files": ["F8"]}, {"articles": ["999999"]}, {"explanation": "ст. 99999"}]
)
def test_fake_reference(bad):
    calls = []

    def model(system, prompt):
        if "помощник по трудовому" not in system:
            return earlier_agent(system, prompt)
        calls.append("consultant")
        source = json.loads(prompt)["archive_TK_RF"][0]["article"]
        return {"answer": "Скрыть ответ", "files": ["F1"], "articles": [source], **bad}

    r = assist("Составь ходатайство", [{"name": "a.txt", "text": "отпуск"}], llm=model)
    assert calls == ["consultant"]
    assert "Скрыть ответ" not in r["answer"] and r["warnings"]


def test_long_text():
    files = [
        {"name": "case", "text": "начало " + "один " * 9500 + "отпуск " + "два " * 2500 + "конец"}
    ] * 6
    context = excerpts(files, "отпуск")
    assert all(f["partial"] and "отпуск" in f["text"] and "конец" in f["text"] for f in context)
    assert sum(len(f["text"]) for f in context) <= MAX_CONTEXT


def test_app_roundtrip():
    app = AppTest.from_file(str(ASSETS.parent / "app/agents/app.py"), default_timeout=30).run()
    assert not app.exception
    app.file_uploader[0].upload("test.txt", "Долг 37000 руб.".encode(), "text/plain").run()
    next(b for b in app.button if b.label == "Добавить в дело").click().run()
    assert app.session_state["folder"][0]["name"] == "test.txt"
    app.chat_input[0].set_value("Составь иск о задержке зарплаты").run()
    next(b for b in app.button if "редакторе PDF" in b.label).click().run()
    assert not app.exception
    next(b for b in app.button if "Сформировать PDF" in b.label).click().run()
    assert not app.exception
    data = app.session_state["messages"][-1]["pdf"]
    assert "37000" in extract("draft.pdf", data)
    next(b for b in app.button if b.label == "Новое дело").click().run()
    assert not app.exception
    assert not app.session_state["messages"] and not app.session_state["folder"]
