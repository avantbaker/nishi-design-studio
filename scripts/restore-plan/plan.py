"""Step 4: turn the evidence into the restore plan.

Writes WORK_DIR/restore-plan.json and restore-plan.csv: one row per image
slot, plus one row for each old imgix path that no longer fills a slot.

Source priority for each photo: Drive original -> archived copy -> backup ->
empty. How a photo is identified:

  archived copy  the archived copy shows what imgix served at that path, so a
                 Drive file showing the same photo is its Drive original
  number match   a Drive file named with the path's number, trusted only if
                 the numbering rule passes (see numbering_rule)
  backup         the slot's WordPress image. Backups turned out to be the
                 photos the slots held before imgix (March 2022), mostly not
                 the photo imgix showed, so they never identify the imgix
                 photo. The developer chose (#16) that a slot whose imgix photo
                 can't be identified keeps its own backup photo, as a Drive
                 original where Drive has it.
"""

import csv
import re
from collections import Counter, defaultdict

from PIL import Image, ImageOps

from common import (
    ARCHIVE,
    BACKUPS,
    CROPS_DIR,
    DRIVE_INDEX,
    IMGIX_FOLDER_TO_SPACE,
    INVENTORY,
    MATCHES,
    PLAN_CSV,
    PLAN_JSON,
    WORK_DIR,
    load_json,
    path_key,
    save_json,
    split_imgix_path,
    upload_limit_mb,
)
from similarity import compare, features, locate

# Use the archived copy instead of the Drive copy when it has at least this many times the pixels.
ARCHIVE_BEATS_DRIVE = 1.5

# Planar surfaces (a living wall, wallpaper) line up under a homography even across
# different shots, so a weak hit can be a different photo of the same wall.
# True matches here score NCC 0.89-1.0; different shots of the same wall 0.6-0.87.
WEAK_MATCH = 0.93

# Below this share of the Drive original, a reference counts as a tight crop,
# and the original is cut to the reference's framing.
TIGHT_CROP = 0.6


def compare_files(a, b):
    """compare() for two files in the work folder."""
    return compare(features(a), features(b))


def numbering_rule(paths, matches, archive):
    """#14's rule, with archived copies as the only references: numbering is
    trusted only if every photo with a number match and an archived copy has a
    number match showing that same photo."""
    checked, wrong, applies = [], [], []
    for p in paths:
        m = matches[p]
        if not m["number_files"]:
            continue
        if p in archive:
            checked.append(p)
            if not any(nf.get("vs_archived", {}).get("same") for nf in m["number_files"]):
                wrong.append(p)
        else:
            applies.append(p)
    return {
        "checked": len(checked),
        "correct": len(checked) - len(wrong),
        "wrong": wrong,
        "checked_paths": checked,
        "trusted": bool(checked) and not wrong,
        "applies_to": applies,
    }


def same_framing(a, b):
    """Two Drive files are copies of one photo (any size) only if they align
    almost exactly and neither is a crop of the other."""
    r = compare_files(a, b)
    return r["ncc"] >= 0.95 and r["coverage"] >= 0.9 and (r["crop"] or 0) >= 0.9


def pick(hits, drive_by_file, number_files=()):
    """The best-matching Drive file, swapped for a larger copy of the same photo if Drive has one.

    The highest NCC wins: a reference that is a crop also matches wider or
    nearby shots that contain the same objects, and those score lower. On a
    near-tie, a number match goes first, as #14 asks."""
    best = max(hits, key=lambda h: (round(h["ncc"], 2), h["file"] in number_files, h["inliers"]))
    copies = [best] + [h for h in hits if h is not best and h["ncc"] >= best["ncc"] - 0.02
                       and same_framing(best["file"], h["file"])]

    def size(h):
        d = drive_by_file[h["file"]]
        return (d["width"] * d["height"], d["kind"] == "shoot", d["bytes"])

    return max(copies, key=size), len(copies)


def match_text(h):
    return f"{h['inliers']} matching features, NCC {h['ncc']}, coverage {h['coverage']}"


