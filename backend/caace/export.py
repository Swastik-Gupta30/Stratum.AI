"""An approved report as a file: a PDF for people, and JSON for other programs.

Both only repeat what was fixed at approval. Nothing is worked out again, and no AI is asked.
Amounts and dates look the same as on the site, whose formats are in `value.js` and `format.js`.
"""

import re
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from fpdf import FPDF, FontFace
from fpdf.enums import TableBordersLayout, XPos, YPos
from pydantic import BaseModel

from caace.buyback import BuybackResult
from caace.fields import EVENTS, Kind
from caace.inputs import INDIA
from caace.openoffer import OpenOfferResult
from caace.review import (
    Connection,
    Correction,
    FilingTerm,
    InvestorField,
    Report,
    ReviewOutcome,
    Unknown,
)
from caace.rights import RightsResult
from caace.swap import SwapResult


class ExportedTerm(BaseModel):
    name: str
    label: str
    kind: Kind
    status: str
    value: str | None  # for programs: "18000000000", "2025-11-14", "2/11"
    shown: str  # for people: "₹1,800 crore", "14 Nov 2025", "2 for every 11"
    page: int | None
    quote: str | None
    correction: Correction | None


class ExportedReport(BaseModel):
    format: Literal["caace-report-1"] = "caace-report-1"
    company: str | None
    filename: str
    sha256: str  # of the filing's PDF, so anyone can check which file this is about
    event_type: str
    approved_by: str
    approved_at: datetime
    summary: str
    summary_note: str | None  # why the summary isn't worded by AI
    notes: str
    terms: list[ExportedTerm]
    outcome: ReviewOutcome


async def load(connection: Connection, filing_id: str) -> ExportedReport:
    cursor = await connection.execute(
        """SELECT company_name, filename, sha256, event_type, content, summary, summary_note
           FROM filings JOIN reports ON filing_id = id WHERE id = %s AND status = 'COMPLETED'""",
        [filing_id],
    )
    row = await cursor.fetchone()
    if not row:
        raise Unknown("This filing has no report yet.")
    report = Report.model_validate(row["content"])
    terms = [_exported(term) for group in report.groups for term in group.terms]
    shown = {term.name: term.shown for term in terms}
    return ExportedReport(
        company=row["company_name"],
        filename=row["filename"],
        sha256=row["sha256"],
        event_type=row["event_type"],
        approved_by=report.approved_by,
        approved_at=report.approved_at,
        # `report.why_unusable` made sure that every code is a term with a value.
        summary=re.sub(r"\[([a-z_]+)\]", lambda code: shown[code[1]], row["summary"]),
        summary_note=row["summary_note"],
        notes=report.notes,
        terms=terms,
        outcome=report.outcome,
    )


def _exported(term: FilingTerm) -> ExportedTerm:
    shown = "Not stated" if term.value is None else show(term.kind, term.value)
    return ExportedTerm.model_validate({**term.model_dump(), "shown": shown})


# ---- Formats ----

_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sept Oct Nov Dec".split()


def show(kind: Kind, value: str) -> str:
    match kind:
        case "money":
            return _money(value)
        case "count":
            return _grouped(value)
        case "percent":
            return f"{value}%"
        case "date":
            return _day(date.fromisoformat(value))
        case "ratio":
            return " for every ".join(_grouped(part) for part in value.split("/"))
        case "yes_no":
            return "Yes" if value == "yes" else "No"
        case _:
            return value


def _grouped(number: str) -> str:
    """The Indian way: "1250000" becomes "12,50,000"."""
    digits, point, decimals = number.partition(".")
    head, tail = digits[:-3], digits[-3:]
    pairs = [head[max(0, end - 2) : end] for end in range(len(head), 0, -2)]
    return ",".join([*reversed(pairs), tail]) + point + decimals


def _money(value: str) -> str:
    """From 1 crore up, the exact amount in crore. Below, paise only if there are any."""
    if re.fullmatch(r"\d{8,}", value):
        rest = value[-7:].rstrip("0")
        return f"₹{_grouped(value[:-7])}{rest and f'.{rest}'} crore"
    return _rupees(Decimal(value)).removesuffix(".00")


def _rupees(amount: Decimal) -> str:
    whole, paise = f"{abs(amount):.2f}".split(".")
    return f"{'-' if amount < 0 else ''}₹{_grouped(whole)}.{paise}"


