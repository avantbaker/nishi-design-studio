"""Shared paths and helpers for the restore-plan scripts.

Everything these scripts download or produce lives in WORK_DIR, outside the
git repo. Set RESTORE_WORK_DIR to move it.
"""

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def env_value(key):
    """KEY from the environment, else from the repo's git-ignored .env.local (#15)."""
    value = os.environ.get(key)
    env_file = REPO_ROOT / ".env.local"
    if value is None and env_file.exists():
        for line in env_file.read_text().splitlines():
            name, _, val = line.partition("=")
            if name.strip() == key:
                value = val.strip().strip("\"'")
    return value or None


WORK_DIR = Path(os.environ.get("RESTORE_WORK_DIR", Path.home() / "Projects" / "nishi-photo-restore"))
WP_BASE = (env_value("WP_BASE_URL") or "https://live-nishi-design-studio.pantheonsite.io").rstrip("/")
IMGIX_HOST = "nishidesignstudio.imgix.net"
SITE_HOSTS = ["nishidesignstudio.com", "www.nishidesignstudio.com"]

INVENTORY = WORK_DIR / "inventory.json"
BACKUPS_DIR = WORK_DIR / "backups"
BACKUPS = WORK_DIR / "backups.json"
ARCHIVE_DIR = WORK_DIR / "archive"
ARCHIVE = WORK_DIR / "archive.json"
DRIVE_DIR = WORK_DIR / "drive"
DRIVE_INDEX = WORK_DIR / "drive.json"
MATCHES = WORK_DIR / "matches.json"
PLAN_JSON = WORK_DIR / "restore-plan.json"
PLAN_CSV = WORK_DIR / "restore-plan.csv"
SHEET_DIR = WORK_DIR / "sheet"
CROPS_DIR = WORK_DIR / "crops"
FEATURE_CACHE = WORK_DIR / "cache"

# imgix folder -> Space slug. `moreno` is not a Space: its one photo fills an About-grid slot.
IMGIX_FOLDER_TO_SPACE = {
    "something-bali": "something-bali-bright",
    "something-socal": "something-so-cal-cool",
    "something-masculine": "something-masculine-rustic",
    "something-hollywood": "something-hollywood-regency",
    "something-grand": "something-grand-generational",
    "something-earthy": "something-earthy-contemporary",
    "something-bespoke": "something-bespoke",
    "moreno": None,
}

IMGIX_PATH_RE = re.compile(r"^(?P<folder>[a-z0-9-]+)/(?P<num>\d+)\.(?P<ext>jpe?g|png)$", re.I)

USER_AGENT = "nishi-photo-restore/1.0 (one-off restore script)"


def imgix_path(url):
    """'https://nishidesignstudio.imgix.net/something-socal/12.jpg?w=1' -> 'something-socal/12.jpg'."""
    if not url or IMGIX_HOST not in url:
        return None
    path = urllib.parse.urlparse(url).path.lstrip("/")
    return urllib.parse.unquote(path)


def split_imgix_path(path):
    """'something-socal/12.jpg' -> ('something-socal', 12)."""
    m = IMGIX_PATH_RE.match(path)
    if not m:
        raise ValueError(f"unexpected imgix path: {path}")
    return m.group("folder"), int(m.group("num"))


def path_key(path):
    """A filesystem-safe name for an imgix path: 'something-socal/12.jpg' -> 'something-socal__12'."""
    folder, num = split_imgix_path(path)
    return f"{folder}__{num}"


def http_get(url, *, retries=4, timeout=60, binary=False, with_headers=False):
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read()
                body = body if binary else body.decode("utf-8")
                return (body, resp.headers) if with_headers else body
        except urllib.error.HTTPError as e:
            if e.code in (404, 403, 410):
                raise
            last = e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
        time.sleep(2 * (attempt + 1))
    raise last


def http_json(url, **kw):
    return json.loads(http_get(url, **kw))


def load_json(path):
    return json.loads(Path(path).read_text())


def save_json(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def upload_limit_mb():
    """Pantheon's upload limit in MB: WP_MAX_UPLOAD_MB from the environment, else from .env.local (#15)."""
    value = env_value("WP_MAX_UPLOAD_MB")
    return float(value) if value else None
