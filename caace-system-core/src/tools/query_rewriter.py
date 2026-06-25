import json
import logging
from langchain_core.messages import SystemMessage

logger = logging.getLogger(__name__)

async def rewrite_query(
    variable_key: str,
    document_type: str,
    company: str,
    groq_client
) -> list[str]:
    prompt = f"""SYSTEM: You are a financial document retrieval specialist
for Indian corporate actions. Given the target variable
and document context, generate exactly 3 search queries.
- Query 1: Use formal SEBI regulatory language.
- Query 2: Use common financial practitioner language.
- Query 3: Use the exact statutory section reference
  if applicable.

TARGET VARIABLE: {variable_key}
DOCUMENT TYPE: {document_type}
COMPANY: {company}

OUTPUT: JSON array of exactly 3 strings. Nothing else."""
    
    try:
        response = await groq_client.ainvoke([SystemMessage(content=prompt)])
        content = response.content.strip()
        
        # Parse JSON
        if content.startswith("```json"):
            content = content[7:-3]
        elif content.startswith("```"):
            content = content[3:-3]
            
        queries = json.loads(content)
        if isinstance(queries, list) and len(queries) == 3 and all(isinstance(q, str) for q in queries):
            return queries
        else:
            raise ValueError("Parsed JSON is not a list of 3 strings")
    except Exception as e:
        logger.error(f"Failed to parse query rewrites for {variable_key}: {str(e)}")
        # Fallback queries
        return [
            f"{variable_key} exactly as per SEBI regulations",
            f"what is the {variable_key} for {company}",
            f"{variable_key} mentioned in {document_type}"
        ]
