from __future__ import annotations

import io

import openpyxl
from fastapi.testclient import TestClient


def test_glossary_template_downloads_csv(client: TestClient) -> None:
    response = client.get("/api/templates/glossary.csv")
    assert response.status_code == 200
    text = response.content.decode("utf-8-sig")
    assert text.startswith("原文,译文,备注")
    assert "Payment Terms" in text


def test_asset_template_downloads_xlsx(client: TestClient) -> None:
    response = client.get("/api/templates/assets.xlsx")
    assert response.status_code == 200
    workbook = openpyxl.load_workbook(io.BytesIO(response.content))
    sheet = workbook.worksheets[0]
    assert [cell.value for cell in sheet[1]] == ["原文", "译文"]
    assert len(workbook.worksheets) == 2
    workbook.close()


def test_glossary_import_csv(client: TestClient) -> None:
    payload = "原文,译文,备注\nPayment Terms,付款条件,合同标题\nSupplier,供应商,\n"
    response = client.post(
        "/api/glossary/import",
        files={"file": ("terms.csv", payload.encode("utf-8-sig"), "text/csv")},
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"imported": 2, "skipped": 1}

    terms = {item["source_term"]: item["target_term"] for item in client.get("/api/glossary").json()}
    assert terms["Payment Terms"] == "付款条件"
    assert terms["Supplier"] == "供应商"


def test_glossary_import_xlsx_skips_bad_rows(client: TestClient) -> None:
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(["原文", "译文"])
    sheet.append(["Confidential Information", "保密信息"])
    sheet.append(["只有一列"])
    buffer = io.BytesIO()
    workbook.save(buffer)

    response = client.post(
        "/api/glossary/import",
        files={
            "file": (
                "terms.xlsx",
                buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"imported": 1, "skipped": 2}

    terms = {item["source_term"]: item["target_term"] for item in client.get("/api/glossary").json()}
    assert terms["Confidential Information"] == "保密信息"


def test_glossary_import_rejects_unsupported_suffix(client: TestClient) -> None:
    response = client.post(
        "/api/glossary/import",
        files={"file": ("terms.pdf", b"%PDF-1.4", "application/pdf")},
    )
    assert response.status_code == 400
    assert "只支持" in response.json()["detail"]