def copies_text(n):
    return f"{n} Drive cop{'y' if n == 1 else 'ies'}"


def file_source(file, width, height, **extra):
    size = (WORK_DIR / file).stat().st_size
    return {"file": file, "width": width, "height": height, "bytes": size, **extra}


def empty(evidence, flags=()):
    return {"source_type": "empty", "source": None, "target_filename": None, "evidence": evidence,
            "flags": list(flags)}


def weak_flag(h):
    if h["ncc"] < WEAK_MATCH:
        return f"Weakest kind of match (NCC {h['ncc']}): check by eye that it's the same photo, not a nearby shot."
    return None


def crop_to_reference(choice, ref, ref_name, path):
    """If the reference is a tight crop of the chosen Drive original, cut the
    original to the reference's framing at full resolution (the developer's
    call on #16), so the slot shows what it showed before, sharper."""
    src = choice["source"]["file"]
    crop = compare_files(ref["file"], src)["crop"]
    if crop is None or crop >= TIGHT_CROP:
        return choice, None
    corners = locate(features(ref["file"]), features(src))
    if not corners:
        return choice, f"The {ref_name} is a tight crop, but it couldn't be located in the Drive original."
    with Image.open(WORK_DIR / src) as img:
        icc = img.info.get("icc_profile")
        img = ImageOps.exif_transpose(img)
        W, H = img.size
        xs, ys = [x * W for x, _ in corners], [y * H for _, y in corners]
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        # Keep the reference's exact proportions, centred on where it sits.
        aspect = ref["width"] / ref["height"]
        w, h = (w, w / aspect) if w / h > aspect else (h * aspect, h)
        scale = min(1.0, W / w, H / h)
        w, h = w * scale, h * scale
        left = min(max(cx - w / 2, 0), W - w)
        top = min(max(cy - h / 2, 0), H - h)
        box = (round(left), round(top), round(left + w), round(top + h))
        out = CROPS_DIR / f"{path_key(path)}.jpg"
        out.parent.mkdir(parents=True, exist_ok=True)
        img.crop(box).convert("RGB").save(out, quality=95, subsampling=0, icc_profile=icc)
    rel = str(out.relative_to(WORK_DIR))
    check = compare_files(ref["file"], rel)
    cw, ch = box[2] - box[0], box[3] - box[1]
    choice = choice | {
        "source": file_source(rel, cw, ch, cropped_from=src, crop_box=list(box)),
        "evidence": choice["evidence"] + (
            f" The {ref_name} shows about {round(crop * 100)}% of that photo, so it is cut to the {ref_name}'s "
            f"framing at full resolution ({cw}×{ch}; checked against the {ref_name}: NCC {check['ncc']}, "
            f"coverage {check['coverage']}, framing {check['crop']})."),
    }
    flag = f"Cropped from {src} to the {ref_name}'s framing."
    if not (check["ncc"] >= 0.9 and (check["crop"] or 0) >= 0.85):
        flag += " The crop doesn't line up cleanly with the reference: check it by eye."
    return choice, flag


