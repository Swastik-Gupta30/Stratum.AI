from pydantic import BaseModel
from typing import List, Tuple
import re

class OffsetMap(BaseModel):
    markdown_char_start: int
    markdown_char_end: int
    pdf_char_start: int
    pdf_char_end: int

def generate_offset_mapping(original_pdf_text: str, markdown_text: str, chunks) -> List[OffsetMap]:
    """
    Generate an offset map between the cleaned Markdown and original PDF text.
    In a fully robust system, this aligns the tokens bidirectionally.
    Here we use a simplified alignment using sliding window search or proportion.
    """
    offset_maps = []
    
    # Simplified approach:
    # Since layout-aware parsers completely restructure tables and strip headers/footers,
    # perfect byte-to-byte offset mapping is an advanced alignment problem (often requiring diff/Levenshtein).
    # For Phase 2, we will track the Markdown offsets precisely, and do an approximate
    # mapping to the PDF text based on raw text searching.
    
    for chunk in chunks:
        # Find this chunk's text in the original pdf text approximately
        # This is a naive implementation placeholder.
        chunk_clean = re.sub(r'\s+', ' ', chunk.text.strip())
        
        pdf_start = original_pdf_text.find(chunk_clean[:50]) # match first 50 chars
        pdf_end = pdf_start + len(chunk.text) if pdf_start != -1 else -1
        
        offset_maps.append(OffsetMap(
            markdown_char_start=chunk.char_start,
            markdown_char_end=chunk.char_end,
            pdf_char_start=pdf_start if pdf_start != -1 else chunk.char_start,  # Fallback
            pdf_char_end=pdf_end if pdf_end != -1 else chunk.char_end
        ))
        
    return offset_maps
