"""Read bounded OOXML worksheet data without evaluating formulas or following links."""
from io import BytesIO
import posixpath
import re
from zipfile import ZipFile

from lxml import etree

from .documents import Block, clean, DocumentError, MAX_TEXT


def cell_column(ref):
    result = 0
    for ch in ref:
        result = result * 26 + ord(ch) - 64
    return result


def text_runs(node):
    return clean("".join(t.text or "" for t in node.findall(".//{*}t")).replace("\n", " "))


def read_cell(c, shared):
    if c.find("{*}f") is not None:
        # No recalculation or trust in stale formula caches.
        return ""
    kind = c.get("t", "n")
    value = c.findtext("{*}v", default="")
    if kind == "inlineStr":
        return text_runs(c)
    if kind == "s":
        if not value.isdecimal() or int(value) >= len(shared):
            raise DocumentError("invalid_xlsx")
        return shared[int(value)]
    if kind == "b":
        return "是" if value == "1" else "否"
    if kind not in {"n", "str", "d"}:
        return ""
    return clean(value)


def worksheet(sheet, name, shared, warnings):
    hidden = [(int(col.get("min")), int(col.get("max"))) for col in sheet.findall("./{*}cols/{*}col")
              if col.get("hidden") in ("1", "true")]
    if len(hidden)>512:
        raise DocumentError("xlsx_too_large")
    header = {}
    last = 0
    for row in sheet.iterfind("./{*}sheetData/{*}row"):
        number = int(row.get("r", last+1))
        if not last < number <= 1048576:
            raise DocumentError("invalid_xlsx")
        last = number
        if row.get("hidden") in ("1","true"):
            continue
        values = {}
        index = 0
        for c in row.iterfind("{*}c"):
            ref = c.get("r")
            if ref:
                m = re.fullmatch(r"([A-Z]{1,3})(\d+)", ref)
                if not m or int(m[2]) != number or cell_column(m[1]) <= index:
                    raise DocumentError("invalid_xlsx")
                index = cell_column(m[1])
            else:
                index += 1
            if index>16384 or len(values)>=256:
                raise DocumentError("xlsx_too_large")
            if any(left<=index<=right for left,right in hidden):
                continue
            if c.find("{*}f") is not None and "formula_skipped" not in warnings:
                warnings.append("formula_skipped")
            value = read_cell(c, shared)
            if value:
                values[index] = value
        if not values:
            continue
        if not header and len(values)>1:
            header = values
            continue
        if values == header:
            continue
        text = " | ".join(f"{header.get(col, '列'+str(col))}：{v}" for col,v in values.items())
        yield Block(text, f"第{number}行", name)


def spreadsheet_blocks(data, warnings):
    with ZipFile(BytesIO(data)) as archive:
        names = archive.namelist()
        if len(names)>2000 or sum(i.file_size for i in archive.infolist())>64*1024**2:
            raise DocumentError("xlsx_too_large")
        if len(names)!=len(set(names)) or any(n.lower().endswith("vbaproject.bin") for n in names):
            raise DocumentError("invalid_xlsx")

        def xml(path):
            if path not in names:
                raise DocumentError("invalid_xlsx")
            if archive.getinfo(path).file_size>12*1024**2:
                raise DocumentError("xlsx_too_large")
            node = etree.fromstring(archive.read(path), etree.XMLParser(
                resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False))
            if node.getroottree().docinfo.doctype:
                raise DocumentError("invalid_xlsx")
            return node

        links = {x.get("Id"):x.get("Target","") for x in xml("xl/_rels/workbook.xml.rels")
                 if x.get("TargetMode") != "External" and x.get("Type","").endswith("/worksheet")}
        shared = []
        if "xl/sharedStrings.xml" in names:
            shared = [text_runs(s) for s in xml("xl/sharedStrings.xml").iterfind("{*}si")]
        if sum(map(len, shared))>MAX_TEXT:
            raise DocumentError("xlsx_too_large")
        seen = set()
        for item in xml("xl/workbook.xml").iterfind("./{*}sheets/{*}sheet"):
            if item.get("state","visible") != "visible":
                continue
            rid = next((v for k,v in item.attrib.items() if k.endswith("}id")), "")
            path = posixpath.normpath(posixpath.join("xl",links.get(rid,""))).lstrip("/")
            if not path.startswith("xl/worksheets/") or path in seen:
                raise DocumentError("invalid_xlsx")
            seen.add(path)
            yield from worksheet(xml(path), clean(item.get("name",""))[:80], shared, warnings)
