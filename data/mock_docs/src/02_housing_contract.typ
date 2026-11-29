#import "common.typ": *
#show: mock.with(size: 9.5pt)

#grid(columns: (auto, 1fr, auto), gutter: 10pt,
  logo("RL", rgb("#2f6b4f")),
  [#text(14pt, weight: "bold")[CRU Residential Life] \
   #text(8.5pt, fill: luma(90))[Calloway Ridge University · 410 Commons Way, Calloway Ridge, OR 97999 · housing\@cru.example]],
  align(right, text(8.5pt)[Contract No. *RL-27F-08841* \ Issued: November 25, 2026]))
#line(length: 100%, stroke: 1pt + rgb("#2f6b4f"))

#align(center, text(13pt, weight: "bold")[Housing & Dining Agreement — Fall 2027])

#grid(columns: (auto, 1fr, auto, 1fr), column-gutter: 10pt, row-gutter: 6pt,
  [*Resident*], [Yi-An Lin], [*Student ID*], [C2780415],
  [*Building*], [Alder Hall, Room 314 (double)], [*Term*], [Aug 21, 2027 – Dec 18, 2027],
  [*Meal plan*], [Flex 14 (14 meals/week)], [*Status*], [Visiting exchange student],
)

== 1. Charges
#table(columns: (1fr, auto),
  [Description], [Amount (USD)],
  [Room rate — Alder Hall double, Fall 2027], amt[5,200.00],
  [Meal plan — Flex 14, Fall 2027], amt[2,400.00],
  [*Total housing & dining charges*], amt[*7,600.00*],
)

== 2. Payment schedule
Housing charges are billed by Residential Life separately from tuition and are *not* included on the University Statement of Account.

#table(columns: (auto, 1fr, auto, auto),
  [\#], [Payment], [Due date], [Amount (USD)],
  [1], [Housing deposit (credited to total charges)], [Feb 26, 2027], amt[300.00],
  [2], [First installment], [Aug 13, 2027], amt[3,650.00],
  [3], [Second installment], [Oct 15, 2027], amt[3,650.00],
  table.cell(colspan: 3)[*Total*], amt[*7,600.00*],
)

Payments must be received in U.S. dollars on or before the due date. A late fee of USD 50.00 applies to each installment received after its due date.

== 3. Payment methods
- *International wire transfer.* Beneficiary: Calloway Ridge University — Residential Life; Bank: Cascadia Federal Bank (sample); Account No. 0000-4417-2093; SWIFT: CSFBUS00 (sample). Reference: *RL-27F-08841*. Sender pays all bank charges; short-paid amounts remain due.
- *Credit or debit card* via the housing portal (2.85% card service fee).

== 4. Cancellation
The housing deposit is fully refundable if this agreement is cancelled in writing before *May 1, 2027*. After May 1, 2027 the deposit is forfeited. Cancellation after check-in is subject to the University's prorated refund schedule.

== 5. Acceptance
By signing below, the resident agrees to the terms of this agreement and the Residential Life Handbook.

#v(18pt)
#grid(columns: (1fr, 1fr), gutter: 30pt,
  [#line(length: 90%, stroke: 0.5pt) Resident signature / Date],
  [#line(length: 90%, stroke: 0.5pt) Residential Life / Date])
