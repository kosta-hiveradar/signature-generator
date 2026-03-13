"""
Integration tests for the crawler.

Spins up a real aiohttp HTTP server, runs the crawler against it with a real
Playwright/Chromium browser, and asserts that the correct output files are
created on disk.
"""
import asyncio
import os
import sys
import threading
from pathlib import Path

import pytest
from aiohttp import web

sys.path.insert(0, str(Path(__file__).parent.parent))
from crawler import crawl, normalise, url_to_path

# ---------------------------------------------------------------------------
# Auto-detect an older bundled Chromium if the default one isn't present.
# This keeps tests green in sandboxed environments without network access.
# ---------------------------------------------------------------------------
_FALLBACK_CHROMIUM = Path("/root/.cache/ms-playwright/chromium-1194/chrome-linux/chrome")
if _FALLBACK_CHROMIUM.exists() and not os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"):
    os.environ["PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"] = str(_FALLBACK_CHROMIUM)

# ---------------------------------------------------------------------------
# Minimal multi-page site served locally
# ---------------------------------------------------------------------------

SITE = {
    "/": """
        <html><body>
          <a href="/about">About</a>
          <a href="/blog">Blog</a>
          <a href="https://external.com/page">External</a>
          <a href="/image.jpg">Image</a>
        </body></html>
    """,
    "/about": """
        <html><body>
          <h1>About</h1>
          <a href="/">Home</a>
          <a href="/blog/post-1">Post 1</a>
        </body></html>
    """,
    "/blog": """
        <html><body>
          <h1>Blog</h1>
          <a href="/blog/post-1">Post 1</a>
          <a href="/blog/post-2">Post 2</a>
        </body></html>
    """,
    "/blog/post-1": "<html><body><h1>Post 1</h1></body></html>",
    "/blog/post-2": "<html><body><h1>Post 2</h1></body></html>",
}

# Site where links are only in data-href attributes (no <a href>).
DATA_HREF_SITE = {
    "/": """
        <html><body>
          <span data-href="/page-a">Page A</span>
          <span data-href="/page-b">Page B</span>
        </body></html>
    """,
    "/page-a": "<html><body><h1>Page A</h1></body></html>",
    "/page-b": "<html><body><h1>Page B</h1></body></html>",
}


async def make_handler(site: dict):
    async def handle(request):
        body = site.get(request.path)
        if body is None:
            return web.Response(status=404, text="Not found")
        return web.Response(text=body, content_type="text/html")
    return handle


def start_server(site: dict) -> tuple[str, asyncio.AbstractEventLoop, threading.Thread]:
    """Start an aiohttp server in a background thread; return (base_url, loop, thread)."""
    loop = asyncio.new_event_loop()
    app = web.Application()

    async def handle(request):
        body = site.get(request.path)
        if body is None:
            return web.Response(status=404, text="Not found")
        return web.Response(text=body, content_type="text/html")

    app.router.add_route("GET", "/{path_info:.*}", handle)
    app.router.add_route("GET", "/", handle)

    runner = web.AppRunner(app)

    async def start():
        await runner.setup()
        s = web.TCPSite(runner, "127.0.0.1", 0)
        await s.start()
        return runner.addresses[0][1]

    port = loop.run_until_complete(start())
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    return f"http://127.0.0.1:{port}", loop, thread


@pytest.fixture(scope="module")
def local_server():
    base_url, loop, thread = start_server(SITE)
    yield base_url
    loop.call_soon_threadsafe(loop.stop)
    thread.join(timeout=5)


@pytest.fixture(scope="module")
def data_href_server():
    base_url, loop, thread = start_server(DATA_HREF_SITE)
    yield base_url
    loop.call_soon_threadsafe(loop.stop)
    thread.join(timeout=5)


# ---------------------------------------------------------------------------
# PDF integration tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_crawl_creates_pdfs_for_all_pages(local_server, tmp_path):
    """The crawler must produce one PDF per unique in-domain page."""
    await crawl(root_url=local_server, out_dir=tmp_path, concurrency=2, strip_query=False)

    pdfs = list(tmp_path.rglob("*.pdf"))
    assert len(pdfs) == 5, f"Expected 5 PDFs, got {len(pdfs)}: {pdfs}"


