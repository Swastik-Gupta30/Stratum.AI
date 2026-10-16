import logging
from src.graph.state_definitions import CorporateActionState

logger = logging.getLogger(__name__)

def _get_val(ev: dict, key: str):
    """Safely extract value from nested dictionary."""
    field = ev.get(key, {})
    if not field or field.get("extraction_status") == "NOT_FOUND":
        return None
    val = field.get("extracted_value")
    if val == "NOT FOUND" or val is None:
        return None
    return val

def compliance_auditor_node(state: CorporateActionState) -> dict:
    """Compliance auditor node that validates extracted data and math results."""
    extracted_variables = state.get("extracted_variables", {})
    math_results = state.get("math_results", {})
    event_type = state.get("event_type", "BUYBACK")
    event_id = state.get("event_id", "")
    
    # Safely extend existing flags from extractor
    flags = list(state.get("compliance_flags", []))

    # RULE SEBI-001: Tender timeline consistency
    tender_open = _get_val(extracted_variables, "tender_open_date")
    tender_close = _get_val(extracted_variables, "tender_close_date")

    if tender_open and tender_close:
        try:
            from datetime import date
            open_dt = date.fromisoformat(str(tender_open))
            close_dt = date.fromisoformat(str(tender_close))
            if close_dt <= open_dt:
                flags.append({
                    "rule_key": "SEBI-001",
                    "severity": "CRITICAL",
                    "field": "tender_close_date",
                    "message": (
                        f"Tender close date {tender_close} is not after open date {tender_open}. "
                        "Violates SEBI Buyback Regulations 2018 timeline requirements."
                    )
                })
            else:
                flags.append({
                    "rule_key": "SEBI-001",
                    "severity": "INFO",
                    "field": "tender_close_date",
                    "message": (
                        f"Timeline valid: tender open {tender_open} to close {tender_close} "
                        f"({(close_dt - open_dt).days} calendar days)."
                    )
                })
        except ValueError:
            flags.append({
                "rule_key": "SEBI-001",
                "severity": "WARNING",
                "field": "tender_close_date",
                "message": (
                    "Could not parse tender open or close dates for timeline validation. "
                    "Manual check required."
                )
            })
    else:
        flags.append({
            "rule_key": "SEBI-001",
            "severity": "WARNING",
            "field": "tender_open_date",
            "message": (
                "Tender open or close date not extracted from filing. "
                "Timeline validation skipped."
            )
        })

    # RULE SEBI-002: Record date presence
    record_date = _get_val(extracted_variables, "record_date")

    if not record_date:
        flags.append({
            "rule_key": "SEBI-002",
            "severity": "WARNING",
            "field": "record_date",
            "message": (
                "Record date not extracted from filing. Record date is mandatory for "
                "buyback entitlement eligibility under SEBI Buyback Regulations 2018. "
                "Manual extraction required before downstream processing."
            )
        })
    else:
        flags.append({
            "rule_key": "SEBI-002",
            "severity": "INFO",
            "field": "record_date",
            "message": f"Record date confirmed: {record_date}."
        })

    # RULE SEBI-003: Section 115QA tax treatment validation
    if event_type == "BUYBACK":
        tax_treatment = math_results.get("tax_treatment", "")
        if "115QA" in tax_treatment and "Zero tax at shareholder level" in tax_treatment:
            flags.append({
                "rule_key": "SEBI-003",
                "severity": "INFO",
                "field": "tax_treatment",
                "message": (
                    "Section 115QA treatment confirmed: tax liability sits at company level. "
                    "Net yield equals gross yield for shareholders post-Budget 2024."
                )
            })
        elif tax_treatment:
            flags.append({
                "rule_key": "SEBI-003",
                "severity": "WARNING",
                "field": "tax_treatment",
                "message": (
                    f"115QA tax treatment not confirmed in math results. "
                    f"Found: '{tax_treatment}'. Verify Section 115QA applicability manually."
                )
            })
        else:
            flags.append({
                "rule_key": "SEBI-003",
                "severity": "WARNING",
                "field": "tax_treatment",
                "message": (
                    "Tax treatment field missing from math results entirely. "
                    "Section 115QA applicability cannot be confirmed."
                )
            })

    # RULE MATH-001: Yield sanity check
    gross_yield = math_results.get("gross_yield_percent")
    annualized = math_results.get("annualized_yield_percent")

    if gross_yield is not None:
        try:
            gy_float = float(gross_yield)
            if gy_float < 0:
                flags.append({
                    "rule_key": "MATH-001",
                    "severity": "CRITICAL",
                    "field": "gross_yield_percent",
                    "message": (
                        f"Negative gross yield {gross_yield}% indicates buyback price is below "
                        "current market price. Verify market price input and sandbox calculation."
                    )
                })
            elif gy_float > 50:
                flags.append({
                    "rule_key": "MATH-001",
                    "severity": "WARNING",
                    "field": "gross_yield_percent",
                    "message": (
                        f"Gross yield {gross_yield}% is unusually high for a buyback. "
                        "Verify buyback price and acceptance ratio inputs before trading on this."
                    )
                })
            else:
                flags.append({
                    "rule_key": "MATH-001",
                    "severity": "INFO",
                    "field": "gross_yield_percent",
                    "message": (
                        f"Gross yield {gross_yield}% is within expected range for an Indian buyback. "
                        f"Annualized: {annualized}%."
                    )
                })
        except (ValueError, TypeError):
            flags.append({
                "rule_key": "MATH-001",
                "severity": "WARNING",
                "field": "gross_yield_percent",
                "message": (
                    f"Could not convert gross yield '{gross_yield}' to number. "
                    "Manual check required."
                )
            })
    else:
        flags.append({
            "rule_key": "MATH-001",
            "severity": "CRITICAL",
            "field": "gross_yield_percent",
            "message": (
                "Gross yield missing from math results. Sandbox may have failed silently. "
                "Cannot validate yield. Do not route downstream without this value."
            )
        })

    # RULE DATA-001: Critical field coverage check (event-type-specific required fields)
    REQUIRED_FIELDS_BY_EVENT = {
        "BUYBACK": ["buyback_price", "acceptance_ratio_estimate", "entitlement_ratio_small", "tender_open_date", "tender_close_date"],
        "OPEN_OFFER": ["offer_price", "offer_size_percent", "tender_open_date", "tender_close_date", "acquirer_name"],
        "DEMERGER": ["swap_ratio", "appointed_date", "effective_date", "demerged_entity_name", "resulting_entity_name"],
        "RIGHTS_ISSUE": ["rights_ratio", "issue_price", "open_date", "close_date", "rights_entitlement_ratio"],
    }
    optional_fields = ["record_date"]

    required_fields = REQUIRED_FIELDS_BY_EVENT.get(event_type, REQUIRED_FIELDS_BY_EVENT["BUYBACK"])
    missing_required = [f for f in required_fields if not _get_val(extracted_variables, f)]
    missing_optional = [f for f in optional_fields if not _get_val(extracted_variables, f)]

    if missing_required:
        flags.append({
            "rule_key": "DATA-001",
            "severity": "CRITICAL",
            "field": ",".join(missing_required),
            "message": (
                f"Critical fields not extracted: {missing_required}. "
                "Pipeline cannot produce reliable yield calculations without these. "
                "Do not approve for downstream use."
            )
        })
    else:
        message = "All critical fields extracted successfully."
        if missing_optional:
            message += f" Optional fields missing (acceptable for processing): {missing_optional}."
        flags.append({
            "rule_key": "DATA-001",
            "severity": "INFO",
            "field": "coverage",
            "message": message
        })

    has_critical = any(f.get("severity") == "CRITICAL" for f in flags)

    logger.info(
        f"Compliance audit complete for {event_id}. "
        f"{len(flags)} flags generated. Critical violation: {has_critical}."
    )

    return {
        "compliance_flags": flags,
        "has_critical_compliance_violation": has_critical,
        "compliance_audit_complete": True,
        "routing_destination": "synthesis"
    }
