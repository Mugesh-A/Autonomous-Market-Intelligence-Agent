"""Run with python -m crawler.logistics_spider https://host.example/news --pages 20"""
import argparse
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlsplit

import scrapy
from bs4 import BeautifulSoup
from markdownify import markdownify
from scrapy.crawler import CrawlerProcess

from config import KB, MAX_FILE_BYTES


def clean_url(base, href):
    try:
        url = urldefrag(urljoin(base, href))[0]
        parsed = urlsplit(url)
        if (parsed.scheme in {"http", "https"} and parsed.hostname
                and not parsed.username and len(url.encode()) <= 8192):
            return url
    except ValueError:
        pass
    return ""


def filename(url):
    stem = re.sub(r"[^a-z0-9]+", "-", urlsplit(url).path.lower()).strip("-")[:48] or "index"
    return f"web-{stem}-{hashlib.sha256(url.encode()).hexdigest()[:16]}.md"


def abort_asset(request):
    return request.resource_type in {"image", "media", "font", "websocket"}


class LogisticsSpider(scrapy.Spider):
    name = "logistics"
    custom_settings = {
        "REMOTE_CONTROL_ENABLED": False,
        "TELNETCONSOLE_ENABLED": False,
        "ROBOTSTXT_OBEY": True,
        "USER_AGENT": "LogisticsMarkdownResearch/0.1",
        "CONCURRENT_REQUESTS": 2,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 2,
        "DOWNLOAD_DELAY": 0.5,
        "DOWNLOAD_TIMEOUT": 35,
        "DOWNLOAD_MAXSIZE": 2 * 1024 * 1024,
        "RETRY_TIMES": 1,
        "DEPTH_LIMIT": 3,
        "TWISTED_REACTOR": "twisted.internet.asyncioreactor.AsyncioSelectorReactor",
        "DOWNLOAD_HANDLERS": {p: "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler"
                              for p in ("http", "https")},
        "PLAYWRIGHT_BROWSER_TYPE": "chromium",
        "PLAYWRIGHT_MAX_CONTEXTS": 1,
        "PLAYWRIGHT_MAX_PAGES_PER_CONTEXT": 2,
        "PLAYWRIGHT_DEFAULT_NAVIGATION_TIMEOUT": 25000,
        "PLAYWRIGHT_ABORT_REQUEST": abort_asset,
        "PLAYWRIGHT_LAUNCH_OPTIONS": {"headless": True,
            **({"channel": os.environ["CHROMIUM_CHANNEL"]} if os.getenv("CHROMIUM_CHANNEL") else {}),
            "args": [
            "--renderer-process-limit=2", "--js-flags=--max-old-space-size=256",
            "--disable-background-networking"]},
        "EXTENSIONS": {"scrapy.extensions.memusage.MemoryUsage": None,
                       "scrapy_playwright.memusage.ScrapyPlaywrightMemoryUsageExtension": 0},
        "MEMUSAGE_LIMIT_MB": 6144,
        "MEMUSAGE_CHECK_INTERVAL_SECONDS": 5,
    }

    def __init__(self, seeds, pages=20, topic="logistics", **kwargs):
        super().__init__(**kwargs)
        self.seeds = seeds
        self.allowed_domains = [urlsplit(url).hostname for url in seeds]
        self.limit = pages
        self.topic = topic
        self.scheduled = set()
        self.saved = {}
        self.alias = {}
        KB.mkdir(exist_ok=True)
        self.stage = tempfile.TemporaryDirectory(prefix=".crawl-", dir=KB)

    def schedule(self, url):
        if url and url not in self.scheduled and len(self.scheduled) < self.limit:
            if urlsplit(url).hostname in self.allowed_domains:
                self.scheduled.add(url)
                return scrapy.Request(url, callback=self.parse, meta={
                    "playwright": True, "origin": url,
                    "playwright_page_goto_kwargs": {"wait_until": "domcontentloaded"}})

    async def start(self):
        for url in self.seeds:
            request = self.schedule(url)
            if request:
                yield request

    def parse(self, response):
        url = clean_url(response.url, "")
        if (not url or urlsplit(url).hostname not in self.allowed_domains
                or len(response.body) > 2 * 1024 * 1024
                or b"html" not in response.headers.get(b"Content-Type", b"").lower()):
            return
        self.alias[response.meta["origin"]] = url
        if url in self.saved:
            return
        soup = BeautifulSoup(response.text, "html.parser")
        base_tag = soup.select_one("base[href]")
        base = clean_url(url, base_tag["href"]) if base_tag else url
        for tag in soup.select("script, style, nav, footer, form, iframe, noscript, img, svg"):
            tag.decompose()
        article = soup.select_one("main, article") or soup.body or soup
        dest = Path(self.stage.name, filename(url) + ".stage")
        dest.write_text(str(article), encoding="utf-8")
        self.saved[url] = (dest, base or url, datetime.now(timezone.utc).isoformat())
        for a in article.select("a[href]"):
            request = self.schedule(clean_url(base or url, a["href"]))
            if request:
                yield request

    def closed(self, reason):
        # All successful fetches are known now. Unfetched links stay on the web.
        try:
            for url, (path, base, stamp) in self.saved.items():
                soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
                for a in soup.select("a[href]"):
                    href = a["href"]
                    target = clean_url(base, href)
                    final = self.alias.get(target, target)
                    if final in self.saved:
                        a["href"] = filename(final)
                    elif target:
                        a["href"] = urljoin(base, href)
                    else:
                        a.unwrap()
                fields = {"source_url": url, "scraped_at": stamp, "topic": self.topic}
                front = "\n".join(f"{k}: {json.dumps(v)}" for k, v in fields.items())
                body = markdownify(str(soup), heading_style="ATX").strip()
                header = f"---\n{front}\n---\n\n".encode()
                content = (body + "\n").encode()
                if len(header) + len(content) > MAX_FILE_BYTES:
                    marker = b"\n[Document truncated]\n"
                    room = MAX_FILE_BYTES - len(header) - len(marker)
                    content = content[:room].decode("utf-8", "ignore").encode() + marker
                data = header + content
                path.write_bytes(data)
                os.replace(path, KB / filename(url))
            self.logger.info("Published %d Markdown pages (%s)", len(self.saved), reason)
        finally:
            self.stage.cleanup()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("urls", nargs="+")
    parser.add_argument("--pages", type=int, default=20)
    parser.add_argument("--topic", default="logistics")
    args = parser.parse_args()
    urls = [clean_url(url, "") for url in args.urls]
    if not all(urls) or not 1 <= args.pages <= 100:
        parser.error("Supply HTTP(S) seed URLs and a page budget of 1-100.")
    if len(args.topic.encode()) > 256 or any(len(u.encode()) > 8192 for u in urls):
        parser.error("Topic limit is 256 bytes. Seed URL limit is 8192 bytes.")
    proc = CrawlerProcess({"LOG_LEVEL": "INFO"})
    crawler = proc.create_crawler(LogisticsSpider)
    job = proc.crawl(crawler, seeds=urls, pages=args.pages, topic=args.topic)
    proc.start()
    if not job.called or not crawler.spider or not crawler.spider.saved:
        raise SystemExit("No pages captured. Check crawl logs, robots rules and Chromium installation.")


if __name__ == "__main__":
    main()