def _difference(amount: Decimal) -> str:
    if not amount:
        return "the same"
    return f"{_rupees(abs(amount))} {'less' if amount < 0 else 'more'}"


def _percent(value: Decimal | str) -> str:
    text = f"{Decimal(value):f}"
    return f"{text.rstrip('0').rstrip('.') if '.' in text else text}%"


def _day(day: date) -> str:
    return f"{day.day} {_MONTHS[day.month - 1]} {day.year}"


def _moment(moment: datetime) -> str:
    local = moment.astimezone(INDIA)
    half = "am" if local.hour < 12 else "pm"
    return f"{_day(local.date())}, {local.hour % 12 or 12}:{local:%M} {half} IST"


# ---- PDF ----

_FONTS = "/usr/share/fonts/opentype/inter/Inter-{}.otf"  # from the Dockerfile
_INK, _MUTED, _LINE, _NAVY, _PANEL = (
    (18, 26, 44),
    (83, 96, 122),
    (217, 223, 235),
    (11, 31, 75),
    (244, 246, 250),
)
_STATUSES = {
    "VERIFIED": "Verified",
    "CORRECTED": "Corrected",
    "NEEDS_CHECK": "Needs check",
    "NOT_FOUND": "Not found",
}
_CHECKS = {"pass": "Pass", "fail": "Fail", "not_checked": "Not checked"}
Rows = list[tuple[str, ...]]


class _Pdf(FPDF):
    def __init__(self, title: str) -> None:
        super().__init__()
        self.set_margin(18)
        self.set_auto_page_break(True, 20)
        self.add_font("Inter", "", _FONTS.format("Regular"))
        self.add_font("Inter", "B", _FONTS.format("SemiBold"))
        self.set_title(title)
        self.set_lang("en-IN")
        self.add_page()

    def footer(self) -> None:
        self.set_y(-13)
        self.set_font("Inter", size=8)
        self.set_text_color(_MUTED)
        self.cell(0, 5, "Information, not tax or investment advice.")
        self.set_x(self.l_margin)
        self.cell(0, 5, f"Page {self.page_no()} of {{nb}}", align="R")

    def write_text(
        self,
        text: str,
        size: float = 10,
        *,
        bold: bool = False,
        color: tuple[int, int, int] = _INK,
        after: float = 0,
        link: str = "",
    ) -> None:
        self.set_font("Inter", "B" if bold else "", size)
        self.set_text_color(color)
        self.multi_cell(
            0, size * 0.52, text, align="L", link=link, new_x=XPos.LMARGIN, new_y=YPos.NEXT
        )
        self.ln(after)

    def heading(self, text: str) -> None:
        if self.will_page_break(30):  # never alone at the bottom of a page
            self.add_page()
        self.ln(6)
        self.start_section(text)
        self.write_text(text, 13, bold=True, after=2)

    def rows(self, rows: Rows, widths: tuple[int, ...], *, head: bool = False) -> None:
        self.set_font("Inter", size=9)
        self.set_text_color(_INK)
        self.set_draw_color(_LINE)
        right = ("LEFT", *["RIGHT"] * (len(widths) - 1)) if head else "LEFT"
        with self.table(
            col_widths=widths,
            text_align=right,
            line_height=4.8,
            padding=(1.4, 2, 1.4, 0),
            borders_layout=TableBordersLayout.HORIZONTAL_LINES,
            first_row_as_headings=head,
            headings_style=FontFace(emphasis="BOLD", color=_MUTED),
        ) as table:
            for row in rows:
                table.row(row)


