#!/usr/bin/env python3

"""Daily digest of AI-crawler activity in the nginx access log.

Scans nginx's access log(s) for the User-Agent strings of known
AI-training/AI-search crawlers (GPTBot, ClaudeBot, CCBot, &c.), tallies what
each one fetched in a trailing window (default 24h), and files a dated summary.
Written for the An_Algorithmic_Lucidity VPS, where nginx logs to
/var/log/nginx/access.log* in the `combined_extended` format -- nginx's stock
`combined`, unchanged, plus two appended fields: "$host"
"$sent_http_content_type" (see conf.d/common_log_formats.conf).

The Content-Type field is what makes a Markdown *content negotiation* visible:
it's served by try_files without rewriting the request, so `GET
/blog/2016/Jun/foo/` with `Accept: text/markdown` is otherwise
indistinguishable in the log from the same URL fetched as HTML. Both extra
fields are parsed as optional, so rotated archives written under plain
`combined` still work -- negotiated fetches in those simply can't be seen and
count as HTML.

SECOND SITE ON THIS BOX
-----------------------
Nothing here assumes one site, but the defaults describe this one. When another
blog moves onto the VPS:

  * If it writes its own access log (the tidy option -- give its server block
    its own `access_log /var/log/nginx/<site>.access.log combined_extended;`),
    just run a second copy of this job with --log-glob and --site.
  * If it shares this access log, lines are attributed by the logged $host,
    which by default must match --site (so a second copy run with --site
    other.example filters itself; no separate flag to forget). Pass --host to
    name a different host, or --host "" to count every site in the log. Lines
    predating `combined_extended` have no host field and are always kept,
    since they can only be this site's.
  * If it's mounted somewhere other than /blog, pass --blog-prefix (a blog
    served at the domain root wants --blog-prefix ""). Every path-structural
    rule derives from that and ARTICLE_PATTERN (below), so if its permalinks
    are shaped differently too, ARTICLE_PATTERN is the one constant to edit.

To run several, give the one oneshot unit an extra ExecStart line per site
(they run in order, sharing the timer; prefix it with "-" so one site's
failure doesn't mark the whole job failed), or copy the .service and .timer
if the runs ought to be isolated.

WHAT THIS CAN AND CAN'T TELL YOU
--------------------------------
This only sees crawlers that *honestly self-identify* by User-Agent -- which is
exactly the set of well-behaved training/search bots you'd want to watch. A
scraper that spoofs an ordinary browser UA (or lies and claims to be Googlebot)
will not show up here. And a log line means a *fetch happened*, not that the
bytes were necessarily used to train anything. Treat this as "who's politely
crawling me," not "have I been scraped," which is unknowable from logs alone.

Self-identifying bots that aren't in BOTS get a short UNRECOGNIZED BOTS section
at the end (token, request count, a sample UA), so a crawler missing from the
list shows up as a candidate instead of disappearing.

The list of crawlers lives in BOTS below; add or prune to taste. Note the class
of AI training this approach structurally cannot see: Google-Extended and
Applebot-Extended are robots.txt *tokens*, not User-Agents. No request ever
carries them -- they govern what a vendor may do with bytes its ordinary
crawler (Googlebot, Applebot) already fetched. So a Googlebot hit destined for
Gemini training and one destined for the search index are identical in the log,
and no amount of UA matching will separate them. See the note above BOTS.

Stdlib only (no venv needed); safe to run as root or any user that can read the
logs. Robust to logrotate: it reads access.log, access.log.1, and rotated .gz
archives, and filters by each line's own timestamp rather than trusting which
file a line landed in.

OUTPUT
------
Each run writes its digest to ARCHIVE_DIR as <site>-<YYYY-MM-DD>.txt and prints
a one-line summary (so a healthy timer is visible in the journal without the
whole report going there). --stdout prints the report too; --archive-dir ""
turns the file off and prints instead.

The point of running it on a timer even though nothing emails you: nginx's
access logs rotate away (Debian's default is daily, 14 kept), so without a
standing job there is no way to ask in October what the crawlers were doing in
July -- the data is simply gone. These digests outlive the logs they came from.
Read them whenever you're curious:

      ls /var/log/ai-bot-digest/
      less /var/log/ai-bot-digest/zackmdavis.net-2026-07-25.txt
      grep -l ClaudeBot /var/log/ai-bot-digest/*   # which days had ClaudeBot

Nothing prunes them: ~13KB/day is a few MB/year, not worth managing. They do
outlast the access logs they came from, which is mildly nice if you ever want
to compare months. If a cap is ever wanted, a tmpfiles.d age sweep fits better
than logrotate, whose rename-the-active-file model doesn't suit dated files:

      # /etc/tmpfiles.d/ai-bot-digest.conf
      d /var/log/ai-bot-digest 0755 root root 365d

DEPLOY
------
  1. Copy to the VPS (it does not need the blog's venv):
         scp provisioning/ai_bot_digest.py blogmistress@zackmdavis.net:~/
         # then, on the box, somewhere on root's path:
         sudo install -m 0755 ai_bot_digest.py /usr/local/bin/ai_bot_digest
  2. Install the units in provisioning/systemd/ (see SYSTEMD below).

  Test it by hand first -- print a week's worth without writing a file:
         ai_bot_digest --stdout --archive-dir "" --window-hours 168

SYSTEMD  (preferred over cron on a systemd box: `journalctl -u ai-bot-digest`
          shows every run, and a failure is visible in `systemctl list-timers`)
------------------------------------------------------------------------------
  The unit files live in provisioning/systemd/ next to this script, so they're
  version-controlled rather than pasted from a comment:

        sudo install -m 0644 provisioning/systemd/ai-bot-digest.service \\
                             provisioning/systemd/ai-bot-digest.timer \\
                             /etc/systemd/system/
        sudo systemctl daemon-reload
        sudo systemctl enable --now ai-bot-digest.timer
        sudo systemctl start ai-bot-digest.service   # fire once now to test
        journalctl -u ai-bot-digest -n 20            # confirm it ran clean

CRON alternative
----------------
  # crontab of a user that can read the logs
  0 8 * * *  /usr/local/bin/ai_bot_digest
"""

