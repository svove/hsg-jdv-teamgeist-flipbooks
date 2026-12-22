import math
import os
import re
import subprocess
import sys
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pymupdf
from werkzeug.utils import secure_filename

APP_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(os.getenv("REPO_DIR", APP_ROOT)).resolve()
BUILD_SCRIPT = APP_ROOT / "code" / "create_flipbook.py"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_REQUEST_BYTES = MAX_UPLOAD_BYTES + 64 * 1024
MAX_PDF_PAGES = 200
MAX_PAGE_PIXELS = 20_000_000
MAX_TOTAL_PIXELS = 250_000_000
BUILD_TIMEOUT_SECONDS = 900
_BUILD_LOCK = threading.Lock()


class UploadRejected(ValueError):
    pass


class PublishNotReady(RuntimeError):
    pass


class BuildBusy(RuntimeError):
    pass


def validate_pdf(data, dpi):
    if not data:
        raise UploadRejected("The uploaded file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadRejected("The PDF exceeds the configured upload limit.")
    if b"%PDF-" not in data[:1024]:
        raise UploadRejected("The file does not have a PDF signature.")

    try:
        with pymupdf.open(stream=data, filetype="pdf") as document:
            if not document.is_pdf:
                raise UploadRejected("The uploaded file is not a PDF.")
            if document.is_encrypted or document.needs_pass:
                raise UploadRejected("Password-protected PDFs are not accepted.")
            page_count = document.page_count
            if page_count < 1:
                raise UploadRejected("The PDF has no pages.")
            if page_count > MAX_PDF_PAGES:
                raise UploadRejected(f"The PDF exceeds the {MAX_PDF_PAGES}-page limit.")

            total_pixels = 0
            for index in range(page_count):
                rect = document.load_page(index).rect
                if (
                    not math.isfinite(rect.width)
                    or not math.isfinite(rect.height)
                    or rect.width <= 0
                    or rect.height <= 0
                ):
                    raise UploadRejected("The PDF contains a page with invalid dimensions.")
                pixel_width = math.ceil(rect.width * dpi / 72)
                pixel_height = math.ceil(rect.height * dpi / 72)
                page_pixels = pixel_width * pixel_height
                if page_pixels > MAX_PAGE_PIXELS:
                    raise UploadRejected("A PDF page is too large to render safely.")
                total_pixels += page_pixels
                if total_pixels > MAX_TOTAL_PIXELS:
                    raise UploadRejected("The PDF contains too many pixels to render safely.")
    except UploadRejected:
        raise
    except (pymupdf.FileDataError, RuntimeError, ValueError, IndexError) as exc:
        raise UploadRejected("The uploaded file is not a valid, readable PDF.") from exc

    return page_count


def make_book_id(filename):
    if not filename or len(filename) > 255:
        raise UploadRejected("Provide a filename no longer than 255 characters.")

    cleaned = secure_filename(filename)
    if Path(cleaned).suffix.lower() != ".pdf":
        raise UploadRejected("Upload a file with a .pdf extension.")

    stem = Path(cleaned).stem
    filename_slug = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")[:80].strip("-")
    if not filename_slug:
        raise UploadRejected("The filename must contain letters or numbers.")

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return f"{timestamp}-{filename_slug}-{uuid.uuid4().hex[:8]}"


def ensure_publish_ready():
    git = ["git", "-C", str(REPO_ROOT)]
    try:
        status = subprocess.run(
            [*git, "status", "--porcelain", "--untracked-files=all"],
            capture_output=True,
            text=True,
            check=True,
        )
        if status.stdout:
            raise PublishNotReady("The publishing repository has uncommitted changes.")

        upstream = subprocess.run(
            [*git, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        ahead = subprocess.run(
            [*git, "rev-list", "--count", f"{upstream}..HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except subprocess.CalledProcessError as exc:
        raise PublishNotReady("The publishing branch must track a GitHub remote.") from exc

    if int(ahead):
        raise PublishNotReady("Push or remove local commits before using the upload app.")


def publish_upload(filename, stream, pages_base, dpi):
    if not _BUILD_LOCK.acquire(blocking=False):
        raise BuildBusy

    try:
        book_id = make_book_id(filename)
        data = stream.read(MAX_UPLOAD_BYTES + 1)
        validate_pdf(data, dpi)
        ensure_publish_ready()

        pdf_dir = REPO_ROOT / "pdf"
        if not pdf_dir.is_dir():
            raise PublishNotReady("The server PDF directory is missing.")

        with tempfile.TemporaryDirectory(prefix=".web-upload-", dir=pdf_dir) as temporary_dir:
            temp_dir = Path(temporary_dir)
            (temp_dir / "upload.pdf").write_bytes(data)

            env = os.environ.copy()
            env.pop("UPLOAD_TOKEN", None)
            env.pop("FLASK_SECRET_KEY", None)
            env.update(
                REPO_DIR=str(REPO_ROOT),
                PDF_FILE=f"{temp_dir.relative_to(pdf_dir).as_posix()}/upload.pdf",
                BOOK_SLUG=f"output/{book_id}",
                PAGES_SLUG=book_id,
                GITHUB_PAGES_BASE=pages_base,
                DPI=str(dpi),
            )
            subprocess.run(
                [
                    sys.executable,
                    str(BUILD_SCRIPT),
                    "--publish",
                    "--no-clipboard",
                ],
                cwd=REPO_ROOT,
                env=env,
                capture_output=True,
                text=True,
                timeout=BUILD_TIMEOUT_SECONDS,
                check=True,
            )

        return f"{pages_base}/output/{book_id}/"
    finally:
        _BUILD_LOCK.release()
