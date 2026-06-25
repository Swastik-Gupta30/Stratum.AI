import re

def prune_context(chunks: list[dict]) -> list[dict]:
    phrases = [
        r"Notwithstanding anything contained herein",
        r"Subject to the provisions of",
        r"In accordance with the applicable laws",
        r"As may be required under applicable law",
        r"Without prejudice to the generality of",
        r"For the avoidance of doubt"
    ]
    
    # Compile regex pattern case-insensitively
    pattern = re.compile("|".join(phrases), flags=re.IGNORECASE)
    
    pruned_chunks = []
    for chunk in chunks:
        new_chunk = chunk.copy()
        if "chunk_text" in new_chunk:
            new_chunk["chunk_text"] = pattern.sub("", new_chunk["chunk_text"])
        pruned_chunks.append(new_chunk)
        
    return pruned_chunks
