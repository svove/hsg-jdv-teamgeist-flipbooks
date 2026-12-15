import argparse
import os
import shutil
import subprocess
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pymupdf
import pyperclip
import dotenv

# --- CONFIGURATION ---
dotenv.load_dotenv()
PDF_FILE = os.getenv("PDF_FILE", "teamgeist.pdf")
REPO_DIR = os.getenv("REPO_DIR")
BOOK_SLUG = os.getenv("BOOK_SLUG", "output/latest")
GITHUB_PAGES_BASE = os.getenv("GITHUB_PAGES_BASE")
PAGES_SLUG = os.getenv("PAGES_SLUG", "")
DPI = int(os.getenv("DPI", "110"))  # Defaults to 110 if not set

_worker_doc = None
_worker_pages_dir = None
_worker_dpi = None


def init_render_worker(pdf_path, pages_dir, dpi):
    global _worker_doc, _worker_pages_dir, _worker_dpi
    _worker_doc = pymupdf.open(pdf_path)
    _worker_pages_dir = pages_dir
    _worker_dpi = dpi


def render_page(idx):
    pix = _worker_doc[idx].get_pixmap(dpi=_worker_dpi)
    pix.save(os.path.join(_worker_pages_dir, f"page_{idx+1:03d}.jpg"), "jpeg", jpg_quality=78)


