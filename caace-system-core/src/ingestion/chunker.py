import re
from typing import List
from pydantic import BaseModel
import tiktoken

class Chunk(BaseModel):
    text: str
    token_count: int
    char_start: int
    char_end: int

def count_tokens(text: str, model_name: str = "gpt-3.5-turbo") -> int:
    """Count tokens using tiktoken (approximate for most models)."""
    try:
        encoding = tiktoken.encoding_for_model(model_name)
    except KeyError:
        encoding = tiktoken.get_encoding("cl100k_base")
    return len(encoding.encode(text))

def is_boundary_line(line: str) -> bool:
    """Check if a line is a natural boundary (heading or list item)."""
    line = line.strip()
    if not line:
        return False
    # Heading
    if line.startswith("#"):
        return True
    # Top level list items
    if line.startswith(("- ", "* ", "1. ", "2. ", "3. ")):
        return True
    return False

def chunk_markdown(markdown: str, max_tokens: int = 512, overlap_tokens: int = 64) -> List[Chunk]:
    """
    Split markdown into chunks respecting boundaries.
    """
    lines = markdown.split('\n')
    chunks = []
    
    current_chunk_lines = []
    current_chunk_tokens = 0
    current_char_start = 0
    current_char_offset = 0
    
    for i, line in enumerate(lines):
        line_with_newline = line + ('\n' if i < len(lines) - 1 else '')
        line_tokens = count_tokens(line_with_newline)
        
        # If adding this line exceeds max_tokens and it's a boundary, or just exceeds a hard limit
        is_boundary = is_boundary_line(line)
        
        if current_chunk_tokens + line_tokens > max_tokens and (is_boundary or current_chunk_tokens > max_tokens * 0.8):
            # Finish current chunk
            chunk_text = "".join(current_chunk_lines)
            chunks.append(Chunk(
                text=chunk_text,
                token_count=current_chunk_tokens,
                char_start=current_char_start,
                char_end=current_char_start + len(chunk_text)
            ))
            
            # Start new chunk with overlap
            # Simple overlap strategy: keep last N lines that fit in overlap_tokens
            overlap_lines = []
            overlap_tokens_count = 0
            overlap_char_count = 0
            for prev_line in reversed(current_chunk_lines):
                prev_line_tokens = count_tokens(prev_line)
                if overlap_tokens_count + prev_line_tokens > overlap_tokens:
                    break
                overlap_lines.insert(0, prev_line)
                overlap_tokens_count += prev_line_tokens
                overlap_char_count += len(prev_line)
                
            current_chunk_lines = overlap_lines
            current_chunk_tokens = overlap_tokens_count
            current_char_start = current_char_offset - overlap_char_count
            
        current_chunk_lines.append(line_with_newline)
        current_chunk_tokens += line_tokens
        current_char_offset += len(line_with_newline)
        
    # Add last chunk
    if current_chunk_lines:
        chunk_text = "".join(current_chunk_lines)
        chunks.append(Chunk(
            text=chunk_text,
            token_count=current_chunk_tokens,
            char_start=current_char_start,
            char_end=current_char_start + len(chunk_text)
        ))
        
    return chunks
