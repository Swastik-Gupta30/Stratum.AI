# Legal sources

Every tax rate and SEBI rule in the code, with the official text it was checked against on 28 and 29 December 2026. The rules live in [`backend/caace/tax.py`](backend/caace/tax.py), [`backend/caace/rules.py`](backend/caace/rules.py) and [`backend/caace/workdays.py`](backend/caace/workdays.py).

This is the authors' reading of the law. It is information, not tax or legal advice.

## Tax on a buyback, for the shareholder

| Payment date | Treatment | Provision | Official text |
|---|---|---|---|
| Up to 30 Sep 2024 | Tax-free; the company pays | Income-tax Act 1961, ss. 115QA and 10(34A). Both stop applying to buybacks from 1 Oct 2024 | [Finance (No. 2) Act 2024][fa24], ss. 4 and 39 |
| 1 Oct 2024 to 31 Mar 2026 | Whole amount taxed as a dividend at the slab rate. Purchase cost becomes a capital loss | Income-tax Act 1961, ss. 2(22)(f) and 46A | [Finance (No. 2) Act 2024][fa24], ss. 3 and 18; [explanatory memorandum][memo24], page 44 |
| From 1 Apr 2026 | Capital gains: amount received minus cost | Income-tax Act 2025, s. 69; s. 2(40)(f) omitted | [Finance Act 2026][fa26], s. 42; [the Act as amended][ita25] |

**Which date decides.** The 2024 change applies to a buyback "that takes place on or after" 1 October 2024. Section 69 of the 2025 Act taxes the gain "in the year in which the company purchases the shares". The calculator uses the payment date for both. If an offer's other dates fall before a change and the payment after it, the page shows a warning.

## Tax on selling listed shares

This also applies to shares tendered in an open offer: they are sold through the stock exchange, so the same rates and the same tax-free amount apply. For a rights issue, a merger and a demerger CAACE leaves tax out and says so.

| Sale date | Held 12 months or less | Held longer | Tax-free long-term gains a year | Official text |
|---|---|---|---|---|
| Up to 31 Mar 2024 | 15% | 10% | ₹1,00,000 | [Memorandum to the 2024 Bill][memo24], pages 34–35 |
| 1 Apr to 22 Jul 2024 | 15% | 10% | ₹1,25,000 | [Finance (No. 2) Act 2024][fa24], ss. 29 and 31 |
| 23 Jul 2024 to 31 Mar 2026 | 20% | 12.5% | ₹1,25,000 | [Finance (No. 2) Act 2024][fa24], ss. 29 and 31 |
| From 1 Apr 2026 | 20% | 12.5% | ₹1,25,000 | [Income-tax Act 2025][ita25], ss. 196 and 198 |

- **Long-term** means held for more than twelve months: [Income-tax Act 2025][ita25], s. 2(101).
- **Cess** is 4% of the tax: [Finance Act 2026][fa26], ss. 2 and 3.
- **Capital losses.** A short-term loss can be set off against any capital gain, a long-term loss only against long-term gains, for up to eight years: [Income-tax Act 2025][ita25], ss. 108 and 111. The page shows what the loss would save against gains on other listed shares at the rates on the payment date. It never adds that to the result.

## SEBI checks for buybacks

All from the [SEBI (Buy-Back of Securities) Regulations 2018][sebi], as amended to July 2026. These limits took effect on 9 March 2023, so the calculator doesn't take buybacks paid before then.

| Check | Regulation |
|---|---|
| Letter of offer within 2 working days of the record date | 8(i) and 9(ii) |
| Offer opens within 4 working days of the record date | 9(v) |
| Offer stays open for 5 working days | 9(vi) |
| Size at most 25% of paid-up capital and free reserves, on the standalone or consolidated accounts, whichever is lower | 4(i) |
| Small shareholder: holding worth at most ₹2,00,000 at the record date's closing price | 2(1)(n) |
| "Working day" means a working day of SEBI | 2(1)(s) |

**The words shown on the site.** "Explain this rule" shows the text of regulations 2(i)(s), 4(i), 8(i)(a), 9(ii), 9(v) and 9(vi), kept in [`backend/caace/regulations.py`](backend/caace/regulations.py). It was compared with SEBI's PDF letter by letter on 29 December 2026, leaving out the marks and footnotes of earlier amendments. SHA-256 of that PDF: `06989a0e064e5e204127b6687fcf913be6637ffa3b2b188ab1fe53b9ef86e4ce`.

