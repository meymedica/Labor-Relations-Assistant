import chromadb
from sentence_transformers import SentenceTransformer
from sentence_transformers import CrossEncoder

# Загружаем реранкер (он небольшой)
reranker = CrossEncoder('BAAI/bge-reranker-base')

def search_legal_docs_with_rerank(query_text, n_results=5):
    query_embedding = model.encode(query_text).tolist()
    
    # 1. Ищем в базе в 3 раза больше результатов, чем нужно
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=n_results * 3, 
        include=["documents", "distances"]
    )
    
    if not results["documents"] or not results["documents"][0]:
        return []
    
    docs = results["documents"][0]
    
    # 2. Переранжируем их
    # Создаем пары [запрос, текст_документа]
    pairs = [[query_text, doc] for doc in docs]
    scores = reranker.predict(pairs)
    
    # 3. Сортируем по убыванию точности и берем топ n_results
    scored_docs = sorted(zip(docs, scores), key=lambda x: x[1], reverse=True)[:n_results]
    
    output = []
    for doc, score in scored_docs:
        output.append({"text": doc, "score": score})
    return output

client = chromadb.PersistentClient(path="./chroma_db")
collection = client.get_collection(name="ragchunker") 
model = SentenceTransformer("intfloat/multilingual-e5-large")

def search_legal_docs(query_text, n_results=2):
    query_embedding = model.encode(query_text).tolist()
    
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=n_results,
        include=["documents", "distances"]
    )
    
    if not results["documents"] or not results["documents"][0]:
        return []
    
    output = []
    for i in range(len(results["documents"][0])):
        output.append({
            "text": results["documents"][0][i],
            "distance": results["distances"][0][i] if results.get("distances") else None
        })
    return output

if __name__ == "__main__":
    keyword = "увольнение"
    print(f"Ищем по запросу: '{keyword}'\n")
    
    # Запрашиваем 2 результата (целые статьи)
    results = search_legal_docs(keyword, n_results=2) 
    
    if results:
        for idx, res in enumerate(results, 1):
            print(f"=== РЕЗУЛЬТАТ {idx} (Длина: {len(res['text'])} символов) ===")
            
            # Печатаем ВЕСЬ текст чанка (целую статью)
            print(res['text'])
            
            print(f"\n[Расстояние (меньше = лучше): {res['distance']:.4f}]")
            print("=" * 60 + "\n")
    else:
        print("Ничего не найдено.")
    else:
        print(result)
