"""Step 6: write the approved restore plan to WordPress (#17, #18).

Reads only the approved plan, WORK_DIR/restore-plan.json, and the photo files
it names. A dry run (the default) lists every WordPress change, with each
field's current Live value next to the new one, and writes nothing. --apply
makes the changes: it uploads photos through the REST media endpoint and sets
the ACF image fields. Slots that are already done are skipped, so a partial
run can simply be run again. Nothing is ever deleted.

Every change is appended to WORK_DIR/restore-log.jsonl as old value -> new
value, so any mistake can be undone by hand in the WordPress admin.

  python write.py --field space_featured_image            dry run for the featured images (#17)
  python write.py --field space_featured_image --apply    write them to Live
  python write.py --all [--apply]                         every image slot in the plan (#18)

Pantheon drops the HTTP Authorization header, so this logs in like a browser
(#15): it loads wp-login.php for WordPress's test cookie, posts WP_USERNAME
and WP_PASSWORD from .env.local, gets a REST nonce from admin-ajax.php, and
sends it as X-WP-Nonce with the session cookies. If WordPress answers
rest_cookie_invalid_nonce, it logs in again.
"""

import argparse
import copy
import datetime as dt
import http.cookiejar
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict

from common import PLAN_JSON, USER_AGENT, WORK_DIR, WP_BASE, env_value, load_json, upload_limit_mb

LOG = WORK_DIR / "restore-log.jsonl"
SHRUNK_DIR = WORK_DIR / "shrunk"
UPLOAD_SOURCES = ("drive_original", "archived_copy")
MEDIA_SOURCES = ("existing_media", "backup")
ENDPOINT = {"post": "posts", "page": "pages"}
MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}


class WordPressError(Exception):
    def __init__(self, message, status=None, code=None, headers=None):
        super().__init__(message)
        self.status, self.code, self.headers = status, code, headers


class WordPress:
    """The WordPress REST API, through a logged-in browser session."""

    def __init__(self, base, username, password):
        self.base, self.username, self.password = base, username, password
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.nonce = None
        self.user_id = None

    def _open(self, url, data=None, headers=None, method=None, timeout=60):
        request = urllib.request.Request(url, data=data, method=method,
                                         headers={"User-Agent": USER_AGENT, **(headers or {})})
        return self.opener.open(request, timeout=timeout)

    def login(self):
        login_url = f"{self.base}/wp-login.php"
        self._open(login_url).read()  # WordPress sets its test cookie here
        form = urllib.parse.urlencode({
            "log": self.username, "pwd": self.password, "rememberme": "forever", "testcookie": "1",
            "wp-submit": "Log In", "redirect_to": f"{self.base}/wp-admin/",
        }).encode()
        self._open(login_url, data=form).read()
        if not any(c.name.startswith("wordpress_logged_in_") for c in self.jar):
            raise WordPressError(f"WordPress didn't accept the login for {self.username!r}.")
        nonce = self._open(f"{self.base}/wp-admin/admin-ajax.php?action=rest-nonce").read().decode().strip()
        if not re.fullmatch(r"[0-9a-f]{10}", nonce):
            raise WordPressError("Logged in, but couldn't get a REST nonce.")
        self.nonce = nonce
        self.user_id = self.rest("GET", "/wp/v2/users/me?_fields=id", retry=False)["id"]

    def rest(self, method, route, body=None, headers=None, retry=True, timeout=120):
        """Calls /wp-json<route>. A dict or list body is sent as JSON, bytes as they are."""
        headers = dict(headers or {})
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        headers["X-WP-Nonce"] = self.nonce
        try:
            with self._open(f"{self.base}/wp-json{route}", body, headers, method, timeout) as response:
                return json.loads(response.read() or b"null")
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                payload = json.loads(raw)
            except ValueError:
                payload = None
            code = payload.get("code") if isinstance(payload, dict) else None
            if code == "rest_cookie_invalid_nonce" and retry:
                self.login()
                return self.rest(method, route, body, headers, retry=False, timeout=timeout)
            message = payload.get("message") if isinstance(payload, dict) else e.reason
            raise WordPressError(f"{method} {route}: HTTP {e.code} {code or ''} {message}".strip(),
                                 e.code, code, e.headers) from None

    def acf(self, owner):
        return self.rest("GET", f"{owner_route(owner)}?context=edit&_fields=id,acf")["acf"]

    def acf_schema(self, owner):
        schema = self.rest("OPTIONS", owner_route(owner))["schema"]
        return schema["properties"]["acf"]["properties"]

    def update_acf(self, owner, fields):
        return self.rest("POST", owner_route(owner), {"acf": fields})["acf"]

    def media(self, media_id):
        try:
            return self.rest("GET", f"/wp/v2/media/{media_id}?context=edit&_fields={MEDIA_FIELDS}")
        except WordPressError as e:
            if e.status == 404:
                return None
            raise

    def search_media(self, text):
        query = urllib.parse.quote(text)
        return self.rest("GET", f"/wp/v2/media?search={query}&per_page=100&context=edit&_fields={MEDIA_FIELDS}")

    def upload(self, path, filename):
        headers = {"Content-Type": MIME[path.suffix.lower()],
                   "Content-Disposition": f'attachment; filename="{filename}"'}
        return self.rest("POST", f"/wp/v2/media?_fields={MEDIA_FIELDS}", path.read_bytes(), headers, timeout=900)

    def finish_sizes(self, media, attempts=5):
        """Makes the resized copies WordPress didn't finish for a large upload,
        the way the block editor does. WordPress saves each copy as it goes, so
        every attempt gets further. Returns the media item, or None if copies
        are still missing after the last attempt (the full-size file is fine)."""
        for _ in range(attempts):
            try:
                return self.rest("POST", f"/wp/v2/media/{media['id']}/post-process?_fields={MEDIA_FIELDS}",
                                 {"action": "create-image-subsizes"}, timeout=900)
            except Exception as e:
                if not gateway_trouble(e):
                    raise
        return None


