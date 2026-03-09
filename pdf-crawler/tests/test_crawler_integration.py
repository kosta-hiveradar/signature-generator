"""
Integration tests for the crawler.

Spins up a real aiohttp HTTP server, runs the crawler against it with a real
Playwright/Chromium browser, and asserts that the correct PDFs are created on disk.
"""
import asyncio
import os
import sys
import threading
from pathlib import Path

import pytest
import pytest_asyncio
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


async def handle(request):
    path = request.path
    body = SITE.get(path)
    if body is None:
        return web.Response(status=404, text="Not found")
    return web.Response(text=body, content_type="text/html")


@pytest.fixture(scope="module")
def local_server():
    """Start an aiohttp server in a background thread and yield its base URL."""
    loop = asyncio.new_event_loop()
    app = web.Application()
    app.router.add_route("GET", "/{path_info:.*}", handle)
    app.router.add_route("GET", "/", handle)

    runner = web.AppRunner(app)

    async def start():
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = runner.addresses[0][1]
        return port

    port = loop.run_until_complete(start())

    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    yield base_url

    async def stop():
        await runner.cleanup()

    asyncio.run_until_complete_from_thread = None  # safety
    loop.call_soon_threadsafe(loop.stop)
    thread.join(timeout=5)


# ---------------------------------------------------------------------------
# Integration tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_crawl_creates_pdfs_for_all_pages(local_server, tmp_path):
    """The crawler must produce one PDF per unique in-domain page."""
    await crawl(
        root_url=local_server,
        out_dir=tmp_path,
        concurrency=2,
        strip_query=False,
    )

    pdfs = list(tmp_path.rglob("*.pdf"))
    # We have 5 distinct pages in SITE
    assert len(pdfs) == 5, f"Expected 5 PDFs, got {len(pdfs)}: {pdfs}"


@pytest.mark.asyncio
async def test_crawl_mirrors_url_structure(local_server, tmp_path):
    """PDFs for nested paths must be placed in matching subdirectories."""
    await crawl(
        root_url=local_server,
        out_dir=tmp_path,
        concurrency=2,
        strip_query=False,
    )

    blog_dir = tmp_path / "blog"
    assert blog_dir.is_dir(), "blog/ subdirectory should exist"

    post1 = blog_dir / "post-1.pdf"
    post2 = blog_dir / "post-2.pdf"
    assert post1.exists(), "post-1.pdf should exist under blog/"
    assert post2.exists(), "post-2.pdf should exist under blog/"


@pytest.mark.asyncio
async def test_crawl_does_not_follow_external_links(local_server, tmp_path):
    """External domains must never be crawled."""
    await crawl(
        root_url=local_server,
        out_dir=tmp_path,
        concurrency=2,
        strip_query=False,
    )
    # No PDF path should contain 'external'
    pdfs = list(tmp_path.rglob("*.pdf"))
    names = [str(p) for p in pdfs]
    assert not any("external" in n for n in names)


@pytest.mark.asyncio
async def test_crawl_skips_binary_extensions(local_server, tmp_path):
    """Links to .jpg/.png/etc. must not produce PDFs."""
    await crawl(
        root_url=local_server,
        out_dir=tmp_path,
        concurrency=2,
        strip_query=False,
    )
    pdfs = list(tmp_path.rglob("*.pdf"))
    names = [str(p) for p in pdfs]
    assert not any("image" in n for n in names)


@pytest.mark.asyncio
async def test_crawl_no_duplicate_pdfs(local_server, tmp_path):
    """Each page URL must produce exactly one PDF (no duplicates from cycles)."""
    await crawl(
        root_url=local_server,
        out_dir=tmp_path,
        concurrency=2,
        strip_query=False,
    )
    pdfs = list(tmp_path.rglob("*.pdf"))
    paths = [str(p) for p in pdfs]
    assert len(paths) == len(set(paths)), "Duplicate PDFs found"


@pytest.mark.asyncio
async def test_crawl_pdfs_are_non_empty(local_server, tmp_path):
    """Every exported PDF must be a non-empty file (valid Chromium PDF output)."""
    await crawl(
        root_url=local_server,
        out_dir=tmp_path,
        concurrency=2,
        strip_query=False,
    )
    for pdf in tmp_path.rglob("*.pdf"):
        assert pdf.stat().st_size > 0, f"{pdf} is empty"


@pytest.mark.asyncio
async def test_strip_query_deduplicates_urls(local_server, tmp_path):
    """With strip_query=True, ?foo=1 and ?foo=2 on the same path count as one page."""
    # Manually inject a URL with a query string into the visited set via the
    # normalise helper — we test the dedup logic without needing the server to
    # serve query-string variants.
    base = local_server
    u1 = normalise(f"{base}/about?ref=a", strip_query=True)
    u2 = normalise(f"{base}/about?ref=b", strip_query=True)
    assert u1 == u2, "strip_query should collapse different query strings to the same URL"
