"""Option keys of this module."""

CONF_MEMORY = "memory"
CONF_EMBEDDINGS = "memory_embeddings"  # memory: auto | openai | gemini | ollama | words
CONF_OLLAMA_MODEL = "memory_ollama_model"  # memory: embedding model of Ollama
CONF_CONSOLIDATE_AT = "consolidate_at"
DEFAULT_CONSOLIDATE_AT = "03:30:00"
CONF_MEMORY_TASK = "memory_task"  # AI task entities, empty = HA's preferred
CONF_MEMORY_NOTES = "memory_notes"
OLLAMA_EMBEDDING_MODELS_URL = "https://ollama.com/search?c=embedding"
