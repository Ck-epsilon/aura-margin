from __future__ import annotations

import re

from pathlib import Path

import openpyxl
from fastapi.testclient import TestClient
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Font

from app.documents import export_document, parse_document


def build_workbook(path: Path) -> Path:
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "报价表"
    sheet["A1"] = "项目"
    sheet["B1"] = "金额"
    sheet["A2"] = "翻译服务"
    sheet["B2"] = 1000
    sheet["A3"] = "备注"
    sheet["B3"] = "=SUM(B2:B2)"
    sheet["A2"].font = Font(name="Calibri", bold=True, size=12)
    sheet.merge_cells("A4:B4")
    sheet["A4"] = "合计行说明"
    workbook.save(path)
    return path


def test_parse_xlsx_builds_cell_blocks(tmp_path: Path) -> None:
    path = build_workbook(tmp_path / "quote.xlsx")
    parsed = parse_document(path)

    by_anchor = {block.anchor: block for block in parsed.blocks}
    assert by_anchor["sheet[0]/r[1]/c[1]"].text == "项目"
    assert by_anchor["sheet[0]/r[1]/c[2]"].text == "金额"
    assert by_anchor["sheet[0]/r[2]/c[1]"].text == "翻译服务"
    assert by_anchor["sheet[0]/r[3]/c[2]"].blocked_reason == "公式单元格"
    assert by_anchor["sheet[0]/r[4]/c[1]"].text == "合计行说明"
    # 数字不是文本，不进分段
    assert "sheet[0]/r[2]/c[2]" not in by_anchor


def test_export_xlsx_rewrites_clears_and_keeps_formula(tmp_path: Path) -> None:
    source = build_workbook(tmp_path / "quote.xlsx")
    destination = tmp_path / "out" / "quote_译文.xlsx"

    report = export_document(
        source,
        destination,
        {"sheet[0]/r[1]/c[1]": "项目", "sheet[0]/r[2]/c[1]": "翻译服务费"},
    )

    assert report.rewritten == 2
    assert report.cleared == 3  # 金额、备注、合计行说明未译，清空
    assert report.untouched == 1  # 公式单元格保留

    workbook = openpyxl.load_workbook(destination)
    sheet = workbook.active
    assert sheet["A2"].value == "翻译服务费"
    assert sheet["B1"].value is None
    assert sheet["B3"].value == "=SUM(B2:B2)"
    assert sheet["A2"].font.bold is True
    workbook.close()


def test_export_xlsx_applies_font(tmp_path: Path) -> None:
    source = build_workbook(tmp_path / "quote.xlsx")
    destination = tmp_path / "out" / "font.xlsx"

    export_document(
        source,
        destination,
        {"sheet[0]/r[2]/c[1]": "翻译服务费"},
        font={"family": "微软雅黑", "size_pt": 14},
    )

    workbook = openpyxl.load_workbook(destination)
    cell = workbook.active["A2"]
    assert cell.font.name == "微软雅黑"
    assert cell.font.sz == 14
    assert cell.font.bold is True
    workbook.close()


def test_chart_is_reported_as_flag(tmp_path: Path) -> None:
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet["A1"] = "季度"
    sheet["A2"] = 10
    sheet["A3"] = 20
    chart = BarChart()
    chart.add_data(Reference(sheet, min_col=1, min_row=1, max_row=3))
    sheet.add_chart(chart, "C1")
    path = tmp_path / "chart.xlsx"
    workbook.save(path)

    parsed = parse_document(path)
    assert any("图表" in flag for flag in parsed.flags)


def test_upload_xlsx_and_export(client: TestClient, tmp_path: Path) -> None:
    path = build_workbook(tmp_path / "quote.xlsx")
    job = client.post("/api/jobs", json={"title": "表格", "client_name": "张三"}).json()

    with path.open("rb") as handle:
        response = client.post(
            f"/api/jobs/{job['id']}/documents",
            files={
                "file": (
                    "quote.xlsx",
                    handle,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
    assert response.status_code == 201, response.text
    document = response.json()["document"]
    assert document["format"] == "xlsx"

    segments = client.get(f"/api/documents/{document['id']}/segments").json()
    target = next(item for item in segments if item["source_text"] == "翻译服务")
    client.patch(f"/api/segments/{target['id']}", json={"target_text": "翻译服务费"})

    exported = client.post(f"/api/documents/{document['id']}/export?force=true")
    assert exported.status_code == 200, exported.text
    body = exported.json()
    assert re.search(r"_译文-\d{8}-\d{6}\.xlsx$", body["rel_path"])

    workbook = openpyxl.load_workbook(Path(body["path"]))
    assert workbook.active["A2"].value == "翻译服务费"
    workbook.close()


def test_unsupported_format_is_rejected(client: TestClient, tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    path.write_text("hello", encoding="utf-8")
    job = client.post("/api/jobs", json={"title": "纯文本"}).json()

    with path.open("rb") as handle:
        response = client.post(
            f"/api/jobs/{job['id']}/documents",
            files={"file": ("note.txt", handle, "text/plain")},
        )
    assert response.status_code == 400
