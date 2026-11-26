import os
import shutil
import subprocess
import pymupdf 
import pyperclip
import dotenv

# --- CONFIGURATION ---
dotenv.load_dotenv()
PDF_FILE = os.getenv("PDF_FILE", "teamgeist.pdf")
REPO_DIR = os.getenv("REPO_DIR", "/Users/svove/Desktop/code/hsg-jdv-teamgeist-flipbooks")
BOOK_SLUG = os.getenv("BOOK_SLUG", "output/latest")
GITHUB_PAGES_BASE = os.getenv("GITHUB_PAGES_BASE", "https://svove.github.io/my-hsg-jdv-teamgeist-flipbooks")
DPI = int(os.getenv("DPI", 150))


def build_and_publish():
    target_dir = os.path.join(REPO_DIR, BOOK_SLUG)
    pages_dir = os.path.join(target_dir, "pages")
    pdf_path = os.path.join(REPO_DIR, "pdf", PDF_FILE)

    # Clean old build if overwriting
    if os.path.exists(target_dir):
        shutil.rmtree(target_dir)
    os.makedirs(pages_dir, exist_ok=True)

    # 1. Export PDF pages as separate JPEGs (fast loading for 20-40 pages)
    doc = pymupdf.open(pdf_path)
    total_pages = len(doc)
    rect = doc[0].rect
    page_w, page_h = int(rect.width), int(rect.height)

    print(f"Rendering {total_pages} pages...")
    for i, page in enumerate(doc):
        pix = page.get_pixmap(dpi=DPI)
        pix.save(os.path.join(pages_dir, f"page_{i+1:03d}.jpg"), "jpeg", jpg_quality=85)

    # 2. Generate lightweight index.html referencing the pages/ folder
    page_divs = []
    for i in range(total_pages):
        density = 'data-density="hard"' if i in (0, total_pages - 1) else ""
        page_divs.append(
            f'<div class="page" {density}><img src="pages/page_{i+1:03d}.jpg" loading="lazy" alt="Page {i+1}"/></div>'
        )

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Flipbook</title>
<script src="https://jsdelivr.net"></script>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background: #2c2c2c; display: flex; flex-direction: column; align-items: center; justify-content: center; height: 100vh; overflow: hidden; font-family: sans-serif; }}
  #container {{ width: 92vw; height: 86vh; display: flex; align-items: center; justify-content: center; }}
  .page {{ background: #fff; box-shadow: 0 4px 15px rgba(0,0,0,0.4); }}
  .page img {{ width: 100%; height: 100%; object-fit: contain; display: block; }}
  .controls {{ margin-top: 10px; display: flex; gap: 15px; align-items: center; color: #fff; font-size: 14px; }}
  button {{ padding: 6px 14px; border: none; border-radius: 4px; background: #fff; color: #222; font-weight: bold; cursor: pointer; }}
</style>
</head>
<body>
  <div id="container"><div id="flipbook">{''.join(page_divs)}</div></div>
  <div class="controls">
    <button id="prev">Previous</button>
    <span id="info">Page 1 of {total_pages}</span>
    <button id="next">Next</button>
  </div>
  <script>
    document.addEventListener('DOMContentLoaded', () => {{
      const pf = new St.PageFlip(document.getElementById('flipbook'), {{
        width: {page_w}, height: {page_h}, size: "stretch",
        minWidth: 280, maxWidth: 1000, minHeight: 350, maxHeight: 1400,
        showCover: true, maxShadowOpacity: 0.5
      }});
      pf.loadFromHTML(document.querySelectorAll('.page'));
      document.getElementById('prev').onclick = () => pf.flipPrev();
      document.getElementById('next').onclick = () => pf.flipNext();
      pf.on('flip', e => document.getElementById('info').innerText = `Page ${{e.data + 1}} of {total_pages}`);
    }});
  </script>
</body>
</html>"""

    with open(os.path.join(target_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(html_content)

    # 3. Direct upload to GitHub repo
    print("Pushing to GitHub...")
    subprocess.run(["git", "-C", REPO_DIR, "add", "."], check=True)
    subprocess.run(["git", "-C", REPO_DIR, "commit", "-m", f"Update flipbook: {BOOK_SLUG}"], check=True)
    subprocess.run(["git", "-C", REPO_DIR, "push"], check=True)

    # 4. Generate Jimdo widget snippet & copy to clipboard
    live_url = f"{GITHUB_PAGES_BASE}/{BOOK_SLUG}/"
    jimdo_widget = f"""<div style="position: relative; width: 100%; height: 650px; overflow: hidden;">
  <iframe src="{live_url}" style="width: 100%; height: 100%; border: none;" allowfullscreen loading="lazy"></iframe>
</div>"""

    pyperclip.copy(jimdo_widget)
    print("\nSUCCESS! Jimdo widget HTML copied to your clipboard:\n")
    print(jimdo_widget)


if __name__ == "__main__":
    build_and_publish()
