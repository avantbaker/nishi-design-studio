"""Step 2c: download the Space folders from Nishi's Drive and index them.

Uses the rclone remote `gdrive` (scope drive.readonly) and the shared folder
named in RESTORE_DRIVE_REMOTE. Only the folders in FOLDERS are copied: the numbered Space folders, the folders holding each
Space's whole shoot, and the folder holding the About-grid photo.

  python drive.py download   # rclone copy, read-only
  python drive.py index      # writes WORK_DIR/drive.json

drive.json lists every image with the imgix folders it may hold photos for,
the number its filename starts with (if any) and which imgix folder that
number refers to, and its pixel size.
"""

import os
import re
import subprocess
import sys

from PIL import Image

from common import DRIVE_DIR, DRIVE_INDEX, WORK_DIR, save_json

# The shared Drive folder, as an rclone path such as "gdrive:<folder name>". It
# isn't kept in this public repo: set it in your shell before downloading.
REMOTE = os.environ.get("RESTORE_DRIVE_REMOTE")
RCLONE_FLAGS = ["--drive-shared-with-me", "--contimeout", "30s", "--timeout", "300s", "--transfers", "4"]

# Drive folder -> (imgix folders it holds photos for, kind). "numbered" folders
# look like partial copies of what was uploaded to imgix; "shoot" folders hold a
# Space's whole photo shoot. Either can hold a Drive original. "Social Moreno Pics" is the Hollywood Regency shoot: its 05.jpg
# is imgix moreno/05, which is pixel-identical to imgix something-hollywood/3.
FOLDERS = {
    "2 SOMETHING SO-CAL + COOL": (["something-socal"], "numbered"),
    "3 SOMETHING EARTHY + CONTEMPORARY": (["something-earthy"], "numbered"),
    "4 SOMETHING GRAND + GENERATIONAL": (["something-grand"], "numbered"),
    "5 SOMETHING BESPOKE + BIOPHILIC": (["something-bespoke"], "numbered"),
    "6 SOMETHING HOLLYWOOD REGENCY": (["something-hollywood"], "numbered"),
    "Something SO-CAL Cool": (["something-socal"], "shoot"),
    "Something Earthy+Contemporary": (["something-earthy"], "shoot"),
    "Something Grandiose+Multi-generational": (["something-grand"], "shoot"),
    "Something Bespoke, San Antonio, TX, 2017 Boutique ": (["something-bespoke"], "shoot"),
    "Something Hollywood Regency": (["something-hollywood"], "shoot"),
    "Something Masculine+Rustic": (["something-masculine"], "shoot"),
    "Social Moreno Pics": (["moreno", "something-hollywood"], "shoot"),
}

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"}
# "01.jpg", "1 COVER OF ALBUM.jpg", "12 - kitchen.jpg" -> 1 / 1 / 12. Camera names like
# "IMG_4021.jpg" or "NISHI-774.jpg" don't start with a number and get none.
LEADING_NUMBER = re.compile(r"^(\d{1,3})(?!\d)")


def download():
    if not REMOTE:
        sys.exit('Set RESTORE_DRIVE_REMOTE to the shared folder, e.g. RESTORE_DRIVE_REMOTE="gdrive:<folder name>".')
    for folder in FOLDERS:
        dest = DRIVE_DIR / folder.strip()
        print(f"copying {folder!r}", flush=True)
        subprocess.run(["rclone", "copy", f"{REMOTE}/{folder}", str(dest), *RCLONE_FLAGS], check=True)


def index():
    files = []
    for folder, (imgix_folders, kind) in FOLDERS.items():
        root = DRIVE_DIR / folder.strip()
        for f in sorted(root.rglob("*")):
            if not f.is_file() or f.suffix.lower() not in IMAGE_EXT or f.name.startswith("._"):
                continue
            m = LEADING_NUMBER.match(f.stem)
            try:
                with Image.open(f) as img:
                    w, h = img.size
            except Exception as e:
                print(f"  can't read {f}: {e}", file=sys.stderr)
                continue
            files.append(
                {
                    "file": str(f.relative_to(WORK_DIR)),
                    "drive_folder": folder.strip(),
                    "subpath": str(f.relative_to(root)),
                    "imgix_folders": imgix_folders,
                    # A filename's number refers to the first imgix folder only.
                    "numbers_for": imgix_folders[0],
                    "kind": kind,
                    "number": int(m.group(1)) if m else None,
                    "bytes": f.stat().st_size,
                    "width": w,
                    "height": h,
                }
            )
    save_json(DRIVE_INDEX, files)
    print(f"indexed {len(files)} images; wrote {DRIVE_INDEX}")


if __name__ == "__main__":
    {"download": download, "index": index}[sys.argv[1]]()
