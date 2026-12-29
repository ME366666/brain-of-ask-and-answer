"""E 的同步解析服务。调用方负责授权、隔离工作进程和索引提交。"""
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import unicodedata
from zipfile import ZipFile

from ..schemas import Chunk

MAX_BYTES = 20 * 1024 * 1024
MAX_TEXT = 2_000_000
MAX_CHUNKS = 10_000
MAX_PAGES = 500
FORMATS = {".xlsx", ".pdf", ".docx", ".md", ".markdown", ".txt"}
ARTICLE = re.compile(r"^第[零〇一二三四五六七八九十百千万两0-9]+[章节条]")
HEADING = re.compile(r"^#{1,6}\s+(.+)$")
PRODUCT = re.compile(r"[A-Za-z0-9]+(?:[-._/][A-Za-z0-9]+)*")


class DocumentError(ValueError):
    """稳定的错误码，可直接写入任务状态。"""


@dataclass(frozen=True)
class Block:
    text: str
    location: str
    section: str = ""


def clean(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = re.sub(r"[\x00-\x08\x0b-\x1f\u200b\ufeff]", "", text)
    return re.sub(r"[ \t\u3000\xa0]+", " ", text).strip()


def word_blocks(data: bytes) -> Iterator[Block]:
    from docx import Document
    from docx.table import Table

    with ZipFile(BytesIO(data)) as z:
        if len(z.infolist()) > 2000 or sum(i.file_size for i in z.infolist()) > 80 * 1024**2:
            raise DocumentError("docx_too_large")
        if "word/document.xml" not in z.namelist():
            raise DocumentError("invalid_docx")
    doc = Document(BytesIO(data))
    section = ""
    paragraph = table = 0
    caption = ""
    for obj in doc.iter_inner_content():
        if isinstance(obj, Table):
            table += 1
            header = []
            for row_no, row in enumerate(obj.rows, 1):
                cells = [clean(cell.text.replace("\n", " ")) for cell in row.cells]
                if not any(cells):
                    continue
                if row_no == 1 and len(obj.rows)>1 and all(cells) and all(len(x)<=24 for x in cells):
                    header = cells
                    continue
                text = " | ".join(cells)
                if header and len(header)==len(cells):
                    text = caption + " | ".join(f"{k}：{v}" for k,v in zip(header,cells) if v)
                yield Block(text, f"表{table}第{row_no}行", section)
            caption = ""
        else:
            paragraph += 1
            text = clean(obj.text.replace("\n", " "))
            if not text:
                continue
            style = obj.style.name if obj.style else ""
            if style.startswith(("Heading", "标题")):
                section = text[:96]
                continue
            caption = text if text.endswith(("：",":")) and len(text)<=80 else ""
            marker = ARTICLE.match(text)
            if marker:
                section = marker[0]
            yield Block(text, f"第{paragraph}段", section)


def line_blocks(text: str, page: int | None = None, markdown: bool = False) -> Iterator[Block]:
    parts = []
    section = ""
    start = 1

    def block():
        place = f"第{page}页 " if page else ""
        return Block("\n".join(parts), f"{place}第{start}行", section)

    for number, raw in enumerate(text.splitlines(), 1):
        line = clean(raw)
        heading = HEADING.match(line) if markdown else None
        marker = ARTICLE.match(line)
        if (not line or heading or marker) and parts:
            yield block()
            parts = []
        if heading:
            section = heading[1][:96]
            continue
        if marker:
            section = marker[0]
        if line:
            if not parts:
                start = number
            parts.append(line)
    if parts:
        yield block()


def blocks(ext: str, data: bytes, warnings: list[str]) -> Iterator[Block]:
    if ext == ".xlsx":
        from .spreadsheets import spreadsheet_blocks
        yield from spreadsheet_blocks(data, warnings)
    elif ext == ".docx":
        yield from word_blocks(data)
    elif ext == ".pdf":
        from pypdf import PdfReader

        if not data.startswith(b"%PDF-"):
            raise DocumentError("invalid_pdf")
        pdf = PdfReader(BytesIO(data))
        if pdf.is_encrypted:
            raise DocumentError("encrypted_pdf")
        if len(pdf.pages) > MAX_PAGES:
            raise DocumentError("too_many_pages")
        section = ""
        pending = None
        for number, page in enumerate(pdf.pages, 1):
            text = page.extract_text() or ""
            if not text.strip():
                warnings.append(f"no_text_page_{number}")
            for index, block in enumerate(line_blocks(text, page=number)):
                # Carry the condition and its exclusions together across a page break.
                section = block.section or section
                body = re.sub(r"(?<=[\u3400-\u9fff])\n(?=[\u3400-\u9fff])", "", block.text)
                if (index == 0 and pending and section and not block.section
                        and pending.section == section and len(pending.text)+len(body)<420):
                    pending = Block(pending.text + "\n" + body,
                                    f"{pending.location} 至第{number}页", section)
                    continue
                if pending:
                    yield pending
                pending = Block(body, block.location, section)
        if pending:
            yield pending
    else:
        if b"\0" in data:
            raise DocumentError("invalid_text")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                text = data.decode("gb18030")
            except UnicodeDecodeError as exc:
                raise DocumentError("unsupported_encoding") from exc
        yield from line_blocks(text, markdown=ext in {".md", ".markdown"})


def split(text: str, limit: int) -> Iterator[str]:
    """优先沿句末切分，避免截断型号和小数。超长单个标识符走硬上限。"""
    while len(text) > limit:
        cut = max(text.rfind(mark, limit // 2, limit) for mark in "。！？；\n")
        if cut >= 0:
            cut += 1
        else:
            cut = limit
            token = next((m for m in PRODUCT.finditer(text, 0, 2 * limit + 1)
                          if 0 < m.start() < limit < m.end()), None)
            if token:
                cut = token.start()
        yield text[:cut].strip()
        text = text[cut:].lstrip()
    if text:
        yield text


def parse_document(filename: str, data: bytes, *, tenant_id: str, kb_id: str,
                   doc_id: str | None = None, limit: int = 420,
                   on_status: Callable[[str], None] | None = None) -> tuple[list[Chunk], list[str]]:
    """保持输入顺序。成功返回全部片段与警告，失败不返回残片。"""
    notify = on_status or (lambda _: None)
    notify("parsing")
    try:
        name = Path(filename.replace("\\", "/")).name
        ext = Path(name).suffix.lower()
        if ext not in FORMATS:
            raise DocumentError("unsupported_type")
        if not data or len(data) > MAX_BYTES:
            raise DocumentError("empty_file" if not data else "file_too_large")
        if not 64 <= limit <= 5000:
            raise DocumentError("invalid_chunk_limit")
        if not name or name != clean(name) or len(name) > 256:
            raise DocumentError("invalid_filename")
        document = doc_id or sha256(name.encode() + b"\0" + data).hexdigest()[:32]
        warnings, result = [], []
        total = 0
        for block in blocks(ext, data, warnings):
            # Mask literal passwords before constructing searchable content, logs or citations.
            safe = re.sub(r"((?:默认|初始|登录)密码[为是：:\s]*)([A-Za-z0-9@#$_!%&.*/+-]{4,})",
                          r"\1[已隐藏]", block.text)
            block = Block(safe, block.location, block.section)
            total += len(block.text)
            if total > MAX_TEXT:
                raise DocumentError("too_much_text")
            for i, text in enumerate(split(block.text, limit), 1):
                if len(result) >= MAX_CHUNKS:
                    raise DocumentError("too_many_chunks")
                position = " · ".join(filter(None, [block.section, block.location,
                                      f"片段{i}" if len(block.text) > limit else ""]))
                key = f"{document}\0{position}\0{text}"
                result.append(Chunk(tenant_id=tenant_id, kb_id=kb_id, doc_id=document,
                                    chunk_id=sha256(key.encode()).hexdigest()[:32],
                                    title=name, location=position, text=text))
        if not result:
            raise DocumentError("ocr_required" if warnings else "no_text")
    except DocumentError:
        notify("failed")
        raise
    except Exception as exc:
        notify("failed")
        raise DocumentError("invalid_document") from exc
    notify("parsed")
    return result, warnings
