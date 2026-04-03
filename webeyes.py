#!/usr/bin/env python3
"""
webeyes.py — Give your AI agent eyes to see the internet.
A modular, open-source scraping scaffolding for AI agents.

Usage:
    python webeyes.py doctor
    python webeyes.py webpage https://example.com
    python webeyes.py youtube https://youtube.com/watch?v=xxx
    python webeyes.py reddit python --sort hot --limit 5
    python webeyes.py github openai/gpt-4
    python webeyes.py search "best Python tutorials" --engine ddg
"""

import sys
import json
import time
import hashlib
import urllib.parse
from pathlib import Path
from typing import Optional

import click
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich import box
from rich.progress import Progress, SpinnerColumn, TextColumn

console = Console()

# ─────────────────────────────────────────────
#  SHARED UTILITIES
# ─────────────────────────────────────────────

def make_session(use_cookies: Optional[str] = None):
    """Build a requests.Session with browser-like headers and optional cookies."""
    import requests

    UA_POOL = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
        "Mozilla/5.0 (X11; Linux x86_64; rv:125.0) Gecko/20100101 Firefox/125.0",
    ]
    import random
    session = requests.Session()
    session.headers.update({
        "User-Agent": random.choice(UA_POOL),
        "Accept-Language": "en-US,en;q=0.9",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "DNT": "1",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
    })

    if use_cookies:
        try:
            import browser_cookie3
            loaders = {
                "chrome":  browser_cookie3.chrome,
                "firefox": browser_cookie3.firefox,
                "edge":    browser_cookie3.edge,
                "brave":   browser_cookie3.brave,
            }
            loader = loaders.get(use_cookies.lower())
            if loader:
                session.cookies.update(loader())
                console.print(f"[green]✓[/green] Loaded cookies from [bold]{use_cookies}[/bold]")
            else:
                console.print(f"[yellow]⚠[/yellow] Unknown browser '{use_cookies}'. Skipping cookies.")
        except Exception as e:
            console.print(f"[yellow]⚠[/yellow] Could not load browser cookies: {e}")

    return session


def print_result(data: dict, output_format: str = "pretty"):
    """Print result either as pretty rich output or raw JSON."""
    if output_format == "json":
        click.echo(json.dumps(data, indent=2, ensure_ascii=False))
        return

    if data.get("error"):
        console.print(Panel(
            f"[bold red]Error:[/bold red] {data['error']}\n\n[dim]{data.get('hint', '')}[/dim]",
            title="[red]✗ Failed[/red]",
            border_style="red"
        ))
        return

    source = data.get("source", "result")
    title  = data.get("title", "")
    body   = data.get("content", data.get("text", ""))
    meta   = {k: v for k, v in data.items() if k not in ("source","title","content","text","error")}

    header = Text(f"[{source.upper()}]", style="bold cyan")
    if title:
        header.append(f"  {title}", style="bold white")

    console.print(Panel(
        body[:6000] + ("…[truncated]" if len(body) > 6000 else ""),
        title=header,
        border_style="cyan",
        subtitle="[dim]" + "  |  ".join(f"{k}: {v}" for k, v in list(meta.items())[:4]) + "[/dim]"
    ))


# ─────────────────────────────────────────────
#  SCRAPERS
# ─────────────────────────────────────────────

def scrape_webpage(url: str, session) -> dict:
    """Generic webpage reader. Works on any public URL."""
    from bs4 import BeautifulSoup
    try:
        r = session.get(url, timeout=15)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "lxml")

        # Remove noise
        for tag in soup(["script", "style", "nav", "footer", "header", "aside", "ads"]):
            tag.decompose()

        title = soup.title.string.strip() if soup.title else url

        # Prefer <article> or <main> for cleaner content
        body_el = soup.find("article") or soup.find("main") or soup.body
        text = body_el.get_text(separator="\n", strip=True) if body_el else soup.get_text(separator="\n", strip=True)

        # Collapse excessive blank lines
        lines = [l for l in text.splitlines() if l.strip()]
        clean = "\n".join(lines)

        return {
            "source": "webpage",
            "title": title,
            "url": url,
            "content": clean,
            "chars": len(clean),
        }
    except Exception as e:
        return {
            "source": "webpage",
            "error": str(e),
            "hint": "Check the URL, or try passing --cookies chrome if the page requires login.",
        }