import argparse
import glob
import gzip
import os
import re
import sys
import textwrap
from collections import Counter
from datetime import datetime, timedelta, timezone

# --- configuration (command-line flags override these) -----------------------

LOG_GLOB = "/var/log/nginx/access.log*"
WINDOW_HOURS = 24

# The site this run reports on: the label in the subject and header, and by
# default also the logged $host a line must carry to count (see host_matches).
# The filter was once opt-in, with a docstring note to switch it on "when a
# second site moves onto the box". One did, on 2026-09-27, nobody remembered,
# and days of digests silently counted both blogs. Hence on by default:
# HOST = None means "same as SITE"; "" means don't filter.
SITE = "zackmdavis.net"
HOST = None

# Where the Pelican blog is mounted, and how its article permalinks are shaped.
# Everything path-structural is derived from these two, so pointing this script
# at a differently-organized site is configuration rather than surgery -- see
# the SECOND SITE note in the module docstring.
BLOG_PREFIX = "/blog"
# Article permalinks are /blog/YYYY/Mon/slug/ (ARTICLE_URL in pelicanconf.py),
# optionally with the .md source alternative or an explicit index.html.
ARTICLE_PATTERN = (r"/(?P<year>\d{4})/(?P<month>[A-Za-z]{3}|\d{2})/"
                   r"(?P<slug>[^/]+?)(?P<md>\.md)?/?(?:index\.html)?$")

# Per-crawler cap on listed pages (0 = list everything). Keeps a bot that swept
# the entire archive from turning the digest into thousands of lines.
MAX_PAGES = 30

# Archive/tag pages are listed by name only when a crawler touched at most this
# many distinct ones. Past that it's walking the navigation graph, and the list
# would be most of the site's ~255 index pages -- the breakdown by kind (tag,
# month, ...) with distinct counts says everything the names would.
MAX_NAV_LISTED = 8

# Where each run's digest is filed, as <site>-<YYYY-MM-DD>.txt. Set to "" (or
# pass --archive-dir "") to just print instead.
ARCHIVE_DIR = "/var/log/ai-bot-digest"

# Known AI-training / AI-search crawlers, matched (case-insensitively) as
# substrings of the User-Agent. First match wins, so keep specific labels above
# generic patterns.
#
# Deliberately absent: Google-Extended and Applebot-Extended. Those are
# robots.txt *tokens*, not User-Agents -- they're how a site opts out of having
# its content used for Gemini / Apple Intelligence training, but no request ever
# carries them, because the fetching is done by the vendor's ordinary crawler
# (Googlebot, Applebot). Listing them here would be a pattern that can never
# match, and worse, would imply this digest can see AI-training use by Google or
# Apple. It can't: for those two, whether crawled bytes reach a training run is
# decided after the fetch, by a control surface that leaves no trace in an
# access log. Nothing here can distinguish a Googlebot search crawl from a
# Googlebot fetch destined for Gemini.
BOTS = [
    ("GPTBot (OpenAI, training)",        r"GPTBot"),
    ("ChatGPT-User (OpenAI, on-demand)", r"ChatGPT-User"),
    ("OAI-SearchBot (OpenAI, search)",   r"OAI-SearchBot"),
    # Anthropic runs three distinct crawlers, per its crawler docs: ClaudeBot
    # collects training data, Claude-User fetches a page because a human asked
    # Claude about it, Claude-SearchBot builds a search index. Only the first is
    # pretraining. (Claude-Web and anthropic-ai are older UAs, kept because
    # impostors still wear them -- see the scanner section.)
    ("ClaudeBot (Anthropic, training)",  r"ClaudeBot"),
    ("Claude-User (Anthropic, on-demand)", r"Claude-User"),
    ("Claude-SearchBot (Anthropic, search)", r"Claude-SearchBot"),
    ("Claude-Web (Anthropic)",           r"Claude-Web"),
    ("anthropic-ai (Anthropic)",         r"anthropic-ai"),
    # Google's non-search crawler: fetches for product/R&D purposes rather than
    # the web index ("one-off crawls for internal research and development,"
    # per Google's crawler docs). A real User-Agent, unlike Google-Extended --
    # see the note above BOTS about why that one isn't listed here.
    ("GoogleOther (Google, non-search)", r"GoogleOther"),
    ("CCBot (Common Crawl)",             r"CCBot"),
    ("PerplexityBot",                    r"PerplexityBot"),
    ("Perplexity-User",                  r"Perplexity-User"),
    ("Bytespider (ByteDance)",           r"Bytespider"),
    # Amazon split its search crawler off as Amzn-SearchBot ("does not crawl
    # content for generative AI model training"), leaving Amazonbot as the one
    # that "may be used to train Amazon AI models" (developer.amazon.com/amazonbot).
    ("Amazonbot (Amazon, training)",     r"Amazonbot"),
    ("Amzn-SearchBot (Amazon, search)",  r"Amzn-SearchBot"),
    ("Amzn-User (Amazon, on-demand)",    r"Amzn-User"),
    ("Applebot",                         r"Applebot"),
    ("Meta / Facebook AI",               r"Meta-ExternalAgent|meta-externalfetcher|FacebookBot"),
    ("cohere-ai (Cohere)",               r"cohere-ai"),
    # Same training / search / on-demand split as Anthropic's, each per the
    # operator's own crawler page (kimi.ai/policies/kimi-crawlers,
    # docs.mistral.ai/robots, sbintuitions.co.jp/en/bot).
    ("KimiBot (Moonshot, training)",     r"KimiBot"),
    ("Kimi-SearchBot (Moonshot, search)", r"Kimi-SearchBot"),
    ("Kimi-User (Moonshot, on-demand)",  r"Kimi-User"),
    ("MistralAI-Training (Mistral)",     r"MistralAI-Training"),
    ("MistralAI-Index (Mistral, search)", r"MistralAI-Index"),
    ("MistralAI-User (Mistral, on-demand)", r"MistralAI-User"),
    # allenai.org/crawler documents only AI2Bot; the pattern also catches the
    # Ai2Bot-Dolma and AI2Bot-DeepResearchEval variants on the community list.
    ("AI2Bot (Ai2, training)",           r"AI2Bot"),
    ("SBIntuitionsBot (SoftBank, training)", r"SBIntuitionsBot"),
    ("SBIntuitions-SearchBot (SoftBank)", r"SBIntuitions-SearchBot"),
    # Tokens with no first-party documentation found (as of 2026-10-27), only
    # third-party directories and ai.robots.txt. Listed so a visit is seen: one
    # showing up here is evidence the token is real, which is the bar for
    # considering it for the robots.txt diary group.
    ("QwenBot (Alibaba, unverified)",    r"QwenBot|TongyiBot"),
    ("DeepSeekBot (unverified)",         r"DeepSeekBot"),
    ("Grok / xAI (unverified)",          r"GrokBot|xAI-Grok|xAI-SearchBot|Grok-DeepSearch"),
    ("cohere-training-data-crawler (Cohere, unverified)", r"cohere-training-data-crawler"),
    ("MoonshotBot / Kimi-Agent (unverified)", r"MoonshotBot|Kimi-Agent"),
    ("Hunyuan (Tencent, unverified)",    r"Hunyuan"),
    ("ERNIEBot / YiyanBot (Baidu, unverified)", r"ERNIEBot|YiyanBot"),
    ("PanguBot (Huawei, unverified)",    r"PanguBot"),
    ("DoubaoBot / TikTokSpider (ByteDance, unverified)", r"DoubaoBot|TikTokSpider"),
    ("ChatGLM-Spider (Zhipu, unverified)", r"ChatGLM-Spider"),
    ("YiBot (01.ai, unverified)",        r"\bYiBot"),
    ("Diffbot",                          r"Diffbot"),
    ("YouBot (You.com)",                 r"YouBot"),
    ("Timpibot",                         r"Timpibot"),
    ("ImagesiftBot",                     r"ImagesiftBot"),
    ("Omgili / Webz.io",                 r"[Oo]mgili"),
    ("PetalBot (Huawei)",                r"PetalBot"),
    ("DataForSeoBot",                    r"DataForSeoBot"),
]
BOTS = [(label, re.compile(pattern, re.IGNORECASE)) for label, pattern in BOTS]