def decide(path, matches, archive, backups, drive_by_file, rule):
    """Choose the photo for one old imgix path."""
    m = matches[path]
    arch, bk = archive.get(path), backups.get(path)
    refs = []
    if arch:
        refs.append({"kind": "archived_copy", "file": arch["file"], "width": arch["width"], "height": arch["height"],
                     "note": f"captured {arch['timestamp'][:8]} via {arch['via']}"})
    if bk:
        refs.append({"kind": "backup", "file": bk["file"], "width": bk["width"], "height": bk["height"],
                     "media_id": bk["media_id"], "note": f"media {bk['media_id']}"})
    flags = []
    number_files = [nf["file"] for nf in m["number_files"]]

    def drive(file, evidence, identity):
        d = drive_by_file[file]
        return {"source_type": "drive_original", "source": file_source(file, d["width"], d["height"]),
                "evidence": evidence, "identity": identity}

    def archived(evidence):
        return {"source_type": "archived_copy", "source": file_source(arch["file"], arch["width"], arch["height"]),
                "evidence": evidence, "identity": "archived_copy"}

    if arch:
        hits = m["archived_hits"]
        if not hits:
            choice = archived(f"No Drive file matches the archived copy; using the archived copy itself "
                              f"({arch['width']}×{arch['height']}, captured {arch['timestamp'][:8]}).")
        else:
            h, n = pick(hits, drive_by_file, number_files)
            d = drive_by_file[h["file"]]
            if arch["width"] * arch["height"] >= ARCHIVE_BEATS_DRIVE * d["width"] * d["height"]:
                # #14 asks for the best copy available. Here imgix served a bigger file than Drive holds.
                choice = archived(f"Drive has this photo ({h['file']}, {d['width']}×{d['height']}; {match_text(h)}), "
                                  f"but the archived copy is larger ({arch['width']}×{arch['height']}), so it is "
                                  f"the best copy available.")
                flags.append("Archived copy used over a smaller Drive copy.")
            else:
                how = "a number match" if h["file"] in number_files else "found in the rest of the Space's folders"
                choice = drive(h["file"], f"Same photo as the archived copy ({match_text(h)}); {how}. "
                                          f"Largest of {copies_text(n)} of that photo.", "archived_copy")
                choice, flag = crop_to_reference(choice, arch, "archived copy", path)
                flags += [flag, weak_flag(h)]
        if bk and not compare_files(arch["file"], bk["file"])["same"]:
            flags.append("Backup is a different photo from the archived copy (the slot's pre-imgix photo).")
    elif number_files and rule["trusted"]:
        nf = m["number_files"][0]
        if len(m["number_files"]) > 1:
            flags.append(f"{len(m['number_files'])} Drive files share this number; using {nf['file']}.")
        h, n = pick([{"file": nf["file"], "ncc": 1.0, "inliers": 0}] + nf["copies"], drive_by_file)
        choice = drive(h["file"], f"Number match {nf['file']} (numbering rule passed, {rule['correct']}/"
                                  f"{rule['checked']}); largest of {copies_text(n)} of that photo.", "number_match")
    elif bk:
        why = "no archived copy" + (", numbering not trusted" if number_files else ", no number match")
        hits = m["backup_hits"]
        if hits:
            h, n = pick(hits, drive_by_file, number_files)
            choice = drive(h["file"], f"Imgix photo unidentifiable ({why}). Using the backup's photo from Drive "
                                      f"({match_text(h)}); largest of {copies_text(n)}.", "backup")
            choice, flag = crop_to_reference(choice, bk, "backup", path)
            flags += [flag, weak_flag(h)]
        else:
            choice = {"source_type": "backup",
                      "source": {"media_id": bk["media_id"], "url": bk["url"], "file": bk["file"],
                                 "width": bk["width"], "height": bk["height"]},
                      "evidence": f"Imgix photo unidentifiable ({why}). Keeping the backup (media {bk['media_id']}).",
                      "identity": "backup"}
        flags.append("Not the photo imgix showed: this is the photo the slot held before imgix (2022).")
    else:
        why = ["no archived copy", "numbering not trusted" if number_files else "no Drive number match", "no backup"]
        choice = empty("Can't identify the photo: " + ", ".join(why) + ".") | {"identity": None}
    if number_files and not rule["trusted"] and not arch:
        flags.append(f"Drive number match {number_files[0]} not used: the numbering rule failed.")
    return choice | {"references": refs, "flags": [f for f in flags if f]}


# The upload's name for a page slot, by image field. Repeater rows add their position.
PAGE_FIELD_NAMES = {"simple_photo": "header", "newsletter_photo": "newsletter", "image_sections": "grid",
                    "social_images": "social", "space_featured_image": "featured", "expertise_banner_photo": "top-banner",
                    "expertise_bottom_banner_photo": "bottom-banner"}


