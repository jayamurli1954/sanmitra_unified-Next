"""Hardened XLSX pre-flight security checks (CD-02 / C-04)."""

from __future__ import annotations

import io
import posixpath
import re
import zipfile
from dataclasses import dataclass

from defusedxml import ElementTree as DefusedET
from defusedxml.common import DefusedXmlException

# Approved CD-02 limits.
MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MiB
MAX_EXPANDED_BYTES = 25 * 1024 * 1024  # 25 MiB
MAX_ZIP_ENTRIES = 100
MAX_COMPRESSION_RATIO = 100.0
MAX_SHEETS = 10
MAX_ROWS_PER_SHEET = 5000
MAX_COLS_PER_SHEET = 50
MAX_CELL_LENGTH = 500
MAX_AGGREGATE_CELLS = 250_000
PARSE_TIMEOUT_SECONDS = 10.0

_ZIP_MAGIC = b"PK\x03\x04"
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

_FORBIDDEN_PATH_RE = re.compile(
    r"(^|/)("
    r"vbaProject\.bin|"
    r"externalLinks/|"
    r"embeddings/|"
    r"activeX/|"
    r"customXml/|"
    r"ctrlProps/"
    r")",
    re.IGNORECASE,
)

_FORBIDDEN_CONTENT_TYPES = (
    "vbaproject",
    "macroenabled",
    "oleobject",
    "activex",
    "externallink",
)

_XML_CHUNK_BYTES = 65_536


@dataclass(frozen=True)
class WorkbookSecurityError(Exception):
    code: str
    message: str

    def __str__(self) -> str:
        return self.message


def sanitize_filename(raw_name: str | None) -> str:
    if not raw_name:
        return "upload.xlsx"
    # Strip directory separators & control characters.
    base = raw_name.replace("\\", "/").split("/")[-1]
    base = re.sub(r"[\x00-\x1f\x7f]+", "", base).strip()
    if not base:
        return "upload.xlsx"
    return base[:255]


def _validate_member_path(name: str) -> None:
    if not name or "\\" in name or name.startswith("/") or "\x00" in name:
        raise WorkbookSecurityError("UNSAFE_ARCHIVE_PATH", "Workbook archive contains an unsafe member path.")
    if re.match(r"^[A-Za-z]:", name):
        raise WorkbookSecurityError("UNSAFE_ARCHIVE_PATH", "Workbook archive contains a drive-qualified path.")
    normalized = posixpath.normpath(name)
    if normalized.startswith("..") or "/../" in f"/{normalized}/":
        raise WorkbookSecurityError("UNSAFE_ARCHIVE_PATH", "Workbook archive contains path traversal segments.")
    if _FORBIDDEN_PATH_RE.search(normalized):
        raise WorkbookSecurityError(
            "UNSUPPORTED_WORKBOOK_CONTENT",
            "Workbook contains unsupported macros, external links, embedded objects, or ActiveX controls.",
        )


