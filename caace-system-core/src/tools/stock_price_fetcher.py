import os
import httpx
import logging

logger = logging.getLogger(__name__)

FALLBACK_PRICES = {
    "RELIANCE": "2890.50",
    "RELIANCE.BSE": "2890.50",
    "INFY.BSE": "1450.00",
    "TCS.BSE": "3800.00"
}

async def fetch_current_price(ticker: str) -> str:
    """
    Fetches the current price of a ticker using Alpha Vantage GLOBAL_QUOTE.
    Returns price as STRING for Decimal safety.
    """
    api_key = os.getenv("ALPHA_VANTAGE_API_KEY")
    if not api_key:
        logger.warning("ALPHA_VANTAGE_API_KEY not found in environment. Using fallback prices.")
        if ticker in FALLBACK_PRICES:
            return FALLBACK_PRICES[ticker]
        logger.error(f"No fallback price for {ticker}. Returning '0'.")
        return "0"

    url = "https://www.alphavantage.co/query"
    params = {
        "function": "GLOBAL_QUOTE",
        "symbol": ticker,
        "apikey": api_key
    }
    
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
            
            if "Global Quote" in data and "05. price" in data["Global Quote"]:
                return str(data["Global Quote"]["05. price"])
            else:
                logger.warning(f"Unexpected API response for {ticker}: {data}. Using fallback.")
    except Exception as e:
        logger.warning(f"API request failed for {ticker}: {e}. Using fallback.")
        
    if ticker in FALLBACK_PRICES:
        return FALLBACK_PRICES[ticker]
        
    logger.error(f"No fallback price for {ticker}. Returning '0'.")
    return "0"
