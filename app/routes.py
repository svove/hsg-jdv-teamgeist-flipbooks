import hmac
import logging
import re
import subprocess

from flask import Blueprint, abort, current_app, redirect, render_template, request, session, url_for

from .upload_service import (
    MAX_UPLOAD_BYTES,
    BuildBusy,
    PublishNotReady,
    UploadRejected,
    publish_upload,
)

bp = Blueprint("main", __name__)
logger = logging.getLogger(__name__)


def _render_upload_page(status=200, error=None, result_url=None, embed_html=None):
    return (
        render_template(
            "upload.html",
            error=error,
            result_url=result_url,
            embed_html=embed_html,
            max_upload_mb=MAX_UPLOAD_BYTES // (1024 * 1024),
        ),
        status,
    )


@bp.get("/")
def index():
    result_url = session.pop("published_url", None)
    embed_html = session.pop("published_embed_html", None)
    return _render_upload_page(result_url=result_url, embed_html=embed_html)


@bp.post("/upload")
def upload():
    submitted_csrf = request.form.get("csrf_token", "")
    expected_csrf = session.get("csrf_token", "")
    if not expected_csrf or not hmac.compare_digest(submitted_csrf, expected_csrf):
        abort(400)
    submitted_token = request.form.get("upload_token", "")
    if not hmac.compare_digest(submitted_token, current_app.config["UPLOAD_TOKEN"]):
        abort(403)

    uploaded_file = request.files.get("pdf")
    if uploaded_file is None:
        return _render_upload_page(400, "Choose a PDF to upload.")

    try:
        book_url = publish_upload(
            filename=uploaded_file.filename or "",
            stream=uploaded_file.stream,
            pages_base=current_app.config["GITHUB_PAGES_BASE"],
            dpi=current_app.config["DPI"],
        )
        session.pop("csrf_token", None)
        session["published_url"] = book_url
        session["published_embed_html"] = (
            '<div style="position: relative; width: 100%; height: 650px; overflow: hidden;">\n'
            f'  <iframe src="{book_url}" style="width: 100%; height: 100%; border: none;" allowfullscreen></iframe>\n'
            "</div>"
        )
        return redirect(url_for("main.index"))
    except UploadRejected as exc:
        return _render_upload_page(400, str(exc))
    except BuildBusy:
        return _render_upload_page(409, "A flipbook is already being built. Try again shortly.")
    except PublishNotReady as exc:
        return _render_upload_page(409, str(exc))
    except subprocess.TimeoutExpired:
        logger.error("Flipbook build timed out")
        return _render_upload_page(504, "The flipbook build timed out. Try a smaller PDF.")
    except subprocess.CalledProcessError as exc:
        details = " ".join((exc.stderr or exc.stdout or "").splitlines())
        details = re.sub(r"(https?://)[^/@\s]+@", r"\1[redacted]@", details)[:1000]
        logger.error(
            "Flipbook build or publish failed with exit code %s: %s",
            exc.returncode,
            details or "no command output",
        )
        return _render_upload_page(500, "The flipbook could not be published. Check the server logs.")