def as_pdf(report: ExportedReport) -> bytes:
    name = report.company or report.filename
    kind = EVENTS[report.event_type].name
    pdf = _Pdf(f"{name}: {kind.lower()} report")
    pdf.set_creation_date(report.approved_at)  # so the same report is always the same file
    pdf.set_author("CAACE")

    pdf.write_text(f"{kind} report", 10, color=_MUTED, after=1)
    pdf.write_text(name, 20, bold=True, after=2)
    approved = f"Approved by {report.approved_by} on {_moment(report.approved_at)}"
    pdf.write_text(f"{approved}\nFrom {report.filename}", 9, color=_MUTED)

    pdf.heading("Summary")
    pdf.write_text(report.summary, 11, after=1.5)
    worded = (
        f"Put together by code, not by AI. {report.summary_note}"
        if report.summary_note
        else "Worded by AI. Every number and date in it was put in by code, from the terms below."
    )
    pdf.write_text(worded, 8, color=_MUTED)
    if report.notes:
        pdf.heading("Notes")
        pdf.write_text(report.notes)

    pdf.heading("Approved terms")
    pdf.rows(
        [
            (
                term.label,
                term.shown
                + (f"\n{term.correction.by}: {term.correction.reason}" if term.correction else ""),
                _STATUSES[term.status] + (f", page {term.page}" if term.page else ""),
            )
            for term in report.terms
        ],
        (32, 45, 23),
    )

    pdf.heading("Outcome for an example investor")
    _write_outcome(pdf, report.outcome)

    pdf.heading("SEBI checks")
    if not report.outcome.checks:
        pdf.write_text("CAACE has no checks for this type of filing.", 9)
    for check in report.outcome.checks:
        if pdf.will_page_break(22):
            pdf.add_page()
        pdf.write_text(f"{_CHECKS[check.result]}: {check.title}", 10, bold=True)
        pdf.write_text(check.reason, 9)
        pdf.write_text(check.reference, 8, color=_MUTED, link=check.url, after=3)

    pdf.heading("The source")
    pdf.write_text(
        f"Page numbers are those of {report.filename}. The SHA-256 fingerprint of that file is\n"
        f"{report.sha256}",
        8,
        color=_MUTED,
    )
    return bytes(pdf.output())


Result = BuybackResult | OpenOfferResult | RightsResult | SwapResult


def _write_outcome(pdf: _Pdf, outcome: ReviewOutcome) -> None:
    result = outcome.result
    if not result:
        pdf.write_text("There is no result, because some values are missing.", bold=True, after=1)
        for problem in outcome.problems:
            pdf.write_text(f"{problem.label or problem.field}: {problem.message}", 9)
        return
    pdf.set_fill_color(_NAVY)
    pdf.set_text_color(255)
    pdf.set_font("Inter", "B", 11)
    pdf.multi_cell(0, 6, _verdict(result), fill=True, align="L", padding=4)
    pdf.set_fill_color(255)  # or the table below is navy too
    pdf.ln(3)
    for warning in result.warnings:
        pdf.write_text(f"Warning: {warning}", 9, bold=True, after=2)
    _write_investor(pdf, {name: value for name, value in outcome.investor.items() if value})
    match result:
        case RightsResult():
            _write_choices(pdf, result)
        case SwapResult():
            _write_exchange(pdf, result)
        case _:
            _write_tender_or_sell(pdf, result)


def _write_investor(pdf: _Pdf, investor: dict[InvestorField, str]) -> None:
    def rupees(value: str) -> str:
        return _rupees(Decimal(value))

    formats: dict[InvestorField, tuple[str, Callable[[str], str]]] = {
        "shares_held": ("Shares held", _grouped),
        "purchase_price": ("Purchase price", rupees),
        "purchase_date": ("Purchase date", lambda value: _day(date.fromisoformat(value))),
        "market_price": ("Market price", rupees),
        "new_price": ("Market price of the other company", rupees),
        "right_price": ("Market price of one right", rupees),
        "slab_percent": ("Income tax slab", _percent),
        "long_term_gains_used": ("Other long-term gains", rupees),
        "extra_accepted_percent": ("Extra shares accepted", _percent),
        "accepted_percent": ("Shares accepted", _percent),
    }
    pdf.write_text(
        "The investor is made up. "
        + ". ".join(
            f"{label}: {shown(investor[name])}"
            for name, (label, shown) in formats.items()
            if name in investor
        )
        + ".",
        9,
        after=3,
    )


def _write_choices(pdf: _Pdf, result: RightsResult) -> None:
    choices = [result.buy, result.sell, result.nothing]
    pdf.rows(
        [
            ("", "Buy the new shares", "Sell the rights", "Do nothing"),
            ("Shares afterwards", *[_grouped(str(choice.shares)) for choice in choices]),
            ("You pay", *[_rupees(choice.paid) for choice in choices]),
            ("You get for the rights", *[_rupees(choice.received) for choice in choices]),
            ("Worth of the shares", *[_rupees(choice.worth) for choice in choices]),
            ("Change against before", *[_rupees(choice.change) for choice in choices]),
        ],
        (31, 23, 23, 23),
        head=True,
    )
    pdf.ln(3)
    pdf.write_text(
        f"Price of a share after the issue, in theory: {_rupees(result.price_after)}. Value of "
        f"one right: {_rupees(result.right_worth)}. Worth of the shares before: "
        f"{_rupees(result.worth_before)}. Tax isn't included.",
        9,
    )


