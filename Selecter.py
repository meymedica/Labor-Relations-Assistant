import chromadb
from sentence_transformers import SentenceTransformer

CHROMA_PATH = "./chroma_db" 
client = chromadb.PersistentClient(path=CHROMA_PATH)

# Получаем коллекцию. Имя коллекции обычно задается по умолчанию или указано в вашем коде ragchunker
# Если не знаете имя, можно вывести список: print(client.list_collections())
collection = client.get_collection(name="ragchunker") # Замените на ваше имя, если отличается

model = SentenceTransformer("all-MiniLM-L6-v2")

def search_legal_docs(query_text, n_results=1):
    
    query_embedding = model.encode(query_text).tolist()
    
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=n_results,
        include=["documents", "metadatas", "distances"]
    )
    
    if not results["documents"] or not results["documents"][0]:
        return "Ничего не найдено."
    
    top_document = results["documents"][0][0]
    metadata = results["metadatas"][0][0] if results["metadatas"] else {}
    distance = results["distances"][0][0] if results["distances"] else None
    
    return {
        "text": top_document,
        "metadata": metadata,
        "distance": distance
    }

# --- Пример использования ---
if __name__ == "__main__":
    keyword = "увольнение по сокращению"
    print(f"Ищем по запросу: '{keyword}'\n")
    
    result = search_legal_docs(keyword, n_results=1)
    
    if isinstance(result, dict):
        print("--- Найденный отрывок ---")
        print(result["text"])
        print("\n--- Метаданные ---")
        print(result["metadata"])
        # Примечание: distance — это расстояние (меньше = ближе), а не вероятность
        print(f"Расстояние (для отладки): {result['distance']}")
    else:
        print(result)