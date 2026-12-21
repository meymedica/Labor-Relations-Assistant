"""CLI: python -m app.main [question]."""
import argparse
from app.graph import build_graph


def main():
    parser = argparse.ArgumentParser(description='Трудовой консультант РФ')
    parser.add_argument('question',nargs='?')
    args = parser.parse_args()
    graph = build_graph()
    history = []
    while True:
        try:
            question = args.question if args.question is not None else input('\nВы (выход: /exit): ')
        except (EOFError,KeyboardInterrupt):
            break
        if question.strip()=='/exit': break
        result = graph.invoke({'user_message':question,'chat_history':history})['response']
        print('\n'+result['answer'])
        for source in result['sources']:
            print(f"\nТК РФ, ст. {source['article']} (ред. {source['edition']})\n{source['text'][:600]}…")
        history += [{'role':'user','content':question},{'role':'assistant','content':result['answer']}]
        if args.question is not None: break

if __name__ == '__main__':
    main()
