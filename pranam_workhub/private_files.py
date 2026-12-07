import mimetypes
import os

from django.http import FileResponse, Http404


INLINE_IMAGE_TYPES = {
    "image/bmp",
    "image/gif",
    "image/jpeg",
    "image/png",
    "image/tiff",
    "image/webp",
}


def _safe_filename(name):
    return os.path.basename(str(name).replace("\\", "/")) or "download"


def _file_response(file_field, filename, content_type, as_attachment):
    try:
        file_object = file_field.open("rb")
    except FileNotFoundError as exc:
        raise Http404("The requested file is unavailable.") from exc

    response = FileResponse(
        file_object,
        as_attachment=as_attachment,
        filename=_safe_filename(filename),
        content_type=content_type,
    )
    response["Cache-Control"] = "private, no-store"
    response["Cross-Origin-Resource-Policy"] = "same-origin"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def private_download_response(file_field, filename=None):
    return _file_response(
        file_field,
        filename or file_field.name,
        "application/octet-stream",
        as_attachment=True,
    )


def private_image_response(file_field):
    content_type, _encoding = mimetypes.guess_type(file_field.name)
    if content_type not in INLINE_IMAGE_TYPES:
        raise Http404("The requested image is unavailable.")
    return _file_response(
        file_field,
        file_field.name,
        content_type,
        as_attachment=False,
    )
