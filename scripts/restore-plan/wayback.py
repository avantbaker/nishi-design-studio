"""Step 2a: fetch archived copies from the Wayback Machine.

Queries the CDX API two ways:
  - the imgix domain directly
  - the site's /_next/image URLs, whose `url` parameter holds the imgix URL

For every old imgix path, downloads the captures with the largest requested
widths, keeps the one with the most pixels, and writes WORK_DIR/archive.json:

  { "<imgix path>": { "file", "width", "height", "format", "capture_url",
                      "timestamp", "via", "captures" } }
"""

import io
import sys
import time
import urllib.parse

from PIL import Image

from common import (
    ARCHIVE,
    ARCHIVE_DIR,
    IMGIX_HOST,
    INVENTORY,
    SITE_HOSTS,
    WORK_DIR,
    http_get,
    http_json,
    imgix_path,
    load_json,
    path_key,
    save_json,
)

CDX = "https://web.archive.org/cdx/search/cdx"
# Download at most this many captures per path, widest first, to find the largest real image.
TRY_PER_PATH = 3


def cdx(url_pattern):
    q = urllib.parse.urlencode(
        {"url": url_pattern, "output": "json", "fl": "timestamp,original,statuscode,mimetype", "filter": "statuscode:200"}
    )
    rows = http_json(f"{CDX}?{q}", timeout=180)
    return [dict(zip(rows[0], r)) for r in rows[1:]] if rows else []


def width_param(url):
    w = urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get("w")
    try:
        return int(w[0]) if w else None
    except ValueError:
        return None


def candidates():
    """Every 200 image capture, as (imgix path, nominal width, capture row, via)."""
    out = []
    for row in cdx(f"{IMGIX_HOST}/*"):
        path = imgix_path(row["original"])
        if path and row["mimetype"].startswith("image/"):
            # No w parameter means imgix served the full-size original.
            out.append((path, width_param(row["original"]) or 100_000, row, "imgix"))
    for host in SITE_HOSTS:
        for row in cdx(f"{host}/_next/image*"):
            if not row["mimetype"].startswith("image/"):
                continue
            inner = urllib.parse.parse_qs(urllib.parse.urlparse(row["original"]).query).get("url", [None])[0]
            path = imgix_path(inner)
            if path:
                # The served width is the smaller of Next's w and the imgix w inside `url`.
                nominal = min(width_param(row["original"]) or 0, width_param(inner) or 100_000)
                out.append((path, nominal, row, "_next/image"))
    return out


def download(row):
    url = f"https://web.archive.org/web/{row['timestamp']}id_/{row['original']}"
    data = http_get(url, binary=True, timeout=120)
    img = Image.open(io.BytesIO(data))
    img.load()
    return url, data, img


def main():
    paths = set(load_json(INVENTORY)["imgix_paths"]) | set(load_json(INVENTORY)["code_only_imgix_paths"])
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    by_path = {}
    seen = set()
    for path, nominal, row, via in candidates():
        key = (path, row["original"])
        if key in seen:
            continue
        seen.add(key)
        by_path.setdefault(path, []).append((nominal, row, via))

    result = {}
    for path in sorted(paths):
        caps = sorted(by_path.get(path, []), key=lambda c: -c[0])
        best = None
        tried_widths = set()
        for nominal, row, via in caps:
            if len(tried_widths) >= TRY_PER_PATH and best:
                break
            if nominal in tried_widths and best:
                continue
            tried_widths.add(nominal)
            try:
                url, data, img = download(row)
            except Exception as e:  # a bad capture is skipped, the next one is tried
                print(f"  {path}: capture {row['timestamp']} failed: {e}", file=sys.stderr)
                continue
            finally:
                time.sleep(1)
            if not best or img.width * img.height > best["width"] * best["height"]:
                ext = {"JPEG": "jpg", "WEBP": "webp", "PNG": "png", "AVIF": "avif"}.get(img.format, img.format.lower())
                file = ARCHIVE_DIR / f"{path_key(path)}.{ext}"
                for old in ARCHIVE_DIR.glob(f"{path_key(path)}.*"):
                    old.unlink()
                file.write_bytes(data)
                best = {
                    "file": str(file.relative_to(WORK_DIR)),
                    "width": img.width,
                    "height": img.height,
                    "format": img.format,
                    "capture_url": url,
                    "timestamp": row["timestamp"],
                    "via": via,
                }
        if best:
            best["captures"] = len(caps)
            result[path] = best
            print(f"{path}: {best['width']}x{best['height']} {best['format']} via {best['via']} ({len(caps)} captures)")
        else:
            print(f"{path}: no archived copy ({len(caps)} captures)")
    save_json(ARCHIVE, result)
    print(f"archived copies: {len(result)} of {len(paths)}; wrote {ARCHIVE}")


if __name__ == "__main__":
    main()