def scrape_youtube(url: str, session) -> dict:
    """
    Fetch YouTube video metadata + transcript.
    Uses yt-dlp for metadata and youtube-transcript-api for captions.
    No API key needed.
    """
    import yt_dlp
    from youtube_transcript_api import YouTubeTranscriptApi, TranscriptsDisabled, NoTranscriptFound

    # Extract video ID
    parsed = urllib.parse.urlparse(url)
    vid_id = urllib.parse.parse_qs(parsed.query).get("v", [None])[0]
    if not vid_id:
        # Handle youtu.be/xxxx format
        vid_id = parsed.path.lstrip("/").split("?")[0]
    if not vid_id:
        return {"source": "youtube", "error": "Could not extract video ID from URL."}

    # Metadata via yt-dlp (no download, just info)
    ydl_opts = {
        "quiet": True,
        "skip_download": True,
        "extract_flat": False,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
        title       = info.get("title", "")
        channel     = info.get("uploader", "")
        duration    = info.get("duration_string", "")
        views       = info.get("view_count", 0)
        description = (info.get("description") or "")[:500]
    except Exception as e:
        return {"source": "youtube", "error": f"yt-dlp failed: {e}", "hint": "yt-dlp may be temporarily blocked. Try again or update: pip install -U yt-dlp"}

    # Transcript
    transcript_text = ""
    transcript_note = ""
    try:
        transcript_list = YouTubeTranscriptApi.get_transcript(vid_id, languages=["en", "en-US", "en-GB"])
        transcript_text = " ".join(seg["text"] for seg in transcript_list)
    except TranscriptsDisabled:
        transcript_note = "[Transcripts are disabled for this video]"
    except NoTranscriptFound:
        # Try auto-generated captions in any language
        try:
            api = YouTubeTranscriptApi()
            transcripts = api.list(vid_id)
            generated = next((t for t in transcripts if t.is_generated), None)
            if generated:
                segs = generated.fetch()
                transcript_text = " ".join(s.text for s in segs)
                transcript_note = f"[Auto-generated, lang: {generated.language_code}]"
            else:
                transcript_note = "[No English transcript found]"
        except Exception:
            transcript_note = "[Could not retrieve any transcript]"
    except Exception as e:
        transcript_note = f"[Transcript error: {e}]"

    content_parts = []
    if description:
        content_parts.append(f"DESCRIPTION:\n{description}")
    if transcript_text:
        content_parts.append(f"TRANSCRIPT {transcript_note}:\n{transcript_text}")
    elif transcript_note:
        content_parts.append(transcript_note)

    return {
        "source":   "youtube",
        "title":    title,
        "channel":  channel,
        "duration": duration,
        "views":    f"{views:,}" if views else "N/A",
        "video_id": vid_id,
        "content":  "\n\n".join(content_parts),
    }


def scrape_reddit(subreddit_or_url: str, sort: str, limit: int, session) -> dict:
    """
    Fetch Reddit posts using the public JSON API (no OAuth needed).
    Works with subreddit names or full post URLs.
    """
    try:
        # Detect if it's a direct post URL
        if subreddit_or_url.startswith("http"):
            url = subreddit_or_url.rstrip("/") + ".json?limit=1"
            r = session.get(url, timeout=10, headers={"Accept": "application/json"})
            r.raise_for_status()
            data = r.json()

            # Post + comments
            post_data    = data[0]["data"]["children"][0]["data"]
            comments_raw = data[1]["data"]["children"]

            title    = post_data.get("title", "")
            selftext = post_data.get("selftext", "")
            author   = post_data.get("author", "")
            score    = post_data.get("score", 0)
            sub      = post_data.get("subreddit", "")

            comments = []
            for c in comments_raw[:10]:
                if c.get("kind") == "t1":
                    cd = c["data"]
                    comments.append(f"[{cd.get('author')} | ↑{cd.get('score')}] {cd.get('body','')}")

            content = f"POST BY u/{author} in r/{sub}:\n{selftext}\n\nTOP COMMENTS:\n" + "\n\n".join(comments)
            return {
                "source":  "reddit",
                "title":   title,
                "score":   score,
                "content": content,
            }

        # Subreddit listing
        sub = subreddit_or_url.lstrip("r/").strip()
        url = f"https://www.reddit.com/r/{sub}/{sort}.json?limit={limit}"
        r = session.get(url, timeout=10, headers={"Accept": "application/json"})
        r.raise_for_status()
        data = r.json()

        posts = data["data"]["children"]
        lines = []
        for i, post in enumerate(posts, 1):
            d = post["data"]
            lines.append(
                f"{i}. [{d.get('score')} ↑] {d.get('title')}\n"
                f"   u/{d.get('author')} | {d.get('url')}\n"
                f"   {(d.get('selftext') or '')[:200]}"
            )

        return {
            "source":    "reddit",
            "title":     f"r/{sub} — {sort.upper()} ({len(posts)} posts)",
            "subreddit": sub,
            "sort":      sort,
            "content":   "\n\n".join(lines),
        }
    except Exception as e:
        return {
            "source": "reddit",
            "error":  str(e),
            "hint":   "Reddit's public JSON API sometimes rate-limits. Try --cookies firefox if logged in. For deleted/private subs, nothing can help.",
        }


def scrape_github(repo_or_url: str, session) -> dict:
    """
    Fetch GitHub repo info using the public REST API. No token needed for public repos.
    Optionally reads README.
    """
    try:
        # Normalise input
        if "github.com" in repo_or_url:
            parts = repo_or_url.rstrip("/").split("github.com/")[-1].split("/")
            owner, repo = parts[0], parts[1]
        elif "/" in repo_or_url:
            owner, repo = repo_or_url.split("/", 1)
        else:
            return {"source": "github", "error": "Provide owner/repo or full GitHub URL."}

        api_base = f"https://api.github.com/repos/{owner}/{repo}"

        # Repo metadata
        r = session.get(api_base, timeout=10, headers={"Accept": "application/vnd.github+json"})
        r.raise_for_status()
        d = r.json()

        # README
        readme_text = ""
        try:
            rr = session.get(f"{api_base}/readme", timeout=10,
                             headers={"Accept": "application/vnd.github.raw+json"})
            if rr.status_code == 200:
                readme_text = rr.text[:3000]
        except Exception:
            pass

        content = (
            f"Description: {d.get('description', 'N/A')}\n"
            f"Language: {d.get('language', 'N/A')}\n"
            f"Stars: {d.get('stargazers_count', 0):,}  Forks: {d.get('forks_count', 0):,}  "
            f"Open Issues: {d.get('open_issues_count', 0)}\n"
            f"License: {(d.get('license') or {}).get('name', 'N/A')}\n"
            f"Topics: {', '.join(d.get('topics', []))}\n"
            f"Last push: {d.get('pushed_at', 'N/A')}\n\n"
        )
        if readme_text:
            content += f"README (first 3000 chars):\n{readme_text}"

        return {
            "source":   "github",
            "title":    f"{owner}/{repo}",
            "url":      d.get("html_url"),
            "stars":    d.get("stargazers_count", 0),
            "language": d.get("language", "N/A"),
            "content":  content,
        }
    except Exception as e:
        return {
            "source": "github",
            "error":  str(e),
            "hint":   "GitHub API rate-limits anonymous requests to 60/hour. Set GITHUB_TOKEN env var to raise limit.",
        }


def scrape_twitter(query_or_url: str, session) -> dict:
    """
    Twitter/X scraping. 
    Honest status: The free tier is essentially dead for unauthenticated scraping.
    We try nitter.net mirrors and fall back to a clear explanation.
    """
    # Try public Nitter instances (community-maintained Twitter front-ends)
    NITTER_INSTANCES = [
        "https://nitter.privacydev.net",
        "https://nitter.poast.org",
        "https://nitter.cz",
    ]

    # Detect if URL points to a specific tweet or profile
    is_tweet = "/status/" in query_or_url
    is_profile = query_or_url.startswith("@") or (
        "twitter.com" in query_or_url and "/status/" not in query_or_url
    )

    path = ""
    if "twitter.com" in query_or_url or "x.com" in query_or_url:
        path = "/" + "/".join(query_or_url.split("com/", 1)[-1].split("?")[0].split("/"))
    elif query_or_url.startswith("@"):
        path = f"/{query_or_url.lstrip('@')}"
    else:
        # Treat as search — nitter search
        path = f"/search?q={urllib.parse.quote(query_or_url)}&f=tweets"

    from bs4 import BeautifulSoup

    for instance in NITTER_INSTANCES:
        try:
            url = instance + path
            r = session.get(url, timeout=10)
            if r.status_code == 200 and "nitter" in r.text.lower():
                soup = BeautifulSoup(r.text, "lxml")
                tweets = soup.find_all("div", class_="tweet-content")
                if tweets:
                    lines = [t.get_text(strip=True) for t in tweets[:20]]
                    return {
                        "source":   "twitter",
                        "title":    f"Twitter via {instance}",
                        "instance": instance,
                        "content":  "\n\n".join(f"{i+1}. {l}" for i, l in enumerate(lines)),
                        "note":     "Served via Nitter mirror. Results may be incomplete.",
                    }
        except Exception:
            continue

    # All Nitter instances failed
    return {
        "source": "twitter",
        "error":  "All Nitter mirrors failed or returned no results.",
        "hint": (
            "Twitter/X aggressively blocks scrapers. Options:\n"
            "  1. Pass --cookies chrome/firefox (uses your logged-in session)\n"
            "  2. Use the official Twitter API v2 free tier (1,500 tweets/month)\n"
            "  3. Use a paid proxy service\n"
            "  Nitter instances go up and down — check https://status.d420.de for live instances."
        ),
    }


def scrape_search(query: str, engine: str, session) -> dict:
    """
    Web search without a paid API.
    DuckDuckGo HTML endpoint (no JS needed), or SearXNG public instances.
    """
    from bs4 import BeautifulSoup

    if engine == "ddg":
        try:
            url = "https://html.duckduckgo.com/html/"
            r = session.post(url, data={"q": query, "b": "", "kl": "us-en"}, timeout=15)
            soup = BeautifulSoup(r.text, "lxml")
            results = soup.find_all("div", class_="result__body")

            lines = []
            for res in results[:10]:
                title_el = res.find("a", class_="result__a")
                snippet_el = res.find("a", class_="result__snippet")
                title   = title_el.get_text(strip=True)   if title_el   else ""
                snippet = snippet_el.get_text(strip=True) if snippet_el else ""
                href    = title_el["href"]                if title_el   else ""
                lines.append(f"• {title}\n  {href}\n  {snippet}")

            if lines:
                return {
                    "source":  "search",
                    "engine":  "DuckDuckGo",
                    "query":   query,
                    "content": "\n\n".join(lines),
                }
        except Exception as e:
            pass  # Fall through to error

    # Fallback: SearXNG public instance
    SEARX_INSTANCES = [
        "https://searx.be",
        "https://search.mdosch.de",
        "https://searxng.site",
    ]
    for instance in SEARX_INSTANCES:
        try:
            url = f"{instance}/search"
            r = session.get(url, params={"q": query, "format": "json"}, timeout=10)
            if r.status_code == 200:
                data = r.json()
                results = data.get("results", [])[:10]
                lines = [f"• {res.get('title')}\n  {res.get('url')}\n  {res.get('content','')}" for res in results]
                return {
                    "source":   "search",
                    "engine":   f"SearXNG ({instance})",
                    "query":    query,
                    "content":  "\n\n".join(lines),
                }
        except Exception:
            continue

    return {
        "source": "search",
        "error": "All search engines failed.",
        "hint": "DDG HTML endpoint may be rate-limiting. Try again in a few seconds.",
    }


def scrape_bilibili(url_or_bvid: str, session) -> dict:
    """
    Bilibili video info using the public web API.
    No login required for public videos.
    """
    try:
        # Extract BV ID
        if "bilibili.com" in url_or_bvid:
            bvid = url_or_bvid.split("/video/")[-1].split("/")[0].split("?")[0]
        else:
            bvid = url_or_bvid.strip()

        api = f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}"
        r = session.get(api, timeout=10, headers={
            "Referer": "https://www.bilibili.com",
        })
        d = r.json()

        if d.get("code") != 0:
            return {"source": "bilibili", "error": d.get("message", "API error"), "hint": "Video may be region-locked or require login."}

        info = d["data"]
        content = (
            f"Title: {info.get('title')}\n"
            f"Author: {info.get('owner', {}).get('name')}\n"
            f"Views: {info.get('stat', {}).get('view', 0):,}\n"
            f"Likes: {info.get('stat', {}).get('like', 0):,}\n"
            f"Description: {info.get('desc', '')}\n"
            f"Duration: {info.get('duration', 0)}s\n"
            f"Tags: {', '.join(t.get('tag_name','') for t in info.get('tags', [])[:10])}"
        )
        return {
            "source":  "bilibili",
            "title":   info.get("title"),
            "bvid":    bvid,
            "content": content,
        }
    except Exception as e:
        return {"source": "bilibili", "error": str(e), "hint": "Check the BV ID or URL."}


