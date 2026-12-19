"""Checks for material files: allowed type, size, and content that matches the extension.

Used for browser uploads and for imports, so no file reaches storage unchecked.
"""

import zipfile
from typing import Protocol

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from .models import MATERIAL_EXTENSIONS

MATERIAL_MAX_BYTES = 20 * 1024 * 1024

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
# The part every genuine Word or PowerPoint file has inside its zip container.
OFFICE_PARTS = {"docx": "word/document.xml", "pptx": "ppt/presentation.xml"}
OFFICE_INDEX = "[Content_Types].xml"


class UploadLike(Protocol):
    name: str | None
    size: int | None

    def seek(self, offset: int, whence: int = 0, /) -> object: ...
    def read(self, size: int = -1, /) -> bytes: ...


def _refuse() -> ValidationError:
    return ValidationError(
        _("This file is not allowed. Use a PDF, PPTX, DOCX, PNG or JPG file up to 20 MB."),
        code="invalid_file",
    )


def validate_material_file(file: UploadLike) -> str:
    """Return the file's extension if its name, size and content are all acceptable.

    Raises ValidationError otherwise. The file is left positioned at its start."""
    name = file.name or ""
    extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if extension not in MATERIAL_EXTENSIONS:
        raise _refuse()
    if not file.size or file.size > MATERIAL_MAX_BYTES:
        raise _refuse()

    file.seek(0)
    head = file.read(8)
    file.seek(0)
    if extension == "pdf":
        ok = head.startswith(b"%PDF-")
    elif extension == "png":
        ok = head.startswith(PNG_SIGNATURE)
    elif extension == "jpg":
        ok = head.startswith(b"\xff\xd8\xff")
    else:
        other = OFFICE_PARTS["pptx" if extension == "docx" else "docx"]
        ok = _is_office_file(file, OFFICE_PARTS[extension], not_allowed=other)
    file.seek(0)
    if not ok:
        raise _refuse()
    return extension


def _is_office_file(file: UploadLike, required_part: str, not_allowed: str) -> bool:
    """True for a zip that has the Office index and `required_part` but not the other format's
    main part. Only the zip's index is read; nothing is unpacked."""
    try:
        with zipfile.ZipFile(file) as archive:  # type: ignore[arg-type]  # file-like object
            names = set(archive.namelist())
            return {OFFICE_INDEX, required_part} <= names and not_allowed not in names
    except (zipfile.BadZipFile, OSError):
        return False
