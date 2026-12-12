"""轻量文档预览：用标准库读取 DOCX / XLSX / PPTX 的文字内容。"""

from __future__ import annotations

import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

MAX_TEXT = 2 * 1024 * 1024
MAX_ROWS = 2000
MAX_COLUMNS = 60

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


def _decode_text(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "big5", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _read_text(path: Path) -> dict:
    size = path.stat().st_size
    with path.open("rb") as handle:
        raw = handle.read(MAX_TEXT)
    text, clipped = _clip(_decode_text(raw))
    return {"text": text, "truncated": clipped or size > MAX_TEXT, "meta": {"bytes": size}}


def _docx(path: Path) -> dict:
    with zipfile.ZipFile(path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    paragraphs = []
    for paragraph in root.iter(f"{{{_W}}}p"):
        value = "".join(node.text or "" for node in paragraph.iter(f"{{{_W}}}t"))
        if value.strip():
            paragraphs.append(value)
    text, clipped = _clip("\n\n".join(paragraphs))
    return {"text": text, "truncated": clipped, "meta": {"paragraphs": len(paragraphs)}}


def _pptx(path: Path) -> dict:
    with zipfile.ZipFile(path) as archive:
        names = [
            name
            for name in archive.namelist()
            if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)
        ]
        names.sort(key=lambda name: int(re.search(r"(\d+)", name).group(1)))
        blocks = []
        for index, name in enumerate(names, 1):
            root = ET.fromstring(archive.read(name))
            values = [node.text or "" for node in root.iter(f"{{{_A}}}t")]
            body = "\n".join(value for value in values if value.strip())
            if body:
                blocks.append(f"## 第 {index} 页\n{body}")
    text, clipped = _clip("\n\n".join(blocks))
    return {"text": text, "truncated": clipped, "meta": {"slides": len(names)}}


def _xlsx(path: Path) -> dict:
    with zipfile.ZipFile(path) as archive:
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            for item in root.iter(f"{{{_S}}}si"):
                shared.append("".join(node.text or "" for node in item.iter(f"{{{_S}}}t")))

        sheet_names = []
        rel_targets = {}
        if "xl/workbook.xml" in archive.namelist():
            workbook = ET.fromstring(archive.read("xl/workbook.xml"))
            if "xl/_rels/workbook.xml.rels" in archive.namelist():
                rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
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
            root = ET.fromstring(archive.read(target))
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
