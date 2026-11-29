"""把部分 PDF 做成手機翻拍 / 掃描版，測試 F1 的圖片與無文字層 PDF 擷取。用法：python3 make_scans.py"""
import random
import fitz
from PIL import ImageChops, Image, ImageFilter, ImageEnhance, ImageDraw

random.seed(7)

def render(pdf, dpi):
    pix = fitz.open(pdf)[0].get_pixmap(dpi=dpi)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)

def noise(im, amount):
    px = im.load()
    for _ in range(im.width * im.height // 40):
        x, y = random.randrange(im.width), random.randrange(im.height)
        r, g, b = px[x, y]
        d = random.randint(-amount, amount)
        px[x, y] = (max(0, min(255, r + d)), max(0, min(255, g + d)), max(0, min(255, b + d)))
    return im

def phone_photo(pdf, out, angle):
    page = render(pdf, 150)
    # 桌面背景 + 旋轉的紙
    bg = Image.new("RGB", (int(page.width * 1.18), int(page.height * 1.12)), (92, 78, 66))
    paper = page.rotate(angle, expand=True, fillcolor=(92, 78, 66), resample=Image.BICUBIC)
    bg.paste(paper, ((bg.width - paper.width) // 2, (bg.height - paper.height) // 2))
    # 左上亮、右下暗的光線
    gx = Image.linear_gradient("L").rotate(90).resize(bg.size)  # 左亮右暗
    gy = Image.linear_gradient("L").resize(bg.size)              # 上亮下暗
    shade = ImageChops.invert(Image.blend(gx, gy, 0.5))
    im = Image.composite(bg, ImageEnhance.Brightness(bg).enhance(0.8), shade)
    im = ImageEnhance.Color(im).enhance(0.85)
    im = im.filter(ImageFilter.GaussianBlur(0.7))
    im = noise(im, 18)
    im.save(out, quality=72)

def flat_scan(pdf, out):
    page = render(pdf, 200).convert("L")
    page = page.rotate(-0.8, expand=False, fillcolor=255, resample=Image.BICUBIC)
    page = ImageEnhance.Contrast(page).enhance(1.25).filter(ImageFilter.GaussianBlur(0.5))
    d = ImageDraw.Draw(page)
    for _ in range(60):  # 掃描灰塵點
        x, y = random.randrange(page.width), random.randrange(page.height)
        d.ellipse((x, y, x + 2, y + 2), fill=random.randint(90, 160))
    page.convert("RGB").save(out, "PDF", resolution=200)  # 只有圖片、沒有文字層

phone_photo("pdf/03_tuition_statement.pdf", "scan/03_tuition_statement_photo.jpg", 3.2)
phone_photo("pdf/05_scholarship_notice_zh.pdf", "scan/05_scholarship_notice_zh_photo.jpg", -2.4)
flat_scan("pdf/08_supplier_invoice_jpy.pdf", "scan/08_supplier_invoice_jpy_scanned.pdf")
print("done")