def scrape_xiaohongshu(query: str, session) -> dict:
    """
    XiaoHongShu (Little Red Book) — honest status.
    XHS has one of the most aggressive anti-bot systems in China.
    Even with cookies, request signing (X-s header) blocks most scraping.
    """
    return {
        "source": "xiaohongshu",
        "error": "XiaoHongShu cannot be reliably scraped without request signing.",
        "hint": (
            "XHS uses a proprietary JS-based request signature (X-s, X-t headers) that:\n"
            "  1. Cannot be replicated in pure Python without a JS runtime\n"
            "  2. Changes frequently (obfuscated JS)\n"
            "  Realistic options:\n"
            "  a) Use Playwright/Selenium to drive a real browser session\n"
            "  b) Use a commercial XHS data API (e.g., RapidAPI has some)\n"
            "  c) Install webeyes as a browser extension (future feature)\n"
            "  This limitation is documented honestly so your agent doesn't silently fail."
        ),
    }


# ─────────────────────────────────────────────
#  DOCTOR COMMAND
# ─────────────────────────────────────────────

def run_doctor():
    """Diagnose all scrapers and report their real status."""
    import importlib

    console.print(Panel.fit(
        "[bold cyan]webeyes doctor[/bold cyan] — Checking all scrapers & dependencies",
        border_style="cyan"
    ))

    # Dependency check
    deps = {
        "requests":               "HTTP client",
        "bs4":                    "HTML parser (beautifulsoup4)",
        "lxml":                   "Fast XML/HTML parser",
        "yt_dlp":                 "YouTube metadata + download",
        "youtube_transcript_api": "YouTube transcript extraction",
        "praw":                   "Reddit API wrapper",
        "browser_cookie3":        "Browser cookie extraction",
        "rich":                   "Terminal UI",
        "click":                  "CLI framework",
        "fake_useragent":         "User-agent rotation [optional]",
    }

    dep_table = Table(title="Python Dependencies", box=box.ROUNDED, show_header=True)
    dep_table.add_column("Package",     style="cyan",  no_wrap=True)
    dep_table.add_column("Purpose",     style="white")
    dep_table.add_column("Status",      style="bold")
    dep_table.add_column("Version",     style="dim")

    for pkg, purpose in deps.items():
        try:
            mod = importlib.import_module(pkg)
            ver = getattr(mod, "__version__", "?")
            dep_table.add_row(pkg, purpose, "[green]✓ OK[/green]", ver)
        except ImportError:
            optional = "optional" in purpose
            dep_table.add_row(
                pkg, purpose,
                "[yellow]⚠ MISSING[/yellow]" if optional else "[red]✗ MISSING[/red]",
                f"pip install {pkg.replace('_','-')}"
            )

    console.print(dep_table)

    # Live scraper tests
    console.print("\n[bold]Live Scraper Tests[/bold] [dim](making real requests)[/dim]\n")

    import requests
    session = make_session()

    tests = [
        ("Webpage (example.com)",     lambda: scrape_webpage("https://example.com", session)),
        ("YouTube transcript",         lambda: scrape_youtube("https://www.youtube.com/watch?v=dQw4w9WgXcQ", session)),
        ("Reddit (r/python, hot)",     lambda: scrape_reddit("python", "hot", 3, session)),
        ("GitHub (openai/openai-python)", lambda: scrape_github("openai/openai-python", session)),
        ("Search DDG (test query)",    lambda: scrape_search("Python web scraping 2024", "ddg", session)),
        ("Twitter/Nitter",             lambda: scrape_twitter("@elonmusk", session)),
        ("Bilibili",                   lambda: scrape_bilibili("BV1GJ411x7h7", session)),
        ("XiaoHongShu",                lambda: scrape_xiaohongshu("test", session)),
    ]

    results_table = Table(title="Scraper Status", box=box.ROUNDED)
    results_table.add_column("Scraper",  style="cyan",  no_wrap=True, width=28)
    results_table.add_column("Status",   style="bold",  width=12)
    results_table.add_column("Note",     style="white", width=55)

    for name, test_fn in tests:
        try:
            with console.status(f"Testing {name}…"):
                res = test_fn()
            if res.get("error"):
                results_table.add_row(name, "[yellow]⚠ PARTIAL[/yellow]", res["error"][:80])
            else:
                preview = (res.get("content") or "")[:60].replace("\n", " ")
                results_table.add_row(name, "[green]✓ LIVE[/green]", preview + "…")
        except Exception as e:
            results_table.add_row(name, "[red]✗ ERROR[/red]", str(e)[:80])

        time.sleep(0.5)  # Be polite

    console.print(results_table)

    # Cookie check
    console.print("\n[bold]Browser Cookie Access[/bold]\n")
    try:
        import browser_cookie3
        browsers_found = []
        for browser, loader in [("Chrome", browser_cookie3.chrome), ("Firefox", browser_cookie3.firefox), ("Edge", browser_cookie3.edge)]:
            try:
                cookies = loader()
                count = len(list(cookies))
                if count > 0:
                    browsers_found.append(f"[green]✓ {browser}[/green] ({count} cookies)")
            except Exception:
                browsers_found.append(f"[dim]✗ {browser} (not found/accessible)[/dim]")
        for b in browsers_found:
            console.print(f"  {b}")
    except ImportError:
        console.print("  [red]✗ browser_cookie3 not installed[/red]")

    console.print(Panel(
        "[bold]Install missing packages:[/bold]\n"
        "  pip install yt-dlp requests beautifulsoup4 browser-cookie3 "
        "youtube-transcript-api rich click lxml fake-useragent\n\n"
        "[bold]To upgrade yt-dlp (do this weekly):[/bold]\n"
        "  pip install -U yt-dlp",
        title="[cyan]Setup Help[/cyan]",
        border_style="dim"
    ))