**Working days.** Regulation 2(1)(s) counts SEBI's working days, not the stock exchanges'. The calendar is [SEBI's own holiday list][holidays] for its Mumbai head office, 2023 to 2027. The two differ: on 19 March 2026 SEBI was closed and the exchanges traded. One-off closures that SEBI hasn't added to its list aren't counted. For other years the checks say "Not checked".

## SEBI checks for open offers

All from the [SEBI (Substantial Acquisition of Shares and Takeovers) Regulations 2011][sast], as amended to 5 December 2025.

| Check | Regulation |
|---|---|
| Offer for at least 26% of all shares. Below that the check says "Not checked", because voluntary offers and companies with few public shares may have less, and the letter's terms alone don't settle which case applies. The auditor then looks for the letter's own reason | 7(1), and 7(2) for voluntary offers |
| Identified date is the 10th working day before the offer opens | 2(1)(k) |
| Offer stays open for 10 working days | 18(8) |
| Shareholders are paid within 10 working days after it closes | 18(10) |
| Price isn't below the price agreed with the sellers or the 60-day average market price. The rule has more minimum prices, which aren't checked, and the site says so | 8(2)(a) and (d) |
| "Working day" means a working day of SEBI | 2(1)(zf) |

SHA-256 of that PDF: `f34866984eed83113ed920a7d5194d72972a7c199fdbae7c958aff197f4fc29a`. The text of 7(2) shown on the site was compared with it letter by letter on 30 December 2026, without the mark of an earlier amendment.

## SEBI checks for rights issues

From SEBI's [master circular on capital issues][icdr-circular], last updated on 9 February 2026.

| Check | Source | Applied to issues from |
|---|---|---|
| Issue stays open for 7 to 30 days | Chapter 2, paragraph 1.6 | 7 April 2025 |
| Trading in the rights ends at least 3 working days before the issue closes | Chapter 2, paragraph 1.9.1 | 19 May 2022 |

**Working days** in the second check are counted with SEBI's own holidays. The [capital issues regulations][icdr], 2(1)(mmm), go by the days on which banks in the city of the offer document are open, and CAACE has no list of those. The site says which holidays it used.

SHA-256: `1f6763cdb3a30061802e117d5615ec16a2e97d25dfe0c09a3144f449bc1d7ce0` (circular) and `98b627709b65f174f9b86b44d725bf5d0c43da79b80a704cf22ea48c6755bcf6` (regulations).

The words that the site shows for all of these were compared with the PDFs letter by letter on 29 December 2026, in the same way as for buybacks.

## Mergers and demergers

CAACE has no checks for these. A company law tribunal approves a scheme, and most of its conditions can't be read from one document.

## Reference case

Infosys's [letter of offer][infosys] of 18 November 2025: price ₹1,800, 2 for every 11 shares for small shareholders and 17 for every 706 for others, record-date close ₹1,502.80, and 24.31% of standalone capital and free reserves. It ignores fractions of a share (paragraph 22.14), and so does the calculator.

## Left out

Surcharge, rebates, brokerage, securities transaction tax, stamp duty, the extra tax on promoters (Income-tax Act 2025, s. 69(2)), non-residents and companies, and the special cost rule for shares bought before February 2018 (the page warns about this one).

[fa24]: https://egazette.gov.in/WriteReadData/2024/256436.pdf
[memo24]: https://www.indiabudget.gov.in/budget2024-25/doc/memo.pdf
[fa26]: https://egazette.gov.in/WriteReadData/2026/271439.pdf
[ita25]: https://www.incometaxindia.gov.in/documents/d/guest/income_tax_act_2025_as_amended_by_fa_act_2026-pdf
[sebi]: https://www.sebi.gov.in/sebi_data/attachdocs/jul-2026/1784895062551.pdf
[sast]: https://www.sebi.gov.in/sebi_data/attachdocs/aug-2026/1785911192198.pdf
[icdr]: https://www.sebi.gov.in/sebi_data/attachdocs/mar-2026/1774592300989.pdf
[icdr-circular]: https://www.sebi.gov.in/sebi_data/attachdocs/feb-2026/1770636136785.pdf
[holidays]: https://www.sebi.gov.in/sebiweb/holiday/HolidayAction.do?doHoliday=yes
[infosys]: https://nsearchives.nseindia.com/corporate/Infosys_18112025182523_SE_letter_LoF_18112025.pdf
