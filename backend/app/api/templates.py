"""模板下载：术语 CSV 与老底句对 XLSX。

下载只给格式参照，导入流程不变：术语走上传导入，老底仍是选文件夹扫描。
"""

from __future__ import annotations

from io import BytesIO

import openpyxl
from fastapi import APIRouter
from fastapi.responses import Response

router = APIRouter()

GLOSSARY_ROWS = [
    ("原文", "译文", "备注"),
    ("Payment Terms", "付款条件", "可选，写成一句话说明"),
    ("Supplier", "供应商", "全称与简称要统一"),
    ("Confidential Information", "保密信息", ""),
]


@router.get("/templates/glossary.csv")
def glossary_template() -> Response:
    lines = [",".join(cells) for cells in GLOSSARY_ROWS]
    body = "\ufeff" + "\n".join(lines) + "\n"
    return Response(
        body.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="glossary-template.csv"'},
    )


@router.get("/templates/assets.xlsx")
def assets_template() -> Response:
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "句对"
    sheet.append(["原文", "译文"])
    sheet.append(["The Supplier shall provide translation services.", "供应商应提供翻译服务。"])
    sheet.append(["Payment is due within 30 days of invoice.", "付款应在收到发票后 30 天内完成。"])
    sheet.column_dimensions["A"].width = 58
    sheet.column_dimensions["B"].width = 44

    guide = workbook.create_sheet("填写说明")
    guide.append(["说明"])
    guide.append(["第一列原文、第二列译文，一行一对；第一行表头会被自动跳过。"])
    guide.append(["支持 .xlsx / .csv / .tmx / .docx（两列表格）；csv 用 UTF-8 或 GBK 保存都可以。"])
    guide.append(["导入时翻译程序会按原文关键词自动检索这些句对，作为参考译法带进提示词。"])
    guide.column_dimensions["A"].width = 80

    buffer = BytesIO()
    workbook.save(buffer)
    return Response(
        buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="asset-template.xlsx"'},
    )