# ─────────────────────────────────────────────
#  CLI DEFINITION
# ─────────────────────────────────────────────

GLOBAL_OPTS = dict(
    cookies=click.option("--cookies", "-c", default=None,
        metavar="BROWSER",
        help="Load cookies from browser: chrome, firefox, edge, brave"),
    output=click.option("--output", "-o", default="pretty",
        type=click.Choice(["pretty", "json"]),
        help="Output format"),
)

@click.group()
@click.version_option("1.0.0", prog_name="webeyes")
def cli():
    """
    webeyes — Give your AI agent eyes to see the internet.

    Free, open-source scrapers for major platforms.
    No paid API keys required.

    \b
    Quick start:
      python webeyes.py doctor
      python webeyes.py webpage https://example.com
      python webeyes.py youtube https://youtube.com/watch?v=xxx
      python webeyes.py reddit python --sort hot
      python webeyes.py search "your query"
    """
    pass


@cli.command()
def doctor():
    """Check all scrapers, dependencies, and browser cookie access."""
    run_doctor()


@cli.command()
@click.argument("url")
@click.option("--cookies", "-c", default=None, help="Browser to load cookies from")
@click.option("--output",  "-o", default="pretty", type=click.Choice(["pretty","json"]))
def webpage(url, cookies, output):
    """Scrape any public webpage and extract its text content."""
    session = make_session(cookies)
    result = scrape_webpage(url, session)
    print_result(result, output)


