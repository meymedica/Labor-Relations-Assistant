"""Compatibility entry point for the original search API."""
from app.rag.hybrid import search_legal_docs


def search_legal_docs_with_rerank(query_text, n_results=5):
    return search_legal_docs(query_text, n_results)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('query', nargs='?', default='задержка зарплаты')
    args = parser.parse_args()
    for result in search_legal_docs(args.query):
        print(result['article_id'], result['text'][:200])

