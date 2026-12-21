from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import streamlit as st

from app.casework import MAX_FILES, assist
from app.documents import GPK, KINDS, make_pdf
from app.giga import GigaError
from app.llm import configured_llm
from app.media import AUDIO, EXTENSIONS, MAX_CHARS, ReadError, extract
from app.rag.hybrid import installed
from app.rag.search import EDITION

st.set_page_config(
    page_title="LaborAI · Трудовое право",
    page_icon="⚖️",
    layout="centered",
    initial_sidebar_state="expanded",
)
st.markdown(
    """<style>
.block-container {max-width: 860px; padding-top: 3.7rem; padding-bottom: 5rem}
[data-testid="stSidebar"] {border-right: 1px solid #efd9e3}
[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {padding-top:1.75rem}
h1,h2,h3 {letter-spacing:-.025em}
[data-testid="stChatMessage"] {border-radius: 17px; padding: 1.05rem 1.2rem}
[data-testid="stChatMessage"] [data-testid="stText"] pre {font-family: inherit; line-height:1.55; font-size:1rem}
[data-testid="stChatInput"] {border:1px solid #dcb3c4; border-radius:20px; background:white}
[data-testid="stFileUploaderDropzone"] {background:#fffafc}
[data-testid="stButton"] button,[data-testid="stDownloadButton"] button {border-radius:12px}
.wordmark{font-size:27px;font-weight:720;letter-spacing:-1px;color:#752340;display:flex;align-items:center;gap:11px}
.emblem{border-radius:13px;background:#a7305b;color:white;display:inline-grid;place-items:center;width:42px;height:42px;font-size:23px}
.kicker{font-size:12px;letter-spacing:.13em;color:#9a345a;font-weight:650;margin-bottom:.5rem}
</style>""",
    unsafe_allow_html=True,
)

