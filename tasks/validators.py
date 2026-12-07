import codecs
import zipfile
from pathlib import PureWindowsPath

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.text import get_valid_filename

_SUPPORTED_EXTENSIONS = {
    ".csv",
    ".doc",
    ".docx",
    ".gif",
    ".jpeg",
    ".jpg",
    ".mp3",
    ".mp4",
    ".mov",
    ".pdf",
    ".png",
    ".ppt",
    ".pptx",
    ".txt",
    ".wav",
    ".webm",
    ".webp",
    ".xls",
    ".xlsx",
    ".zip",
}
_OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_OOXML_CONTENTS = {
    ".docx": "word/document.xml",
    ".pptx": "ppt/presentation.xml",
    ".xlsx": "xl/workbook.xml",
}


def safe_upload_name(name):
    basename = PureWindowsPath(str(name).replace("/", "\\")).name
    return get_valid_filename(basename)[:255] or "attachment"


def _is_text_file(uploaded_file):
    decoder = codecs.getincrementaldecoder("utf-8-sig")()
    try:
        for chunk in uploaded_file.chunks():
            if b"\x00" in chunk:
                return False
            decoder.decode(chunk)
        decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        return False
    return True


def _is_valid_zip(uploaded_file, required_file=None):
    try:
        with zipfile.ZipFile(uploaded_file) as archive:
            return required_file is None or required_file in archive.namelist()
    except (OSError, zipfile.BadZipFile):
        return False


def validate_task_attachment(uploaded_file):
    extension = PureWindowsPath(str(uploaded_file.name).replace("/", "\\")).suffix.lower()
    if extension not in _SUPPORTED_EXTENSIONS:
        raise ValidationError(
            "Unsupported attachment type. Use a PDF, image, office document, "
            "text file, ZIP archive, or common audio/video file."
        )

    max_size = settings.TASK_ATTACHMENT_MAX_SIZE
    if uploaded_file.size > max_size:
        raise ValidationError(
            f"Attachment must be no larger than {max_size // (1024 * 1024)} MB."
        )

    uploaded_file.seek(0)
    try:
        header = uploaded_file.read(16)
        if extension == ".pdf":
            valid = header.startswith(b"%PDF-")
        elif extension in {".jpg", ".jpeg"}:
            valid = header.startswith(b"\xff\xd8\xff")
        elif extension == ".png":
            valid = header.startswith(b"\x89PNG\r\n\x1a\n")
        elif extension == ".gif":
            valid = header.startswith((b"GIF87a", b"GIF89a"))
        elif extension == ".webp":
            valid = header.startswith(b"RIFF") and header[8:12] == b"WEBP"
        elif extension in {".doc", ".ppt", ".xls"}:
            valid = header.startswith(_OLE_SIGNATURE)
        elif extension in _OOXML_CONTENTS:
            valid = _is_valid_zip(uploaded_file, _OOXML_CONTENTS[extension])
        elif extension == ".zip":
            valid = _is_valid_zip(uploaded_file)
        elif extension in {".csv", ".txt"}:
            uploaded_file.seek(0)
            valid = _is_text_file(uploaded_file)
        elif extension in {".mp4", ".mov"}:
            valid = len(header) >= 8 and header[4:8] == b"ftyp"
        elif extension == ".webm":
            valid = header.startswith(b"\x1a\x45\xdf\xa3")
        elif extension == ".mp3":
            valid = header.startswith(b"ID3") or (
                len(header) >= 2 and header[0] == 0xFF and header[1] & 0xE0 == 0xE0
            )
        else:
            valid = header.startswith(b"RIFF") and header[8:12] == b"WAVE"
    finally:
        uploaded_file.seek(0)

    if not valid:
        raise ValidationError(
            "The attachment content does not match its file extension."
        )