@cli.command()
@click.argument("url")
@click.option("--cookies", "-c", default=None, help="Browser to load cookies from")
@click.option("--output",  "-o", default="pretty", type=click.Choice(["pretty","json"]))
def youtube(url, cookies, output):
    """
    Fetch YouTube video metadata and transcript.

    \b
    Examples:
      python webeyes.py youtube https://youtube.com/watch?v=dQw4w9WgXcQ
      python webeyes.py youtube https://youtu.be/dQw4w9WgXcQ --output json
    """
    session = make_session(cookies)
    result = scrape_youtube(url, session)
    print_result(result, output)


@cli.command()
@click.argument("subreddit_or_url")
@click.option("--sort",   "-s", default="hot", type=click.Choice(["hot","new","top","rising"]))
@click.option("--limit",  "-l", default=10, type=int, help="Number of posts")
@click.option("--cookies","-c", default=None, help="Browser to load cookies from")
@click.option("--output", "-o", default="pretty", type=click.Choice(["pretty","json"]))
def reddit(subreddit_or_url, sort, limit, cookies, output):
    """
    Fetch Reddit posts from a subreddit or a specific post URL.

    \b
    Examples:
      python webeyes.py reddit python --sort hot --limit 5
      python webeyes.py reddit https://reddit.com/r/python/comments/xxx/
    """
    session = make_session(cookies)
    result = scrape_reddit(subreddit_or_url, sort, limit, session)
    print_result(result, output)


