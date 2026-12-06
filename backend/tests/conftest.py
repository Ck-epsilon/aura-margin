from __future__ import annotations

import secrets
from pathlib import Path

import pytest
from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    value = Settings(
        root=tmp_path / "workspace",
        port=17860,
        token=secrets.token_urlsafe(8),
        edition="pro",
    )
    value.ensure_layout()
    return value


@pytest.fixture()
def client(settings: Settings) -> TestClient:
    app = create_app(settings)
    with TestClient(app, base_url=f"http://127.0.0.1:{settings.port}") as test_client:
        test_client.headers.update({"x-studio-token": settings.token})
        yield test_client


@pytest.fixture()
def sample_docx(tmp_path: Path) -> Path:
    path = tmp_path / "sample.docx"
    document = Document()
    document.add_heading("服务协议 / Service Agreement", level=1)

    rich = document.add_paragraph()
    rich.add_run("本协议由")
    bold = rich.add_run("甲方")
    bold.bold = True
    rich.add_run("与乙方于二〇二五年签署。")

    document.add_paragraph("第二条 付款方式：合同签署后三十日内付清。")

    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "项目"
    table.cell(0, 1).text = "金额"
    table.cell(1, 0).text = "翻译服务"
    table.cell(1, 1).text = "1,000 元"

    document.sections[0].header.paragraphs[0].text = "页眉：保密"
    document.save(path)
    return path


@pytest.fixture()
def upload_doc(client: TestClient):
    def _upload(job_id: str, path: Path):
        with path.open("rb") as handle:
            return client.post(
                f"/api/jobs/{job_id}/documents",
                files={
                    "file": (
                        path.name,
                        handle,
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
            )

    return _upload


@pytest.fixture()
def hyperlink_docx(tmp_path: Path) -> Path:
    path = tmp_path / "link.docx"
    document = Document()
    paragraph = document.add_paragraph("See ")
    relationship = paragraph.part.relate_to("https://example.com/terms", RT.HYPERLINK, is_external=True)
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), relationship)
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "our terms"
    run.append(text)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)
    document.save(path)
    return path
