#import "common.typ": *
#show: mock.with(size: 9.5pt)

#grid(columns: (auto, 1fr, auto), gutter: 10pt,
  logo("CRU", rgb("#6b1f2a")),
  [#text(14pt, weight: "bold")[Calloway Ridge University] \
   #text(8.5pt, fill: luma(90))[Office of Student Accounts · 1200 Alder Crest Drive, Calloway Ridge, OR 97999 · studentaccounts\@cru.example]],
  align(right)[#text(13pt, weight: "bold")[STATEMENT OF ACCOUNT] \ #text(8.5pt)[Term: Fall 2027]])
#line(length: 100%, stroke: 1pt + rgb("#6b1f2a"))

#grid(columns: (1fr, 1fr), row-gutter: 4pt,
  [*Billed to* \ Yi-An Lin \ Student ID: C2780415 \ Visiting Exchange Student, College of Business],
  align(right)[*Statement date:* November 20, 2026 \ *Statement no.:* SA-27F-C2780415-01 \ *Payment due:* #text(fill: rgb("#a01010"), weight: "bold")[July 30, 2027]],
)

#v(4pt)
#table(columns: (auto, 1fr, auto),
  fill: (x, y) => if y == 0 { luma(235) },
  [Date], [Description], [Amount (USD)],
  [11/20/2026], [Tuition — Visiting Exchange, 12 credit hours], amt[14,200.00],
  [11/20/2026], [Student Activity Fee], amt[180.00],
  [11/20/2026], [Technology Fee], amt[250.00],
  [11/20/2026], [International Student Services Fee], amt[400.00],
  [11/20/2026], [Health Center Fee], amt[350.00],
  [11/20/2026], [Student Health Insurance Plan (SHIP) — Fall 2027 #super(typographic: false)[1]], amt[1,450.00],
  table.cell(colspan: 2)[*Total charges*], amt[*16,830.00*],
  [—], [Enrollment Deposit — due 01/15/2027, credited when received #super(typographic: false)[2]], amt[(500.00)],
  table.cell(colspan: 2, fill: luma(235))[*Amount due by July 30, 2027 (after deposit credit)*], table.cell(fill: luma(235), amt[*16,330.00*]),
)

#text(8.5pt)[
#super(typographic: false)[1] SHIP is charged automatically. If you have comparable U.S.-compliant coverage, you may submit a waiver by September 3, 2027; the SHIP charge will then be removed. \
#super(typographic: false)[2] If the Enrollment Deposit has not been received, the full USD 16,830.00 is due. \
Housing charges are billed separately by Residential Life and do not appear on this statement.]

== Payment options
#table(columns: (auto, 1fr, auto),
  [Method], [Details], [Fee],
  [International wire], [Via CRU payment portal; select "Pay from outside the U.S.". Reference: *C2780415*. Allow 3–5 business days. Funds must arrive by the due date.], [Sender's bank fees],
  [Credit card], [Visa, Mastercard, AMEX via portal. Charged in USD.], [2.85% service fee],
  [ACH / e-check], [U.S. bank accounts only.], [None],
)

== Important
- A late payment fee of *USD 75.00* will be assessed on balances unpaid after July 30, 2027, and a registration hold may be placed.
- Payments are applied to the oldest charges first. Overpayments will be refunded after the add/drop deadline.
- Questions? Contact Student Accounts at studentaccounts\@cru.example.

#v(6pt)
#rect(width: 100%, stroke: (dash: "dashed", paint: luma(120)), inset: 8pt)[
  #text(8.5pt)[*REMITTANCE — return with payment* #h(1fr) Statement no. SA-27F-C2780415-01] \
  #grid(columns: (1fr, 1fr, 1fr),
    [Student: Yi-An Lin (C2780415)], [Due date: July 30, 2027], [Amount due: *USD 16,330.00*])
]
