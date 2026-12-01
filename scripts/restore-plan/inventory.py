"""Step 1: list every image slot that used to show a photo through a link field.

Reads live WordPress over the public REST API (read-only) and writes
WORK_DIR/inventory.json:

  slots         one entry per image slot whose link field holds a value, plus
                the Blog newsletter slot, which shows the code's hardcoded
                default photo
  imgix_paths   the unique old imgix paths those slots point at
  code_only_imgix_paths  old imgix paths shown only through Contact's
                hardcoded social-grid defaults, which fill no slot after #18
  unrendered    imgix link values in fields no page displays (Space posts'
                social grids). They aren't image slots, but #19 must clear them
                for the "no imgix in WordPress" check.
  already_empty rendered slots that were empty before the restore
  media         every media library item, for backups and conversions
"""

import json
import re
import sys

from common import (
    INVENTORY,
    WP_BASE,
    WORK_DIR,
    http_get,
    imgix_path,
    save_json,
    split_imgix_path,
)

# Link field -> the image field that replaces it (REST/ACF names).
LINK_TO_IMAGE = {
    "space_featured_image_new": "space_featured_image",
    "expertise_banner_imgix": "expertise_banner_photo",
    "expertise_bottom_banner_imgix": "expertise_bottom_banner_photo",
    "simple_image": "simple_photo",
    "newsletter_image": "newsletter_photo",
}
ROW_LINK, ROW_IMAGE = "imgix_url", "image"

# The newsletter section's hardcoded default photo in components/sections/signup-section.
# Blog's newsletter link field holds a stale "483", which GraphQL returns as
# url: null, so the Blog page shows this photo.
NEWSLETTER_CODE_DEFAULT = "something-socal/12.jpg"

# The social section's hardcoded photos (components/sections/social-section DEFAULT_IMAGES).
# Contact shows these because its use_defaults switch is on. #18 drops the switch,
# so Contact shows its own photos and these fill no image slot afterwards.
SOCIAL_CODE_DEFAULTS = [
    "something-masculine/2.jpg",
    "something-grand/11.jpg",
    "something-grand/2.jpg",
    "something-socal/27.jpg",
    "something-socal/9.jpg",
    "something-hollywood/3.jpg",
]

CONTACT_PAGE_ID = 217
PAGE_LABELS = {22: "home", 132: "about", 134: "expertise", CONTACT_PAGE_ID: "contact", 243: "blog"}


def link_url(value):
    """The URL in an ACF link field: a {url, title, target} dict, or occasionally a bare URL string."""
    if isinstance(value, dict):
        return value.get("url") or None
    if isinstance(value, str) and value.startswith("http"):
        return value
    return None


def fetch_all(endpoint, fields):
    """Every item of a REST collection. Pages can come back short (WordPress drops
    items the visitor can't see after paging), so follow X-WP-TotalPages."""
    items, page, total_pages = [], 1, 1
    while page <= total_pages:
        body, headers = http_get(
            f"{WP_BASE}/wp-json/wp/v2/{endpoint}?per_page=100&page={page}&_fields={fields}", with_headers=True
        )
        items += json.loads(body)
        total_pages = int(headers.get("X-WP-TotalPages", "1"))
        page += 1
    return items


def slot(owner, field_label, image_field, link_field, link_value, existing_image, rendered, note=None):
    url = link_url(link_value)
    path = imgix_path(url)
    return {
        "slot_id": f"{owner['type']}:{owner['id']}/{image_field}",
        "owner": owner,
        "label": f"{owner['name']} · {field_label}",
        "image_field": image_field,
        "link_field": link_field,
        "link_value": url if url else (link_value if link_value not in ("", None) else None),
        "imgix_path": path,
        "wp_url": url if url and not path else None,
        "existing_image_id": existing_image if isinstance(existing_image, int) else None,
        "rendered": rendered,
        "note": note,
    }


def space_slots(post):
    acf = post["acf"]
    owner = {"type": "post", "id": post["id"], "slug": post["slug"], "name": post["slug"], "kind": "space"}
    out = []
    for link, label in [
        ("space_featured_image_new", "featured image"),
        ("expertise_banner_imgix", "top banner"),
        ("expertise_bottom_banner_imgix", "bottom banner"),
    ]:
        image = LINK_TO_IMAGE[link]
        out.append(slot(owner, label, image, link, acf.get(link), acf.get(image), rendered=True))
    for i, section in enumerate(acf.get("image_sections") or []):
        for j, row in enumerate(section.get("images") or []):
            # The Space page renders only the first two gallery sections.
            out.append(
                slot(
                    owner,
                    f"gallery {i + 1}, photo {j + 1}",
                    f"image_sections[{i}].images[{j}].{ROW_IMAGE}",
                    f"image_sections[{i}].images[{j}].{ROW_LINK}",
                    row.get(ROW_LINK),
                    row.get(ROW_IMAGE),
                    rendered=i < 2,
                )
            )
    return out


