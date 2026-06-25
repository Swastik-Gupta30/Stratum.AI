from typing import TypedDict
from pydantic import BaseModel
from decimal import Decimal
from datetime import date

class CorporateActionState(TypedDict):
    event_id: str
    ticker: str
    event_type: str          # BUYBACK, DEMERGER, OPEN_OFFER, RIGHTS_ISSUE
    raw_markdown: str
    extracted_variables: dict
    math_results: dict
    compliance_flags: list[dict]
    iteration_count: int
    routing_destination: str
    critical_error: bool
    human_review_notes: str
    correction_history: list[dict]
    synthesis_output: dict
    synthesis_complete: bool
    compliance_audit_complete: bool
    has_critical_compliance_violation: bool

class BuybackParameters(BaseModel):
    buyback_price: Decimal
    current_market_price: Decimal
    entitlement_ratio_small: str
    entitlement_ratio_general: str
    record_date: date
    tender_open_date: date
    tender_close_date: date
    buyback_tax_rate: Decimal
    acceptance_ratio_estimate: Decimal

from pydantic import BaseModel, Field

class ExtractionOutput(BaseModel):
    variable_key: str
    extracted_value: str | int | float | Decimal
    citation_source_text: str
    char_offset_start: int
    char_offset_end: int
    extraction_confidence: float = Field(ge=0.0, le=1.0)
    extraction_status: str   # "FOUND", "NOT_FOUND", "AMBIGUOUS"

class ComplianceFlag(BaseModel):
    severity: str            # "CRITICAL", "WARNING", "INFO"
    rule_key: str
    message: str
    affected_variable: str
