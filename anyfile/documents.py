"""轻量文档预览：用标准库读取 DOCX / XLSX / PPTX 的文字内容。"""

from __future__ import annotations

import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

MAX_TEXT = 2 * 1024 * 1024
TEXT_CHUNK_DEFAULT = 128 * 1024
TEXT_CHUNK_MAX = 512 * 1024
TEXT_LINE_EXTENSION = 1024 * 1024
TEXT_ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "big5", "latin-1")
MAX_ROWS = 2000
MAX_COLUMNS = 60
MAX_ZIP_ENTRY = 16 * 1024 * 1024
MAX_ZIP_TOTAL = 48 * 1024 * 1024

TEXT_EXTENSIONS = {
    "txt", "md", "markdown", "log", "json", "js", "mjs", "ts", "tsx",
    "css", "scss", "html", "htm", "xml", "yaml", "yml", "ini", "toml",
    "csv", "tsv", "py", "java", "c", "h", "cpp", "hpp", "cs", "rs",
    "go", "sh", "bat", "cmd", "ps1", "sql", "conf", "cfg", "properties",
    "srt", "ass", "vtt",
}
OFFICE_EXTENSIONS = {"docx", "xlsx", "pptx"}
DOCUMENT_EXTENSIONS = TEXT_EXTENSIONS | OFFICE_EXTENSIONS

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"


def _clip(text: str) -> tuple[str, bool]:
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    if len(text) > MAX_TEXT:
        return text[:MAX_TEXT], True
    return text, False


def _safe_read(archive: zipfile.ZipFile, name: str, budget: list[int]) -> bytes:
    info = archive.getinfo(name)
    if info.file_size > MAX_ZIP_ENTRY or info.file_size > budget[0]:
        raise ValueError("文档内容过大，已停止解析")
    budget[0] -= info.file_size
    return archive.read(name)


def _decode_text(raw: bytes) -> str:
    for encoding in TEXT_ENCODINGS:
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _detect_text_encoding(raw: bytes) -> str:
    for encoding in TEXT_ENCODINGS:
        try:
            raw.decode(encoding)
            return encoding
        except UnicodeDecodeError:
            continue
    return "utf-8"


def text_format(extension: str) -> str:
    return {
        "md": "markdown",
        "markdown": "markdown",
        "csv": "csv",
        "tsv": "csv",
        "json": "code",
    }.get(extension.lower().lstrip("."), "text")


def read_text_chunk(
    path: Path,
    offset: int = 0,
    limit: int = TEXT_CHUNK_DEFAULT,
    encoding: str | None = None,
) -> dict:
    """读取文本文件的一段，按行边界结束，避免把超大文件一次读进内存。"""
    size = path.stat().st_size
    offset = max(0, min(int(offset or 0), size))
    limit = max(4096, min(int(limit or TEXT_CHUNK_DEFAULT), TEXT_CHUNK_MAX))
    with path.open("rb") as handle:
        handle.seek(offset)
        raw = handle.read(limit)
        if offset + len(raw) < size:
            extra = bytearray()
            while len(extra) < TEXT_LINE_EXTENSION:
                more = handle.read(4096)
                if not more:
                    break
                extra.extend(more)
                if b"\n" in more:
                    break
            raw += bytes(extra)
            newline = raw.rfind(b"\n")
            if newline >= 0:
                raw = raw[: newline + 1]
    if offset == 0:
        if b"\x00" in raw[:4096]:
            raise ValueError("文件包含二进制内容，不能按文本预览")
        chosen = _detect_text_encoding(raw)
    elif encoding in TEXT_ENCODINGS:
        chosen = encoding
    else:
        chosen = _detect_text_encoding(raw)
    try:
        text = raw.decode(chosen)
    except UnicodeDecodeError:
        text = raw.decode(chosen, errors="replace")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    next_offset = offset + len(raw)
    return {
        "text": text,
        "truncated": False,
        "offset": offset,
        "next_offset": next_offset,
        "eof": next_offset >= size,
        "has_more": next_offset < size,
        "size": size,
        "encoding": chosen,
        "format": text_format(path.suffix),
        "meta": {"bytes": size},
    }


def _read_text(path: Path) -> dict:
    size = path.stat().st_size
    with path.open("rb") as handle:
        raw = handle.read(MAX_TEXT)
    if b"\x00" in raw[:4096]:
        raise ValueError("文件包含二进制内容，不能按文本预览")
    text, clipped = _clip(_decode_text(raw))
    return {"text": text, "truncated": clipped or size > MAX_TEXT, "meta": {"bytes": size}}


