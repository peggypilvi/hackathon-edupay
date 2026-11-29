// 共用版型：所有模擬文件都加浮水印與虛構聲明，避免被誤認為真實文件。
#let sans = ("Helvetica Neue", "PingFang TC", "Noto Sans CJK TC")
#let serif = ("Times New Roman", "Songti TC", "Noto Serif CJK TC")

#let mock(body, font: sans, paper: "us-letter", size: 10pt, accent: rgb("#1f3a5f")) = {
  set page(
    paper: paper,
    margin: (x: 2.1cm, top: 1.8cm, bottom: 2.2cm),
    background: rotate(-35deg, text(58pt, fill: rgb(0, 0, 0, 12), weight: "bold", font: sans)[SAMPLE · 模擬文件]),
    footer: context [
      #set text(6.5pt, fill: luma(120), font: sans)
      #line(length: 100%, stroke: 0.3pt + luma(190))
      #grid(columns: (1fr, auto),
        [Fictional sample for hackathon demo only. All institutions, people, addresses and account numbers are invented.\
         黑客松 Demo 用虛構文件，機構、人名、地址與帳號皆為虛構，非真實文件。],
        [Page #counter(page).display() / #counter(page).final().first()])
    ],
  )
  set text(font: font, size: size, lang: "en")
  set par(leading: 0.62em, spacing: 0.9em)
  set table(stroke: 0.4pt + luma(170), inset: (x: 6pt, y: 5pt))
  show table.cell.where(y: 0): set text(weight: "bold")
  body
}

// 金額右對齊欄
#let amt(x) = align(right, x)

// 簡單的 logo 方塊
#let logo(initials, color) = box(
  width: 1.15cm, height: 1.15cm, radius: 3pt, fill: color,
  align(center + horizon, text(13pt, fill: white, weight: "bold", font: sans, initials)),
)
