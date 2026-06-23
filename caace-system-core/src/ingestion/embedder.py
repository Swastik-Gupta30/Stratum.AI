import logging
from typing import List
from fastembed import TextEmbedding

logger = logging.getLogger(__name__)

# Load the model lazily
_model = None

def get_model():
    global _model
    if _model is None:
        logger.info("Loading fastembed model (BAAI/bge-small-en-v1.5)...")
        _model = TextEmbedding()
    return _model

def embed_chunks(chunks_text: List[str]) -> List[List[float]]:
    """
    Generate dense vectors for a list of text chunks using local fastembed.
    Returns vectors of dimension 384.
    """
    try:
        model = get_model()
        # embed() returns an iterable of numpy arrays. Convert to a list of lists of floats.
        embeddings = list(model.embed(chunks_text))
        return [emb.tolist() for emb in embeddings]
    except Exception as e:
        logger.error(f"Failed to embed chunks with fastembed: {e}")
        raise ValueError(f"Embedding failed: {e}")
