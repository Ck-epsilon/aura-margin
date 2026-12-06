"""报价单 PDF：用 reportlab 的 CID 字体，不依赖系统字体文件。"""

from __future__ import annotations

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FONT = "STSong-Light"
_registered = False

UNIT_LABELS = {
    "per_1k_words": "每千字",
    "per_word": "每词",
    "per_page": "每页",
    "flat": "整单",
}


def _ensure_font() -> None:
    global _registered
    if not _registered:
        pdfmetrics.registerFont(UnicodeCIDFont(FONT))
        _registered = True


def _money(cents: int, currency: str) -> str:
    return f"{cents / 100:,.2f} {currency}"


def render_quote_pdf(
    destination: Path,
    *,
    job: dict,
    quote: dict,
    client_name: str,
) -> None:
    _ensure_font()
    title_style = ParagraphStyle("title", fontName=FONT, fontSize=22, leading=30, spaceAfter=6)
    meta_style = ParagraphStyle("meta", fontName=FONT, fontSize=10, leading=16, textColor=colors.HexColor("#555555"))
    body_style = ParagraphStyle("body", fontName=FONT, fontSize=11, leading=18)
    cell_style = ParagraphStyle("cell", fontName=FONT, fontSize=10, leading=15)

    document = SimpleDocTemplate(
        str(destination),
        pagesize=A4,
        leftMargin=22 * mm,
        rightMargin=22 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
        title=f"报价单-{job['title']}",
    )

    currency = quote["currency"]
    urgency = {"normal": "不加急", "48h": "48 小时加急", "24h": "24 小时加急"}.get(
        quote["urgency"], quote["urgency"]
    )
    unit_label = UNIT_LABELS.get(quote["unit_type"], quote["unit_type"])
    counting = quote.get("counting_rule_formula") or ""

    rows = [
        ["项目", "内容"],
        ["客户", client_name or "未填客户"],
        ["任务", job["title"]],
        ["语言对", f"{job.get('source_lang') or 'en'} → {job.get('target_lang') or 'zh'}"],
        ["计费口径", f"{quote['rule_name']}（{unit_label}）"],
        ["统计口径", counting or "—"],
        ["数量", f"{quote['units']} {unit_label.split('每')[-1]}"],
        ["单价", _money(quote["unit_price_cents"], currency)],
        ["小计", _money(quote["base_cents"], currency)],
        ["加急", urgency],
        ["合计", _money(quote["total_cents"], currency)],
        ["账期", f"{quote['payment_days']} 天"],
        ["有效期至", quote["valid_until"] or "不限"],
    ]

    table = Table(rows, colWidths=[38 * mm, 108 * mm])
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), FONT),
                ("FONTSIZE", (0, 0), (-1, -1), 10),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#666666")),
                ("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.HexColor("#cccccc")),
                ("LINEBELOW", (0, 1), (-1, -2), 0.3, colors.HexColor("#eeeeee")),
                ("BACKGROUND", (0, len(rows) - 1), (-1, len(rows) - 1), colors.HexColor("#f5f5f5")),
                ("FONTNAME", (0, len(rows) - 1), (-1, len(rows) - 1), FONT),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )

    story = [
        Paragraph("报价单", title_style),
        Paragraph(
            f"{client_name or '未填客户'} · 第 {quote['version']} 版 · {quote['created_at'][:10]}",
            meta_style,
        ),
        Spacer(1, 12),
        table,
        Spacer(1, 14),
        Paragraph(quote.get("note") or "", body_style),
        Spacer(1, 24),
        Paragraph("Aura Margin · 本地翻译工作台", meta_style),
    ]
    document.build(story)