# Any other self-declared crawler: the first User-Agent token containing one of
# these words. Not for attribution -- for noticing. BOTS is hand-maintained, and
# an unlisted UA used to be dropped without a trace, which is how KimiBot,
# MistralAI-Training and AI2Bot went months without being in either robots.txt
# or these digests. Matching a token rather than the whole UA groups versions
# and IPs of one crawler under one name.
BOTLIKE_RE = re.compile(r"[\w.-]*(?:bot|crawl|spider|scrap|fetch)[\w.-]*",
                        re.IGNORECASE)
# Recognized crawlers that aren't AI (search engines, SEO tools, link
# previewers): totalled in one line rather than listed, so the section stays
# about unknowns. Grow it from what the section actually shows.
NOT_AI_RE = re.compile(
    r"^(Googlebot|AdsBot-Google|Storebot-Google|bingbot|BingPreview|YandexBot|"
    r"YandexImages|DuckDuckBot|Baiduspider|SeznamBot|Qwantbot|AhrefsBot|"
    r"SemrushBot|MJ12bot|DotBot|BLEXBot|Twitterbot|Slackbot|Discordbot|"
    r"TelegramBot|LinkedInBot|Pinterestbot|redditbot)", re.IGNORECASE)
MAX_UNRECOGNIZED = 25