def _stream_read_bounded(zf: zipfile.ZipFile, info: zipfile.ZipInfo, remaining: int) -> bytes:
    """Read member bytes while enforcing actual decompressed byte limit (never trusting ZIP headers)."""
    chunks: list[bytes] = []
    total = 0
    with zf.open(info, "r") as handle:
        while True:
            chunk = handle.read(_XML_CHUNK_BYTES)
            if not chunk:
                break
            total += len(chunk)
            if total > remaining:
                raise WorkbookSecurityError(
                    "EXPANDED_SIZE_LIMIT_EXCEEDED",
                    "Decompressed workbook exceeds the 25 MiB safety limit.",
                )
            chunks.append(chunk)
    return b"".join(chunks)


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def validate_xlsx_bytes(content: bytes, filename: str | None = None) -> None:
    """Run all pre-flight binary, ZIP, XML, relationship, and formula checks before openpyxl load."""
    if not content:
        raise WorkbookSecurityError("EMPTY_FILE", "Uploaded file is empty.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise WorkbookSecurityError("UPLOAD_SIZE_LIMIT_EXCEEDED", "Uploaded workbook exceeds the 5 MiB limit.")

    if filename:
        lower = sanitize_filename(filename).lower()
        if not lower.endswith(".xlsx"):
            raise WorkbookSecurityError("UNSUPPORTED_FILE_FORMAT", "Only .xlsx workbooks are accepted.")

    if content.startswith(_OLE_MAGIC):
        raise WorkbookSecurityError(
            "UNSUPPORTED_ENCRYPTED_OR_LEGACY_FORMAT",
            "Encrypted or legacy binary Excel files are not supported. Upload an unencrypted .xlsx file.",
        )
    if not content.startswith(_ZIP_MAGIC):
        raise WorkbookSecurityError("INVALID_FILE_SIGNATURE", "File signature does not match a valid .xlsx workbook.")

    try:
        zf = zipfile.ZipFile(io.BytesIO(content), "r")
    except (zipfile.BadZipFile, zipfile.LargeZipFile, ValueError) as exc:
        raise WorkbookSecurityError("MALFORMED_ARCHIVE", "File is not a valid ZIP-based .xlsx workbook.") from exc

    try:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise WorkbookSecurityError("ZIP_ENTRY_LIMIT_EXCEEDED", "Workbook archive exceeds 100 entries.")

        seen_names: set[str] = set()
        total_expanded = 0
        has_content_types = False
        has_workbook_xml = False

        for info in infos:
            _validate_member_path(info.filename)
            if info.filename in seen_names:
                raise WorkbookSecurityError("DUPLICATE_ARCHIVE_MEMBER", "Workbook archive contains duplicate entries.")
            seen_names.add(info.filename)

            if info.flag_bits & 0x1:
                raise WorkbookSecurityError("ENCRYPTED_WORKBOOK", "Encrypted .xlsx workbooks are not supported.")

            if info.compress_size > 0 and (info.file_size / info.compress_size) > MAX_COMPRESSION_RATIO:
                raise WorkbookSecurityError("ZIP_BOMB_DETECTED", "Workbook compression ratio exceeds safety limits.")

            lower_name = info.filename.lower()
            if lower_name == "[content_types].xml":
                has_content_types = True
            elif lower_name == "xl/workbook.xml":
                has_workbook_xml = True

            remaining = MAX_EXPANDED_BYTES - total_expanded
            raw = _stream_read_bounded(zf, info, remaining)
            total_expanded += len(raw)

            if info.compress_size > 0 and (len(raw) / info.compress_size) > MAX_COMPRESSION_RATIO:
                raise WorkbookSecurityError("ZIP_BOMB_DETECTED", "Actual decompressed ratio exceeds safety limits.")

            if lower_name.endswith(".xml") or lower_name.endswith(".rels"):
                try:
                    root = DefusedET.fromstring(raw, forbid_dtd=True, forbid_entities=True, forbid_external=True)
                except (DefusedXmlException, Exception) as exc:
                    raise WorkbookSecurityError("UNSAFE_OR_MALFORMED_XML", "Workbook XML failed safety validation.") from exc

                if lower_name == "[content_types].xml":
                    raw_lower = raw.decode("utf-8", errors="ignore").lower()
                    for marker in _FORBIDDEN_CONTENT_TYPES:
                        if marker in raw_lower:
                            raise WorkbookSecurityError(
                                "UNSUPPORTED_WORKBOOK_CONTENT",
                                "Workbook declares unsupported macro, OLE, ActiveX, or external-link content.",
                            )

                if lower_name.endswith(".rels"):
                    for elem in root.iter():
                        if _local_tag(elem.tag) == "Relationship":
                            target_mode = (elem.attrib.get("TargetMode") or "").strip().lower()
                            target = (elem.attrib.get("Target") or "").strip()
                            if target_mode == "external" or re.match(r"^(https?|ftp|file|mailto):", target, re.I):
                                raise WorkbookSecurityError(
                                    "EXTERNAL_LINK_DETECTED",
                                    "Workbook contains external relationships/links, which are not permitted.",
                                )

                # Reject ALL formulas, including formulas with cached values (CD-02).
                if lower_name.startswith("xl/worksheets/") and lower_name.endswith(".xml"):
                    for elem in root.iter():
                        if _local_tag(elem.tag) == "f":
                            raise WorkbookSecurityError(
                                "FORMULAS_NOT_ALLOWED",
                                "Workbook contains formulas. Please upload a values-only .xlsx workbook.",
                            )

        if not has_content_types or not has_workbook_xml:
            raise WorkbookSecurityError("INVALID_XLSX_STRUCTURE", "Workbook is missing required OOXML structure.")
    finally:
        zf.close()
