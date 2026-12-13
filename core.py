"""Find blog topics competitors cover that you don't. No AI API."""
import datetime, gzip, html, io, ipaddress, re, socket, time
from difflib import SequenceMatcher
from urllib.parse import urljoin, urlparse, unquote
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree

import requests
from bs4 import BeautifulSoup

AGENT = "TopicGapFinder/1.0"
MAX_BYTES = 5_000_000
SKIP = {"category", "categories", "tag", "tags", "author", "page", "feed"}
STOP = set("""a an the and or but of to in on for with without your you i my me we our is are am be
it its this that how what why when where which who do does can should will yes no vs versus guide
tips best top ultimate complete simple actually really real here heres more than into from about
if so not just them they their there way ways things thing get getting make making one""".split())


def check_public(url):
    """Refuse addresses inside a private network (the app may be public)."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError(f"Not a web address: {url}")
    for info in socket.getaddrinfo(p.hostname, None):
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise ValueError(f"Blocked private address: {url}")


def fetch(url):
    """Return (bytes, headers) or None."""
    try:
        for _ in range(5):
            check_public(url)
            r = requests.get(url, headers={"User-Agent": AGENT}, timeout=15,
                             allow_redirects=False, stream=True)
            if r.is_redirect:
                url = urljoin(url, r.headers["Location"])
                continue
            if r.status_code != 200:
                return None
            body = r.raw.read(MAX_BYTES, decode_content=True)
            if body[:2] == b"\x1f\x8b":
                body = gzip.GzipFile(fileobj=io.BytesIO(body)).read(MAX_BYTES)
            return body, r.headers
    except (requests.RequestException, ValueError, OSError):
        return None
    return None


def slug_title(url):
    slug = unquote(urlparse(url).path.rstrip("/").split("/")[-1])
    slug = re.sub(r"\.(html?|php)$", "", slug)
    return re.sub(r"[-_]+", " ", slug).strip().capitalize()


def is_post(url, host, marker):
    p = urlparse(url)
    parts = [x for x in p.path.split("/") if x]
    if re.search(r"\.(xml|gz|json|txt|pdf|jpe?g|png|webp)$", p.path, re.I):
        return False
    if p.netloc.removeprefix("www.") != host or SKIP & set(parts):
        return False
    markers = {marker} if marker else {"blog", "posts"}
    return any(x in markers for x in parts[:-1])


def from_wordpress(blog):
    posts = {}
    for page in range(1, 11):
        got = fetch(f"{blog}wp-json/wp/v2/posts?per_page=100&page={page}&_fields=title,link")
        if not got:
            break
        try:
            rows = requests.models.complexjson.loads(got[0])
            for row in rows:
                posts[row["link"]] = html.unescape(row["title"]["rendered"])
        except (ValueError, KeyError, TypeError):
            break
        if len(rows) < 100:
            break
    return posts


def from_sitemaps(queue, host, marker, allowed):
    posts, seen = {}, set()
    while queue and len(seen) < 25:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        got = fetch(url) if allowed(url) else None
        if not got or b"<!DOCTYPE" in got[0][:1000].upper():
            continue
        try:
            root = ElementTree.fromstring(got[0])
        except ElementTree.ParseError:
            continue
        locs = [e.text.strip() for e in root.iter() if e.tag.endswith("}loc") and e.text
                and "image" not in e.tag]
        if root.tag.endswith("sitemapindex"):
            queue.extend(locs)
        else:
            posts.update({u: slug_title(u) for u in locs if is_post(u, host, marker)})
    return posts


def from_page(blog, host, marker):
    got = fetch(blog)
    if not got:
        return {}
    posts = {}
    for a in BeautifulSoup(got[0], "html.parser").find_all("a", href=True):
        url = urljoin(blog, a["href"]).split("#")[0]
        if is_post(url, host, marker):
            text = a.get_text(" ", strip=True)
            better = text if len(text.split()) >= 4 and len(text) < 120 else slug_title(url)
            if len(better) > len(posts.get(url, "")):
                posts[url] = better
    return posts


def get_posts(blog):
    """Return ({url: title}, note)."""
    blog = blog.strip()
    if "://" not in blog:
        blog = "https://" + blog
    blog = blog.rstrip("/") + "/"
    p = urlparse(blog)
    root = f"{p.scheme}://{p.netloc}/"
    host = p.netloc.removeprefix("www.")
    parts = [x for x in p.path.split("/") if x]
    marker = parts[-1] if parts else None

    robots = RobotFileParser()
    got = fetch(root + "robots.txt")
    lines = got[0].decode("utf-8", "ignore").splitlines() if got else []
    robots.parse(lines)
    allowed = lambda u: robots.can_fetch(AGENT, u)
    if not allowed(blog):
        return {}, "blocked by the site's robots.txt"

    posts = from_wordpress(blog)
    if posts:
        return posts, "WordPress"
    maps = [l.split(":", 1)[1].strip() for l in lines if l.lower().startswith("sitemap:")]
    maps += [root + "sitemap.xml", blog + "sitemap.xml", root + "sitemap_index.xml"]
    posts = from_sitemaps(maps, host, marker, allowed)
    if posts:
        return posts, "sitemap"
    posts = from_page(blog, host, marker)
    return posts, "links on the page" if posts else "no posts found"


def stem(word):
    for end in ("ing", "es", "s", "ed"):
        if word.endswith(end) and len(word) - len(end) >= 3:
            return word[: -len(end)]
    return word


def words(title):
    return {stem(w) for w in re.findall(r"[a-z]+", title.lower()) if w not in STOP}


def similarity(a, b):
    wa, wb = words(a), words(b)
    overlap = len(wa & wb) / len(wa | wb) if wa | wb else 0
    return max(overlap, SequenceMatcher(None, a.lower(), b.lower()).ratio() * 0.8)


def keyword(title):
    """Cut a title down to a search-like phrase."""
    t = re.split(r"\s*(?::|\||\(|\?|\s[-–—]\s)", title.lower().replace("’", "'"))[0]
    t = re.sub(r"\b(in )?20\d\d\b|\b\d+\+?\b", " ", t)
    t = re.sub(r"\b(the )?(ultimate|complete|simple|practical|beginner's|best|top)( guide( to)?)?\b", " ", t)
    t = re.sub(r"[^a-z' ]", " ", t)
    return " ".join(t.split()[:8])


def title_idea(kw, year=None):
    year = year or datetime.date.today().year
    small = {"a", "an", "the", "to", "of", "in", "on", "for", "and", "or", "with", "over", "vs"}
    name = " ".join(w if i and w in small else w.capitalize() for i, w in enumerate(kw.split()))
    if re.search(r"\balternatives?\b", kw):
        thing = re.sub(r"\balternatives?\b", "", name, flags=re.I).strip()
        return f"Best {thing} Alternatives in {year}"
    if kw.startswith("how to "):
        return f"{name}: A Step-by-Step Guide"
    if re.match(r"(is|are|can|do|does|should|am)\b", kw):
        return f"{name}? What to Know"
    if kw.startswith("signs "):
        return f"{name}: What to Look For"
    if kw.startswith(("why ", "what ", "when ", "where ", "how ")):
        return f"{name}? A Clear Answer"
    if re.search(r"\b(vs|versus)\b", kw):
        return f"{name}: Which One Suits You?"
    if re.search(r"\b(questions|starters|ideas|topics)\b", kw):
        return f"{name} That Keep a Chat Going"
    return f"{name}: A Practical Guide"


def find_gaps(mine, competitors, cutoff=0.45):
    """mine: list of titles. competitors: {site: {url: title}}."""
    groups = []
    for site, posts in competitors.items():
        for url, title in posts.items():
            kw = keyword(title)
            brand = site.split(".")[0]
            if len(kw.split()) < 2 or brand in re.sub(r"[^a-z]", "", kw):
                continue
            for g in groups:
                if similarity(kw, g["kw"]) >= 0.6:
                    g["sites"].add(site)
                    break
            else:
                groups.append({"kw": kw, "title": title, "url": url, "sites": {site}})
    rows = []
    for g in groups:
        score, close = max(((max(similarity(g["kw"], keyword(m)), similarity(g["title"], m)), m)
                            for m in mine), default=(0, ""))
        if score >= cutoff:
            continue
        rows.append({
            "Keyword": g["kw"],
            "Title idea": title_idea(g["kw"]),
            "Competitors covering it": len(g["sites"]),
            "Seen on": ", ".join(sorted(g["sites"])),
            "Their title": g["title"],
            "Their URL": g["url"],
            "Your closest post": close if len(words(close) & words(g["title"])) >= 2 else "",
        })
    return sorted(rows, key=lambda r: (-r["Competitors covering it"], r["Keyword"]))


def suggest(query):
    """Google autocomplete (free, unofficial). None means the request failed."""
    try:
        r = requests.get("https://suggestqueries.google.com/complete/search",
                         params={"client": "firefox", "hl": "en", "q": query},
                         headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        r.raise_for_status()
        return [s.lower() for s in r.json()[1]]
    except (requests.RequestException, ValueError, IndexError, TypeError):
        return None


def add_keywords(rows, mine, lookup=suggest, limit=100, pause=0.3):
    """Replace each rough phrase with one people search for, and rank the ideas."""
    out, used = [], set()
    for row in rows[:limit]:
        rough = row["Keyword"]
        found, failed = [], False
        for query in dict.fromkeys([rough, " ".join(rough.split()[:4]), " ".join(rough.split()[:3])]):
            result = lookup(query)
            time.sleep(pause)
            if result is None:
                failed = True
                break
            found = [s for s in result if len(words(s) & words(rough)) >= 0.7 * len(words(rough))]
            if found:
                break
        kw = max(found, key=lambda s: similarity(s, rough)) if found else rough
        if kw in used or any(similarity(kw, keyword(m)) >= 0.7 for m in mine):
            continue
        used.add(kw)
        sites = row["Competitors covering it"]
        if failed:
            priority = "Not checked"
        elif not found:
            priority = "Low"
        else:
            priority = "High" if sites > 1 or len(found) >= 5 else "Medium"
        out.append({**row, "Keyword": kw, "Title idea": title_idea(kw), "Priority": priority,
                    "Related searches": ", ".join(s for s in found if s != kw)})
    order = {"High": 0, "Medium": 1, "Low": 2, "Not checked": 3}
    first = ["Keyword", "Priority", "Title idea", "Related searches"]
    out.sort(key=lambda r: (order[r["Priority"]], -r["Competitors covering it"]))
    return [{**{k: r[k] for k in first}, **r} for r in out]
