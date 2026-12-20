#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Notion -> static site builder for lilei2894.github.io

Fetches the published Notion page (3stones.notion.site) via Notion's public
legacy endpoints (the same ones the Notion site frontend uses) — anonymous,
no token required — and renders it as a static HTML site.

Stdlib only. Run:  python build/sync.py   (outputs ./dist)
"""

import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

# ----------------------------- config -------------------------------------

SITE_ORIGIN = "https://3stones.notion.site"
SPACE_ID = "d44abf8f-5ab3-422f-a755-3855b08aff05"
ROOT_PAGE_ID = "8e519d9f-5654-43e6-930f-4f25f03c881a"   # Chinese page
EN_PAGE_ID = "12bf852c-d22c-80da-92db-c3e76e8a5d5f"     # English page
# shared project database (the EN page's collection_view lacks an explicit
# collection pointer; fall back to this if no collection was crawled yet)
FALLBACK_COLLECTION_ID = "d94c7836-6813-49b5-9d32-443a9b2c48ea"
DIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dist")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

KATEX_VER = "0.16.11"
KATEX_CDN = "https://cdn.jsdelivr.net/npm/katex@" + KATEX_VER + "/dist"

# internal Notion link: /<32 hex>?pvs=25
INTERNAL_LINK = re.compile(r"^/([0-9a-f]{32})(\?pvs=\d+)?$")


def dashify(h32):
    return "-".join([h32[0:8], h32[8:12], h32[12:16], h32[16:20], h32[20:32]])


# ----------------------------- http ---------------------------------------

def http_post(path, body, cell=None, retries=4):
    url = SITE_ORIGIN + "/api/v3" + path
    headers = {
        "Content-Type": "application/json",
        "Origin": SITE_ORIGIN,
        "Referer": SITE_ORIGIN + "/" + ROOT_PAGE_ID,
        "User-Agent": UA,
    }
    if cell:
        headers["X-Notion-Cell"] = cell
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                         method="POST", headers=headers)
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:
            last_err = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError("POST %s failed after %d tries: %r" % (path, retries, last_err))


def http_get(url, retries=3, referer=None):
    last_err = None
    headers = {"User-Agent": UA}
    if referer:
        headers["Referer"] = referer
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except Exception as e:
            last_err = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError("GET %s failed: %r" % (url, last_err))


# --------------------------- crawler ---------------------------------------

class Crawler:
    def __init__(self):
        self.blocks = {}        # block_id -> block value
        self.collections = {}   # collection_id -> {"schema":..., "rows":[page values]}

    def sync(self, pairs):
        """pairs: list of (table, id). Returns {id: value}. Follows fanout."""
        body = {
            "requests": [{"pointer": {"table": t, "id": i, "spaceId": SPACE_ID},
                          "version": -1} for t, i in pairs],
            "spacePointer": {"table": "space", "id": SPACE_ID},
        }
        for _ in range(5):
            res = http_post("/syncRecordValuesSpaceInitial", body)
            out = {}
            for tbl in res.get("recordMap", {}).values():
                if isinstance(tbl, dict):
                    for k, v in tbl.items():
                        if isinstance(v, dict) and "value" in v:
                            val = v["value"]
                            out[k] = val.get("value", val)
            self.blocks.update(out)
            fanouts = res.get("fanoutData") or []
            if not fanouts:
                return out
            fo = fanouts[0]
            cell = (fo.get("headers") or {}).get("x-notion-cell")
            body = fo.get("request") or body
            res = http_post("/syncRecordValuesSpaceInitial", body, cell=cell)
            out = {}
            for tbl in res.get("recordMap", {}).values():
                if isinstance(tbl, dict):
                    for k, v in tbl.items():
                        if isinstance(v, dict) and "value" in v:
                            val = v["value"]
                            out[k] = val.get("value", val)
            self.blocks.update(out)
            if not (res.get("fanoutData") or []):
                return out
        return out

    def crawl_page(self, page_id):
        """Fetch a page block and recursively crawl its content tree."""
        if page_id not in self.blocks:
            for attempt in range(4):
                self.sync([("block", page_id)])
                if self.blocks.get(page_id):
                    break
                time.sleep(2 * (attempt + 1))
        root = self.blocks.get(page_id)
        todo = [c for c in (root or {}).get("content", []) if isinstance(c, str)] \
            if root else []
        seen = set(todo)
        while todo:
            batch, todo = todo[:60], todo[60:]
            self.sync([("block", i) for i in batch])
            # the internal API occasionally drops records from a batch;
            # retry the missing ids before giving up on them, otherwise
            # their children are never discovered
            for attempt in range(3):
                miss = [i for i in batch if i not in self.blocks]
                if not miss:
                    break
                time.sleep(1.0 * (attempt + 1))
                self.sync([("block", i) for i in miss])
            for i in batch:
                v = self.blocks.get(i)
                if not v:
                    continue
                content = v.get("content", [])
                if isinstance(content, list):
                    for c in content:
                        if isinstance(c, str) and c not in seen:
                            seen.add(c)
                            todo.append(c)
                        elif isinstance(c, dict) and c.get("id") and c["id"] not in seen:
                            seen.add(c["id"])
                            todo.append(c["id"])
                # collection views inside this block
                if v.get("type") == "collection_view":
                    cid = v.get("collection_id")
                    if not cid:
                        # embedded view without explicit collection pointer
                        # (EN page case): reuse what we already have
                        cid = next(iter(self.collections)) if self.collections \
                            else FALLBACK_COLLECTION_ID
                    self.crawl_collection(cid, v.get("view_ids", [""])[0])
            time.sleep(0.25)
        return root

    def crawl_collection(self, coll_id, view_id):
        if not coll_id or coll_id in self.collections:
            return
        body = {
            "clientType": "notion_app",
            "supportsResultPagination": False,
            "source": {"type": "collection", "id": coll_id, "spaceId": SPACE_ID},
            "collectionView": {"id": view_id, "spaceId": SPACE_ID},
            "loader": {
                "reducers": {"collection_group_results": {
                    "type": "results", "limit": 50, "loadContentCover": False}},
                "sort": [], "searchQuery": "",
                "archiveStatus": "NON_ARCHIVED",
                "userTimeZone": "Asia/Shanghai",
            },
        }
        res = http_post("/queryCollection?src=initial_load", body)
        recmap = res.get("recordMap", {})
        coll_val = None
        for k, v in (recmap.get("collection") or {}).items():
            if isinstance(v, dict) and "value" in v:
                coll_val = v["value"].get("value", v["value"])
        rows = []
        for k, v in (recmap.get("block") or {}).items():
            if isinstance(v, dict) and "value" in v:
                val = v["value"].get("value", v["value"])
                if val and val.get("type") == "page":
                    rows.append(val)
        self.collections[coll_id] = {"schema": (coll_val or {}).get("schema", {}),
                                     "rows": rows}
        # crawl each row page's body (for subpages)
        for row in rows:
            self.crawl_page(row["id"])


# --------------------------- rich text -------------------------------------

def rich_text(title, blocks, projects):
    """title: legacy [[text, [[ann,...],...]], ...] -> html string."""
    if not title:
        return ""
    parts = []
    for seg in title:
        if not isinstance(seg, list) or not seg:
            continue
        text = str(seg[0])
        anns = seg[1] if len(seg) > 1 and isinstance(seg[1], list) else []
        flat = set()
        link = None
        hl = None
        color = None
        for a in anns:
            if isinstance(a, list) and a:
                t = a[0]
                if t == "a" and len(a) > 1:
                    link = a[1]
                elif t == "h" and len(a) > 1:
                    hl = a[1]
                elif t == "c":
                    # legacy "c" annotation = text color (bare value observed
                    # to render as Notion red #d44c47 on the source page)
                    color = a[1] if len(a) > 1 and isinstance(a[1], str) else "red"
                else:
                    flat.add(t)
            elif isinstance(a, str):
                flat.add(a)
        esc = html.escape(text)
        if link:
            href = resolve_link(link, blocks, projects)
            if href:
                esc = '<a href="%s">%s</a>' % (html.escape(href, quote=True), esc)
        if color:
            esc = '<span class="tc-%s">%s</span>' % (slug(color), esc)
        if "b" in flat:
            esc = "<strong>%s</strong>" % esc
        if "i" in flat:
            esc = "<em>%s</em>" % esc
        if "u" in flat:
            esc = "<u>%s</u>" % esc
        if "s" in flat:
            esc = "<del>%s</del>" % esc
        if hl:
            if hl.endswith("_background") or color:
                # background-style highlight; explicit text color wins otherwise
                esc = '<span class="hl hl-%s">%s</span>' % (slug(hl), esc)
            else:
                # plain color value (blue/gray/...) renders as TEXT color
                # on the source page (verified against reference screenshot)
                esc = '<span class="tc-%s">%s</span>' % (slug(hl), esc)
        parts.append(esc)
    return "".join(parts)


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-") or "default"


PAGE_LINKS = {ROOT_PAGE_ID: "/", EN_PAGE_ID: "/en/"}


def resolve_link(link, blocks, projects):
    m = INTERNAL_LINK.match(link)
    if m:
        pid = dashify(m.group(1))
        if pid in PAGE_LINKS:
            return PAGE_LINKS[pid]
        if pid in projects:
            return "/project/%s/" % pid
        # target page is not part of this site (e.g. the WeChat QR page):
        # render as plain text so links never leave lilei2894.github.io
        return None
    return link


# --------------------------- block render -----------------------------------

def block_title(v):
    props = v.get("properties", {}) or {}
    return props.get("title", [])


def text_value(v):
    """plain text of a block (first segment texts joined)."""
    out = []
    for seg in block_title(v) or []:
        if isinstance(seg, list) and seg:
            out.append(str(seg[0]))
    return "".join(out).strip()


def render_blocks(ids, blocks, projects, imgmap, context="body"):
    """Render a list of block ids to html; groups consecutive bullets."""
    out = []
    i, n = 0, len(ids)
    while i < n:
        bid = ids[i]
        v = blocks.get(bid)
        if not v:
            i += 1
            continue
        t = v.get("type")
        # group consecutive bulleted_list / numbered_list
        if t in ("bulleted_list", "numbered_list"):
            items = []
            while i < n:
                vv = blocks.get(ids[i])
                if vv and vv.get("type") == t:
                    items.append(rich_text(block_title(vv), blocks, projects))
                    i += 1
                else:
                    break
            tag = "ul" if t == "bulleted_list" else "ol"
            out.append("<%s class=\"n-list\">%s</%s>"
                       % (tag, "".join("<li>%s</li>" % x for x in items if x.strip()), tag))
            continue
        out.append(render_block(v, blocks, projects, imgmap))
        i += 1
    return "\n".join(x for x in out if x)


def render_block(v, blocks, projects, imgmap):
    t = v.get("type")
    fmt = v.get("format", {}) or {}
    rt = rich_text(block_title(v), blocks, projects)
    color = fmt.get("block_color")

    def with_color(h):
        return h if color in (None, "default") \
            else '<div class="c-%s">%s</div>' % (slug(color), h)

    if t == "text" or t == "paragraph":
        if not rt:
            return ""
        cls = "n-text"
        if fmt.get("block_page_width"):
            cls += " full-width"
        return with_color('<p class="%s">%s</p>' % (cls, rt))

    if t in ("sub_header", "heading_2"):
        return with_color('<h2 class="n-h2">%s</h2>' % (rt or "&nbsp;"))
    if t in ("sub_sub_header", "heading_3"):
        return with_color('<h3 class="n-h3">%s</h3>' % (rt or "&nbsp;"))

    if t == "divider":
        return '<hr class="n-divider">'

    if t == "image":
        src = fmt.get("display_source") or fmt.get("original_source") or ""
        if not src:
            s = block_title(v) or v.get("properties", {}).get("source") or []
            if s and isinstance(s[0], list):
                src = str(s[0][0])
        local = imgmap.get(src, src)
        bw = fmt.get("block_width")
        style = ""
        if bw:
            style = ' style="max-width:%dpx"' % int(bw)
        align = fmt.get("block_alignment")
        if align == "center":
            wrap = '<figure class="n-img center">%s</figure>'
        else:
            wrap = '<figure class="n-img">%s</figure>'
        return wrap % ('<img src="%s" loading="lazy" alt=""%s>' % (local, style))

    if t == "equation":
        expr = ""
        tt = block_title(v)
        if tt and isinstance(tt[0], list) and tt[0]:
            expr = str(tt[0][0])
        if not expr:
            return ""
        return '<div class="n-eq" data-tex="%s"></div>' % html.escape(expr, quote=True)

    if t == "callout":
        inner = render_blocks([c for c in v.get("content", []) if isinstance(c, str)],
                              blocks, projects, imgmap)
        if not inner and rt:
            inner = '<p class="n-text">%s</p>' % rt
        cls = "n-callout" + ("" if color in (None, "default") else " c-" + slug(color))
        icon = fmt.get("page_icon")
        icon_html = ""
        if isinstance(icon, str) and icon.startswith("http"):
            icon_html = '<img class="n-callout-icon" src="%s" loading="lazy" alt="">' \
                        % imgmap.get(icon, icon)
        return '<div class="%s">%s<div class="n-callout-body">%s</div></div>' \
               % (cls, icon_html, inner or rt or "&nbsp;")

    if t == "toggle":
        inner = render_blocks([c for c in v.get("content", []) if isinstance(c, str)],
                              blocks, projects, imgmap)
        return ('<details class="n-toggle"><summary>%s</summary><div class="n-toggle-body">%s</div></details>'
                % (rt or "&nbsp;", inner or "&nbsp;"))

    if t == "column_list":
        cols = [c for c in v.get("content", []) if isinstance(c, str)]
        colvals = [blocks.get(c) for c in cols]
        colhtml = []
        for cv in colvals:
            inner = ""
            if cv:
                inner = render_blocks([x for x in cv.get("content", []) if isinstance(x, str)],
                                      blocks, projects, imgmap)
            colhtml.append('<div class="n-col">%s</div>' % inner)
        # Notion's real per-column widths: format.column_ratio as grid fr units
        ratios = []
        for cv in colvals:
            r = (cv.get("format") or {}).get("column_ratio") if cv else None
            ratios.append(r if isinstance(r, (int, float)) and r > 0 else 1)
        style = "grid-template-columns:%s" % " ".join("%.6gfr" % r for r in ratios)
        return '<div class="n-cols" style="%s">%s</div>' % (style, "".join(colhtml))

    if t == "column":
        return render_blocks([c for c in v.get("content", []) if isinstance(c, str)],
                             blocks, projects, imgmap)

    if t == "collection_view":
        return render_collection(v, blocks, projects, imgmap)

    if t == "bookmark":
        url = ""
        p = v.get("properties", {})
        src = p.get("source") or []
        if src and isinstance(src[0], list):
            url = str(src[0][0])
        return '<p class="n-text"><a href="%s">%s</a></p>' % (html.escape(url, quote=True), url)

    if t == "file":
        url = ""
        p = v.get("properties", {})
        src = p.get("source") or []
        if src and isinstance(src[0], list):
            url = str(src[0][0])
            local = imgmap.get(url, url)
            name = text_value(v) or os.path.basename(local)
            return '<p class="n-text"><a href="%s">%s</a></p>' % (local, html.escape(name))

    # fallback: show whatever text exists
    if rt:
        return '<p class="n-text">%s</p>' % rt
    return ""


def render_collection(v, blocks, projects, imgmap):
    coll_id = v.get("collection_id")
    if not coll_id:
        # EN page case: reuse the collection we actually crawled
        coll_id = next(iter(COLLECTIONS)) if COLLECTIONS else FALLBACK_COLLECTION_ID
    # Crawler populated COLLECTIONS during crawl; look it up here
    data = COLLECTIONS.get(coll_id)
    if not data:
        return ""
    schema = data.get("schema", {})
    rows = data.get("rows", [])
    cards = []
    for row in rows:
        if not row:
            continue
        props = row.get("properties", {}) or {}
        title = rich_text(props.get("title", []), blocks, projects)
        fmt = row.get("format", {}) or {}
        cover = fmt.get("page_cover", "")
        icon = fmt.get("page_icon", "")
        cover_local = imgmap.get(cover, cover) if cover else ""
        icon_local = imgmap.get(icon, icon) if icon else ""
        card = []
        if cover_local:
            card.append('<div class="proj-cover"><img src="%s" loading="lazy" alt=""></div>' % cover_local)
        else:
            card.append('<div class="proj-cover"></div>')
        head = []
        if icon_local:
            head.append('<img class="proj-icon" src="%s" alt="" loading="lazy">' % icon_local)
        if title:
            head.append('<span class="proj-title">%s</span>' % title)
        else:
            head.append('<span class="proj-title untitled">%s</span>'
                        % ("New Page" if UI_LANG == "en" else "新页面"))
        card.append('<div class="proj-foot">%s</div>' % "".join(head))
        cards.append('<a class="proj-card" href="/project/%s/">%s</a>' % (row["id"], "".join(card)))
    if not cards:
        return ""
    return '<div class="proj-grid">%s</div>' % "".join(cards)


# --------------------------- page assembly ----------------------------------

COLLECTIONS = {}
PROJECTS = {}   # project page id -> page value
UI_LANG = "zh"  # set by build_page_html; drives localized fallback strings
FAVICON = ""    # set by main() when assets/favicon.png is present


def build_page_html(page_val, blocks, imgmap, title_override=None, lang="zh"):
    global UI_LANG
    UI_LANG = lang
    fmt = page_val.get("format", {}) or {}
    seo_title = title_override or fmt.get("seo_title") or "个人主页"
    seo_desc = fmt.get("seo_description") or ""
    # favicon: committed black logo asset wins; otherwise the page's own
    # Notion icon, else the first image block (profile photo), so a favicon
    # still exists and keeps syncing even without the asset
    href = ""
    if FAVICON:
        href = FAVICON
    else:
        icon = fmt.get("page_icon")
        if not isinstance(icon, str) or not icon:
            for v in blocks.values():
                if isinstance(v, dict) and v.get("type") == "image":
                    f = v.get("format", {}) or {}
                    icon = f.get("display_source") or f.get("original_source")
                    if icon:
                        break
        if isinstance(icon, str) and icon:
            href = imgmap.get(icon, icon)
    icon_link = ""
    if href:
        icon_link = '<link rel="icon" href="%s">\n' % html.escape(href, quote=True)
    body = render_blocks([c for c in page_val.get("content", []) if isinstance(c, str)],
                         blocks, PROJECTS, imgmap)
    return PAGE_TEMPLATE % {
        "lang": "zh-CN" if lang == "zh" else "en",
        "icon_link": icon_link,
        "title": html.escape(seo_title),
        "desc": html.escape(seo_desc),
        "body": body,
    }


PAGE_TEMPLATE = """<!doctype html>
<html lang="%(lang)s">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
%(icon_link)s<title>%(title)s</title>
<meta name="description" content="%(desc)s">
<link rel="stylesheet" href="/site.css">
<link rel="stylesheet" href="/katex/katex.min.css">
</head>
<body>
<div class="page">
%(body)s
</div>
<script src="/katex/katex.min.js"></script>
<script>
document.querySelectorAll('.n-eq').forEach(function(el){
  var tex = el.getAttribute('data-tex') || '';
  try { katex.render(tex, el, {throwOnError:false, displayMode: true}); }
  catch(e){ el.textContent = tex; }
});
</script>
</body>
</html>
"""


# --------------------------- images & katex ---------------------------------

def proxy_url(s3, record_id, width):
    return (SITE_ORIGIN + "/image/" + urllib.parse.quote(s3, safe="")
            + "?table=block&id=" + record_id
            + "&spaceId=" + SPACE_ID
            + "&width=" + str(width) + "&userId=&cache=v2")


def collect_image_refs(blocks, projects):
    """Return {s3_url: (record_id, width)} for every image we need."""
    refs = {}
    for bid, v in blocks.items():
        if not isinstance(v, dict):
            continue
        fmt = v.get("format", {}) or {}
        for key in ("display_source", "original_source"):
            u = fmt.get(key)
            if isinstance(u, str) and u.startswith("http"):
                refs.setdefault(u, (bid, 1000))
        pi = fmt.get("page_icon")
        if isinstance(pi, str) and pi.startswith("http"):
            refs.setdefault(pi, (bid, 128))
        if v.get("type") == "image":
            src = (v.get("properties", {}) or {}).get("source") or []
            if src and isinstance(src[0], list) and src[0]:
                refs.setdefault(str(src[0][0]), (bid, 1000))
    for pid, row in (projects or {}).items():
        if not row:
            continue
        fmt = row.get("format", {}) or {}
        if isinstance(fmt.get("page_cover"), str):
            refs.setdefault(fmt["page_cover"], (pid, 1200))
        if isinstance(fmt.get("page_icon"), str):
            refs.setdefault(fmt["page_icon"], (pid, 128))
    return refs


def download_images(refs, dist):
    imgmap = {}
    d = os.path.join(dist, "img")
    os.makedirs(d, exist_ok=True)
    for u, (rid, width) in refs.items():
        h = hashlib.sha1(u.encode()).hexdigest()[:12]
        ext = os.path.splitext(u.split("?")[0])[1].lower() or ".png"
        if ext not in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
            ext = ".png"
        name = h + ext
        path = os.path.join(d, name)
        if not os.path.exists(path):
            try:
                data = http_get(proxy_url(u, rid, width), referer=SITE_ORIGIN + "/")
                # fix extension if content differs
                if data[:4] == b"\x89PNG" and ext != ".png":
                    name = h + ".png"; path = os.path.join(d, name)
                elif data[:3] == b"\xff\xd8\xff" and ext not in (".jpg", ".jpeg"):
                    name = h + ".jpg"; path = os.path.join(d, name)
                with open(path, "wb") as f:
                    f.write(data)
            except Exception as e:
                print("  img failed: %s (%r)" % (u[:80], e), file=sys.stderr)
                continue
        imgmap[u] = "/img/" + name
    return imgmap


def fetch_katex(dist):
    kd = os.path.join(dist, "katex")
    os.makedirs(os.path.join(kd, "fonts"), exist_ok=True)
    css = http_get(KATEX_CDN + "/katex.min.css").decode("utf-8", "replace")
    js = http_get(KATEX_CDN + "/katex.min.js")
    refs = re.findall(r"url\((['\"]?)([^'\()]+)\1\)", css)
    css2 = css
    for q, ref in refs:
        if not ref.startswith(("fonts/", "http")):
            continue
        fn = ref.split("?")[0]
        data = http_get(KATEX_CDN + "/" + fn)
        outp = os.path.join(kd, fn)
        os.makedirs(os.path.dirname(outp), exist_ok=True)
        with open(outp, "wb") as f:
            f.write(data)
        css2 = css2.replace("url(%s%s%s)" % (q, ref, q), "url(%s)" % ref)
    with open(os.path.join(kd, "katex.min.css"), "w", encoding="utf-8") as f:
        f.write(css2)
    with open(os.path.join(kd, "katex.min.js"), "wb") as f:
        f.write(js)


# --------------------------- main -------------------------------------------

def main():
    t0 = time.time()
    print("[1/5] crawling Notion (CN + EN) ...", flush=True)
    cr = Crawler()
    page = cr.crawl_page(ROOT_PAGE_ID)
    if not page:
        print("FATAL: could not fetch root page", file=sys.stderr)
        return 1
    page_en = None
    try:
        page_en = cr.crawl_page(EN_PAGE_ID)
    except Exception as e:
        print("  EN page crawl failed (continuing without /en/): %r" % e, file=sys.stderr)
    COLLECTIONS.update(cr.collections)

    projects = {}
    for data in COLLECTIONS.values():
        for row in data.get("rows", []):
            if row:
                projects[row["id"]] = row
    PROJECTS.update(projects)
    print("      blocks=%d collections=%d project_rows=%d"
          % (len(cr.blocks), len(COLLECTIONS), len(projects)), flush=True)

    print("[2/5] downloading images ...", flush=True)
    refs = collect_image_refs(cr.blocks, projects)
    dist = os.path.abspath(DIST)
    os.makedirs(dist, exist_ok=True)
    global FAVICON
    fav_src = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "..", "assets", "favicon.png")
    if os.path.exists(fav_src):
        with open(fav_src, "rb") as f1, open(os.path.join(dist, "favicon.png"), "wb") as f2:
            f2.write(f1.read())
        FAVICON = "/favicon.png"
    imgmap = download_images(refs, dist)
    print("      images: %d found, %d saved" % (len(refs), len(imgmap)), flush=True)

    print("[3/5] fetching KaTeX (self-hosted) ...", flush=True)
    fetch_katex(dist)

    print("[4/5] rendering ...", flush=True)
    index_html = build_page_html(page, cr.blocks, imgmap)
    with open(os.path.join(dist, "index.html"), "w", encoding="utf-8") as f:
        f.write(index_html)

    en_html = ""
    if page_en:
        en_html = build_page_html(page_en, cr.blocks, imgmap,
                                  title_override="Li Lei | Personal Homepage",
                                  lang="en")
        en_dir = os.path.join(dist, "en")
        os.makedirs(en_dir, exist_ok=True)
        with open(os.path.join(en_dir, "index.html"), "w", encoding="utf-8") as f:
            f.write(en_html)

    with open(os.path.join(dist, "site.css"), "w", encoding="utf-8") as f:
        f.write(CSS)

    for pid, row in projects.items():
        pd = os.path.join(dist, "project", pid)
        os.makedirs(pd, exist_ok=True)
        props = row.get("properties", {}) or {}
        extra = []
        for k, val in props.items():
            if k == "title" or not val:
                continue
            txt = rich_text(val, cr.blocks, PROJECTS)
            extra.append('<p class="proj-prop">%s</p>' % txt)
        inner = render_blocks([c for c in row.get("content", []) if isinstance(c, str)],
                              cr.blocks, PROJECTS, imgmap)
        body = ("\n<h2 class=\"n-h2\">%s</h2>\n%s\n%s"
                % (rich_text(props.get("title", []), cr.blocks, PROJECTS) or "项目",
                   "".join(extra), inner))
        html_doc = build_page_html(
            dict(row, content=[]), cr.blocks, imgmap,
            title_override=text_value(row) or "项目")
        html_doc = html_doc.replace('<div class="page">\n\n</div>', '<div class="page">\n%s\n</div>' % body)
        with open(os.path.join(pd, "index.html"), "w", encoding="utf-8") as f:
            f.write(html_doc)

    with open(os.path.join(dist, "404.html"), "w", encoding="utf-8") as f:
        f.write(("<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
                 "<title>404</title><link rel=\"stylesheet\" href=\"/site.css\"></head><body>"
                 "<div class=\"page\"><h2 class=\"n-h2\">页面不存在</h2>"
                 "<p class=\"n-text\"><a href=\"/\">返回主页</a></p></div></body></html>"))

    print("[5/5] sanity check ...", flush=True)
    # structural sanity: section headings get renamed/emojified in Notion
    # over time, so guard against empty/collapsed crawls by heading count
    # instead of exact section names
    h2 = index_html.count('<h2 class="n-h2">')
    if h2 < 5:
        print("FATAL: only %d section headings in index" % h2, file=sys.stderr)
        return 1
    if page_en:
        h2_en = en_html.count('<h2 class="n-h2">')
        if h2_en < 5:
            print("FATAL: only %d section headings in EN page" % h2_en, file=sys.stderr)
            return 1
    if len(imgmap) < 5:
        print("FATAL: too few images (%d)" % len(imgmap), file=sys.stderr)
        return 1
    print("OK — dist built in %.1fs (%s)" % (time.time() - t0, dist))
    return 0


CSS = r"""/* Notion-style static site (lilei2894.github.io) */
:root{
  --text:#37352f; --muted:#9b9a97; --line:#e9e9e7;
  --link:#337ea9; --bg:#ffffff;
  --mono:SFMono-Regular,Menlo,Consolas,"Liberation Mono",monospace;
}
*{box-sizing:border-box}
html,body{margin:0;padding:0;background:var(--bg);color:var(--text);
  font:14px/1.6 ui-sans-serif,-apple-system,BlinkMacSystemFont,"Segoe UI",
  "PingFang SC","Hiragino Sans GB","Microsoft YaHei",Helvetica,Arial,sans-serif}
