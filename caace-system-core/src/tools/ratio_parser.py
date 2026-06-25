from decimal import Decimal

def parse_ratio(ratio_str: str) -> Decimal:
    """
    Converts entitlement ratio string to acceptance fraction.
    
    "15:1" means 15 shares accepted out of every 16 tendered.
    Returns 15/16 = 0.9375 as Decimal.
    
    "1:2" means 1 new share for every 2 held (rights issue).
    Returns 1/3 as Decimal.
    
    Raises ValueError if format is not "X:Y".
    """
    if ":" not in ratio_str:
        raise ValueError("Ratio format must be 'X:Y'")
    
    parts = ratio_str.split(":")
    if len(parts) != 2:
        raise ValueError("Ratio format must be 'X:Y'")
        
    try:
        numerator = Decimal(parts[0].strip())
        denominator = numerator + Decimal(parts[1].strip())
        return numerator / denominator
    except Exception as e:
        raise ValueError(f"Could not parse ratio: {e}")
