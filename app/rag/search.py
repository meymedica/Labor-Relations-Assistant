"""Read-only search of the bundled legal corpus. No model download required."""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

from nltk.stem.snowball import RussianStemmer

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / 'data/legal/articles.json'
TITLE = 'Трудовой кодекс Российской Федерации'
EDITION = '28.12.2025'
SAVED_AT = '12.01.2026'
ARTICLE_RE = re.compile(r'^Статья\s+(\d+(?:[.-]\d+)*)\.\s*', re.I)
STEMMER = RussianStemmer()
STOP = set('и в во на не что это как ли по за для от до с со у я мы мне меня мой моя они он она а но или если то же был была были есть быть о об из к ко при так уже еще ещё очень нужно можно хочу делать работодатель работник работа трудовой рф здравствуйте привет добрый день помогите скажите пожалуйста'.split())
# Query expansion / ranking hints, not legal determinations.
HINTS = [
 (r'невыплат\w*.{0,30}(?:зарплат|заработн)|задолженност\w*.{0,30}зарплат|не заплатили|задержк\w* (?:оплат|заработн)', ['136','236','142']),
 (r'задерж\w*.{0,55}(?:зарплат|выплат|денег)|(?:зарплат|заработн\w* плат).{0,55}(?:задерж|не плат|не выплат)|не платят зарплат|не выплач\w* зарплат', ['136','142','236']),
 (r'приостанов\w* работ|не выходить на работу', ['142','236']),
 (r'увол\w*.{0,100}(?:расч[её]т|деньг|выплат|перевел)|расч[её]т.{0,60}увол|последний рабочий день.{0,100}(?:денег|деньг|выплат|перевел)', ['140','236','84.1']),
 (r'собственн\w* желан|застав\w* увол|принужд\w* к увольн', ['80','392','81']),
 (r'увол|сокращен', ['81','84.1','392']),
 (r'сокращен\w* (?:штат|численност)', ['180','179','178','82','81']),
 (r'прогул', ['81','193','192']),
 (r'беремен', ['261','70','254']),
 (r'сверхуроч|переработ|рабочий день.{0,90}(?:доплач|не плат)|(?:задержива|работаем|пашем).{0,45}(?:вечер|ноч)', ['99','152','91']),
 (r'преми', ['129','135','191']),
 (r'отпуск', ['123','124','114','115']),
 (r'отпускн', ['136','236','124']),
 (r'отзыв\w* из отпуск|выход\w* из отпуск|выйти из отпуск|прерыва\w* отпуск', ['125']),
 (r'измен\w*.{0,50}(?:договор|оклад|услови)|перевод\w* на|переводят|оклад уреза|меня\w* систему оплаты', ['72','74','77','135','178']),
 (r'друг\w* должност|друг\w* функци|перевод\w* на|переводят', ['72.1','72','60']),
 (r'переезжа|переезд|друг\w* местност', ['72.1','77','178']),
 (r'дополнительн\w* обязанност|совмещен|без доплат|в договоре этого нет|не предусмотрен\w* договор', ['60','60.2','151']),
 (r'удержан|удержива|вычита\w* из зарплат|вычел|недостач|материальн\w* ущерб', ['137','138','247','248']),
 (r'выговор|дисциплинар|объяснительн', ['193','192']),
 (r'штраф|штрафан|оштраф', ['192','193','137']),
 (r'трудов\w* инспекц|жалоб|защит\w* прав', ['352','356','357','392']),
 (r'испытательн|испытани', ['70','71']),
 (r'больничн|нетрудоспособ', ['183']),
 (r'договор\w*.{0,50}(?:нет|не заключ|не оформ)|без договора', ['16','19.1','67']),
 (r'выходн|праздничн|работ\w* в суббот|работ\w* в воскресен', ['113','153']),
 (r'дистанцион|удален|удалён', ['312.1','312.3','312.8']),
]

@lru_cache(maxsize=30000)
def stem(word: str) -> str:
    return STEMMER.stem(word)


def tokens(text: str) -> list[str]:
    return [stem(w) for w in re.findall(r'[а-яёa-z0-9]+', text.lower().replace('ё','е')) if w not in STOP and len(w)>1]


@lru_cache(maxsize=4)
def _index(path: str, modified: int):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    rows = data['articles']
    counts = [Counter(tokens(r['text'])) for r in rows]
    headings = [Counter(tokens(r['text'][:250])) for r in rows]
    lengths = [sum(c.values()) for c in counts]
    df = Counter(term for c in counts for term in c)
    return data, rows, counts, headings, lengths, df


def search_legal_docs(query_text: str, n_results: int = 5, *, corpus_path: Path | None = None) -> list[dict]:
    if not isinstance(query_text, str) or not query_text.strip() or n_results <= 0:
        return []
    path = Path(corpus_path or CORPUS)
    data, rows, counts, headings, lengths, df = _index(str(path.resolve()), path.stat().st_mtime_ns)
    if not rows:
        return []
    query = query_text.lower().replace('ё','е')
    terms = set(tokens(query))
    hints = Counter()
    for pattern, articles in HINTS:
        if re.search(pattern, query):
            for i, article in enumerate(articles):
                hints[article] += 28 - i * 3
    for article in re.findall(r'\b(?:статья|стать[еёиью]|ст\.)\s*(\d+(?:[.-]\d+)*)', query):
        hints[article] += 100
    avg = max(sum(lengths) / len(rows), 1)
    ranked = []
    for row, counts_i, head_i, length in zip(rows, counts, headings, lengths):
        score = 0.0
        for term in terms:
            freq = counts_i[term]
            if freq:
                idf = math.log(1 + (len(rows)-df[term]+0.5)/(df[term]+0.5))
                score += idf * freq * 2.2 / (freq + 1.2*(0.25+0.75*length/avg))
                if head_i[term]:
                    score += 1.2 * idf
        score += hints[row['article']]
        if score > 0:
            ranked.append((score, row))
    ranked.sort(key=lambda pair: -pair[0])
    return [dict(row, document_title=TITLE, article_id='tk_rf:'+row['article'], edition=data['edition'], saved_at=data['saved_at'], url=None, rerank_score=round(score, 4)) for score, row in ranked[:n_results]]
