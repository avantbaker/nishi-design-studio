"""Step 3: compare references with Drive files and record the evidence.

For every old imgix path this records, without deciding anything yet:

  number_files    Drive files in that Space's folders whose name starts with
                  the path's number, and whether each one shows the same photo
                  as the archived copy and as the backup
  archived_hits   Drive files showing the same photo as the archived copy,
                  number matches checked first, then the rest of the Space
  backup_hits     the same for the backup
  copies          for each number file, other Drive files showing the same
                  photo (so the largest copy can be chosen)

plan.py turns this evidence into decisions. Writes WORK_DIR/matches.json.
"""

import sys
from collections import defaultdict

from common import (
    ARCHIVE,
    BACKUPS,
    DRIVE_INDEX,
    INVENTORY,
    MATCHES,
    load_json,
    save_json,
    split_imgix_path,
)
from similarity import compare, features


def hits(ref_rel, files):
    """Drive files that show the same photo as ref, best first, with metrics."""
    ref = features(ref_rel)
    out = []
    for f in files:
        r = compare(ref, features(f["file"]))
        if r["same"]:
            out.append({"file": f["file"], **r})
    return sorted(out, key=lambda h: (-h["ncc"], -h["inliers"]))


def main():
    inv = load_json(INVENTORY)
    archive = load_json(ARCHIVE)
    backups = load_json(BACKUPS)
    drive = load_json(DRIVE_INDEX)

    by_folder = defaultdict(list)
    for f in drive:
        for folder in f["imgix_folders"]:
            by_folder[folder].append(f)

    paths = inv["imgix_paths"] + inv["code_only_imgix_paths"]
    print(f"computing features for {len(drive)} Drive files…", flush=True)
    for i, f in enumerate(drive):
        features(f["file"])
        if i % 50 == 49:
            print(f"  {i + 1}/{len(drive)}", flush=True)

    result = {}
    for path in paths:
        folder, num = split_imgix_path(path)
        space_files = by_folder.get(folder, [])
        number_files = [f for f in space_files if f["number"] == num and f["numbers_for"] == folder]
        rest = [f for f in space_files if f not in number_files]
        entry = {"folder": folder, "number": num, "number_files": [], "archived_hits": [], "backup_hits": []}

        for ref_kind, ref in (("archived", archive.get(path)), ("backup", backups.get(path))):
            if not ref:
                continue
            # Number matches first, then the rest of that Space's folders.
            entry[f"{ref_kind}_hits"] = hits(ref["file"], number_files) + hits(ref["file"], rest)

        for nf in number_files:
            info = {"file": nf["file"], "width": nf["width"], "height": nf["height"]}
            for ref_kind, ref in (("archived", archive.get(path)), ("backup", backups.get(path))):
                if ref:
                    info[f"vs_{ref_kind}"] = compare(features(ref["file"]), features(nf["file"]))
            # Other Drive files showing this same photo, to find the largest copy.
            info["copies"] = hits(nf["file"], [f for f in space_files if f["file"] != nf["file"]])
            entry["number_files"].append(info)

        result[path] = entry
        summary = (
            f"numbers={len(number_files)} "
            f"archived_hits={len(entry['archived_hits'])} backup_hits={len(entry['backup_hits'])}"
        )
        print(f"{path}: {summary}", flush=True)

    save_json(MATCHES, result)
    print(f"wrote {MATCHES}")


if __name__ == "__main__":
    sys.exit(main())
