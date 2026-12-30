"""Join only consecutive overlapping passages in one authorized document."""
import re


def _overlap(left, right):
    for n in range(min(len(left), len(right), 512), 7, -1):
        if left.endswith(right[:n]) and len(right[:n].strip()) >= 8:
            return n
    return 0


def _runs(rows):
    text, spans, previous = "", [], None
    for c in rows:
        number = re.fullmatch(r"片段\s*(\d+)", c.location)
        key = c.tenant_id, c.kb_id, c.doc_id
        index = int(number[1]) if number else None
        adjacent = index is not None and previous == (key, index - 1)
        overlap = _overlap(spans[-1][2].text, c.text) if adjacent else 0
        if spans and not overlap:
            yield text, spans
            text, spans = "", []
        start = len(text) - overlap
        text += c.text[overlap:]
        spans.append((start, len(text), c))
        previous = key, index
    if spans:
        yield text, spans


def sections(rows):
    """Keep original citations, including both sides of a split clause."""
    for text, spans in _runs(rows):
        starts = [0] + [m.start() for m in re.finditer(
            r"(?m)^第[一二三四五六七八九十百零〇\d]+[条章](?=[\s：:])", text) if m.start()]
        for start, end in zip(starts, starts[1:] + [len(text)]):
            body = text[start:end].strip()
            if not body:
                continue
            sources = [c for lo, hi, c in spans if lo < end and hi > start]
            complete = next((c for c in sources if body in c.text), None)
            yield body, [complete] if complete else sources
