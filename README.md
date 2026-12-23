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

The generated HTML will be in the directory specified by `BOOK_SLUG` (by default, `output/latest`). Rendered JPGs are written to `docs/pages/`, separately from the HTML. Each run deletes and recreates the `BOOK_SLUG` output directory and replaces generated `page_*.jpg` files in its selected image directory.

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

When `GITHUB_PAGES_BASE` is set, generated HTML references images at `{GITHUB_PAGES_BASE}/docs/pages/{PAGES_SLUG}/page_NNN.jpg` (`PAGES_SLUG` is optional and empty by default), so it works even when the HTML is served from a different location. Without that setting, it uses relative paths to the image directory for local preview. The JPG files are hosted by GitHub Pages rather than embedded in the HTML.

## Upload web app

The Flask web app accepts a PDF, validates it, creates a timestamped flipbook named from the sanitized upload filename, and publishes it using the repository's configured Git credentials. Each upload gets its own output and `docs/pages/<timestamp>-<filename>-<id>/` asset directory, so new uploads don't overwrite previously published flipbooks. Before publishing, it requires a clean working tree and a branch tracking a remote with no unpushed local commits.

Configure two different, random secrets in `.env` for `UPLOAD_TOKEN` and `FLASK_SECRET_KEY`. Generate each separately:

```sh
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Set `GITHUB_PAGES_BASE` to the actual HTTPS root URL for this repository's GitHub Pages site, and make sure Git is configured with permission to push. The app binds to `127.0.0.1` by default and requires the upload token on every submission:

```sh
python run.py
```

Open `http://127.0.0.1:5000/` and enter the upload token with the PDF. After publishing, the page shows the flipbook link and a copyable iframe HTML snippet for embedding. GitHub Pages deployment is asynchronous; if the link initially returns 404, wait briefly and refresh. For a production deployment, use a WSGI server such as Waitress behind an HTTPS reverse proxy; do not expose Flask's built-in development server to the internet. For example, with the virtual environment active:

```sh
waitress-serve --listen=127.0.0.1:8000 wsgi:app
```

Set `COOKIE_SECURE=true` when HTTPS is enabled.

Uploads are limited to 20 MB, 200 pages, 20 megapixels per page, and 250 megapixels total. The app checks the `.pdf` extension, PDF signature and actual parseability, rejects encrypted PDFs and excessively large page dimensions, sanitizes filenames, applies CSRF protection, and serializes builds in the running process. The original upload is stored temporarily and removed after the build. The app does not execute uploaded content; it renders pages to JPG and only publishes those images and the generated HTML.

The Flask code follows an application-factory layout: `app/` contains the factory, routes, upload service, templates, and static assets; `run.py` starts the local development server and `wsgi.py` exposes the app to a production WSGI server.

## Docker image

The `Dockerfile` builds a production image using Waitress, listening on container port `9876`. The GitHub Actions workflow builds and pushes `ghcr.io/svove/hsg-jdv-teamgeist-flipbooks` for `linux/amd64` and `linux/arm64` when changes are pushed to `main` or a `v*` version tag. It also supports manual runs from the Actions tab. It authenticates with the repository's `GITHUB_TOKEN`; no registry password needs to be stored in the repository.

The first push creates the GHCR package as private by default. Confirm that its visibility is **Private** in the package settings. The `main` and `latest` tags track the default branch, version tags are published as matching image tags, and each build also gets a short-SHA tag.

On the home server, authenticate to `ghcr.io` with a GitHub token that has `read:packages`, then pull the `:latest` image and publish container port `9876`. The application still needs its `UPLOAD_TOKEN`, `FLASK_SECRET_KEY`, and `GITHUB_PAGES_BASE` settings at runtime. To publish uploaded flipbooks, provide a writable Git checkout as a persistent mount at `/data/repo` (the default `REPO_DIR`) and create its ignored `pdf/` staging directory. That checkout must track the publishing remote and have a configured Git identity. The image includes a passwd/group entry for UID/GID `1000:1000`, matching the Compose defaults; if using different `PUID`/`PGID` values, rebuild the image with matching `APP_UID`/`APP_GID` build arguments. Mount a GitHub deploy key at `/run/secrets/github_deploy_key` and the server's SSH `known_hosts` file at `/etc/ssh/ssh_known_hosts`; neither credential is included in the image. Keep the checkout and generated output persistent across container replacements.

Use an HTTPS reverse proxy for public access and set `COOKIE_SECURE=true` in the runtime environment. Do not expose the app directly over public, unencrypted HTTP.
