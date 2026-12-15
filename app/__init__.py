import hmac
import os
import secrets
from urllib.parse import urlsplit

from dotenv import load_dotenv
from flask import Flask, render_template, session
from werkzeug.exceptions import RequestEntityTooLarge

from .upload_service import MAX_REQUEST_BYTES, MAX_UPLOAD_BYTES


def _validate_pages_base(value):
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or "<" in value
        or ">" in value
    ):
        raise RuntimeError("Set GITHUB_PAGES_BASE to the HTTPS root URL of the published site")
    return value.rstrip("/")


def _configured_dpi():
    try:
        dpi = int(os.getenv("DPI", "110"))
    except ValueError as exc:
        raise RuntimeError("DPI must be an integer between 36 and 150") from exc
    if not 36 <= dpi <= 150:
        raise RuntimeError("DPI must be between 36 and 150 for web uploads")
    return dpi


def create_app(test_config=None):
    load_dotenv()
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.getenv("FLASK_SECRET_KEY", ""),
        UPLOAD_TOKEN=os.getenv("UPLOAD_TOKEN", ""),
        GITHUB_PAGES_BASE=os.getenv("GITHUB_PAGES_BASE", ""),
        DPI=_configured_dpi(),
        MAX_CONTENT_LENGTH=MAX_REQUEST_BYTES,
        # A smaller form-memory limit rejects multipart PDF uploads during parsing.
        MAX_FORM_MEMORY_SIZE=MAX_REQUEST_BYTES,
        MAX_FORM_PARTS=8,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "").lower() in {"1", "true", "yes"},
    )
    if test_config:
        app.config.update(test_config)

    upload_token = app.config["UPLOAD_TOKEN"]
    secret_key = app.config["SECRET_KEY"]
    if len(upload_token) < 32:
        raise RuntimeError("Set UPLOAD_TOKEN to a random secret of at least 32 characters")
    if len(secret_key) < 32 or hmac.compare_digest(upload_token, secret_key):
        raise RuntimeError("Set FLASK_SECRET_KEY to a different random secret of at least 32 characters")
    app.config["GITHUB_PAGES_BASE"] = _validate_pages_base(app.config["GITHUB_PAGES_BASE"])

    @app.context_processor
    def provide_csrf_token():
        token = session.get("csrf_token")
        if not isinstance(token, str):
            token = secrets.token_urlsafe(32)
            session["csrf_token"] = token
        return {
            "csrf_token": token,
            "max_upload_mb": MAX_UPLOAD_BYTES // (1024 * 1024),
        }

    @app.after_request
    def set_security_headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self'; "
            "form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
        )
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.errorhandler(RequestEntityTooLarge)
    def upload_too_large(_):
        return (
            render_template(
                "upload.html",
                error=f"Uploads are limited to {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
            ),
            413,
        )

    from .routes import bp

    app.register_blueprint(bp)
    return app
