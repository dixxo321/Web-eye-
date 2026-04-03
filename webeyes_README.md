# webeyes 👁️

**Give your AI agent eyes to see the internet.**

A modular, free, open-source CLI scraping toolkit for AI agents (Claude, Cursor, etc.).  
No paid API keys. No proprietary services. Uses your own browser cookies for gated content.

---

## Installation

```bash
# Clone or download webeyes.py
pip install -r requirements.txt

# Or install manually:
pip install yt-dlp requests beautifulsoup4 browser-cookie3 youtube-transcript-api rich click lxml
```

---

## Usage

```bash
# Check all scrapers are working
python webeyes.py doctor

# Auto-detect platform from URL
python webeyes.py auto https://youtube.com/watch?v=dQw4w9WgXcQ
python webeyes.py auto https://github.com/openai/openai-python
python webeyes.py auto https://reddit.com/r/python

# Specific commands
python webeyes.py webpage  https://example.com
python webeyes.py youtube  https://youtube.com/watch?v=xxx
python webeyes.py reddit   python --sort hot --limit 5
python webeyes.py github   openai/openai-python
python webeyes.py twitter  @elonmusk
python webeyes.py search   "your query" --engine ddg
python webeyes.py bilibili BV1GJ411x7h7

# Use your browser cookies (for login-gated content)
python webeyes.py youtube  https://... --cookies chrome
python webeyes.py reddit   learnprogramming --cookies firefox

# Get raw JSON output (pipe to your agent)
python webeyes.py youtube  https://... --output json
python webeyes.py search   "AI news" --output json | jq '.content'
```

---

## For AI Agents

**Claude / Cursor system prompt snippet:**

```
You have access to webeyes.py — a CLI tool for scraping web content.
Usage: python webeyes.py <command> <args> [--output json]

Commands: auto, webpage, youtube, reddit, github, twitter, search, bilibili
Always use --output json when calling this tool programmatically.
Use the `auto` command if unsure of the platform.
Run `doctor` first if a scraper fails to diagnose the issue.
```

**Example agent call (Python subprocess):**

```python
import subprocess, json

def webeyes(command: str, *args, cookies: str = None) -> dict:
    cmd = ["python", "webeyes.py", command, *args, "--output", "json"]
    if cookies:
        cmd += ["--cookies", cookies]
    result = subprocess.run(cmd, capture_output=True, text=True)
    return json.loads(result.stdout)

# Usage
data = webeyes("youtube", "https://youtube.com/watch?v=xxx")
print(data["content"])  # transcript + description

data = webeyes("search", "best Python tutorials 2024")
print(data["content"])  # search results

data = webeyes("auto", "https://github.com/openai/openai-python")
print(data["content"])  # repo info + README
```

---

## Platform Status (honest)

| Platform       | Status   | Notes                                              |
|----------------|----------|----------------------------------------------------|
| Any Webpage    | ✅ Works  | Reads public HTML, extracts article text           |
| YouTube        | ✅ Works  | Metadata + transcript via yt-dlp + transcript API  |
| Reddit         | ✅ Works  | Public JSON API (no auth needed for public subs)   |
| GitHub         | ✅ Works  | Public REST API (60 req/hr anon)                   |
| Web Search     | ✅ Works  | DuckDuckGo HTML or public SearXNG                  |
| Bilibili       | ✅ Works  | Public API for video metadata                      |
| Twitter/X      | ⚠️ Partial | Via Nitter mirrors (unreliable). Use --cookies     |
| XiaoHongShu    | ❌ Blocked | Request signing makes Python scraping impractical  |

---

## Keeping It Working

- **Update yt-dlp weekly:** `pip install -U yt-dlp`  
  YouTube actively breaks scrapers. yt-dlp updates constantly.
- **Twitter:** Nitter instances go down regularly. Check https://status.d420.de for live ones.
- **Rate limits:** The tool adds polite delays. Don't hammer any platform.

---

## License

MIT — Use freely. Don't be evil.
