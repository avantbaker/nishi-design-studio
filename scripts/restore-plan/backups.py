"""Step 2b: record and download backups.

A backup is the low-res WordPress image already sitting in a slot's image
field. Writes WORK_DIR/backups.json:

  { "<imgix path>": { "media_id", "url", "file", "width", "height", "slots" } }

When several slots share an imgix path, the first slot with a backup provides
it. plan.py only uses a backup for the slot that holds it.
"""

import io

from PIL import Image

from common import BACKUPS, BACKUPS_DIR, INVENTORY, WORK_DIR, http_get, load_json, path_key, save_json


def fetch(media, name):
    data = http_get(media["source_url"], binary=True, timeout=120)
    img = Image.open(io.BytesIO(data))
    ext = media["source_url"].rsplit(".", 1)[-1].lower()
    file = BACKUPS_DIR / f"{name}.{ext}"
    file.write_bytes(data)
    return {
        "media_id": media["id"],
        "url": media["source_url"],
        "file": str(file.relative_to(WORK_DIR)),
        "width": img.width,
        "height": img.height,
    }


def main():
    inv = load_json(INVENTORY)
    media = {m["id"]: m for m in inv["media"]}
    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)

    result = {}
    for s in inv["slots"]:
        path, mid = s["imgix_path"], s["existing_image_id"]
        if not (path and mid):
            continue
        if path in result:
            result[path]["slots"].append(s["slot_id"])
            continue
        result[path] = fetch(media[mid], path_key(path)) | {"slots": [s["slot_id"]]}
        print(f"{path}: media {mid} {result[path]['width']}x{result[path]['height']}")

    save_json(BACKUPS, result)
    print(f"backups: {len(result)} imgix paths; wrote {BACKUPS}")


if __name__ == "__main__":
    main()
