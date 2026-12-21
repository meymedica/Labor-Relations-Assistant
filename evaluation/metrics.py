"""Reproducible retrieval evaluation; no fake CSAT or resolution statistics."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import mean
from time import perf_counter

from app.rag.hybrid import ROOT, search_legal_docs


def rag_search(user_message, k=5):
    return [r['article_id'] for r in search_legal_docs(user_message,n_results=k)]


def run_evaluation(filepath=ROOT/'evaluation/cases.jsonl',k=5):
    results=[]
    for line in Path(filepath).read_text(encoding='utf-8').splitlines():
        if not line.strip(): continue
        case=json.loads(line)
        expected=set(case.get('expected_sources',[]))
        start=perf_counter()
        found=set(rag_search(case['user_message'],k))
        elapsed=perf_counter()-start
        hits=len(expected & found)
        results.append({'case_id':case['case_id'],'expected':sorted(expected),'retrieved':sorted(found),
                        'recall':hits/len(expected) if expected else None,
                        'precision':hits/len(found) if found else 0,'seconds':elapsed})
    if not results: raise ValueError('Нет тестовых кейсов')
    recall=[r['recall'] for r in results if r['recall'] is not None]
    return {'cases':len(results),'k':k,'macro_precision':mean(r['precision'] for r in results),
            'macro_recall':mean(recall) if recall else None,'mean_retrieval_seconds':mean(r['seconds'] for r in results),
            'missing_from_corpus':sorted({a for r in results for a in r['expected'] if not a.startswith('tk_rf:')}),
            'results':results}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases',type=Path,default=ROOT/'evaluation/cases.jsonl')
    parser.add_argument('--k',type=int,default=5)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    result=run_evaluation(args.cases,args.k)
    print(json.dumps({k:v for k,v in result.items() if k!='results'},ensure_ascii=False,indent=2))
    if args.output: args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__': main()