def _docx(path: Path) -> dict:
    with zipfile.ZipFile(path) as archive:
        budget = [MAX_ZIP_TOTAL]
        root = ET.fromstring(_safe_read(archive, "word/document.xml", budget))
    paragraphs = []
    for paragraph in root.iter(f"{{{_W}}}p"):
        value = "".join(node.text or "" for node in paragraph.iter(f"{{{_W}}}t"))
        if value.strip():
            paragraphs.append(value)
    text, clipped = _clip("\n\n".join(paragraphs))
    return {"text": text, "truncated": clipped, "meta": {"paragraphs": len(paragraphs)}}


def _pptx(path: Path) -> dict:
    with zipfile.ZipFile(path) as archive:
        budget = [MAX_ZIP_TOTAL]
        names = [
            name
            for name in archive.namelist()
            if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)
        ]
        names.sort(key=lambda name: int(re.search(r"(\d+)", name).group(1)))
        blocks = []
        for index, name in enumerate(names, 1):
            root = ET.fromstring(_safe_read(archive, name, budget))
            values = [node.text or "" for node in root.iter(f"{{{_A}}}t")]
            body = "\n".join(value for value in values if value.strip())
            if body:
                blocks.append(f"## 第 {index} 页\n{body}")
    text, clipped = _clip("\n\n".join(blocks))
    return {"text": text, "truncated": clipped, "meta": {"slides": len(names)}}


def _xlsx(path: Path) -> dict:
    with zipfile.ZipFile(path) as archive:
        budget = [MAX_ZIP_TOTAL]
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ET.fromstring(_safe_read(archive, "xl/sharedStrings.xml", budget))
            for item in root.iter(f"{{{_S}}}si"):
                shared.append("".join(node.text or "" for node in item.iter(f"{{{_S}}}t")))

        sheet_names = []
        rel_targets = {}
        if "xl/workbook.xml" in archive.namelist():
            workbook = ET.fromstring(_safe_read(archive, "xl/workbook.xml", budget))
            if "xl/_rels/workbook.xml.rels" in archive.namelist():
                rels = ET.fromstring(_safe_read(archive, "xl/_rels/workbook.xml.rels", budget))
                for rel in rels.iter(f"{{{_PKG}}}Relationship"):
                    rel_targets[rel.get("Id", "")] = rel.get("Target", "")
            for sheet in workbook.iter(f"{{{_S}}}sheet"):
                sheet_names.append(
                    (sheet.get("name", ""), rel_targets.get(sheet.get(f"{{{_R}}}id", ""), ""))
                )

        sheets = []
        truncated = False
        for sheet_name, target in sheet_names:
            target = target.lstrip("/")
            if not target.startswith("xl/"):
                target = "xl/" + target
            if target not in archive.namelist():
                continue
            root = ET.fromstring(_safe_read(archive, target, budget))
            rows = []
            for row in root.iter(f"{{{_S}}}row"):
                values = {}
                for cell in row.iter(f"{{{_S}}}c"):
                    reference = cell.get("r", "A1")
                    letters = re.match(r"([A-Z]+)", reference)
                    column = 0
                    for char in letters.group(1) if letters else "A":
                        column = column * 26 + (ord(char) - 64)
                    column -= 1
                    if column >= MAX_COLUMNS:
                        continue
                    kind = cell.get("t")
                    value_node = cell.find(f"{{{_S}}}v")
                    if kind == "s" and value_node is not None:
                        try:
                            value = shared[int(value_node.text or "0")]
                        except (ValueError, IndexError):
                            value = ""
                    elif kind == "inlineStr":
                        value = "".join(node.text or "" for node in cell.iter(f"{{{_S}}}t"))
                    else:
                        value = value_node.text if value_node is not None else ""
                    values[column] = str(value or "")
                if values:
                    width = max(values) + 1
                    rows.append("\t".join(values.get(index, "") for index in range(width)))
                if len(rows) >= MAX_ROWS:
                    truncated = True
                    break
            if rows:
                sheets.append(f"## {sheet_name or 'Sheet'}\n" + "\n".join(rows))
        text, clipped = _clip("\n\n".join(sheets))
    return {
        "text": text,
        "truncated": clipped or truncated,
        "meta": {"sheets": len(sheets)},
    }


def extract_document(path: Path, extension: str) -> dict:
    extension = extension.lower().lstrip(".")
    if extension in TEXT_EXTENSIONS:
        result = _read_text(path)
        result["format"] = {
            "md": "markdown",
            "markdown": "markdown",
            "csv": "csv",
            "tsv": "csv",
            "json": "code",
        }.get(extension, "text")
        return result
    if extension == "docx":
        result = _docx(path)
    elif extension == "pptx":
        result = _pptx(path)
    elif extension == "xlsx":
        result = _xlsx(path)
    else:
        raise ValueError("暂不支持预览这种文档格式")
    result["format"] = extension
    return result
