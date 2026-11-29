#import "common.typ": *
#show: mock.with(size: 9.5pt)

#grid(columns: (1fr, auto),
  [#text(16pt, weight: "bold", fill: rgb("#0f766e"))[fieldnote] #text(16pt, weight: "bold")[cloud] \
   #text(8.5pt, fill: luma(90))[Fieldnote Cloud, Inc. (sample) · 77 Market Lane, Suite 400, San Francisco, CA 94000, USA · billing\@fieldnote.example]],
  align(right)[#text(14pt, weight: "bold")[Invoice] \ #text(8.5pt)[Invoice \# FNC-2026-12-58213]])
#line(length: 100%, stroke: 1pt + rgb("#0f766e"))

#grid(columns: (1fr, 1fr), row-gutter: 4pt,
  [*Billed to* \ Chenxi Design Co., Ltd. \ Taipei, Taiwan \ Account ID: acct_7Q2X9 \ Tax ID: 00000000],
  align(right)[*Invoice date:* December 1, 2026 \ *Billing period:* Dec 5, 2026 – Jan 4, 2027 \ *Amount due:* *USD 288.00* \ *Will be charged:* December 5, 2026],
)

#table(columns: (1fr, auto, auto, auto),
  fill: (x, y) => if y == 0 { luma(235) },
  [Description], [Qty], [Unit price], [Amount (USD)],
  [Team plan — monthly subscription (per seat)], [12], amt[24.00], amt[288.00],
  table.cell(colspan: 3)[Subtotal], amt[288.00],
  table.cell(colspan: 3)[Tax (not applicable — customer outside the U.S.)], amt[0.00],
  table.cell(colspan: 3, fill: luma(235))[*Total*], table.cell(fill: luma(235), amt[*288.00*]),
)

== Payment
This subscription *renews automatically every month on the 5th*. The total will be charged to the card on file (Visa ending in *0000*) on December 5, 2026. Charges are in U.S. dollars; your card issuer may apply foreign transaction fees.

*Save 15% with annual billing:* switch to annual billing (USD 2,937.60 per year for 12 seats, paid upfront) from your Billing settings. Annual billing must be paid by card or by international wire transfer.

#grid(columns: (auto, 1fr), column-gutter: 10pt, row-gutter: 7pt,
  [*Next invoice*], [January 1, 2027 (charged January 5, 2027), estimated USD 288.00],
  [*Seats*], [Changes to seat count are prorated on the next invoice.],
)

Questions about this invoice? Contact billing\@fieldnote.example.