def _write_exchange(pdf: _Pdf, result: SwapResult) -> None:
    rows: Rows = [
        ("New shares", _grouped(str(result.new_shares))),
        ("Part of a share left over", f"{result.fraction.normalize():f}"),
    ]
    for label, amount in (
        ("Worth of the shares now", result.worth_before),
        ("Worth of the new shares", result.worth_after),
    ):
        if amount is not None:
            rows.append((label, _rupees(amount)))
    pdf.rows(rows, (65, 35))
    pdf.ln(3)
    pdf.write_text(result.note, 9)


def _write_tender_or_sell(pdf: _Pdf, result: BuybackResult | OpenOfferResult) -> None:
    tender, sell = result.tender, result.sell
    rows: Rows = [(f"{_grouped(str(result.accepted_shares))} accepted", "Tender", "Sell")]
    for label, key in (
        ("Amount received", "received"),
        ("Purchase cost", "cost"),
        ("Tax-free part of the gain", "exemption_used"),
        ("Taxable amount", "taxable"),
        ("Tax rate", "rate_percent"),
        ("Income tax", "income_tax"),
        ("Cess (4% of tax)", "cess"),
        ("Left after tax", "after_tax"),
        ("Capital loss to use later", "capital_loss"),
    ):
        both: list[Decimal] = [getattr(tender, key), getattr(sell, key)]
        if key in ("exemption_used", "capital_loss") and not any(both):
            continue
        shown = [(_percent if key == "rate_percent" else _rupees)(value) for value in both]
        rows.append((label, *shown))
    if pdf.will_page_break(8 * len(rows)):  # easier to compare on one page
        pdf.add_page()
    pdf.rows(rows, (50, 25, 25), head=True)
    pdf.ln(3)
    pdf.write_text(
        f"After tax, tendering brings {_difference(result.gain_after_tax)}. Measured against the "
        f"market value of the whole holding, that is {_percent(result.gain_percent_of_holding)}.",
        9,
        after=3,
    )
    rates, both_ways = result.sale_rates, "Tax on both"
    if isinstance(result, BuybackResult):
        regime, both_ways = result.regime, "Tax on selling"
        pdf.write_text(f"Tax on tendering: {regime.title.lower()}", 9, bold=True)
        pdf.write_text(regime.summary, 9)
        pdf.write_text(regime.reference, 8, color=_MUTED, link=regime.url, after=2)
    pdf.write_text(f"{both_ways}: capital gains", 9, bold=True)
    pdf.write_text(rates.reference, 8, color=_MUTED, link=rates.url, after=2)
    pdf.write_text(
        "For resident individuals who aren't promoters. Leaves out surcharge, rebates, brokerage "
        "and securities transaction tax, and assumes a market sale on the payment date.",
        8,
        color=_MUTED,
    )


def _verdict(result: Result) -> str:
    match result:
        case RightsResult():
            return _rights_verdict(result)
        case SwapResult():
            return _exchange_verdict(result)
    if result.accepted_shares == 0:
        return "None of the shares would be accepted."
    gain = result.gain_after_tax
    if not gain:
        return "Both choices leave the same amount after tax."
    better = "Selling in the market" if gain < 0 else "Tendering"
    return f"{better} leaves {_rupees(abs(gain))} more after tax."


def _rights_verdict(result: RightsResult) -> str:
    if result.entitled_shares == 0:
        return "This holding is too small to get a new share."
    if not result.right_worth:
        return "The rights have no value at this market price."
    return f"Doing nothing loses {_rupees(abs(result.nothing.change))} in value."


def _exchange_verdict(result: SwapResult) -> str:
    count = result.new_shares
    text = f"The holding brings {_grouped(str(count))} new {'share' if count == 1 else 'shares'}"
    if result.change is None:
        return f"{text}."
    if not result.change:
        return f"{text}, worth the same as before."
    return f"{text}, worth {_difference(result.change)} than before."
