#import "common.typ": *
#show: mock.with(font: serif, size: 10.5pt)

#grid(columns: (auto, 1fr), gutter: 10pt,
  logo("CRU", rgb("#6b1f2a")),
  [#text(15pt, weight: "bold")[Calloway Ridge University] \
   #text(9pt, fill: luma(90))[Office of Financial Aid & Scholarships · finaid\@cru.example]])
#line(length: 100%, stroke: 1pt + rgb("#6b1f2a"))

#v(4pt)
December 3, 2026

Yi-An Lin (Student ID C2780415)

*Re: Global Exchange Grant — Fall 2027*

Dear Yi-An,

We are pleased to inform you that you have been selected to receive the *CRU Global Exchange Grant* in the amount of *USD 2,000.00* for the Fall 2027 semester.

#grid(columns: (auto, 1fr), column-gutter: 10pt, row-gutter: 7pt,
  [*Award*], [CRU Global Exchange Grant],
  [*Amount*], [USD 2,000.00 (one-time)],
  [*Term*], [Fall 2027],
  [*Disbursement*], [Credited directly to your Fall 2027 student account. It will appear on your Statement of Account as a credit and *reduces your tuition balance due July 30, 2027*. No cash will be paid to you.],
  [*Conditions*], [Full-time enrollment (12 credit hours) for the entire Fall 2027 semester.],
)

With this credit and your Enrollment Deposit, your updated Fall 2027 tuition balance is *USD 14,330.00* (charges of USD 16,830.00, less the USD 500.00 deposit and the USD 2,000.00 grant). This award does not apply to housing charges billed by Residential Life.

If you withdraw or drop below full-time enrollment, the grant may be cancelled and the amount charged back to your student account.

Congratulations on this award.

#v(10pt)
Sincerely,

#v(12pt)
*Daniel Okafor* \
Associate Director, Office of Financial Aid & Scholarships
