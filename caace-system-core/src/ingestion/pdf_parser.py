import os
import logging
from typing import Optional
from llama_parse import LlamaParse
import pdfplumber

logger = logging.getLogger(__name__)

def parse_with_llama_parse(pdf_path: str) -> Optional[str]:
    """Parse PDF using LlamaParse for high-quality layout preservation."""
    try:
        api_key = os.getenv("LLAMA_CLOUD_API_KEY")
        if not api_key:
            logger.warning("LLAMA_CLOUD_API_KEY not set. Skipping LlamaParse.")
            return None

        parser = LlamaParse(
            api_key=api_key,
            result_type="markdown",
            verbose=False,
        )
        documents = parser.load_data(pdf_path)
        if documents:
            # Combine all pages into a single markdown string
            return "\n\n".join([doc.text for doc in documents])
        return None
    except Exception as e:
        logger.error(f"LlamaParse failed: {e}")
        return None

def parse_with_pdfplumber(pdf_path: str) -> str:
    """Fallback parser using pdfplumber."""
    markdown_lines = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                text = page.extract_text(layout=True)
                if text:
                    markdown_lines.append(text)
                
                # Basic table extraction fallback
                tables = page.extract_tables()
                for table in tables:
                    if not table:
                        continue
                    # Convert to markdown table
                    for row in table:
                        cleaned_row = [str(cell).replace("\n", " ") if cell else "" for cell in row]
                        markdown_lines.append("| " + " | ".join(cleaned_row) + " |")
        return "\n\n".join(markdown_lines)
    except Exception as e:
        logger.error(f"PDFPlumber parsing failed: {e}")
        raise ValueError(f"Failed to parse PDF {pdf_path}: {e}")

def parse_to_markdown(pdf_path: str) -> str:
    """
    Parse a PDF file to a Markdown string.
    Tries LlamaParse first, falls back to PDFPlumber.
    """
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"PDF file not found: {pdf_path}")
        
    logger.info(f"Starting PDF parsing for {pdf_path}")
    
    # 1. Try LlamaParse
    markdown_content = parse_with_llama_parse(pdf_path)
    
    # 2. Fallback to pdfplumber
    if not markdown_content:
        logger.info("Falling back to PDFPlumber for parsing...")
        markdown_content = parse_with_pdfplumber(pdf_path)
        
    return markdown_content
