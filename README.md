# Flipbook generator

This project converts a PDF into an interactive, browser-based flipbook. Each PDF page is rendered as a JPEG, and the generated `index.html` displays the pages with page-turn controls.

## Requirements

- Python 3
- Git, if you want to publish using `--publish`
- An internet connection to load the page-flip library from jsDelivr in the generated flipbook

## Setup

Run these commands from the repository root:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

On Windows, activate the environment with `.venv\Scripts\activate` instead.

Edit `.env` and set `REPO_DIR` to the absolute path of this repository. Put the PDF in its `pdf/` directory. For example:

```dotenv
PDF_FILE=teamgeist.pdf
REPO_DIR=/absolute/path/to/hsg-jdv-teamgeist-flipbooks
BOOK_SLUG=output/latest
DPI=110
```

`PDF_FILE` is the PDF filename (or a path relative to `pdf/`). `BOOK_SLUG` is the output directory relative to `REPO_DIR`; it must be a subdirectory of the repository. The generator defaults to `teamgeist.pdf` and `output/latest` if those values are omitted. `DPI` controls rendered image resolution: lower values render faster and create smaller images, while higher values preserve more detail. The script defaults to 110 DPI; the supplied `.env.example` uses 150 DPI.

## Generate and preview

With the virtual environment active and `.env` configured, generate the flipbook:

```sh
python code/create_flipbook.py
```

The generated HTML will be in the directory specified by `BOOK_SLUG` (by default, `output/latest`). Rendered JPGs are written to `docs/pages/`, separately from the HTML. Each run deletes and recreates the `BOOK_SLUG` output directory and replaces generated `page_*.jpg` files in `docs/pages/`.

To preview it locally, start a web server from the repository root:

```sh
python -m http.server 8000
```

Open `http://localhost:8000/output/latest/` in a browser. Adjust the URL if you changed `BOOK_SLUG`. Use the Previous/Next buttons or the left and right arrow keys to turn pages.

## Publish

To publish the generated output with Git:

1. Configure `GITHUB_PAGES_BASE` in `.env`, for example `https://your-user.github.io/your-repository`.
2. Make sure Git is configured, the current branch is the one you want to publish from, and the working tree has no unrelated staged changes.
3. Run:

   ```sh
   python code/create_flipbook.py --publish
   ```

The script generates the flipbook, stages the `BOOK_SLUG` directory and `docs/pages/`, creates a commit, and pushes the current branch. It then copies an iframe snippet for embedding the published flipbook to the clipboard. Ensure the GitHub Pages deployment includes both directories, and set `GITHUB_PAGES_BASE` to the root URL of the published site (for example `https://your-user.github.io/your-repository`).

When `GITHUB_PAGES_BASE` is set, generated HTML references images at `{GITHUB_PAGES_BASE}/docs/pages/page_NNN.jpg`, so it works even when the HTML is served from a different location. Without that setting, it uses relative paths to `docs/pages/` for local preview. The JPG files are hosted by GitHub Pages rather than embedded in the HTML.