@cli.command()
@click.argument("repo_or_url")
@click.option("--cookies","-c", default=None, help="Browser to load cookies from")
@click.option("--output", "-o", default="pretty", type=click.Choice(["pretty","json"]))
def github(repo_or_url, cookies, output):
    """
    Fetch GitHub repo info and README.

    \b
    Examples:
      python webeyes.py github openai/openai-python
      python webeyes.py github https://github.com/anthropics/anthropic-sdk-python
    """
    session = make_session(cookies)
    result = scrape_github(repo_or_url, session)
    print_result(result, output)


@cli.command()
@click.argument("query_or_url")
@click.option("--cookies","-c", default=None, help="Browser to load cookies from")
@click.option("--output", "-o", default="pretty", type=click.Choice(["pretty","json"]))
def twitter(query_or_url, cookies, output):
    """
    Scrape Twitter/X via Nitter mirrors.

    \b
    Note: Twitter aggressively blocks scrapers. This uses public
    Nitter mirrors which go up and down. Pass --cookies chrome
    to use your logged-in browser session for better results.

    \b
    Examples:
      python webeyes.py twitter @elonmusk
      python webeyes.py twitter "Python programming" --cookies firefox
      python webeyes.py twitter https://twitter.com/openai/status/xxx
    """
    session = make_session(cookies)
    result = scrape_twitter(query_or_url, session)
    print_result(result, output)