def page_slots(page):
    acf = page["acf"] if isinstance(page["acf"], dict) else {}
    name = PAGE_LABELS.get(page["id"], page["slug"])
    owner = {"type": "page", "id": page["id"], "slug": page["slug"], "name": name, "kind": "page"}
    out = []
    if "simple_image" in acf:
        out.append(slot(owner, "header", "simple_photo", "simple_image", acf["simple_image"], acf.get("simple_photo"), True))
    if "newsletter_image" in acf:
        s = slot(owner, "newsletter", "newsletter_photo", "newsletter_image", acf["newsletter_image"], acf.get("newsletter_photo"), True)
        if s["imgix_path"] is None and s["wp_url"] is None:
            s["imgix_path"] = NEWSLETTER_CODE_DEFAULT
            s["note"] = (
                f"link field holds {acf['newsletter_image']!r}, not a URL; the page shows the "
                f"newsletter section's hardcoded default ({NEWSLETTER_CODE_DEFAULT})"
            )
        out.append(s)
    if "image_sections" in acf:
        # The About page renders only the first section, as its image grid.
        for i, section in enumerate(acf.get("image_sections") or []):
            for j, row in enumerate(section.get("images") or []):
                out.append(
                    slot(
                        owner,
                        f"image grid, photo {j + 1}" if i == 0 else f"image grid section {i + 1}, photo {j + 1}",
                        f"image_sections[{i}].images[{j}].{ROW_IMAGE}",
                        f"image_sections[{i}].images[{j}].{ROW_LINK}",
                        row.get(ROW_LINK),
                        row.get(ROW_IMAGE),
                        rendered=i == 0,
                    )
                )
    if "social_images" in acf:
        uses_defaults = bool(acf.get("use_defaults"))
        for j, row in enumerate(acf.get("social_images") or []):
            s = slot(
                owner,
                f"social grid, photo {j + 1}",
                f"social_images[{j}].{ROW_IMAGE}",
                f"social_images[{j}].{ROW_LINK}",
                row.get(ROW_LINK),
                row.get(ROW_IMAGE),
                rendered=True,
            )
            if uses_defaults:
                s["note"] = "use_defaults is on, so the page shows hardcoded photos; #18 drops that switch and the page shows this row's own image"
            out.append(s)
    return out


def imgix_strings(value, trail=""):
    """Every (acf path, string) under value that mentions imgix."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield from imgix_strings(v, f"{trail}.{k}" if trail else k)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from imgix_strings(v, f"{trail}[{i}]")
    elif isinstance(value, str) and "imgix" in value:
        yield trail, value


def main():
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    posts = fetch_all("posts", "id,slug,status,acf")
    pages = fetch_all("pages", "id,slug,status,acf")
    media = fetch_all("media", "id,source_url,mime_type,media_details")

    slots = []
    for post in posts:
        slots += space_slots(post)
    for page in pages:
        slots += page_slots(page)

    # Everything that mentions imgix must be a known slot, or a field no page displays.
    known = {(s["owner"]["type"], s["owner"]["id"], s["link_field"]) for s in slots}
    unrendered, unknown = [], []
    for kind, items in (("post", posts), ("page", pages)):
        for item in items:
            acf = item["acf"] if isinstance(item["acf"], dict) else {}
            for trail, value in imgix_strings(acf):
                field = re.sub(r"\.(url|title|target)$", "", trail)
                if (kind, item["id"], field) in known:
                    continue
                entry = {"owner": f"{kind}:{item['id']} {item['slug']}", "field": field, "value": value}
                (unrendered if kind == "post" and field.startswith("social_images[") else unknown).append(entry)
    if unknown:
        print("imgix values in fields this script doesn't know about:", file=sys.stderr)
        for u in unknown:
            print("  ", u, file=sys.stderr)
        sys.exit(1)

    # Keep only slots that need something: an imgix path to restore, or a WordPress URL to convert.
    action = [s for s in slots if s["imgix_path"] or s["wp_url"]]
    for s in action:
        if s["imgix_path"]:
            split_imgix_path(s["imgix_path"])  # validates the shape
    all_paths = sorted({s["imgix_path"] for s in action if s["imgix_path"]})
    # Photos the site showed only through Contact's hardcoded defaults. They fill no slot after #18.
    contact_uses_defaults = any(p["id"] == CONTACT_PAGE_ID and isinstance(p["acf"], dict) and p["acf"].get("use_defaults") for p in pages)
    code_only = sorted(set(SOCIAL_CODE_DEFAULTS) - set(all_paths)) if contact_uses_defaults else []

    by_id = {m["id"]: m for m in media}
    for s in action:
        if s["existing_image_id"] and s["existing_image_id"] not in by_id:
            s["note"] = (s["note"] or "") + f" existing image {s['existing_image_id']} is not in the media library"

    save_json(
        INVENTORY,
        {
            "source": WP_BASE,
            "slots": action,
            "imgix_paths": all_paths,
            "code_only_imgix_paths": code_only,
            "unrendered": unrendered,
            # Gallery spots that were empty before the restore, for Nishi's list.
            "already_empty": [s for s in slots if not (s["imgix_path"] or s["wp_url"] or s["existing_image_id"]) and s["rendered"]],
            "media": media,
        },
    )
    print(f"slots needing a photo or conversion: {len(action)} "
          f"(imgix: {sum(1 for s in action if s['imgix_path'])}, WordPress URL: {sum(1 for s in action if s['wp_url'])}, "
          f"not rendered: {sum(1 for s in action if not s['rendered'])})")
    print(f"unique imgix paths: {len(all_paths)}; "
          f"shown only through Contact's hardcoded defaults: {code_only}")
    print(f"imgix values in unrendered Space social grids: {len(unrendered)}")
    print(f"media library items: {len(media)}")
    print(f"wrote {INVENTORY}")


if __name__ == "__main__":
    main()
