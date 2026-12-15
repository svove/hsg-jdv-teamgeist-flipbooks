import io
import subprocess
import unittest
from pathlib import Path
from unittest import mock

import pymupdf

from app import create_app
from app import upload_service

UPLOAD_TOKEN = "test-upload-token-" + ("x" * 32)
APP = create_app(
    {
        "TESTING": True,
        "SECRET_KEY": "test-flask-secret-" + ("y" * 32),
        "UPLOAD_TOKEN": UPLOAD_TOKEN,
        "GITHUB_PAGES_BASE": "https://example.github.io/flipbooks",
        "DPI": 110,
    }
)


def make_pdf():
    document = pymupdf.open()
    document.new_page(width=200, height=300)
    contents = document.tobytes()
    document.close()
    return contents


class UploadValidationTests(unittest.TestCase):
    def test_rejects_non_pdf_and_malformed_pdf(self):
        with self.assertRaises(upload_service.UploadRejected):
            upload_service.validate_pdf(b"not a PDF", 110)

        with self.assertRaises(upload_service.UploadRejected):
            upload_service.validate_pdf(b"%PDF-1.7\nnot a real document", 110)

    def test_accepts_a_readable_pdf(self):
        self.assertEqual(upload_service.validate_pdf(make_pdf(), 110), 1)

    def test_rejects_excessive_page_count_and_upload_size(self):
        document = pymupdf.open()
        for _ in range(upload_service.MAX_PDF_PAGES + 1):
            document.new_page(width=100, height=100)
        many_pages = document.tobytes()
        document.close()
        with self.assertRaisesRegex(upload_service.UploadRejected, "page limit"):
            upload_service.validate_pdf(many_pages, 110)

        with mock.patch.object(upload_service, "MAX_UPLOAD_BYTES", 8):
            with self.assertRaisesRegex(upload_service.UploadRejected, "upload limit"):
                upload_service.validate_pdf(b"%PDF-1.4\n", 110)

    def test_publisher_rejects_a_dirty_repository(self):
        result = subprocess.CompletedProcess(args=["git"], returncode=0, stdout=" M README.md\n", stderr="")
        with mock.patch.object(upload_service.subprocess, "run", return_value=result):
            with self.assertRaisesRegex(upload_service.PublishNotReady, "uncommitted changes"):
                upload_service.ensure_publish_ready()

    def test_rejects_unsafe_filename_and_non_pdf_extension(self):
        with self.assertRaises(upload_service.UploadRejected):
            upload_service.make_book_id("../../not-a-pdf.txt")

        book_id = upload_service.make_book_id("../../Quarterly report.pdf")
        self.assertIn("-quarterly-report-", book_id)
        self.assertNotIn("/", book_id)
        self.assertNotIn("..", book_id)


class UploadRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = APP.test_client()
        self.csrf_token = self._get_csrf_token()

    def _get_csrf_token(self):
        self.client.get("/")
        with self.client.session_transaction() as session:
            return session["csrf_token"]

    def _post_pdf(self, filename, data=None, token=None, csrf=None):
        return self.client.post(
            "/upload",
            data={
                "csrf_token": self.csrf_token if csrf is None else csrf,
                "upload_token": token or UPLOAD_TOKEN,
                "pdf": (io.BytesIO(data if data is not None else make_pdf()), filename),
            },
            content_type="multipart/form-data",
        )

    def test_requires_the_upload_token(self):
        response = self._post_pdf("sample.pdf", token="incorrect")
        self.assertEqual(response.status_code, 403)

    def test_requires_csrf_token(self):
        response = self._post_pdf("sample.pdf", csrf="")
        self.assertEqual(response.status_code, 400)

    def test_rejects_bad_extension_before_publishing(self):
        with mock.patch.object(upload_service.subprocess, "run") as run:
            response = self._post_pdf("sample.txt")
        self.assertEqual(response.status_code, 400)
        run.assert_not_called()

    def test_rejects_a_malformed_pdf_before_publishing(self):
        with mock.patch.object(upload_service.subprocess, "run") as run:
            response = self._post_pdf("sample.pdf", b"%PDF-1.7\ninvalid")
        self.assertEqual(response.status_code, 400)
        run.assert_not_called()

    def test_accepts_a_5_4_mb_multipart_upload(self):
        data = make_pdf()
        data += b" " * (5_400_000 - len(data))
        published_url = "https://example.github.io/flipbooks/output/test/"
        with mock.patch("app.routes.publish_upload", return_value=published_url) as publish:
            response = self._post_pdf("sample.pdf", data)
        self.assertEqual(response.status_code, 302)
        publish.assert_called_once()

    def test_publishes_with_safe_unique_paths_and_cleans_temporary_upload(self):
        with (
            mock.patch.object(upload_service, "ensure_publish_ready"),
            mock.patch.object(upload_service.subprocess, "run") as run,
        ):
            response = self._post_pdf("../../Quarterly report.pdf")

        self.assertEqual(response.status_code, 302)
        run.assert_called_once()
        command = run.call_args.args[0]
        child_env = run.call_args.kwargs["env"]
        self.assertEqual(command[-2:], ["--publish", "--no-clipboard"])
        self.assertTrue(child_env["BOOK_SLUG"].startswith("output/"))
        self.assertRegex(
            child_env["PAGES_SLUG"],
            r"^\d{8}T\d{12}Z-quarterly-report-[a-f0-9]{8}$",
        )
        self.assertNotIn("UPLOAD_TOKEN", child_env)
        temporary_pdf = Path(upload_service.REPO_ROOT / "pdf" / child_env["PDF_FILE"])
        self.assertFalse(temporary_pdf.exists())

        result = self.client.get(response.headers["Location"])
        self.assertIn(b"https://example.github.io/flipbooks/output/", result.data)
        self.assertIn(b'id="embed-html"', result.data)
        self.assertIn(b"&lt;iframe src=&#34;https://example.github.io/flipbooks/output/", result.data)
        self.assertIn(b"Copy HTML", result.data)
        self.assertIn(b"wait briefly and refresh", result.data)


if __name__ == "__main__":
    unittest.main()
