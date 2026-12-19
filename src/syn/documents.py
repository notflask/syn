"""Limited and process-isolated text extraction. Drive originals are read-only."""
import base64
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

FOLDER = "application/vnd.google-apps.folder"
EXPORT = {
    "application/vnd.google-apps.document": ("text/plain", ".txt"),
    "application/vnd.google-apps.spreadsheet": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx"),
    "application/vnd.google-apps.presentation": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", ".pptx"),
}
TEXT = {".md", ".txt", ".csv", ".tsv", ".json", ".log", ".markdown"}
MAX_UNPACKED = 32 * 1024**2
MAX_ENTRIES = 3000
MAX_ZIP_RATIO = 100
MAX_TEXT = 2 * 1024**2


def extension(meta):
    mime = meta.get("mimeType", "")
    if mime in EXPORT:
        return EXPORT[mime][1]
    if mime.startswith("application/vnd.google-apps."):
        return ""
    if mime == "application/pdf":
        return ".pdf"
    suffix = Path(meta.get("name", "")).suffix.lower()
    if suffix in TEXT | {".docx", ".xlsx", ".pptx", ".pdf"}:
        return suffix
    return ".txt" if mime.startswith("text/") else ""


def _validate_zip(stream):
    with ZipFile(stream) as archive:
        infos = archive.infolist()
        if len(infos) > MAX_ENTRIES:
            raise ValueError("Office-Limit")
        total_unpacked = 0
        total_compressed = 0
        for info in infos:
            if ".." in Path(info.filename).parts or info.filename.startswith(("/", "\\")):
                raise ValueError("Ungültiger Archivpfad")
            total_unpacked += info.file_size
            total_compressed += max(info.compress_size, 1)
            if total_unpacked > MAX_UNPACKED:
                raise ValueError("Office-Limit")
        if total_unpacked > 1024**2 and (total_unpacked / max(total_compressed, 1)) > MAX_ZIP_RATIO:
            raise ValueError("Kompressionslimit überschritten")


def sections(meta, data):
    suffix = extension(meta)
    if suffix in TEXT:
        yield data.decode("utf-8-sig")
        return
    stream = BytesIO(data)
    if suffix == ".pdf":
        from pypdf import PdfReader
        pdf = PdfReader(stream)
        if pdf.is_encrypted or len(pdf.pages) > 500:
            raise ValueError("PDF-Limit")
        for index, page in enumerate(pdf.pages, 1):
            text = page.extract_text() or ""
            if text.strip():
                yield f"Seite {index}\n{text}"
        return
    if suffix not in (".docx", ".xlsx", ".pptx"):
        return
    _validate_zip(stream)
    stream.seek(0)
    if suffix == ".docx":
        from docx import Document
        document = Document(stream)
        for paragraph in document.paragraphs:
            yield paragraph.text
        for table in document.tables:
            for row in table.rows:
                yield "\t".join(cell.text for cell in row.cells)
    elif suffix == ".xlsx":
        from openpyxl import load_workbook
        book = load_workbook(stream, read_only=True, data_only=True, keep_links=False)
        try:
            for sheet in book:
                if sheet.sheet_state != "visible":
                    continue
                if (sheet.max_row or 0) * (sheet.max_column or 0) > 1000000:
                    raise ValueError("Tabellenlimit")
                yield sheet.title
                for row in sheet.values:
                    yield "\t".join(str(v) if v is not None else "" for v in row)
        finally:
            book.close()
    elif suffix == ".pptx":
        from pptx import Presentation
        for index, slide in enumerate(Presentation(stream).slides, 1):
            yield f"Folie {index}"
            for shape in slide.shapes:
                if shape.has_text_frame:
                    yield shape.text


def extract(meta, data):
    parts = []
    size = 0
    for part in sections(meta, data):
        size += len(part) + 1
        if size > MAX_TEXT:
            raise ValueError("Textlimit")
        parts.append(part)
    return "\n".join(parts).replace("\x00", " ").strip()


def extract_isolated(meta, data, timeout=20, max_mem_mb=384):
    """Run untrusted document parsing in a stripped-environment bounded child process."""
    suffix = extension(meta)
    if suffix in TEXT:
        # Plain UTF-8 decoding has no complex binary parser surface.
        return extract(meta, data)
    payload = json.dumps({
        "meta": {"name": meta.get("name", ""), "mimeType": meta.get("mimeType", "")},
        "data": base64.b64encode(data).decode("ascii"),
        "max_mem_mb": int(max_mem_mb),
    }).encode("utf-8")
    env = {"PYTHONNOUSERSITE": "1"}
    for key in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PYTHONPATH"):
        if key in os.environ:
            env[key] = os.environ[key]
    src_root = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = src_root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    proc = subprocess.run(
        [sys.executable, "-m", "syn.documents"],
        input=payload,
        capture_output=True,
        timeout=timeout,
        env=env,
        check=False,
    )
    if proc.returncode != 0:
        raise ValueError("Isolierter Parser abgebrochen")
    if len(proc.stdout) > MAX_TEXT * 2:
        raise ValueError("Textlimit")
    return proc.stdout.decode("utf-8", errors="strict")


def descendants(drive, root, archive):
    pending, visited = [root], {archive}
    while pending:
        parent = pending.pop()
        if parent in visited:
            continue
        visited.add(parent)
        for meta in drive.files(f"trashed=false and '{parent}' in parents"):
            if meta["mimeType"] == FOLDER:
                pending.append(meta["id"])
            elif extension(meta):
                yield meta


def inside(drive, meta, root, archive):
    seen = set()
    while not meta.get("trashed") and meta["id"] not in seen:
        seen.add(meta["id"])
        parents = meta.get("parents", [])
        if len(parents) != 1 or parents[0] == archive:
            return False
        if parents[0] == root:
            return True
        meta = drive.metadata(parents[0])
    return False


def _isolated_main():
    raw = sys.stdin.buffer.read()
    job = json.loads(raw.decode("utf-8"))
    try:
        import resource
        mem_bytes = int(job.get("max_mem_mb", 384)) * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
        resource.setrlimit(resource.RLIMIT_CPU, (20, 20))
    except (ImportError, ValueError, OSError):
        pass
    text = extract(job["meta"], base64.b64decode(job["data"]))
    sys.stdout.buffer.write(text.encode("utf-8"))


if __name__ == "__main__":
    _isolated_main()