def build_flipbook(publish=False, copy_widget=True):
    if not REPO_DIR:
        raise ValueError("REPO_DIR must be set in the environment or .env file")

    repo_dir = Path(REPO_DIR).resolve()
    pdf_path = repo_dir / "pdf" / PDF_FILE
    target_dir = (repo_dir / BOOK_SLUG).resolve()
    pages_root = (repo_dir / "docs" / "pages").resolve()
    pages_dir = (pages_root / PAGES_SLUG).resolve() if PAGES_SLUG else pages_root
    if target_dir == repo_dir or repo_dir not in target_dir.parents:
        raise ValueError("BOOK_SLUG must point to a subdirectory inside REPO_DIR")
    if pages_dir != pages_root and pages_root not in pages_dir.parents:
        raise ValueError("PAGES_SLUG must point to a subdirectory inside docs/pages")
    if target_dir == pages_dir or target_dir in pages_dir.parents or pages_dir in target_dir.parents:
        raise ValueError("BOOK_SLUG must not overlap the generated page image directory")
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")
    if publish and not GITHUB_PAGES_BASE:
        raise ValueError("GITHUB_PAGES_BASE must be set to publish the flipbook")

    doc = pymupdf.open(str(pdf_path))
    total_pages = len(doc)
    rect = doc[0].rect
    page_w, page_h = round(rect.width, 3), round(rect.height, 3)
    doc.close()

    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    pages_dir.mkdir(parents=True, exist_ok=True)
    for existing_page in pages_dir.glob("page_*.jpg"):
        if existing_page.stem[5:].isdigit():
            existing_page.unlink()

    # 1. Parallel rendering across CPU cores
    print(f"Rendering {total_pages} pages in parallel...")
    with ProcessPoolExecutor(
        initializer=init_render_worker,
        initargs=(str(pdf_path), str(pages_dir), DPI),
    ) as executor:
        list(executor.map(render_page, range(total_pages)))

    # 2. Generate index.html with valid CDN URL & fast image loading
    image_base = (
        f"{GITHUB_PAGES_BASE.rstrip('/')}/{pages_dir.relative_to(repo_dir).as_posix()}"
        if GITHUB_PAGES_BASE
        else Path(os.path.relpath(pages_dir, target_dir)).as_posix()
    )
    page_divs = []
    for i in range(total_pages):
        density = 'data-density="hard"' if i in (0, total_pages - 1) else ""
        decoding = 'decoding="sync"' if i < 4 else 'decoding="async"'
        page_divs.append(
            f'<div class="page" {density}><img src="{image_base}/page_{i+1:03d}.jpg" {decoding} alt="Page {i+1}"/></div>'
        )

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Teamgeist – Flipbook</title>
<link rel="preload" as="image" href="{image_base}/page_001.jpg">
<link rel="preload" as="image" href="{image_base}/page_002.jpg">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: #2c2c2c; display: flex; flex-direction: column; align-items: center; justify-content: center; height: 100vh; height: 100dvh; overflow: hidden; font-family: sans-serif; }}
  #container {{ width: 92vw; height: calc(100dvh - 64px); display: flex; align-items: center; justify-content: center; }}
  .page {{ background: #fff; box-shadow: 0 4px 15px rgba(0,0,0,0.4); will-change: transform; }}
  .page img {{ width: 100%; height: 100%; object-fit: contain; display: block; }}
  .controls {{ margin-top: 10px; display: flex; gap: 15px; align-items: center; color: #fff; font-size: 14px; }}
  button {{ padding: 8px 14px; border: none; border-radius: 4px; background: #fff; color: #222; font-weight: bold; cursor: pointer; }}
  button:disabled {{ opacity: 0.5; cursor: default; }}
</style>
</head>
<body>
  <div id="container"><div id="flipbook">{''.join(page_divs)}</div></div>
  <div class="controls">
    <button id="prev" type="button" aria-label="Previous page">Previous</button>
    <span id="info" aria-live="polite">Page 1 of {total_pages}</span>
    <button id="next" type="button" aria-label="Next page">Next</button>
  </div>
  <script src="https://cdn.jsdelivr.net/npm/page-flip@2.0.7/dist/js/page-flip.browser.min.js"></script>
  <script>
    const pf = new St.PageFlip(document.getElementById('flipbook'), {{
      width: {page_w}, height: {page_h}, size: "stretch",
      minWidth: 280, maxWidth: 1000, minHeight: 350, maxHeight: 1400,
      showCover: true, maxShadowOpacity: 0.5
    }});
    pf.loadFromHTML(document.querySelectorAll('.page'));
    const previous = document.getElementById('prev');
    const next = document.getElementById('next');
    const info = document.getElementById('info');
    const updateControls = page => {{
      info.textContent = `Page ${{page + 1}} of {total_pages}`;
      previous.disabled = page === 0;
      next.disabled = page === {total_pages - 1};
    }};
    previous.onclick = () => pf.flipPrev();
    next.onclick = () => pf.flipNext();
    pf.on('flip', event => updateControls(event.data));
    document.addEventListener('keydown', event => {{
      if (event.key === 'ArrowLeft') pf.flipPrev();
      if (event.key === 'ArrowRight') pf.flipNext();
    }});
    updateControls(0);
  </script>
</body>
</html>"""

    with open(target_dir / "index.html", "w", encoding="utf-8") as f:
        f.write(html_content)

    print(f"Flipbook created at {target_dir}")

    if publish:
        # 3. Direct upload to GitHub repo
        print("Pushing to GitHub...")
        subprocess.run(
            [
                "git",
                "-C",
                str(repo_dir),
                "add",
                "--",
                str(target_dir.relative_to(repo_dir)),
                str(pages_dir.relative_to(repo_dir)),
            ],
            check=True,
        )
        subprocess.run(
            [
                "git",
                "-C",
                str(repo_dir),
                "commit",
                "--only",
                "-m",
                f"Update flipbook: {BOOK_SLUG}",
                "--",
                str(target_dir.relative_to(repo_dir)),
                str(pages_dir.relative_to(repo_dir)),
            ],
            check=True,
        )
        subprocess.run(["git", "-C", str(repo_dir), "push"], check=True)

        # 4. Generate Jimdo widget snippet & copy to clipboard
        live_url = f"{GITHUB_PAGES_BASE.rstrip('/')}/{BOOK_SLUG.strip('/')}/"
        jimdo_widget = f"""<div style="position: relative; width: 100%; height: 650px; overflow: hidden;">
  <iframe src="{live_url}" style="width: 100%; height: 100%; border: none;" allowfullscreen></iframe>
</div>"""

        if copy_widget:
            pyperclip.copy(jimdo_widget)
            print("\nSUCCESS! Jimdo widget HTML copied to your clipboard:\n")
        else:
            print("\nSUCCESS! Jimdo widget HTML:\n")
        print(jimdo_widget)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the interactive Teamgeist flipbook")
    parser.add_argument("--publish", action="store_true", help="commit and push the generated flipbook")
    parser.add_argument("--no-clipboard", action="store_true", help="do not copy the publish snippet")
    args = parser.parse_args()
    build_flipbook(publish=args.publish, copy_widget=not args.no_clipboard)