@pytest.mark.asyncio
async def test_crawl_mirrors_url_structure(local_server, tmp_path):
    """PDFs for nested paths must be placed in matching subdirectories."""
    await crawl(root_url=local_server, out_dir=tmp_path, concurrency=2, strip_query=False)

    blog_dir = tmp_path / "blog"
    assert blog_dir.is_dir(), "blog/ subdirectory should exist"
    assert (blog_dir / "post-1.pdf").exists()
    assert (blog_dir / "post-2.pdf").exists()


@pytest.mark.asyncio
async def test_crawl_does_not_follow_external_links(local_server, tmp_path):
    """External domains must never be crawled."""
    await crawl(root_url=local_server, out_dir=tmp_path, concurrency=2, strip_query=False)
    names = [str(p) for p in tmp_path.rglob("*.pdf")]
    assert not any("external" in n for n in names)


@pytest.mark.asyncio
async def test_crawl_skips_binary_extensions(local_server, tmp_path):
    """Links to .jpg/.png/etc. must not produce output files."""
    await crawl(root_url=local_server, out_dir=tmp_path, concurrency=2, strip_query=False)
    names = [str(p) for p in tmp_path.rglob("*.pdf")]
    assert not any("image" in n for n in names)


@pytest.mark.asyncio
async def test_crawl_no_duplicate_pdfs(local_server, tmp_path):
    """Each page URL must produce exactly one file (no duplicates from cycles)."""
    await crawl(root_url=local_server, out_dir=tmp_path, concurrency=2, strip_query=False)
    paths = [str(p) for p in tmp_path.rglob("*.pdf")]
    assert len(paths) == len(set(paths))


@pytest.mark.asyncio
async def test_crawl_pdfs_are_non_empty(local_server, tmp_path):
    """Every exported PDF must be a non-empty file."""
    await crawl(root_url=local_server, out_dir=tmp_path, concurrency=2, strip_query=False)
    for pdf in tmp_path.rglob("*.pdf"):
        assert pdf.stat().st_size > 0, f"{pdf} is empty"


# ---------------------------------------------------------------------------
# Screenshot mode
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_screenshot_mode_saves_pngs(local_server, tmp_path):
    """--screenshot must produce .png files, not .pdf."""
    await crawl(root_url=local_server, out_dir=tmp_path, concurrency=2,
                strip_query=False, screenshot=True)
    pngs = list(tmp_path.rglob("*.png"))
    pdfs = list(tmp_path.rglob("*.pdf"))
    assert len(pngs) == 5, f"Expected 5 PNGs, got {len(pngs)}"
    assert len(pdfs) == 0, "No PDFs should exist in screenshot mode"


@pytest.mark.asyncio
async def test_screenshot_files_are_non_empty(local_server, tmp_path):
    """Every screenshot PNG must be non-empty."""
    await crawl(root_url=local_server, out_dir=tmp_path, concurrency=2,
                strip_query=False, screenshot=True)
    for png in tmp_path.rglob("*.png"):
        assert png.stat().st_size > 0, f"{png} is empty"


# ---------------------------------------------------------------------------
# data-href link discovery
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_data_href_links_are_followed(data_href_server, tmp_path):
    """Links in data-href attributes must be discovered and crawled."""
    await crawl(root_url=data_href_server, out_dir=tmp_path, concurrency=2, strip_query=False)
    pdfs = list(tmp_path.rglob("*.pdf"))
    assert len(pdfs) == 3, f"Expected 3 PDFs (root + page-a + page-b), got {len(pdfs)}: {pdfs}"


# ---------------------------------------------------------------------------
# URL normalisation / deduplication
# ---------------------------------------------------------------------------

def test_strip_query_deduplicates_urls():
    """strip_query=True should collapse different query strings to the same URL."""
    u1 = normalise("https://example.com/about?ref=a", strip_query=True)
    u2 = normalise("https://example.com/about?ref=b", strip_query=True)
    assert u1 == u2
