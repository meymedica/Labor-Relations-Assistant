
import streamlit as st
from agents.consultant import get_consultant_response

st.set_page_config(
    page_title="Трудовой консультант",
    page_icon="⚖️",
    layout="centered",
)

st.title("⚖️ Трудовой консультант")
st.warning(
    "Учебный прототип. Ответы пока не проверяются "
    "по нормативным документам."
)
with st.expander("📚 Источники ответа"):
    
    st.caption("Источники появятся после подключения поиска по документам.")

# История сообщений в рамках текущего сеанса
if "messages" not in st.session_state:
    st.session_state.messages = [
        {
            "role": "assistant",
            "content": (
                "Здравствуйте! Я помогу разобраться с вопросами "
                "трудового права России. Задайте свой вопрос."
            ),
        }
    ]

# Отображаем историю переписки
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

        if message.get("sources"):
            with st.expander("Найденные источники"):
                for source in message["sources"]:
                    st.markdown(f"**{source['title']}**")
                    st.write(source["snippet"])

# Поле ввода вопроса
question = st.chat_input("Напишите свой вопрос о трудовом праве...")

if question:
    st.session_state.messages.append(
        {"role": "user", "content": question}
    )

    with st.chat_message("user"):
        st.markdown(question)

    # Временный ответ для проверки интерфейса
    
    answer = get_consultant_response(question)


    with st.chat_message("assistant"):
        st.markdown(answer)

        st.info(
            "Пока используются демонстрационные данные. "
            "Ответ не является юридической консультацией."
        )

    st.session_state.messages.append(
        {"role": "assistant", "content": answer}
    )