def target_name(path, slots, choice):
    """`<space-slug>-<NN>.jpg` for a photo from a Space's imgix folder, wherever
    it's used (#14: Nishi finds a Space's photos by searching its name).
    Otherwise named after the first slot it fills, e.g. `about-grid-06.jpg`."""
    if choice["source_type"] in ("empty", "backup"):
        return None  # nothing to upload: empty, or an existing media item
    folder, num = split_imgix_path(path)
    space = IMGIX_FOLDER_TO_SPACE.get(folder)
    if space:
        return f"{space}-{num:02d}.jpg"
    s = slots[0]
    field = s["image_field"]
    name = PAGE_FIELD_NAMES[field.split("[")[0].split(".")[0]]
    position = re.findall(r"\[(\d+)\]", field)
    suffix = f"-{int(position[-1]) + 1:02d}" if position else ""
    return f"{s['owner']['name']}-{name}{suffix}.jpg"


def resolve_media(url, media):
    """The media item behind a WordPress upload URL. Edited images keep their
    pre-edit file, so also match the URL with WordPress's -e<timestamp> suffix removed."""
    for m in media:
        if m["source_url"] == url:
            return m, None
    for m in media:
        if re.sub(r"-e\d{10,}(?=\.\w+$)", "", m["source_url"]) == url:
            return m, f"The link points at the pre-edit file of media {m['id']}, which now serves {m['source_url'].rsplit('/', 1)[-1]}."
    return None, None


def drop_duplicate_backups(photos):
    """A backup photo that already fills another slot of the same Space would
    show twice: leave it out. Identified photos are kept first, then backup
    photos in path order, each checked against everything kept so far."""
    kept = defaultdict(list)
    for p, c in photos.items():
        if c["source"] and c["identity"] != "backup":
            kept[split_imgix_path(p)[0]].append((p, c["source"]["file"]))
    for p, c in photos.items():
        if c["identity"] != "backup":
            continue
        folder = split_imgix_path(p)[0]
        for other, file in kept[folder]:
            r = compare_files(c["source"]["file"], file)
            # Strict NCC, so a different shot of the same wall doesn't count as a duplicate.
            if c["source"]["file"] == file or (r["same"] and r["ncc"] >= 0.95):
                flags = [f for f in c["flags"] if not f.startswith("Cropped from")]
                photos[p] = c | empty(c["evidence"] + f" Left empty: that photo already fills {other}'s slots.",
                                      flags + [f"Backup photo duplicates {other}."])
                break
        else:
            kept[folder].append((p, c["source"]["file"]))


def slot_row(s, photos, backups, media):
    base = {
        "slot_id": s["slot_id"],
        "slot": s["label"],
        "group": s["owner"]["name"],
        "owner": s["owner"],
        "image_field": s["image_field"],
        "link_field": s["link_field"],
        "old_imgix_path": s["imgix_path"],
        "old_link_value": s["link_value"],
        "current_image_id": s["existing_image_id"],
    }
    if s["wp_url"]:
        m, note = resolve_media(s["wp_url"], media)
        if not m:
            return base | empty("The link field's WordPress URL matches no media item.", ["Needs a manual look."]) \
                | {"references": []}
        md = m.get("media_details") or {}
        return base | {"source_type": "existing_media",
                       "source": {"media_id": m["id"], "url": m["source_url"], "width": md.get("width"),
                                  "height": md.get("height")},
                       "evidence": f"The link field holds media {m['id']}'s URL; convert to that media item.",
                       "target_filename": None, "references": [], "flags": [note] if note else []}
    c = photos[s["imgix_path"]]
    row = base | {k: c[k] for k in ("source_type", "source", "evidence", "target_filename", "references", "flags")}
    if c["identity"] == "backup" and s["existing_image_id"] != backups[s["imgix_path"]]["media_id"]:
        # A backup is the photo one slot held before imgix; it says nothing about other slots.
        row |= empty("Can't identify the photo, and this slot has no backup of its own.")
    if s["note"]:
        row["flags"] = [s["note"]] + row["flags"]
    return row