.page{max-width:1500px;margin:0 auto;padding:72px 48px 96px}
a{color:var(--link);text-decoration:underline;text-underline-offset:2px}
a:hover{text-decoration:underline}
code{font-family:var(--mono);font-size:.9em;color:#cb4b16;background:rgba(42,28,0,.07);
  padding:.1em .3em;border-radius:3px}
/* headers */
.n-h2{font-size:1.25em;font-weight:700;margin:2.1em 0 .8em;color:#191918}
.n-h3{font-size:1.05em;font-weight:700;margin:1.6em 0 .6em;color:#191918}
.n-divider{border:none;border-top:1px solid var(--line);margin:1.3em 0}
.n-text{margin:.6em 0}
/* callout */
.n-callout{background:transparent;border:1px solid #e6e5e3;border-radius:6px;
  padding:.7em 1em;margin:.7em 0;font-size:.95em;display:flex;gap:.6em;align-items:flex-start}
.n-callout.c-gray-background{background:#f7f6f3;border-color:transparent}
.n-callout-icon{width:20px;height:20px;flex:none;margin-top:.15em;object-fit:contain}
.n-callout-body{flex:1;min-width:0}
.n-callout .n-text{margin:.25em 0}
/* toggle */
.n-toggle{margin:.4em 0}
.n-toggle summary{cursor:pointer;font-weight:600;list-style:none;font-size:1em}
.n-toggle summary::-webkit-details-marker{display:none}
.n-toggle summary::before{content:"\25B8";display:inline-block;margin-right:8px;
  font-size:.9em;vertical-align:middle;color:#37352f;transition:transform .15s}
.n-toggle[open] summary::before{transform:rotate(90deg)}
.n-toggle-body{margin:.3em 0 .3em 1.4em}
/* lists (Notion round-dot marker) */
ul.n-list,ol.n-list{list-style:none;padding-left:1.35em;margin:.5em 0}
ul.n-list li,ol.n-list li{margin:.35em 0;position:relative}
ul.n-list li::before{content:"";position:absolute;left:-1.1em;top:.62em;
  width:.32em;height:.32em;border-radius:50%;background:currentColor}
/* columns (per-column grid ratios come from inline style) */
.n-cols{display:grid;gap:2em;margin:.5em 0;align-items:start}
.n-col{min-width:0}
/* images */
.n-img{margin:.7em 0}
.n-img.center{text-align:center}
.n-img img{max-width:100%;border-radius:4px}
/* equations (Notion centers formula blocks) */
.n-eq{margin:.5em 0;text-align:center;font-size:1.05em;overflow-x:auto}
/* text colors (legacy "c" annotation) */
.tc-red{color:#d44c47}
.tc-blue{color:#337ea9}
.tc-orange{color:#dd9900}
.tc-yellow{color:#d9730d}
.tc-green{color:#0f7b6c}
.tc-purple{color:#6940a5}
.tc-pink{color:#d3628a}
.tc-brown{color:#4d3429}
.tc-gray{color:#787774}
.tc-default{color:inherit}
/* highlights */
.hl-gray_background{background:#f1f1ef;border-radius:3px;padding:0 2px}
.hl-gray{background:rgba(115,110,103,.25);border-radius:3px;padding:0 2px}
.hl-blue_background{background:#d3e5ef;border-radius:3px;padding:0 2px}
.hl-orange_background{background:#fadec9;border-radius:3px;padding:0 2px}
.hl-yellow_background{background:#fdecc8;border-radius:3px;padding:0 2px}
.hl-pink_background{background:#fadcf0;border-radius:3px;padding:0 2px}
.hl-purple_background{background:#eae4f2;border-radius:3px;padding:0 2px}
.hl-brown_background{background:#edddd3;border-radius:3px;padding:0 2px}
.hl-default_background{background:rgba(42,28,0,.06);border-radius:3px;padding:0 2px}
/* block colors */
.c-red{color:#e03e3e}
.c-blue{color:#337ea9}
.c-gray{color:#787774}
.c-orange{color:#dd9900}
.c-yellow{color:#d9730d}
.c-green{color:#0f7b6c}
.c-purple{color:#6940a5}
.c-pink{color:#d3628a}
/* project gallery (Notion shows 4 cards per row on wide screens) */
.proj-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:1em;margin:1em 0 1.2em}
.proj-card{display:block;border:1px solid var(--line);border-radius:6px;overflow:hidden;
  background:#fff;color:var(--text);text-decoration:none;transition:box-shadow .15s}
.proj-card:hover{box-shadow:0 2px 12px rgba(15,15,15,.1);text-decoration:none}
.proj-cover{aspect-ratio:16/9;background:#fafaf9}
.proj-cover img{width:100%;height:100%;object-fit:cover;display:block}
.proj-foot{display:flex;align-items:center;gap:6px;padding:8px 10px;font-size:.95em;font-weight:600}
.proj-title{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.proj-title.untitled{color:var(--muted);font-weight:400}
.proj-icon{width:16px;height:16px;flex:none;object-fit:contain}
.proj-prop{margin:.4em 0;font-size:.95em}
/* mobile */
@media (max-width:1100px){
  .page{padding:48px 24px}
  .proj-grid{grid-template-columns:repeat(2,1fr)}
}
@media (max-width:700px){
  .proj-grid{grid-template-columns:1fr}
  .page{padding:36px 16px}
  .n-cols{gap:1.2em}
}
"""

if __name__ == "__main__":
    sys.exit(main())
