
import sys
from pathlib import Path

import streamlit as st


# ==========================================
# 1. ПОДКЛЮЧЕНИЕ МОДУЛЕЙ ПРОЕКТА
# ==========================================

ROOT = Path(__file__).resolve().parents[2]

if str(ROOT) in sys.path:
    sys.path.remove(str(ROOT))

sys.path.insert(0, str(ROOT))

from app.agents.graph_adapter import (
    process_request,
    get_work_mode
)
from app.agents.document_generator import generate_document


# ==========================================
# 2. НАСТРОЙКИ СТРАНИЦЫ
# ==========================================

st.set_page_config(
    page_title="LaborAI",
    page_icon="⚖️",
    layout="wide",
    initial_sidebar_state="expanded"
)


# ==========================================
# 3. УПРАВЛЕНИЕ СОСТОЯНИЕМ ДИАЛОГА
# ==========================================

def reset_dialog():
    """Создаёт новый диалог и очищает данные."""

    st.session_state.messages = [
        {
            "role": "assistant",
            "content": (
                "Здравствуйте! Я LaborAI — помощник "
                "по трудовому праву России. "
                "Расскажите о вашей ситуации."
            )
        }
    ]

    st.session_state.original_question = None
    st.session_state.awaiting_clarification = False
    st.session_state.clarification = ""
    st.session_state.consultation_ready = False
    st.session_state.draft_document = ""
    st.session_state.legal_analysis = ""

    st.session_state.pop("document_editor", None)


# Инициализация состояния приложения
required_keys = [
    "messages",
    "original_question",
    "awaiting_clarification",
    "clarification",
    "consultation_ready",
    "draft_document",
    "legal_analysis"
]

if any(
    key not in st.session_state
    for key in required_keys
):
    reset_dialog()


# ==========================================
# 4. ОТОБРАЖЕНИЕ СООБЩЕНИЙ И ИСТОЧНИКОВ
# ==========================================

def show_message(message):
    """Отображает сообщение и его источники."""

    with st.chat_message(message["role"]):

        st.markdown(message["content"])

        sources = message.get("sources", [])

        if sources:

            with st.expander("📚 Источники ответа"):

                for source in sources:

                    st.markdown(
                        f"**{source.get('title', 'Источник')}**"
                    )

                    st.write(
                        source.get("snippet", "")
                    )

                    url = source.get("url")

                    if url and url.startswith(
                        ("https://", "http://")
                    ):
                        st.markdown(
                            f"[Открыть источник]({url})"
                        )

                    st.divider()


# ==========================================
# 5. БОКОВАЯ ПАНЕЛЬ
# ==========================================

with st.sidebar:

    st.title("⚖️ LaborAI")

    st.caption(
        "Мультиагентная система "
        "по трудовому праву"
    )

    st.divider()

    st.button(
        "➕ Новый диалог",
        on_click=reset_dialog,
        use_container_width=True
    )

    st.subheader("Режим работы")

    if get_work_mode() == "demo":

        st.info("Демонстрационный режим")

    else:

        st.info("Рабочий режим")

    st.subheader("Состояние обращения")

    if st.session_state.awaiting_clarification:

        st.warning("Ожидается уточнение")

    elif st.session_state.consultation_ready:

        st.success("Консультация сформирована")

    else:

        st.info("Готов к новому вопросу")

    st.divider()

    st.subheader("Возможности системы")

    st.markdown("""
    - Анализ трудовой ситуации
    - Уточнение обстоятельств
    - Поиск правовых норм
    - Формирование консультации
    - Подготовка документов
    """)

    st.divider()

    st.caption(
        "Учебный проект. Не заменяет "
        "профессиональную юридическую консультацию."
    )


# ==========================================
# 6. ОСНОВНАЯ СТРАНИЦА
# ==========================================

st.title("Трудовой консультант")

st.caption(
    "Интеллектуальный помощник "
    "по вопросам трудового законодательства"
)

st.warning(
    "Консультации пока формируются на тестовых "
    "данных. Общий граф не подключён."
)


# ==========================================
# 7. ИСТОРИЯ ПЕРЕПИСКИ
# ==========================================

for message in st.session_state.messages:

    show_message(message)