def main():
    inv = load_json(INVENTORY)
    archive = load_json(ARCHIVE)
    backups = load_json(BACKUPS)
    matches = load_json(MATCHES)
    drive_by_file = {f["file"]: f for f in load_json(DRIVE_INDEX)}
    max_mb = upload_limit_mb()
    if max_mb is None:
        print("warning: WP_MAX_UPLOAD_MB isn't set in the environment or .env.local; files aren't checked "
              "against Pantheon's upload limit")

    slots_by_path = defaultdict(list)
    for s in inv["slots"]:
        if s["imgix_path"]:
            slots_by_path[s["imgix_path"]].append(s)
    paths = inv["imgix_paths"]
    rule = numbering_rule(paths + inv["code_only_imgix_paths"], matches, archive)

    photos = {}
    for p in paths:
        choice = decide(p, matches, archive, backups, drive_by_file, rule)
        choice["target_filename"] = target_name(p, slots_by_path[p], choice)
        photos[p] = choice
    drop_duplicate_backups(photos)

    # Crops made for photos that ended up empty aren't part of the plan.
    used = {c["source"]["file"] for c in photos.values() if c["source"] and c["source"].get("file")}
    for f in CROPS_DIR.glob("*.jpg"):
        if str(f.relative_to(WORK_DIR)) not in used:
            f.unlink()

    rows = []
    for s in inv["slots"]:
        row = slot_row(s, photos, backups, inv["media"])
        # An empty slot whose image field holds an image must be cleared, or that old backup keeps showing.
        row["clear_image_field"] = row["source_type"] == "empty" and bool(s["existing_image_id"])
        if row["clear_image_field"]:
            row["flags"].append(f"Clear the image field: it holds media {s['existing_image_id']}, which would keep showing.")
        if max_mb and (row["source"] or {}).get("bytes", 0) > max_mb * 1024 * 1024:
            row["flags"].append(f"Over Pantheon's {max_mb} MB upload limit: shrink before upload.")
        rows.append(row)

    for p in inv["code_only_imgix_paths"]:
        arch = archive.get(p)
        rows.append({
            "slot_id": None, "slot": "contact · social grid (hardcoded default)", "group": "contact",
            "owner": None, "image_field": None, "link_field": None, "old_imgix_path": p, "old_link_value": None,
            "current_image_id": None, "source_type": "none", "source": None, "target_filename": None,
            "references": [{"kind": "archived_copy", "file": arch["file"], "width": arch["width"],
                            "height": arch["height"], "note": ""}] if arch else [],
            "evidence": "Shown only through the social section's hardcoded defaults on Contact. #18 drops the "
                        "use_defaults switch, so Contact shows its own photos and this fills no image slot.",
            "flags": [], "clear_image_field": False,
        })

    save_json(PLAN_JSON, {"work_dir": str(WORK_DIR), "upload_limit_mb": max_mb, "numbering_rule": rule, "rows": rows})
    with open(PLAN_CSV, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["slot_id", "slot", "image_field", "old_imgix_path", "old_link_value", "source_type", "source",
                    "width", "height", "target_filename", "clear_image_field", "evidence", "flags"])
        for r in rows:
            src = r["source"] or {}
            w.writerow([r["slot_id"], r["slot"], r["image_field"], r["old_imgix_path"], r["old_link_value"],
                        r["source_type"], src.get("file") or src.get("url") or "", src.get("width"), src.get("height"),
                        r["target_filename"], r["clear_image_field"], r["evidence"], " | ".join(r["flags"])])

    print("rows:", len(rows), dict(Counter(r["source_type"] for r in rows)))
    print("photos:", dict(Counter(c["source_type"] for c in photos.values())))
    print(f"numbering rule: {rule['correct']}/{rule['checked']} correct, wrong: {rule['wrong']}, "
          f"trusted: {rule['trusted']}, applies to {len(rule['applies_to'])}")
    print(f"wrote {PLAN_JSON} and {PLAN_CSV}")


if __name__ == "__main__":
    main()
