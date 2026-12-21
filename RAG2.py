"""Export the archived Chroma texts or index a verified local TK RF PDF."""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
from pathlib import Path

from app.rag.search import ARTICLE_RE, CORPUS, ROOT, EDITION, SAVED_AT


def clean_text(text: str) -> str:
    text = re.sub(r'КонсультантПлюс\s+надежная правовая поддержка\s+www\.consultant\.ru\s+Страница\s+\d+\s+из\s+\d+\s+Документ предоставлен КонсультантПлюс\s+Дата сохранения:\s*\d{2}\.\d{2}\.\d{4}\s+"Трудовой кодекс Российской Федерации"\s+от\s+30\.12\.2001\s+N\s+197-ФЗ\s+\(ред\. от \d{2}\.\d{2}\.\d{4}\)', ' ', text)
    return re.sub(r'\s+', ' ', text).strip()


def make_corpus(texts, output: Path, edition: str, saved_at: str):
    articles = {}
    for text in texts:
        text = clean_text(text)
        match = ARTICLE_RE.match(text)
        if match:
            number = match.group(1)
            if number in articles:
                raise ValueError(f'Повтор статьи {number}; проверьте исходные материалы')
            articles[number] = {'article': number, 'text': text}
    if not articles:
        raise ValueError('Не найдено ни одной статьи; старый индекс не изменён')
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix('.tmp')
    temp.write_text(json.dumps({'edition': edition, 'saved_at': saved_at, 'articles': list(articles.values())}, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(output)
    return len(articles)


def from_chroma(db: Path):
    with sqlite3.connect(db.resolve().as_uri()+'?mode=ro', uri=True) as conn:
        return [r[0] for r in conn.execute('''SELECT m.string_value FROM embedding_metadata m JOIN embeddings e ON e.id=m.id JOIN segments s ON s.id=e.segment_id JOIN collections c ON c.id=s.collection WHERE m.key='chroma:document' AND c.name='ragchunker' ORDER BY CAST(e.embedding_id AS INTEGER)''')]


def from_pdf(path: Path):
    from pypdf import PdfReader
    reader = PdfReader(path)
    text = '\n'.join(page.extract_text() or '' for page in reader.pages)
    return re.split(r'(?im)(?=^\s*Статья\s+\d+(?:[.-]\d+)*\.\s)', text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pdf', type=Path)
    parser.add_argument('--db', type=Path, default=ROOT/'chroma_db/chroma.sqlite3')
    parser.add_argument('--output', type=Path, default=CORPUS)
    parser.add_argument('--edition')
    parser.add_argument('--saved-at')
    args = parser.parse_args()
    if args.pdf and not (args.edition and args.saved_at):
        parser.error('Для нового PDF укажите --edition и --saved-at после проверки документа')
    texts = from_pdf(args.pdf) if args.pdf else from_chroma(args.db)
    n = make_corpus(texts, args.output, args.edition or EDITION, args.saved_at or SAVED_AT)
    print(f'Статей в индексе: {n}. Файл: {args.output}')

if __name__ == '__main__':
    main()
