from ragchunker.rag_pipeline import run_rag_pipeline
from ragchunker.storage import store_from_result
DATA_DIR = "Материалы"
OUTPUT_DIR = "output"
VECTOR_DB = "chroma"
result = run_rag_pipeline(data_dir = DATA_DIR, 
    output_dir = OUTPUT_DIR, 
    chunk_strategy = "semantic", 
    chunk_size = 800, 
    overlap = 100, 
    embed_model = "all-MiniLM-L6-v2", 
    embed_provider = "sentence-transformers", 
    openai_api_key = None)
print("Congratulations! You've done something!")
print(f"\nStart saving chunks: {VECTOR_DB}")
store_info = store_from_result(result, VECTOR_DB)
print("Information about the store:", store_info)
print("Done")