MEDIA_FIELDS = "id,source_url,media_details,author"


def owner_route(owner):
    """The REST route of the post or page that holds an image slot."""
    return f"/wp/v2/{ENDPOINT[owner['type']]}/{owner['id']}"


def owner_key(row):
    return row["owner"]["type"], row["owner"]["id"]


def gateway_trouble(error):
    """A 5xx or a timeout: Pantheon gives up on a long request (making the
    resized copies of a large photo) though WordPress may have saved the upload."""
    if isinstance(error, WordPressError):
        return (error.status or 0) >= 500
    return isinstance(error, (TimeoutError, urllib.error.URLError))


def media_filename(media):
    """The name the file was uploaded as. Where WordPress makes a `<name>-scaled.jpg`
    copy of a large photo, the uploaded name is kept as `original_image`."""
    details = media.get("media_details") or {}
    return details.get("original_image") or media["source_url"].rsplit("/", 1)[-1]


# ── Field paths ─────────────────────────────────────────────────────────────

def path_tokens(path):
    """'image_sections[1].images[3].image' -> ['image_sections', 1, 'images', 3, 'image']."""
    tokens = []
    for part in path.split("."):
        name, *indexes = re.findall(r"[^\[\]]+", part)
        tokens += [name] + [int(i) for i in indexes]
    return tokens


def get_path(value, tokens):
    for token in tokens:
        try:
            value = value[token]
        except (KeyError, IndexError, TypeError):
            return None
    return value


def set_path(value, tokens, new):
    get_path(value, tokens[:-1])[tokens[-1]] = new


def media_id(value):
    """An image field's media ID, or None when the field is empty (ACF reads it as "")."""
    if isinstance(value, str) and value.isdigit():
        value = int(value)
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def conform(value, schema):
    """A value read from the ACF REST API, in the shape its schema accepts on
    write. ACF reads an empty field as "" whatever its type, but rejects "" on
    write for an image (integer) or link (object) field. Used when a repeater
    is written back whole to change one image in it."""
    types = schema.get("type", [])
    types = {types} if isinstance(types, str) else set(types)
    if isinstance(value, list) and "items" in schema:
        return [conform(v, schema["items"]) for v in value]
    if isinstance(value, dict) and "properties" in schema:
        return {k: conform(v, schema["properties"][k]) if k in schema["properties"] else v for k, v in value.items()}
    if (value == "" and "string" not in types) or (value is False and "boolean" not in types):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool) and types and types <= {"string", "null"}:
        return str(value)
    if isinstance(value, str) and types & {"integer", "number"} and "string" not in types:
        try:
            return int(value) if "integer" in types else float(value)
        except ValueError:
            return value
    return value


# ── Deciding what to change ─────────────────────────────────────────────────

