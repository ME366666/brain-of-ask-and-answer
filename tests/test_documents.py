"""真实小型 PDF/DOCX，临时语料，禁止读写开发者自己的库。"""
from io import BytesIO
import json
from zipfile import ZipFile

from docx import Document
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
import pytest

from backend.app import config
from backend.app.ai.local import parse
from backend.app.services import documents
from backend.app.services.documents import DocumentError, parse_document
from scripts.import_chunks import install
from scripts.parse_documents import build
from scripts.qa50 import cases


def read(name, data, **kwargs):
    return parse_document(name, data, tenant_id="demo", kb_id="hr", **kwargs)


def pdf(pages, encrypted=False):
    writer = PdfWriter()
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    for text in pages:
        page = writer.add_blank_page(600, 800)
        if not text:
            continue
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 60 720 Td ({text}) Tj ET".encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    if encrypted:
        writer.encrypt("fixture")
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def test_pdf_locations_and_warnings():
    rows, warnings = read("manual.PDF", pdf(["Model AB-345", None, "Section 3"]))
    assert [r.text for r in rows] == ["Model AB-345", "Section 3"]
    assert "第1页" in rows[0].location and "第3页" in rows[1].location
    assert warnings == ["no_text_page_2"]
    with pytest.raises(DocumentError, match="ocr_required"):
        read("scan.pdf", pdf([None]))
    with pytest.raises(DocumentError, match="encrypted_pdf"):
        read("lock.pdf", pdf(["private"], True))


def test_word_paragraph_table_and_provenance():
    doc = Document()
    doc.add_heading("实验室规范", level=1)
    doc.add_paragraph("使用前应清洁台面。")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "型号"
    table.cell(0, 1).text = "EQ-23"
    doc.add_paragraph("第二条 关闭电源。")
    buf = BytesIO()
    doc.save(buf)
    rows, _ = read(r"C:\local\规范.docx", buf.getvalue())
    assert all(r.title == "规范.docx" for r in rows)
    assert "实验室规范" in rows[0].location
    assert "表1第1行" in rows[1].location and rows[1].text == "型号 | EQ-23"
    assert rows[2].location.startswith("第二条")


def test_docx_limits(monkeypatch):
    fake = BytesIO()
    with ZipFile(fake, "w") as z:
        z.writestr("unknown.txt", "not word")
    with pytest.raises(DocumentError, match="invalid_docx"):
        read("bad.docx", fake.getvalue())
    monkeypatch.setattr(documents, "MAX_BYTES", 4)
    with pytest.raises(DocumentError, match="file_too_large"):
        read("large.txt", b"abcde")


@pytest.mark.parametrize("file,raw,error", [
    ("macro.docm", b"abc", "unsupported_type"), ("old.doc", b"abc", "unsupported_type"),
    ("broken.docx", b"abc", "invalid_document"), ("fake.pdf", b"abc", "invalid_pdf"),
    ("raw.txt", b"x\x00y", "invalid_text"), ("empty.md", b"", "empty_file"),
    ("blank.txt", b"\r\n ", "no_text"), ("bad.txt", b"\xff", "unsupported_encoding")])
def test_rejected_files(file, raw, error):
    events = []
    with pytest.raises(DocumentError, match=error):
        read(file, raw, on_status=events.append)
    assert events == ["parsing", "failed"]


def test_markdown_sections_and_encoding():
    data = "# 安全\n注意\u200b设备。\n\n## 维护\n每月\t保养。\n第三条 按时检查。"
    rows, _ = read("指南.md", data.encode("utf-8-sig"))
    assert [r.text for r in rows] == ["注意设备。", "每月 保养。", "第三条 按时检查。"]
    assert [r.location.split(" · ")[0] for r in rows] == ["安全", "维护", "第三条"]
    assert read("old.txt", "设备领用".encode("gb18030"))[0][0].text == "设备领用"


@pytest.mark.parametrize("prefix", range(56, 65))
def test_long_model_boundary_reproducible(prefix):
    text = "甲"*prefix + "AB-27.8-X" + "乙"*100 + "。结束。"
    events = []
    rows, _ = read("model.txt", text.encode(), doc_id="d", limit=64, on_status=events.append)
    assert events == ["parsing", "parsed"]
    assert all(0 < len(r.text) <= 64 and r.doc_id == "d" for r in rows)
    assert "".join(r.text for r in rows) == text
    assert any("AB-27.8-X" in r.text for r in rows)
    assert len({r.chunk_id for r in rows}) == len(rows)
    assert rows == read("model.txt", text.encode(), doc_id="d", limit=64)[0]


def test_parse_to_import_and_citation(client, tmp_path):
    file = tmp_path/"培训.md"
    file.write_text("# 安全培训\n安全培训每年安排两次。", encoding="utf8")
    other = tmp_path/"manual.txt"
    other.write_text("第一条 设备在库房登记。", encoding="utf8")
    out = tmp_path/"batch.json"
    assert build([file, other], out, "demo", "hr") == 2
    assert len(parse(out.read_bytes())) == 2
    assert not config.LOCAL_CORPUS.exists()
    assert install(out, False) == 2
    request = dict(kb_id="hr", question="安全培训每年安排几次？")
    answer = client.post("/api/chat", json=request).json()
    assert answer["status"] == "answered" and "两次" in answer["answer"]
    cite = client.get("/api/citations/" + answer["request_id"] + "/1").json()
    assert cite == json.loads(out.read_text(encoding="utf8"))[0]
    assert client.post("/api/chat", json=dict(request, kb_id="fixture")).json()["status"] == "refused"


def test_export_does_not_overwrite_or_publish_partial(tmp_path):
    a = tmp_path/"one.txt"
    a.write_bytes(b"text")
    b = tmp_path/"bad.bin"
    b.write_bytes(b"bad")
    out = tmp_path/"staged.json"
    for inputs in ([a, b], [a, a]):
        with pytest.raises(DocumentError):
            build(inputs, out, "demo", "hr")
        assert not out.exists()
    with pytest.raises(ValueError):
        build([a], tmp_path/"chunks.json", "demo", "hr")
    out.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        build([a], out, "demo", "hr")
    assert out.read_bytes() == b"existing"


def test_gold_coverage():
    rows = cases()
    assert len(rows) == 50
    assert sum(row["status"] == "answered" for row in rows) == 38
    assert len({r["chunk_id"] for r in rows if r["chunk_id"]}) == 12
    assert {r["status"] for r in rows if r["question"] == "研发岗位试用期工资是多少？"} == {
        "answered", "refused"}
