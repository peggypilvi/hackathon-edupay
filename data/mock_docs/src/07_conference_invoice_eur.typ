#import "common.typ": *
#show: mock.with(paper: "a4", size: 9.5pt)

#grid(columns: (auto, 1fr, auto), gutter: 10pt,
  logo("PDS", rgb("#3b3b8f")),
  [#text(13pt, weight: "bold")[Pacific Data Systems Conference 2027] \
   #text(8.5pt, fill: luma(90))[Organised by PDS Events GmbH (sample) · Hafenstraße 12, 20457 Hamburg, Germany · VAT ID DE000000000]],
  align(right)[#text(13pt, weight: "bold")[INVOICE] \ #text(8.5pt)[No. PDS27-REG-04172]])
#line(length: 100%, stroke: 1pt + rgb("#3b3b8f"))

#grid(columns: (1fr, 1fr), row-gutter: 4pt,
  [*Bill to* \ Ms. Hsin-Yu Chou \ Taipei, Taiwan \ Registration ID: R-04172],
  align(right)[*Invoice date:* 24 November 2026 \ *Conference:* 7–9 June 2027, Hamburg \ *Currency:* EUR],
)

#table(columns: (1fr, auto, auto, auto),
  fill: (x, y) => if y == 0 { luma(235) },
  [Description], [Qty], [Unit price], [Amount (EUR)],
  [Full conference registration — Academic, *Early Bird*], [1], amt[620.00], amt[620.00],
  [Workshop: Time-Series Forecasting (8 June)], [1], amt[70.00], amt[70.00],
  table.cell(colspan: 3)[Subtotal], amt[690.00],
  table.cell(colspan: 3)[VAT (included / not separately charged)], amt[0.00],
  table.cell(colspan: 3, fill: luma(235))[*Total due*], table.cell(fill: luma(235), amt[*690.00*]),
)

== Payment deadline and pricing
- The Early Bird rate is guaranteed only if payment is *received* by *15 February 2027*.
- If payment is received after 15 February 2027, the Standard rate applies and a revised invoice of *EUR 840.00* (registration EUR 770.00 + workshop EUR 70.00) will be issued.
- Final payment deadline: *30 April 2027*. Unpaid registrations will be cancelled.

== How to pay
#show table.cell.where(y: 0): set text(weight: "regular")
#show table.cell.where(x: 0): set text(weight: "bold")
#table(columns: (auto, 1fr),
  [Bank transfer (SEPA / SWIFT)], [Beneficiary: PDS Events GmbH · IBAN: DE00 0000 0000 0000 0417 20 (sample) · BIC: PDSXDEHH000 (sample) · Reference: *PDS27-REG-04172*. All bank charges must be paid by the sender (OUR). Allow 2–5 business days for international transfers.],
  [Credit card], [Visa / Mastercard via the registration portal. Charged in EUR. No surcharge.],
)

Cancellation: 50% refund until 31 March 2027; no refund afterwards. Substitutions are free of charge.