def logged_uploads():
    """target filename -> media ID, for every photo this writer has uploaded."""
    uploads = {}
    if LOG.exists():
        for line in LOG.read_text().splitlines():
            entry = json.loads(line)
            if entry["action"] == "upload":
                uploads[entry["target_filename"]] = entry["media_id"]
    return uploads


class Planner:
    """Compares each plan row with Live and decides what to do."""

    def __init__(self, wp, limit_mb):
        self.wp = wp
        self.limit_mb = limit_mb
        self.logged = logged_uploads()
        self.media_cache = {}
        self.uploaded_cache = {}

    def media(self, mid):
        if mid not in self.media_cache:
            self.media_cache[mid] = self.wp.media(mid)
        return self.media_cache[mid]

    def uploaded(self, filename):
        """(media, logged): the media item this writer already uploaded as
        `filename`, if any, and whether the log records it."""
        if filename not in self.uploaded_cache:
            found = self.media(self.logged[filename]) if filename in self.logged else None
            self.uploaded_cache[filename] = (found, True) if found else (self.find_saved(filename), False)
        return self.uploaded_cache[filename]

    def find_saved(self, filename):
        """An upload of `filename` by the restore's own WordPress user that the
        log doesn't record: WordPress saved it, but its answer never arrived."""
        stem = filename.rsplit(".", 1)[0]
        return next((m for m in self.wp.search_media(stem)
                     if media_filename(m) == filename and m.get("author") == self.wp.user_id), None)

    def source_file(self, row):
        source = row["source"]
        path = WORK_DIR / source["file"]
        if not path.exists():
            raise SystemExit(f"{row['slot']}: {path} is missing.")
        if path.stat().st_size != source["bytes"]:
            raise SystemExit(f"{row['slot']}: {path} has changed since the plan was approved "
                             f"({path.stat().st_size} bytes, the plan says {source['bytes']}).")
        return path

    def decide(self, row, live):
        """One change: {row, live, action, new, upload}. Actions: upload (then set),
        set, clear, done, empty (nothing to do) and changed (skipped: Live no
        longer holds what the plan was built from)."""
        kind = row["source_type"]
        change = {"row": row, "live": live, "new": None, "upload": None}
        if kind in UPLOAD_SOURCES:
            path = self.source_file(row)
            existing, logged = self.uploaded(row["target_filename"])
            if existing and live == existing["id"]:
                return change | {"action": "done", "new": live}
            too_big = self.limit_mb and path.stat().st_size > self.limit_mb * 1024 * 1024
            change["upload"] = {"path": path, "filename": row["target_filename"], "existing": existing,
                                "logged": logged, "shrink": bool(too_big)}
            change["new"] = existing["id"] if existing else None
            # An unlogged upload still needs its resized copies finished and its log entry.
            action = "set" if logged else "upload"
        elif kind in MEDIA_SOURCES:
            change["new"] = row["source"]["media_id"]
            if live == change["new"]:
                return change | {"action": "done"}
            action = "set"
        elif kind == "empty":
            if live is None:
                return change | {"action": "done" if row["clear_image_field"] else "empty"}
            action = "clear"
        else:
            raise SystemExit(f"{row['slot']}: unknown source type {kind!r}.")
        if live != media_id(row["current_image_id"]):
            return change | {"action": "changed"}
        return change | {"action": action}

    def changes(self, rows):
        owners = {}
        for row in rows:
            owners.setdefault(owner_key(row), []).append(row)
        out = []
        for owner_rows in owners.values():
            acf = self.wp.acf(owner_rows[0]["owner"])
            for row in owner_rows:
                out.append(self.decide(row, media_id(get_path(acf, path_tokens(row["image_field"])))))
        return out


# ── Showing and applying ────────────────────────────────────────────────────

def describe_media(planner, mid):
    if mid is None:
        return "empty"
    media = planner.media(mid)
    return f"media {mid} · {media_filename(media)}" if media else f"media {mid} (not in the media library)"


def describe_new(planner, change):
    row, action, upload = change["row"], change["action"], change["upload"]
    if action == "empty":
        return "stays empty: the plan has no photo for this slot"
    if action == "clear" or (action == "changed" and row["source_type"] == "empty"):
        return "cleared (empty): no photo could be identified, and the old one must stop showing"
    if upload and upload["existing"] and not upload["logged"]:
        return (f"{describe_media(planner, change['new'])}, saved by an earlier run whose answer was lost: "
                f"finish its resized copies, then use it")
    if upload and not upload["existing"]:
        source = row["source"]
        size = f"{source['width']}×{source['height']}, {source['bytes'] / 1e6:.1f} MB"
        shrink = f", shrunk under Pantheon's {planner.limit_mb:g} MB limit first" if upload["shrink"] else ""
        return f"upload {source['file']} ({size}{shrink}) as {upload['filename']}"
    return describe_media(planner, change["new"])


