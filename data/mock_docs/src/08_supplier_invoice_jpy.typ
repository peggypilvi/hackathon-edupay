#import "common.typ": *
#show: mock.with(paper: "a4", size: 9pt, font: ("Helvetica Neue", "Hiragino Sans", "PingFang TC"))

#grid(columns: (auto, 1fr, auto), gutter: 10pt,
  logo("HS", rgb("#8c2d19")),
  [#text(13pt, weight: "bold")[Hoshimura Seiki Co., Ltd.] #text(10pt)[（星村精機株式会社・サンプル）] \
   #text(8pt, fill: luma(90))[2-14-7 Minato-machi, Kanazawa-shi, Ishikawa 920-0000, Japan · TEL +81-76-000-0000 · sales\@hoshimura.example]],
  align(right)[#text(14pt, weight: "bold")[COMMERCIAL INVOICE] \ #text(8.5pt)[Invoice No. *HS-2612-0193*]])
#line(length: 100%, stroke: 1pt + rgb("#8c2d19"))

#grid(columns: (1fr, 1fr), row-gutter: 4pt,
  [*Sold to (Buyer)* \ Chenxi Design Co., Ltd.（晨曦設計有限公司，虛構）\ 5F, No. 100, Sec. 0, Sample Rd., Taipei, Taiwan \ Attn: Purchasing Dept.],
  align(right)[*Invoice date:* 1 December 2026 \ *P/O No.:* CX-PO-2026-118 \ *Shipment:* by sea, FOB Kanazawa, ETD 8 Dec 2026 \ *Currency:* JPY],
)

#table(columns: (auto, 1fr, auto, auto, auto),
  fill: (x, y) => if y == 0 { luma(235) },
  [No.], [Description], [Qty (pcs)], [Unit price (JPY)], [Amount (JPY)],
  [1], [Anodized aluminum frame, model AF-220 (silver)], amt[400], amt[3,850], amt[1,540,000],
  [2], [Precision hinge set, model PH-12], amt[1,200], amt[620], amt[744,000],
  [3], [Stainless fastener kit, model SF-08], amt[800], amt[495], amt[396,000],
  [4], [Export packing & inland freight to Kanazawa port], amt[1], amt[180,000], amt[180,000],
  table.cell(colspan: 4)[*Total amount (FOB Kanazawa)*], amt[*2,860,000*],
)
#text(8pt)[Japanese consumption tax: not applicable (export transaction).]

== Payment terms
#show table.cell.where(y: 0): set text(weight: "regular")
#show table.cell.where(x: 0): set text(weight: "bold")
#table(columns: (auto, 1fr),
  [Terms], [*2/10 Net 30* — 2% discount if payment is received within 10 days of the invoice date (by *11 December 2026*: pay *JPY 2,802,800*). Otherwise the full amount of *JPY 2,860,000* is due by *31 December 2026*.],
  [Method], [Telegraphic transfer (T/T) in Japanese yen only.],
  [Bank charges], [All bank charges outside Japan, including intermediary bank charges, are for the buyer's account. Short receipts will be invoiced.],
  [Late payment], [Overdue amounts bear interest at 14.6% per annum.],
)

== Remittance instructions
Beneficiary: Hoshimura Seiki Co., Ltd. · Bank: Hokuriku Sample Bank, Kanazawa Branch (sample) · Account (ordinary): 0000-7741203 · SWIFT: HKSBJPJT000 (sample) · Reference: *HS-2612-0193*.

#v(16pt)
#align(right)[Hoshimura Seiki Co., Ltd. \ #v(10pt) #line(length: 5cm, stroke: 0.5pt) \ Kenji Watanabe, Export Sales Manager]