# nginx "combined" log format:
#   $remote_addr - $remote_user [$time_local] "$request" $status
#   $body_bytes_sent "$http_referer" "$http_user_agent"
# ...plus, since conf.d/common_log_formats.conf (the `combined_extended`
# format), a trailing "$host" "$sent_http_content_type". A combined line is a
# strict prefix of an extended one, so the extras are optional groups here --
# that's what lets this single pattern read both the current logs and the
# plain-combined rotated archives beside them.
LINE_RE = re.compile(
    r'^(?P<ip>\S+) \S+ \S+ \[(?P<time>[^\]]+)\] '
    r'"(?P<request>[^"]*)" (?P<status>\d{3}) \S+ '
    r'"[^"]*" "(?P<ua>[^"]*)"'
    r'(?: "(?P<host>[^"]*)")?(?: "(?P<ctype>[^"]*)")?'
)
# Parse the timestamp without depending on the process locale (strptime's %b is
# locale-sensitive; server logs are always English month abbreviations).
TIME_RE = re.compile(
    r'(?P<d>\d{2})/(?P<b>\w{3})/(?P<Y>\d{4}):'
    r'(?P<H>\d{2}):(?P<M>\d{2}):(?P<S>\d{2}) (?P<sign>[+-])(?P<oh>\d{2})(?P<om>\d{2})'
)
MONTHS = {m: i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
     "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], start=1)}


def parse_time(raw):
    """'25/Jul/2026:08:00:00 +0000' -> aware datetime, or None if unparseable."""
    m = TIME_RE.match(raw)
    if not m:
        return None
    month = MONTHS.get(m.group("b").title())
    if month is None:
        return None
    offset = timedelta(hours=int(m.group("oh")), minutes=int(m.group("om")))
    if m.group("sign") == "-":
        offset = -offset
    return datetime(int(m.group("Y")), month, int(m.group("d")),
                    int(m.group("H")), int(m.group("M")), int(m.group("S")),
                    tzinfo=timezone(offset))


def match_bot(user_agent):
    for label, pattern in BOTS:
        if pattern.search(user_agent):
            return label
    return None


def open_log(path):
    if path.endswith(".gz"):
        return gzip.open(path, "rt", errors="replace")
    return open(path, "rt", errors="replace")


class BotStats:
    def __init__(self):
        self.requests = 0
        self.hits = Counter()    # (status, method, path, got_md) -> count
        self.ips = set()

    def record(self, method, path, ip, status, got_md):
        self.requests += 1
        self.hits[(status, method, path, got_md)] += 1
        self.ips.add(ip)

    def distinct_urls(self):
        return len({(method, path) for _s, method, path, _md in self.hits})


class UnrecognizedStats:
    """A bot-like UA token not in BOTS: just enough to decide whether to add it."""

    def __init__(self):
        self.requests = 0
        self.ips = set()
        self.uas = Counter()    # full User-Agent -> count, for the sample line

    def record(self, ip, user_agent):
        self.requests += 1
        self.ips.add(ip)
        self.uas[user_agent] += 1


def host_matches(logged, host):
    """Whether a line's logged $host belongs to `host`.

    A missing field (a pre-`combined_extended` line) always matches. A leading
    "www." is ignored on both sides: nginx_siteconf serves the site under both
    names, and an exact comparison would quietly drop the www half.
    """
    if not logged:
        return True

    def bare(h):
        h = h.lower()
        return h[4:] if h.startswith("www.") else h
    return bare(logged) == bare(host)


def scan(log_glob, cutoff, host=None):
    """Return ({bot_label: BotStats}, {ua_token: UnrecognizedStats}) for lines
    at/after cutoff (aware datetime).

    The second dict holds self-declared bots that BOTS doesn't know (see
    BOTLIKE_RE). `host`, if given, keeps only lines whose logged $host matches
    (see host_matches) -- for when more than one site shares an access log.
    Lines with no host field (written before `combined_extended`) are kept
    either way: they predate the second site, so they can only be this one's.
    """
    stats = {}
    unrecognized = {}
    cutoff_ts = cutoff.timestamp()
    for path in sorted(glob.glob(log_glob)):
        try:
            # Cheap skip: if nothing was written to this file since the cutoff,
            # none of its lines can be in-window -- don't bother decompressing.
            if os.path.getmtime(path) < cutoff_ts:
                continue
        except OSError:
            continue
        try:
            with open_log(path) as log:
                for line in log:
                    m = LINE_RE.match(line)
                    if not m:
                        continue
                    bot = match_bot(m.group("ua"))
                    token = None
                    if bot is None:
                        token = BOTLIKE_RE.search(m.group("ua"))
                        if token is None:
                            continue
                    if host and not host_matches(m.group("host"), host):
                        continue
                    when = parse_time(m.group("time"))
                    if when is None or when < cutoff:
                        continue
                    if token is not None:
                        unrecognized.setdefault(
                            token.group(0), UnrecognizedStats()).record(
                                m.group("ip"), m.group("ua"))
                        continue
                    request = m.group("request").split()
                    method = request[0] if request else "?"
                    raw_path = request[1] if len(request) > 1 else "?"
                    clean_path = raw_path.split("?", 1)[0]  # drop query string
                    # Markdown reached by content negotiation rather than by a
                    # ".md" URL: the request line looks like an ordinary page
                    # fetch (try_files doesn't rewrite it), so the response's
                    # Content-Type is the only tell. Absent on pre-format-change
                    # archives, in which case negotiated hits stay invisible.
                    ctype = m.group("ctype") or ""
                    got_md = ("markdown" in ctype
                              or ctype.startswith("application/octet-stream")
                              and clean_path.endswith(".md"))
                    stats.setdefault(bot, BotStats()).record(
                        method, clean_path, m.group("ip"), m.group("status"),
                        got_md)
        except OSError as e:
            print("warning: could not read {}: {}".format(path, e),
                  file=sys.stderr)
    return stats, unrecognized


def plural(n, noun):
    return "{} {}{}".format(n, noun, "" if n == 1 else "s")


# --- classifying what a request was actually for ----------------------------
# The digest exists to answer "who is ingesting my *writing*." Several kinds of
# request bury that signal, so we bucket them away from the per-post listing:
#   source -- /blog/source is the gitweb repo browser: an effectively infinite
#             spider trap (every commit x file x diff is its own URL), and on a
#             real run it is ~99% of the raw hit count.
#   asset  -- css/js/images/fonts, incidental to rendering.
#   robots \
#   sitemap | machine plumbing, but kept apart rather than lumped into one
#   feed   /  "meta" count: each answers a different question. robots.txt says
#             whether a bot that ignored a Disallow had actually read the rules;
#             sitemap.xml says whether anything consumes the Sitemap: directive
#             (an open question here -- see CLAUDE.md); feeds are ordinary
#             subscription polling, and were drowning the other two.
#   nav    -- tag/category/author/dated archive index pages: navigation, not posts.
#   content-- everything left: post permalinks, .md alternates, /docs, /software.
#             llms.txt deliberately lands here rather than in a plumbing bucket:
#             whether anyone fetches it is a live question, and content is the
#             only bucket that prints a path by name instead of a bare count.
_ASSET_EXT = (".css", ".js", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".svg",
              ".webp", ".woff", ".woff2", ".ttf", ".map")


def set_blog_prefix(prefix):
    """(Re)derive every path rule from where the blog is mounted.

    Module globals rather than arguments threaded through every classifier,
    because one run reports on one site: main() calls this once with
    --blog-prefix, and the import-time call below covers library use.
    """
    global BLOG_PREFIX, _NAV_RE, _ARCHIVE_RE, _SOURCE_PREFIX, _ASSET_PREFIXES
    global POST_RE
    BLOG_PREFIX = prefix.rstrip("/")
    escaped = re.escape(BLOG_PREFIX)
    _NAV_RE = re.compile(escaped + r"/(tag|category|author|page)/",
                         re.IGNORECASE)
    # /blog/2016/ , /blog/2016/Jun/ , /blog/2016/06/ -- archive indexes:
    _ARCHIVE_RE = re.compile(escaped + r"/\d{4}(/([A-Za-z]{3}|\d{2}))?/?$")
    _SOURCE_PREFIX = BLOG_PREFIX + "/source"
    # gitweb's own css/js: /gitweb-static/ here, /static/ on the other blog.
    _ASSET_PREFIXES = tuple(BLOG_PREFIX + p for p in
                            ("/theme/", "/images/", "/gitweb-static/",
                             "/static/"))
    # Parsing permalinks lets the digest report *posts* rather than URLs: the
    # .md and the HTML of one post are the same piece of writing, and belong on
    # one line.
    POST_RE = re.compile("^" + escaped + ARTICLE_PATTERN)


def nav_kind(path):
    """Which kind of navigation page a "nav" path is: tag, category, author,
    index (the paginated /blog/page/N/), month, year, or front."""
    m = _NAV_RE.match(path)
    if m:
        kind = m.group(1).lower()
        return "index" if kind == "page" else kind
    m = _ARCHIVE_RE.match(path)
    if m:
        return "month" if m.group(1) else "year"
    return "front"


def classify_path(path):
    # The segment, not the prefix: at the domain root, a bare startswith
    # would also claim a page slugged /sources-of-error/.
    if (path == _SOURCE_PREFIX
            or path.startswith((_SOURCE_PREFIX + "/", _SOURCE_PREFIX + "?"))):
        return "source"
    if path.startswith(_ASSET_PREFIXES) or path.endswith(_ASSET_EXT):
        return "asset"
    # Feeds live at a path segment named exactly "feed" (/blog/feed/,
    # /blog/feed/rss/, /blog/category/<slug>/feed/). Test segments, not a
    # substring: `"/feed" in path` would swallow a post slugged "feedback" or
    # "feed-forward-networks" and silently drop it from the content listing.
    if "feed" in path.strip("/").split("/"):
        return "feed"
    if path == "/robots.txt":
        return "robots"
    if path == "/sitemap.xml" or path.endswith(".xml"):
        return "sitemap"
    if (_NAV_RE.match(path) or _ARCHIVE_RE.match(path)
            or path in (BLOG_PREFIX, BLOG_PREFIX + "/")):
        return "nav"
    return "content"


set_blog_prefix(BLOG_PREFIX)


def parse_post(path):
    """-> (year, slug, is_md) for an article permalink, else None."""
    m = POST_RE.match(path)
    if not m:
        return None
    slug = m.group("slug")
    if slug.endswith(".html"):
        return None
    return m.group("year"), slug, bool(m.group("md"))


class Analysis:
    """Per-bot rollup derived from a BotStats, in digest-ready form."""

    def __init__(self, label, stats):
        self.label = label
        self.total = stats.requests
        self.ips = stats.ips
        self.buckets = Counter()      # bucket -> request count
        self.redirects = Counter()    # bucket of the *requested* path -> count
        self.content = Counter()      # content display-path -> request count
        self.posts = {}               # (year, slug) -> {"n", "md", "html"}
        self.other = Counter()        # non-post content (/, /docs/*, ...)
        self.nav = Counter()          # archive/tag path -> request count
        self.paths = Counter()        # every path -> request count (for scanners)
        self.four_xx = 0
        for (status, method, path, got_md), n in stats.hits.items():
            self.paths[path] += n
            # Only a 2xx means the crawler actually got your words. A 3xx is a
            # hop (it then fetches the canonical URL, counted on its own line --
            # listing both would double-count and litter the list with the old
            # WordPress-era /06/ paths that exist only to redirect to /Jun/), and
            # a 4xx means it got nothing at all. Neither is an ingestion, so both
            # are collapsed rather than listed as pages read.
            if status.startswith("4"):
                self.four_xx += n
                self.buckets["notfound"] += n
                continue
            if status == "304":
                # Not Modified is a cache revalidation, not a redirect: the
                # crawler already has this page and is checking freshness. No
                # bytes moved, so it isn't a read either -- its own bucket.
                self.buckets["notmodified"] += n
                continue
            if status.startswith("3"):
                self.buckets["redirect"] += n
                # Also bucket by what was *requested*. A flat count can't tell
                # a standing redirect a client re-traverses on a schedule (the
                # bare-feed 302 in nginx_siteconf) from one it hits once per
                # post (the legacy WordPress-permalink 301) -- and those call
                # for opposite responses, so the digest has to name which.
                self.redirects[classify_path(path)] += n
                continue
            bucket = classify_path(path)
            self.buckets[bucket] += n
            if bucket == "nav":
                self.nav[path] += n
            if bucket == "content":
                key = path if method == "GET" else "{} {}".format(method, path)
                self.content[key] += n
                post = parse_post(path)
                if post:
                    year, slug, is_md_url = post
                    entry = self.posts.setdefault(
                        (year, slug), {"n": 0, "md_url": False,
                                       "md_neg": False, "html": False})
                    entry["n"] += n
                    # Three routes to one post, tracked separately because
                    # which one a crawler takes says something different about
                    # it: following a <link rel="alternate"> to a .md URL is
                    # ordinary link-walking, whereas sending Accept:
                    # text/markdown for the page URL is a deliberate choice to
                    # prefer source. (An explicit .md URL also comes back as
                    # text/markdown, so test the URL shape first.)
                    if is_md_url:
                        entry["md_url"] = True
                    elif got_md:
                        entry["md_neg"] = True
                    else:
                        entry["html"] = True
                else:
                    self.other[key] += n

    def is_scanner(self):
        # A host forging bot UAs to probe for holes fetches nothing real: its
        # traffic is almost all 404s. Genuine crawlers sit far below this line
        # (real ClaudeBot here is ~18% 404; the impostors are 90-100%).
        return self.total >= 3 and self.four_xx / self.total >= 0.6

    def content_pages(self):
        return len(self.posts) + len(self.other)


# The three ways a crawler can reach one post, in the order they're listed in a
# tag. Short tags because they're stamped inline next to slugs; the legend line
# spells them out via describe_routes().
ROUTE_TAGS = [("md_url", ".md"), ("md_neg", "neg"), ("html", "html")]
_ROUTE_PHRASES = {
    ".md": "the .md URL",
    "neg": "Accept: text/markdown negotiation",
    "html": "the rendered page",
}


def describe_routes(tag):
    """'.md+neg' -> 'the .md URL and Accept: text/markdown negotiation'."""
    parts = [_ROUTE_PHRASES[t] for t in tag.split("+")]
    if len(parts) == 1:
        return parts[0]
    return "{} and {}".format(", ".join(parts[:-1]), parts[-1])


def describe_redirects(counter):
    """' (44 feed, 1 content)' -- which kinds of URL redirected, commonest first.

    Empty string when nothing redirected, so the caller can append it
    unconditionally to the bare redirect count.
    """
    if not counter:
        return ""
    return " ({})".format(", ".join("{} {}".format(n, kind)
                                    for kind, n in counter.most_common()))


def describe_nav(nav):
    """' (84 tag, 40 month on 37 pages, 2 category)' -- archive/tag fetches by
    kind, commonest first.

    The distinct-page count is what separates a crawler *walking* the archive
    (requests == pages) from one re-polling a few index pages on a schedule
    (many requests, few pages), so it's shown wherever the two differ.
    """
    if not nav:
        return ""
    hits, pages = Counter(), Counter()
    for path, n in nav.items():
        kind = nav_kind(path)
        hits[kind] += n
        pages[kind] += 1
    return " ({})".format(", ".join(
        "{} {}".format(n, kind) +
        ("" if pages[kind] == n else " on {}".format(plural(pages[kind], "page")))
        for kind, n in hits.most_common()))


def _join_items(items):
    """Join slugs for wrapping.

    A comma, not the ' · ' used elsewhere: textwrap can only break at spaces, so
    a free-standing separator between two slugs longer than the line width gets
    stranded alone on a line. A comma binds to the slug before it and wraps the
    way ordinary prose does.
    """
    return ", ".join(items)


def render_posts(a, max_pages):
    """Which posts this crawler read, grouped by year, slugs packed per line.

    One post = one entry, however many URLs it was reached by: the .md source
    alternative is folded into its post and flagged rather than given a line of
    its own. Slugs are what identify a post to a human, so the /blog/YYYY/Mon/
    prefix becomes the year label and drops out of every entry.
    """
    lines = []
    by_year = {}
    for (year, slug), info in a.posts.items():
        by_year.setdefault(year, []).append((slug, info))

    # How a crawler reached each post is interesting -- several take the .md
    # source and never the rendered page -- but stamping the *majority* case on
    # every slug is noise. Build a tag per post naming the routes actually used,
    # state the dominant one once, and mark only departures from it.
    def mark_for(info):
        return "+".join(tag for key, tag in ROUTE_TAGS if info[key])

    habits = Counter(mark_for(i) for i in a.posts.values())
    dominant = None
    if len(a.posts) >= 4:
        top, count = habits.most_common(1)[0]
        if count / len(a.posts) >= 0.6:
            dominant = top
    if dominant and dominant != "html":
        lines.append("  [fetched via {}, except as marked]".format(
            describe_routes(dominant)))
    # With no clear house style, treat the rendered page as the unmarked norm --
    # it's what a human reader would get.
    dominant = dominant or "html"

    # Newest first, and truncate whole years rather than an arbitrary slice of
    # a count-sorted list: "412 more from 2011-2015" says something; thirty
    # 1-fetch slugs picked by tie-break order does not.
    years = sorted(by_year, reverse=True)
    budget = max_pages or len(a.posts)
    spent, cut_from = 0, []
    for year in years:
        entries = sorted(by_year[year])
        if spent >= budget:
            cut_from.append(year)
            continue
        spent += len(entries)
        rendered = []
        for slug, info in entries:
            tag = mark_for(info)
            mark = slug + ("" if tag == dominant else "({})".format(tag))
            if info["n"] > 1:
                mark += "×{}".format(info["n"])
            rendered.append(mark)
        lines += textwrap.wrap(
            _join_items(rendered), width=76,
            initial_indent="  {}  ".format(year),
            subsequent_indent="        ",
            # Slugs are hyphen-heavy; breaking inside one makes it unscannable.
            break_on_hyphens=False, break_long_words=False)
    if cut_from:
        dropped = sum(len(by_year[y]) for y in cut_from)
        lines.append("  ... and {} more from {}{} (--max-pages 0 for all)".format(
            dropped, min(cut_from),
            "" if len(cut_from) == 1 else "-" + max(cut_from)))

    # Content that isn't an article permalink (the landing page, /docs/*.pdf,
    # /software/*) has no year or slug to group by, so it keeps its full path
    # under its own label rather than dangling under the last year listed.
    if a.other:
        others = ["{}{}".format(page, "" if n == 1 else "×{}".format(n))
                  for page, n in sorted(a.other.items(),
                                        key=lambda kv: (-kv[1], kv[0]))]
        lines += textwrap.wrap(_join_items(others), width=76,
                               initial_indent="  else  ",
                               subsequent_indent="        ",
                               break_on_hyphens=False, break_long_words=False)

    # Archive/tag pages by name, but only a handful: see MAX_NAV_LISTED.
    if a.nav and len(a.nav) <= MAX_NAV_LISTED:
        navs = ["{}{}".format(page, "" if n == 1 else "×{}".format(n))
                for page, n in sorted(a.nav.items(),
                                      key=lambda kv: (-kv[1], kv[0]))]
        lines += textwrap.wrap(_join_items(navs), width=76,
                               initial_indent="  nav   ",
                               subsequent_indent="        ",
                               break_on_hyphens=False, break_long_words=False)
    return lines


def render_unrecognized(unrecognized):
    """Self-declared bots BOTS doesn't know, busiest first, each with its
    commonest full User-Agent (which usually carries an info URL to check)."""
    if not unrecognized:
        return []
    shown = sorted(((tok, u) for tok, u in unrecognized.items()
                    if not NOT_AI_RE.match(tok)),
                   key=lambda kv: (-kv[1].requests, kv[0].lower()))
    known = [u for tok, u in unrecognized.items() if NOT_AI_RE.match(tok)]
    lines = ["UNRECOGNIZED BOTS  (self-declared crawlers not in BOTS -- check",
             "                   whether any is an AI crawler worth adding)"]
    for tok, u in shown[:MAX_UNRECOGNIZED]:
        lines.append("  {}  --  {} · {}".format(
            tok, plural(u.requests, "request"), plural(len(u.ips), "IP")))
        lines += textwrap.wrap(u.uas.most_common(1)[0][0], width=76,
                               initial_indent="      ",
                               subsequent_indent="      ")
    if len(shown) > MAX_UNRECOGNIZED:
        lines.append("  ... and {} more".format(len(shown) - MAX_UNRECOGNIZED))
    if known:
        lines += textwrap.wrap(
            "(plus {} from {} known non-AI crawler(s): search engines, SEO"
            " tools, link previews)".format(
                plural(sum(u.requests for u in known), "request"), len(known)),
            width=76, initial_indent="  ", subsequent_indent="   ")
    lines.append("")
    return lines


def _footer(saw_scanners=False):
    # The forgery caveat points at the scanner/forged-identity sections when
    # they're present, but those only render when something tripped them --
    # don't cite sections that aren't in this particular digest.
    forgery = ("hence the scanner and forged-identity sections above."
               if saw_scanners else
               "when a forger shows up, it gets its own section here.")
    return [
        "-" * 60,
        "Caveats: matching is by User-Agent, which is (a) absent for covert",
        "scrapers wearing an ordinary browser UA, and (b) trivially forged --",
        forgery + " A line here is a",
        "fetch, not proof of training use.",
        "Google and Apple are blind spots: whether their crawls feed Gemini or",
        "Apple Intelligence is set by a robots.txt token (Google-Extended,",
        "Applebot-Extended) that no request carries, so their training use is",
        "not visible in an access log at all.",
    ]


def build_report(stats, window_hours, log_glob, max_pages=MAX_PAGES,
                 site=SITE, unrecognized=None):
    now = datetime.now(timezone.utc)
    analyses = [Analysis(label, s) for label, s in stats.items()]
    crawlers = sorted((a for a in analyses if not a.is_scanner()),
                      key=lambda a: a.total, reverse=True)
    scanners = sorted((a for a in analyses if a.is_scanner()),
                      key=lambda a: a.total, reverse=True)
    total = sum(a.total for a in analyses)

    # A single host presenting several bot identities is forging UAs -- and a
    # promiscuous one contaminates even the genuine crawlers' tallies.
    ip_labels = {}
    for a in analyses:
        for ip in a.ips:
            ip_labels.setdefault(ip, set()).add(a.label)
    forgers = sorted(((ip, labs) for ip, labs in ip_labels.items()
                      if len(labs) >= 3),
                     key=lambda kv: len(kv[1]), reverse=True)

    lines = [
        "AI-crawler activity on {}".format(site),
        "Window: last {}h, ending {:%Y-%m-%d %H:%M} UTC".format(window_hours, now),
        "Logs:   {}".format(log_glob),
        "",
    ]

    if total == 0:
        subject = "[AI crawlers] no hits in the last {}h -- {}".format(
            window_hours, site)
        lines.append("No self-identifying AI crawlers hit the site in this window.")
        lines.append("")
        lines += render_unrecognized(unrecognized)
        return subject, "\n".join(lines + _footer())

    # Lead with the number the fame-tracking is actually about: distinct pages
    # of yours that got read. Only mention spoofed-UA scanners when there are
    # any -- a silent "0 scanning" just raises questions it doesn't answer.
    distinct_pages = len(set().union(*(a.content for a in crawlers))
                         if crawlers else set())
    subject = "[AI crawlers] {} read {} -- {} ({}h)".format(
        plural(len(crawlers), "bot"), plural(distinct_pages, "page"),
        site, window_hours)
    if scanners:
        subject += " [+{} spoofing]".format(len(scanners))

    # --- summary of the real content crawlers ---
    lines += ["CONTENT CRAWLERS  (bots that actually fetched your writing --",
              "                   as opposed to the spoofed-UA scanners below)",
              "  {:<32}{:>12}{:>9}{:>7}".format("", "requests", "pages", "IPs")]
    for a in crawlers:
        lines.append("  {:<32}{:>12}{:>9}{:>7}".format(
            a.label[:32], a.total, a.content_pages(), len(a.ips)))
    lines += [
        "  (\"requests\" counts every fetch, incl. the {} git-history".format(
            _SOURCE_PREFIX),
        "   trap; \"pages\" is distinct posts/pages -- the real ingestion signal.)",
        "",
    ]

    # --- per-crawler detail: collapse the noise, list the actual pages ---
    lines += ["Pages fetched, per crawler", "=" * 26, ""]
    for a in crawlers:
        lines.append("{}  --  {} · {} · {}".format(
            a.label, plural(a.total, "request"),
            plural(a.content_pages(), "content page"), plural(len(a.ips), "IP")))
        noise = []
        if a.buckets["source"]:
            noise.append("{}× {} (git browser)".format(
                a.buckets["source"], _SOURCE_PREFIX))
        if a.buckets["asset"]:
            noise.append("{}× assets".format(a.buckets["asset"]))
        if a.buckets["nav"]:
            noise.append("{}× archive/tag{}".format(
                a.buckets["nav"], describe_nav(a.nav)))
        if a.buckets["robots"]:
            noise.append("{}× robots.txt".format(a.buckets["robots"]))
        if a.buckets["sitemap"]:
            noise.append("{}× sitemap.xml".format(a.buckets["sitemap"]))
        if a.buckets["feed"]:
            noise.append("{}× feeds".format(a.buckets["feed"]))
        if a.buckets["redirect"]:
            noise.append("{}× redirects{}".format(
                a.buckets["redirect"], describe_redirects(a.redirects)))
        if a.buckets["notmodified"]:
            noise.append("{}× 304 revalidations".format(
                a.buckets["notmodified"]))
        if a.four_xx:
            noise.append("{}× 404".format(a.four_xx))
        if noise:
            lines += textwrap.wrap(
                "(collapsed: {})".format(" · ".join(noise)), width=76,
                initial_indent="  ", subsequent_indent="   ",
                break_on_hyphens=False, break_long_words=False)
        lines += render_posts(a, max_pages)
        lines.append("")

    # --- spoofed UAs / scanners, quarantined from the real crawlers ---
    if scanners:
        lines += [
            "LIKELY SPOOFED UAs / VULN SCANNERS",
            "(>=60% of responses are 404s -- not real crawls; a host is forging",
            " reputable bot identities to probe for secrets and misconfigurations)",
            "",
        ]
        for a in scanners:
            where = (next(iter(a.ips)) if len(a.ips) == 1
                     else "{} IPs".format(len(a.ips)))
            lines.append('  "{}"  --  {} · {}% 404 · from {}'.format(
                a.label, plural(a.total, "request"),
                round(100 * a.four_xx / a.total), where))
            probes = sorted(a.paths.items(), key=lambda kv: (-kv[1], kv[0]))
            shown = probes[:max_pages] if max_pages else probes
            for path, n in shown:
                lines.append("        {}{}".format(
                    path, "" if n == 1 else "  (x{})".format(n)))
            if len(probes) > len(shown):
                lines.append("        ... and {} more probe(s)".format(
                    len(probes) - len(shown)))
            lines.append("")

    # --- forged-identity hosts ---
    if forgers:
        lines += ["FORGED-IDENTITY HOSTS  (one IP wearing many bot UAs)"]
        for ip, labs in forgers[:10]:
            lines.append("  {}  presented {} different bot User-Agents".format(
                ip, len(labs)))
        lines.append("")

    lines += render_unrecognized(unrecognized)

    return subject, "\n".join(lines + _footer(bool(scanners)))


def archive(report, archive_dir, site):
    """Write the digest to <archive_dir>/<site>-<date>.txt; return the path.

    Dated files rather than one appended log: nginx's own access logs rotate
    away (Debian's default is daily, 14 kept), so these summaries outlive the
    data they were derived from, and one file per run stays greppable and
    trivially prunable.
    """
    os.makedirs(archive_dir, exist_ok=True)
    name = "{}-{}.txt".format(site, datetime.now(timezone.utc)
                              .strftime("%Y-%m-%d"))
    path = os.path.join(archive_dir, name)
    # Same site, same day, run twice: overwrite rather than append, so the file
    # is always exactly one digest and a re-run after a fix is a correction
    # instead of a duplicate.
    with open(path, "w") as out:
        out.write(report + "\n")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--window-hours", type=int, default=WINDOW_HOURS)
    parser.add_argument("--log-glob", default=LOG_GLOB)
    parser.add_argument("--max-pages", type=int, default=MAX_PAGES,
                        help="per-crawler cap on listed pages (0 = no cap)")
    parser.add_argument("--site", default=SITE,
                        help="label for this site in the subject/header")
    parser.add_argument("--blog-prefix", default=BLOG_PREFIX,
                        help="where the blog is mounted (default: {}; \"\""
                             " for the domain root)".format(BLOG_PREFIX))
    parser.add_argument("--host", default=HOST,
                        help="only count lines whose logged $host matches"
                             " (default: same as --site; \"\" counts every"
                             " site sharing the log)")
    parser.add_argument("--archive-dir", default=ARCHIVE_DIR,
                        help="write a dated digest here (default: {}); "
                             "empty string disables".format(ARCHIVE_DIR))
    parser.add_argument("--stdout", action="store_true",
                        help="also print the digest (implied when no archive"
                             " dir is set)")
    args = parser.parse_args()
    set_blog_prefix(args.blog_prefix)

    cutoff = datetime.now(timezone.utc) - timedelta(hours=args.window_hours)
    host = args.site if args.host is None else args.host
    stats, unrecognized = scan(args.log_glob, cutoff, host or None)
    total = sum(s.requests for s in stats.values())
    subject, body = build_report(stats, args.window_hours, args.log_glob,
                                 args.max_pages, args.site, unrecognized)
    report = "{}\n\n{}".format(subject, body)

    written = None
    if args.archive_dir:
        written = archive(report, args.archive_dir, args.site)

    if args.stdout or not written:
        print(report)
    else:
        # One line per run, so a healthy job is still visible in the journal
        # even though the digest itself went to a file.
        print("{}: {} hit(s) from {} bot(s) -> {}".format(
            datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            total, len(stats), written))


if __name__ == "__main__":
    main()