# ==========================================
# 8. ПОЛЕ ВВОДА ПОЛЬЗОВАТЕЛЯ
# ==========================================

if st.session_state.awaiting_clarification:

    placeholder = "Ответьте на уточняющие вопросы..."

else:

    placeholder = "Опишите вашу трудовую ситуацию..."


question = st.chat_input(placeholder)


# ==========================================
# 9. ОБРАБОТКА ОБРАЩЕНИЯ
# ==========================================

if question and question.strip():

    question = question.strip()

    user_message = {
        "role": "user",
        "content": question
    }

    st.session_state.messages.append(
        user_message
    )

    try:

        with st.spinner(
            "Обрабатываем обращение..."
        ):

            # Обработка уточнения
            if st.session_state.awaiting_clarification:

                st.session_state.clarification = question

                result = process_request(
    question=st.session_state.original_question,
    clarification=question,
    chat_history=st.session_state.messages[:-1]
)

            # Обработка нового обращения
            else:

                st.session_state.original_question = question
                st.session_state.clarification = ""
                st.session_state.consultation_ready = False
                st.session_state.draft_document = ""
                st.session_state.legal_analysis = ""

                st.session_state.pop(
                    "document_editor", None
                )

                result = process_request(
    question=question,
    chat_history=st.session_state.messages[:-1]
)

        # Определяем состояние консультации
        st.session_state.awaiting_clarification = (
            result["status"] == "needs_clarification"
        )

        st.session_state.consultation_ready = (
            result["status"] == "ready"
        )

        st.session_state.legal_analysis = str(
            result.get("legal_analysis") or ""
        )

        # Формируем сообщение консультанта
        assistant_message = {
            "role": "assistant",
            "content": result["answer"],
            "sources": result.get("sources", [])
        }

    except Exception as error:

        st.session_state.consultation_ready = False

        assistant_message = {
            "role": "assistant",
            "content": (
                "Произошла ошибка при обработке "
                "обращения. Попробуйте ещё раз."
            ),
            "sources": []
        }

        # Вывод ошибки в терминал разработчика
        print(
            "Consultation error:",
            type(error).__name__
        )

    st.session_state.messages.append(
        assistant_message
    )

    st.rerun()


# ==========================================
# 10. ГЕНЕРАЦИЯ ДОКУМЕНТОВ
# ==========================================

if st.session_state.consultation_ready:

    st.divider()

    st.subheader("📄 Подготовка документов")

    st.caption(
        "Подготовьте черновик письменного "
        "обращения к работодателю."
    )

    document_demo_mode = st.checkbox(
        "Демонстрационная генерация без GigaChat",
        value=True
    )

    if not document_demo_mode:

        st.info(
            "Для генерации через GigaChat необходим "
            "API-ключ. Данные обращения будут "
            "переданы языковой модели."
        )

    if st.button(
        "Сформировать черновик заявления"
    ):

        try:

            with st.spinner(
                "Подготавливаем документ..."
            ):

                document = generate_document(
                    question=(
                        st.session_state.original_question
                    ),
                    clarification=(
                        st.session_state.clarification
                    ),
                    legal_analysis=(
                        st.session_state.legal_analysis
                    ),
                    demo_mode=document_demo_mode
                )

                st.session_state.draft_document = document
                st.session_state.document_editor = document

        except Exception as error:

            st.error(
                "Не удалось создать документ. "
                "Проверьте настройки GigaChat."
            )

            print(
                "Document generation error:",
                type(error).__name__
            )


    # ======================================
    # 11. РЕДАКТИРОВАНИЕ И СКАЧИВАНИЕ
    # ======================================

    if st.session_state.draft_document:

        edited_document = st.text_area(
            "Черновик заявления",
            value=st.session_state.draft_document,
            height=450,
            key="document_editor"
        )

        st.download_button(
            label="⬇ Скачать документ",
            data=edited_document.encode("utf-8"),
            file_name="LaborAI_statement.txt",
            mime="text/plain",
            use_container_width=True
        )

        st.warning(
            "Документ является черновиком. "
            "Перед отправкой проверьте его содержание "
            "и заполните недостающие сведения."
        )