VERDICT = {
    "upload": "", "set": "", "clear": "",
    "done": "  [already done: skipped]",
    "empty": "  [nothing to do]",
    "changed": "  [SKIPPED: Live changed since the plan was built]",
}


def show(planner, changes):
    by_owner = defaultdict(list)
    for change in changes:
        by_owner[(change["row"]["group"], change["row"]["owner"]["type"], change["row"]["owner"]["id"])].append(change)
    for (group, kind, oid), owner_changes in by_owner.items():
        print(f"\n{group} ({kind} {oid})")
        for change in owner_changes:
            row = change["row"]
            label = row["slot"].split(" · ", 1)[-1]
            print(f"  {label} · {row['image_field']}{VERDICT[change['action']]}")
            print(f"      Live now: {describe_media(planner, change['live'])}")
            if change["action"] == "changed":
                print(f"      The plan was built when it held: {describe_media(planner, media_id(row['current_image_id']))}")
            print(f"      New:      {describe_new(planner, change)}")


def log(entry):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as f:
        f.write(json.dumps({"time": dt.datetime.now().astimezone().isoformat(timespec="seconds"), **entry}) + "\n")


def shrink(path, filename, limit_mb):
    """A copy of the photo under Pantheon's upload limit: re-saved, then scaled down until it fits."""
    from PIL import Image  # only needed for a file over the limit

    out = SHRUNK_DIR / filename
    out.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(path) as img:
        icc, exif = img.info.get("icc_profile"), img.info.get("exif")
        scale = 1.0
        while True:
            size = (round(img.width * scale), round(img.height * scale))
            resized = img if scale == 1.0 else img.resize(size, Image.LANCZOS)
            resized.convert("RGB").save(out, quality=90, icc_profile=icc, exif=exif or b"")
            if out.stat().st_size <= limit_mb * 1024 * 1024:
                return out
            scale *= 0.85


def upload_photo(wp, planner, change):
    upload, row = change["upload"], change["row"]
    path, media, note = upload["path"], upload["existing"], None
    if media:
        note = "saved by an earlier run whose answer was lost"
        print(f"  {upload['filename']}: {note} (media {media['id']}); finishing its resized copies…", flush=True)
    else:
        if upload["shrink"]:
            path = shrink(path, upload["filename"], planner.limit_mb)
            print(f"  shrank {row['source']['file']} to {path.stat().st_size / 1e6:.1f} MB")
        print(f"  uploading {upload['filename']} ({path.stat().st_size / 1e6:.1f} MB)…", flush=True)
        try:
            media = wp.upload(path, upload["filename"])
        except Exception as e:
            media = gateway_trouble(e) and planner.find_saved(upload["filename"])
            if not media:
                raise
            note = f"WordPress saved it, then the request failed ({e})"
            print(f"    {note}; finishing its resized copies…", flush=True)
    if note:
        finished = wp.finish_sizes(media)
        if finished:
            media = finished
        else:
            note += "; some resized copies are still missing (the full-size file is fine)"
            print(f"    warning: {upload['filename']}: some resized copies are still missing; the full-size file is fine")
    log({"action": "upload", "target_filename": upload["filename"], "source_file": row["source"]["file"],
         "uploaded_file": str(path), "media_id": media["id"], "url": media["source_url"],
         **({"note": note} if note else {})})
    if media_filename(media) != upload["filename"]:
        print(f"    WordPress saved it as {media_filename(media)}")
    planner.uploaded_cache[upload["filename"]] = (media, True)
    planner.media_cache[media["id"]] = media
    return media


def written_value(new):
    """The value sent to ACF for an image field. A clear is sent as 0, which ACF
    stores as no image: ACF skips a null field inside a repeater row, so the old
    photo would stay."""
    return 0 if new is None else new


