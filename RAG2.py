import os
import re
import chromadb
from pypdf import PdfReader
from sentence_transformers import SentenceTransformer

# --- 1. НАСТРОЙКИ ---
FOLDER_PATH = "C:/Users/admin/.venv312/Scripts/Материалы"  
CHROMA_PATH = "./chroma_db"

# --- 2. ЧТЕНИЕ И ОЧИСТКА PDF ---
all_text = ""
print("Начинаем чтение PDF файлов...")

for filename in os.listdir(FOLDER_PATH):
    if filename.lower().endswith(".pdf"):
        file_path = os.path.join(FOLDER_PATH, filename)
        try:
            reader = PdfReader(file_path)
            print(f"Читаем: {filename} (страниц: {len(reader.pages)})")
            
            for page in reader.pages:
                text = page.extract_text()
                if text:
                    # ВАЖНО: Заменяем одиночные переносы строк на пробелы.
                    # Это нужно, чтобы склеить разорванные предложения и заголовки.
                    # \n\n (двойной перенос) оставляем как есть - это граница абзацев.
                    text = text.replace("\n", " ")
                    text = re.sub(r'\s+', ' ', text) # Убираем лишние пробелы
                    all_text += text + "\n\n"
        except Exception as e:
            print(f"Ошибка при чтении {filename}: {e}")

print(f"Всего прочитано символов: {len(all_text)}")

# --- 3. НАРЕЗКА ПО СТАТЬЯМ ---
print("Нарезаем текст на статьи...")
# Регулярное выражение ищет "Статья" (с заглавной или строчной), номер и текст до следующей статьи
pattern = r'(?=Статья\s+\d+[\.\s])'
articles = re.split(pattern, all_text)

chunks = []
for article in articles:
    article = article.strip()
    # Оставляем только куски длиннее 100 символов (отсеиваем мусор)
    if len(article) > 100: 
        chunks.append(article)

print(f"Найдено статей (чанков): {len(chunks)}")

# Выведем первый чанк для проверки
if chunks:
    print(f"\n--- Пример первого чанка (длина {len(chunks[0])}) ---")
    print(chunks[0][:500] + "...\n")

# --- 4. ЗАГРУЗКА В БАЗУ ---
print("Создаем эмбеддинги и загружаем в ChromaDB...")
client = chromadb.PersistentClient(path=CHROMA_PATH)
collection = client.get_or_create_collection(name="ragchunker")
model = SentenceTransformer("intfloat/multilingual-e5-large")

# Кодируем батчами по 64 штуки, чтобы не перегружать память
batch_size = 64
for i in range(0, len(chunks), batch_size):
    batch = chunks[i:i+batch_size]
    embeddings = model.encode(batch).tolist()
    collection.add(
        documents=batch,
        embeddings=embeddings,
        ids=[str(j) for j in range(i, i+len(batch))]
    )
    print(f"Загружено {i+len(batch)} из {len(chunks)}")

print("Готово! База обновлена.")