s = st.session_state
s.setdefault("folder", [])
s.setdefault("messages", [])
s.setdefault("serial", 0)
s.setdefault("tab", "Диалог")
s.setdefault("draft_id", None)
s.setdefault("kind", "auto")
model = configured_llm()
provider = os.getenv("LABOR_PROVIDER", "gigachat").strip().lower()
is_giga = provider == "gigachat"
api_ready = provider == "openai" and bool(os.getenv("OPENAI_API_KEY", "").strip())
host = (
    "GigaChat · api.giga.chat"
    if is_giga
    else urlparse(os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")).hostname or "API"
)


def clear_case():
    serial = s.serial + 1
    s.clear()
    s.serial = serial


def edit_answer(index):
    s.draft_id = index
    s.tab = "Документ"


def display_mode():
    if s.get("allow_ai") and model:
        return "ИИ · " + (model.model if is_giga else os.getenv("OPENAI_MODEL", ""))
    return "Локальный поиск и шаблоны"


def queue_audio(item):
    s.queued_question = item["text"][:5000]
    s.tab = "Диалог"


def remove_file(item):
    s.folder = [f for f in s.folder if f["id"] != item["id"]]


with st.sidebar:
    st.markdown(
        '<div class="wordmark"><span class="emblem">§</span>LaborAI</div>', unsafe_allow_html=True
    )
    st.caption("Трудовое право России")
    st.button("Новое дело", icon=":material/add:", width="stretch", on_click=clear_case)
    st.caption("Правовая база · ТК РФ от " + EDITION)
    if installed() and os.getenv("LABOR_RAG", "auto") == "auto":
        st.caption("Установлены E5 и BGE. Результат поиска виден под ответом.")
    else:
        st.caption("Локальный поиск. Для подключения E5 и BGE запустите RAG.cmd.")
    with st.expander("Настройки ИИ и приватность", expanded=False):
        if not model:
            field = "GIGACHAT_CREDENTIALS" if is_giga else "OPENAI_API_KEY и OPENAI_MODEL"
            st.caption(f"Для генерации задайте {field} в .env и перезапустите приложение.")
        st.caption(
            f"Провайдер — {host}. Обработка может тарифицироваться. Удалите лишние персональные сведения."
        )
        st.checkbox(
            "Передавать вопрос, историю и выбранные фрагменты в ИИ",
            key="allow_ai",
            disabled=not bool(model),
        )
        if is_giga:
            st.caption(
                "Голос и снимки распознаются локально. Проверка отправит только тестовую фразу без материалов дела."
            )
            if st.button("Проверить GigaChat", disabled=not model):
                try:
                    status = model('Верни только JSON {"ok":true}', "Проверка соединения.")
                    if status.get("ok") is True:
                        st.success("Получен тестовый ответ от " + model.model)
                    else:
                        st.warning("Ответ получен, но формат не совпал.")
                except GigaError as exc:
                    st.error(str(exc))
        else:
            st.checkbox(
                "Передавать аудио, фото и сканы для распознавания через API",
                key="allow_media",
                disabled=not api_ready,
            )
        st.caption(
            "История может включать выдержки даже из снятых с выбора материалов. Для очистки нажмите «Новое дело». Без разрешения файлы обрабатываются локально. Фото распознаёт встроенный Tesseract. Для локального голоса один раз запустите VOICE.cmd. Редактор PDF работает локально."
        )
    st.subheader("Материалы дела")
    sources = st.file_uploader(
        "Прикрепить файлы",
        accept_multiple_files=True,
        type=EXTENSIONS,
        key=f"upload_{s.serial}",
        help="До 20 МБ каждый. После загрузки нажмите «Добавить в дело».",
    )
    st.caption("Word, PDF, PPTX, TXT, фото и аудио · до 20 МБ")
    with st.expander("Записать голос"):
        audio = st.audio_input("Голосовое сообщение", key=f"mic_{s.serial}")
    if any(f.name.lower().endswith(".pdf") for f in sources):
        force = st.checkbox(
            "Распознать все страницы PDF как сканы",
            help="Для PDF, где часть текста находится на изображениях. До 12 страниц.",
        )
    else:
        force = False
    if sources or audio:
        if api_ready and s.get("allow_media"):
            st.warning("Фото, аудио и страницы для распознавания отправятся провайдеру.")
        else:
            st.caption("Распознавание на этом компьютере")
    if st.button(
        "Добавить в дело",
        type="primary",
        width="stretch",
        icon=":material/document_scanner:",
        disabled=not (sources or audio),
    ):
        to_read = [(f.name, f) for f in sources]
        if audio:
            to_read.append(("Голосовая запись.wav", audio))
        if len(to_read) + len(s.folder) > MAX_FILES:
            st.error("Одновременно можно добавить до шести материалов. Удалите лишние.")
        else:
            notices = []
            for name, f in to_read:
                try:
                    with st.spinner("Читаю материал…"):
                        text = extract(
                            name,
                            f.getvalue(),
                            remote=bool(api_ready and s.get("allow_media")),
                            force_ocr=force,
                        )
                    s.folder.append(
                        {
                            "id": uuid.uuid4().hex,
                            "name": Path(name).name[:140],
                            "text": text,
                            "voice": Path(name).suffix[1:].lower() in AUDIO,
                        }
                    )
                except ReadError as exc:
                    notices.append(f"{name} — {exc}")
            s.serial += 1
            s.notices = notices
            s.tab = "Диалог"
            st.rerun()
    if s.get("notices"):
        for note in s.notices:
            st.error(note)
        if st.button("Скрыть сообщения"):
            s.notices = []
            st.rerun()
    if s.folder:
        st.caption(
            "Проверьте распознанные имена, даты и суммы. Изменения сохраняются в этом сеансе."
        )
    enabled = []
    for pos, item in enumerate(s.folder, 1):
        active = st.checkbox(f"{pos}. {item['name']}", value=True, key="use_" + item["id"])
        with st.expander("Проверить текст · " + str(pos)):
            item["text"] = st.text_area(
                "Текст материала",
                item["text"],
                height=215,
                max_chars=MAX_CHARS,
                key="edit_" + item["id"],
            )
            if item["voice"]:
                st.button(
                    "Задать вопрос из записи",
                    key="ask_" + item["id"],
                    disabled=not item["text"].strip() or len(item["text"]) > 5000,
                    on_click=queue_audio,
                    args=(item,),
                )
                if len(item["text"]) > 5000:
                    st.caption("Длинную запись можно использовать как материал к вопросу.")
            st.button(
                "Убрать из дела", key="remove_" + item["id"], on_click=remove_file, args=(item,)
            )
        if active and item["text"].strip():
            enabled.append(item)
    st.divider()
    st.caption(
        f"В деле {len(s.folder)} из {MAX_FILES} материалов. История остаётся в сеансе. «Новое дело» очищает её вместе с материалами."
    )

st.markdown('<div class="kicker">ПРАВОВОЙ АССИСТЕНТ</div>', unsafe_allow_html=True)
head, status = st.columns([1.2, 1], vertical_alignment="center")
with head:
    st.title("Работа с делом")
with status:
    st.caption(f"{display_mode()}  ·  Выбрано файлов {len(enabled)}")
st.segmented_control(
    "Раздел",
    ["Диалог", "Документ"],
    key="tab",
    label_visibility="collapsed",
    selection_mode="single",
    width="stretch",
)
if s.tab == "Документ":
    choices = [i for i, m in enumerate(s.messages) if m["role"] == "assistant"]
    if not choices:
        st.info(
            "Опишите ситуацию в диалоге и выберите нужный вид документа. Здесь можно будет отредактировать и скачать PDF."
        )
    else:
        if s.draft_id not in choices:
            s.draft_id = choices[-1]
        titles = {
            i: f"{i // 2 + 1}. {KINDS[s.messages[i]['kind']]} · {s.messages[i - 1]['content'][:55]}"
            for i in choices
        }
        idx = st.selectbox("Версия", choices, key="draft_id", format_func=titles.get)
        msg = s.messages[idx]
        kind = msg["kind"]
        st.subheader(KINDS[kind])
        if kind == "decision":
            st.warning(
                "Это учебный проект без юридической силы. Для обращения в суд от своего имени выберите иск или ходатайство."
            )
        elif kind == "claim":
            st.info(
                "Сверьте реквизиты, подсудность, расчёт и приложения до подписания. Одного PDF для подачи может быть недостаточно."
            )
        if kind in ("claim", "decision"):
            refs = ("131", "132") if kind == "claim" else ("194", "198")
            st.markdown(
                "  ·  ".join(
                    f"[ГПК РФ, ст. {n}](https://www.consultant.ru/document/cons_doc_LAW_39570/{GPK[n]}/)"
                    for n in refs
                )
            )
        st.caption(
            "Исправьте текст и нажмите «Сформировать PDF». Файл можно скачать и проверить. Отправки в суд нет."
        )
        with st.form("editing_" + str(idx)):
            edited = st.text_area(
                "Текст документа", msg["body"], height=410, max_chars=40000, key="body_" + str(idx)
            )
            create = st.form_submit_button(
                "Сформировать PDF", type="primary", icon=":material/picture_as_pdf:"
            )
        if create:
            try:
                content = make_pdf(kind, edited)
                msg["body"] = edited
                msg["pdf"] = content
            except ValueError as exc:
                st.error(str(exc))
            except Exception:
                st.error("Ошибка создания PDF. Проверьте текст и наличие файлов шрифтов в assets.")
        if msg.get("pdf"):
            st.download_button(
                "Скачать последнюю сборку PDF",
                msg["pdf"],
                file_name="LaborAI-" + kind + ".pdf",
                mime="application/pdf",
                on_click="ignore",
                icon=":material/download:",
            )
            st.caption("После правок заново сформируйте PDF, чтобы обновить скачиваемую версию.")
    st.stop()

kinds = {"auto": "Определить по вопросу", **KINDS}
st.selectbox("Что подготовить", list(kinds), format_func=kinds.get, key="kind")
if s.kind == "decision":
    st.warning(
        "Решение выносит суд. Здесь доступен только учебный проект. Для предъявления требований выберите иск."
    )
if not s.messages and s.kind == "auto":
    st.subheader("Что произошло на работе?")
    st.write(
        "Опишите ситуацию или добавьте материалы слева. Я помогу найти важные пункты и подготовить документ."
    )
    if not s.allow_ai:
        st.caption(
            "В локальном режиме доступны выдержки, поиск по архиву и шаблоны. Для персонального ответа включите ИИ в настройках."
        )
    c1, c2 = st.columns(2)
    if c1.button(
        "Разобрать материалы",
        icon=":material/find_in_page:",
        width="stretch",
        disabled=not enabled,
        key="analyze",
    ):
        s.queued_question = "Разбери приложенные материалы. Какие сроки и обязательства в них указаны? Чего не хватает для вывода?"
    if c2.button("Подготовить иск", icon=":material/edit_document:", width="stretch"):
        s.queued_question = (
            "Помоги составить исковое заявление по трудовому спору. Укажи, что ещё нужно уточнить."
        )
if not s.messages:
    st.caption(
        f"База ТК РФ в редакции от {EDITION}. Актуальность норм и применимость выводов нужно проверить."
    )
for idx, m in enumerate(s.messages):
    with st.chat_message(m["role"]):
        st.text(m["content"])
        if m["role"] == "user":
            if m.get("files"):
                st.text("Материалы · " + ", ".join(m["files"]))
        else:
            st.caption(m["mode"])
            if m.get("steps"):
                with st.expander("Как подготовлен ответ"):
                    for i, step in enumerate(m["steps"], 1):
                        st.text(f"{i}. {step}")
            for warning in m.get("warnings", []):
                st.warning(warning)
            if m.get("sources"):
                with st.expander("Проверить статьи ТК РФ"):
                    for r in m["sources"]:
                        st.caption(f"Ст. {r['article']} · редакция от {r['edition']}")
                        st.text(r["text"])
            st.button(
                "Открыть в редакторе PDF · " + KINDS[m["kind"]],
                key="open_" + str(idx),
                on_click=edit_answer,
                args=(idx,),
                icon=":material/edit_note:",
            )
typed = st.chat_input("Задайте вопрос или попросите составить документ", max_chars=5000)
query = s.pop("queued_question", None) or typed
if query and query.strip():
    with st.spinner("Ищу статьи ТК РФ и проверяю материалы…"):
        try:
            result = assist(query, enabled, s.messages, s.kind, model if s.allow_ai else None)
        except ValueError as exc:
            st.error(str(exc))
            st.stop()
        except Exception:
            st.error("Обработка прервалась. Проверьте файлы и повторите запрос.")
            st.stop()
    s.messages.extend(
        [
            {"role": "user", "content": query, "files": [f["name"] for f in enabled]},
            {"role": "assistant", "content": result.pop("answer"), **result},
        ]
    )
    st.rerun()

