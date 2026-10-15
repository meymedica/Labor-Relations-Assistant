from app.graph import build_graph


def main():
    graph = build_graph()

    result = graph.invoke({
        "session_id": "test-session",
        "user_message": "Работодатель задерживает зарплату",
        "chat_history": [],
    })

    print(result)


if __name__ == "__main__":
    main()