@cli.command()
@click.argument("query")
@click.option("--engine", "-e", default="ddg", type=click.Choice(["ddg","searx"]))
@click.option("--cookies","-c", default=None, help="Browser to load cookies from")
@click.option("--output", "-o", default="pretty", type=click.Choice(["pretty","json"]))
def search(query, engine, cookies, output):
    """
    Search the web without a paid API key.

    Uses DuckDuckGo HTML endpoint (default) or public SearXNG instances.

    \b
    Examples:
      python webeyes.py search "best Python libraries 2024"
      python webeyes.py search "AI news" --engine searx
    """
    session = make_session(cookies)
    result = scrape_search(query, engine, session)
    print_result(result, output)


@cli.command()
@click.argument("url_or_bvid")
@click.option("--cookies","-c", default=None, help="Browser to load cookies from")
@click.option("--output", "-o", default="pretty", type=click.Choice(["pretty","json"]))
def bilibili(url_or_bvid, cookies, output):
    """
    Fetch Bilibili video metadata.

    \b
    Examples:
      python webeyes.py bilibili BV1GJ411x7h7
      python webeyes.py bilibili https://www.bilibili.com/video/BV1GJ411x7h7
    """
    session = make_session(cookies)
    result = scrape_bilibili(url_or_bvid, session)
    print_result(result, output)


@cli.command()
@click.argument("query")
@click.option("--output", "-o", default="pretty", type=click.Choice(["pretty","json"]))
def xiaohongshu(query, output):
    """
    XiaoHongShu (Little Red Book) — see doctor output for honest status.
    """
    result = scrape_xiaohongshu(query, None)
    print_result(result, output)


@cli.command()
@click.argument("url")
@click.option("--cookies","-c", default=None, help="Browser to load cookies from")
@click.option("--output", "-o", default="pretty", type=click.Choice(["pretty","json"]))
def auto(url, cookies, output):
    """
    Auto-detect platform from URL and route to the right scraper.

    \b
    Examples:
      python webeyes.py auto https://youtube.com/watch?v=xxx
      python webeyes.py auto https://reddit.com/r/python
      python webeyes.py auto https://github.com/openai/openai-python
      python webeyes.py auto https://twitter.com/openai
    """
    session = make_session(cookies)
    u = url.lower()

    if "youtube.com" in u or "youtu.be" in u:
        result = scrape_youtube(url, session)
    elif "reddit.com" in u:
        result = scrape_reddit(url, "hot", 10, session)
    elif "github.com" in u:
        result = scrape_github(url, session)
    elif "twitter.com" in u or "x.com" in u:
        result = scrape_twitter(url, session)
    elif "bilibili.com" in u:
        result = scrape_bilibili(url, session)
    elif "xiaohongshu.com" in u or "xhs.link" in u:
        result = scrape_xiaohongshu(url, session)
    else:
        result = scrape_webpage(url, session)

    print_result(result, output)


if __name__ == "__main__":
    cli()