def apply(wp, planner, changes):
    todo = [c for c in changes if c["action"] in ("upload", "set", "clear")]
    uploaded = {}  # a photo that fills several slots is uploaded once
    for change in todo:
        if change["action"] == "upload":
            filename = change["upload"]["filename"]
            if filename not in uploaded:
                uploaded[filename] = upload_photo(wp, planner, change)
            change["new"] = uploaded[filename]["id"]
    by_owner = defaultdict(list)
    for change in todo:
        by_owner[owner_key(change["row"])].append(change)
    for owner_changes in by_owner.values():
        owner = owner_changes[0]["row"]["owner"]
        acf = wp.acf(owner)
        schema = None
        fields = {}
        for change in owner_changes:
            tokens = path_tokens(change["row"]["image_field"])
            value = written_value(change["new"])
            if len(tokens) == 1:
                fields[tokens[0]] = value
                continue
            # A repeater is written back whole, with only this image changed.
            if tokens[0] not in fields:
                schema = schema or wp.acf_schema(owner)
                fields[tokens[0]] = conform(copy.deepcopy(acf[tokens[0]]), schema[tokens[0]])
            set_path(fields[tokens[0]], tokens[1:], value)
        result = wp.update_acf(owner, fields)
        # Log every field the update changed before stopping on one it didn't,
        # so the log always matches Live.
        unchanged = []
        for change in owner_changes:
            row = change["row"]
            now = media_id(get_path(result, path_tokens(row["image_field"])))
            if now != change["new"]:
                unchanged.append(f"{row['slot']}: WordPress holds {now} after the update, expected {change['new']}.")
                continue
            old = planner.media(change["live"]) if change["live"] else None
            new = planner.media(change["new"]) if change["new"] else None
            log({"action": "clear" if change["new"] is None else "set", "slot_id": row["slot_id"], "slot": row["slot"],
                 "owner": owner, "field": row["image_field"], "old": change["live"], "new": change["new"],
                 "old_url": old and old["source_url"], "new_url": new and new["source_url"]})
            print(f"  {row['slot']}: {describe_media(planner, change['live'])} -> {describe_media(planner, change['new'])}")
        if unchanged:
            raise SystemExit("\n".join(unchanged))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--field", action="append", help="only slots in this top-level ACF field (repeatable)")
    scope.add_argument("--all", action="store_true", help="every image slot in the plan")
    parser.add_argument("--apply", action="store_true", help="write to WordPress (default: dry run)")
    args = parser.parse_args()

    plan = load_json(PLAN_JSON)
    rows = [r for r in plan["rows"] if r["slot_id"]]  # rows without a slot fill nothing
    if args.field:
        rows = [r for r in rows if path_tokens(r["image_field"])[0] in args.field]
        if not rows:
            raise SystemExit(f"No plan rows for {', '.join(args.field)}.")

    username, password = env_value("WP_USERNAME"), env_value("WP_PASSWORD")
    if not (username and password):
        raise SystemExit("Set WP_USERNAME and WP_PASSWORD in .env.local (see #15).")
    wp = WordPress(WP_BASE, username, password)
    wp.login()
    planner = Planner(wp, upload_limit_mb())
    if planner.limit_mb is None:
        print("warning: WP_MAX_UPLOAD_MB isn't set; files aren't checked against Pantheon's upload limit")

    changes = planner.changes(rows)
    mode = "Applying" if args.apply else "Dry run (nothing is written)"
    print(f"{mode}: {len(rows)} image slots from {PLAN_JSON}, against {WP_BASE}")
    show(planner, changes)

    counts = Counter(c["action"] for c in changes)
    uploads = {c["upload"]["filename"]: c["row"]["source"]["bytes"]
               for c in changes if c["action"] == "upload" and not c["upload"]["existing"]}
    resumed = {c["upload"]["filename"] for c in changes if c["action"] == "upload" and c["upload"]["existing"]}
    print(f"\n{len(uploads)} photos to upload ({sum(uploads.values()) / 1e6:.0f} MB), "
          f"{len(resumed)} earlier uploads to finish, "
          f"{counts['upload'] + counts['set']} image fields to set, {counts['clear']} to clear, "
          f"{counts['done']} already done, {counts['empty']} staying empty, "
          f"{counts['changed']} skipped because Live changed since the plan was built.")
    if not args.apply:
        print("Dry run: nothing was written. Run again with --apply to make these changes.")
        return
    print(f"\nWriting to {WP_BASE}. Every change is logged in {LOG}.")
    apply(wp, planner, changes)
    print("Done.")
    if counts["changed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
