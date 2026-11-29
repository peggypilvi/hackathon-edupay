#import "common.typ": *
#show: mock.with(size: 10pt)

#grid(columns: (auto, 1fr), gutter: 10pt,
  logo("SH", rgb("#1d5c8c")),
  [#text(14pt, weight: "bold")[CRU Student Health Services] \
   #text(8.5pt, fill: luma(90))[Insurance Office · Calloway Ridge University · ship\@cru.example]])
#line(length: 100%, stroke: 1pt + rgb("#1d5c8c"))

#align(right)[November 22, 2026]

*To:* Yi-An Lin (Student ID C2780415) \
*Subject:* Student Health Insurance Plan (SHIP) — Fall 2027 enrollment notice

Dear Student,

All international students at Calloway Ridge University are automatically enrolled in the Student Health Insurance Plan (SHIP) as a condition of enrollment.

#grid(columns: (auto, 1fr), column-gutter: 10pt, row-gutter: 7pt,
  [*Plan*], [CRU SHIP — International Student Plan],
  [*Coverage period*], [August 15, 2027 – January 14, 2028],
  [*Premium*], [USD 1,450.00 for the coverage period],
  [*Billing*], [The premium *has been billed to your student account* and appears on your Fall 2027 Statement of Account. *No separate payment to Student Health Services is required.*],
  [*Waiver deadline*], [September 3, 2027],
)

*Waiving SHIP.* If you hold other insurance that meets all CRU requirements (minimum USD 250,000 medical coverage per illness, medical evacuation and repatriation, a U.S.-based claims office, and coverage for the full semester), you may submit an online waiver request by *September 3, 2027*. If the waiver is approved, the SHIP charge of USD 1,450.00 will be removed from your student account. Most travel insurance plans purchased outside the U.S. do *not* meet these requirements.

Please do not send insurance payments directly to this office.

Sincerely,

#v(10pt)
Insurance Office \
CRU Student Health Services
