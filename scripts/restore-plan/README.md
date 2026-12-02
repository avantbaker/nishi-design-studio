# Restore plan

Builds the **restore plan** for #14 (which photo goes back into every image slot that used to show an imgix photo), then writes the approved plan to WordPress. Steps 1 to 5 only read: from live WordPress over the public REST API, from the Wayback Machine, and from Nishi's Drive through the read-only rclone remote `gdrive`. Only step 6, the restore writer (#17), writes to WordPress, and only from the approved plan.

Everything the scripts download or produce goes in `~/Projects/nishi-photo-restore/`, outside the repo. Set `RESTORE_WORK_DIR` to use a different folder.

## Setup

```sh
python3 -m venv ~/Projects/nishi-photo-restore/.venv
~/Projects/nishi-photo-restore/.venv/bin/pip install -r scripts/restore-plan/requirements.txt
```

## Steps

Run each step from this folder with the venv's Python. Each step reads the previous steps' files.

| Step | Script | Writes |
|---|---|---|
| 1. List every image slot with a link field, and its old imgix path | `inventory.py` | `inventory.json` |
| 2a. Find and download archived copies from the Wayback Machine | `wayback.py` | `archive/`, `archive.json` |
| 2b. Download backups (each slot's existing WordPress image) | `backups.py` | `backups/`, `backups.json` |
| 2c. Download the Space folders from Drive, read-only, and index them. Set `RESTORE_DRIVE_REMOTE="gdrive:<shared folder name>"` first; the folder isn't named in this public repo | `drive.py download`, then `drive.py index` | `drive/`, `drive.json` |
| 3. Compare references with Drive files and record the evidence | `match.py` | `matches.json`, `cache/` |
| 4. Choose a source for every slot, and cut tight crops | `plan.py` | `restore-plan.json`, `restore-plan.csv`, `crops/` |
| 5. Build the side-by-side sheet for approval | `sheet.py` | `sheet/index.html` |
| 6. Write the approved plan to WordPress: dry run first, then `--apply` | `write.py` | WordPress, and `restore-log.jsonl` |

`plan.py` reads `WP_MAX_UPLOAD_MB` from the environment, or else from the repo's `.env.local`, to flag files over Pantheon's upload limit. It warns if neither has it.

## Writing to WordPress

`write.py` reads only `restore-plan.json` and the photo files it names. Pick the slots by their top-level ACF field, or take them all:

```sh
python write.py --field space_featured_image            # dry run for the Space featured images (#17)
python write.py --field space_featured_image --apply    # write them to Live
python write.py --all                                   # dry run for every slot (#18)
```

- **The dry run is the default.** It lists every change, grouped by post or page, with each field's current Live value next to the new one, and writes nothing. The developer reviews it before every real run. There is no rehearsal on Pantheon's Test environment.
- **A real run** uploads each photo once through the REST media endpoint (`<space-slug>-<NN>.jpg`), then sets the ACF image fields, one update per post or page. A slot inside a repeater (`image_sections[1].images[3].image`) is written by sending the whole repeater back with only that image changed. A slot that must be cleared is sent as `0`, which ACF stores as no image: ACF skips a `null` inside a repeater row, so the old photo would stay.
- **Re-running is safe.** A slot whose field already holds its photo is skipped. A photo already uploaded is reused rather than uploaded again: one recorded in the log, or one with the target file name uploaded by the restore's own WordPress user (an upload whose answer was lost).
- **Live changes are respected.** A slot whose field no longer holds what it held when the plan was built is skipped and reported, not overwritten.
- **Nothing is deleted.** Backups that a restored photo replaces stay in the media library.
- **Files over `WP_MAX_UPLOAD_MB`** are shrunk into `shrunk/` before upload. Every other file is uploaded as-is.
- **Every change is logged** in `restore-log.jsonl` in the work folder, one JSON line each: uploads (file, media ID, URL) and field changes (old value → new value, with both URLs), so a mistake can be undone by hand in the WordPress admin. If WordPress doesn't hold the expected value after an update, the writer still logs the fields that did change, then stops.

It logs in like a browser, because Pantheon drops the `Authorization` header (#15): it loads `wp-login.php` for WordPress's test cookie, posts `WP_USERNAME` and `WP_PASSWORD` from `.env.local`, gets a REST nonce from `admin-ajax.php?action=rest-nonce`, and sends it as `X-WP-Nonce` with the session cookies. On `rest_cookie_invalid_nonce` it logs in again.

### Large photos on Pantheon

Pantheon answers **502** when WordPress makes the resized copies of a large photo (seen at 24 MP and up). WordPress has usually saved the upload by then. The writer finds it, asks WordPress to finish the copies (`POST /wp/v2/media/<id>/post-process`, as the block editor does), and carries on. For the largest photos those requests fail too: the full-size file is saved and is what the site shows, but some of WordPress's own resized copies are missing. The writer warns, and the log entry says so.

This WordPress doesn't make a `-scaled` copy of large images, so the site's image field points at the full-size original and Next's image optimization resizes from that.

## How a photo is identified

- An **archived copy** shows exactly what imgix served at a path. A Drive file showing the same photo is that path's **Drive original**. If none does, the archived copy itself is used.
- A Drive file whose name starts with the path's number (`12.jpg`, `01.jpg`, `1 COVER OF ALBUM.jpg`) is a **number match**. Number matches are trusted only if every photo with both a number match and an archived copy has a number match showing the same photo. That's #14's numbering rule.
- **Backups don't identify the imgix photo.** They were uploaded in March 2022, two months before the site switched to imgix, and most show a different photo from the archived copy at the same path. The developer decided (#16) that a slot whose imgix photo can't be identified keeps its own backup photo, using the Drive original of that photo where Drive has one. It's left empty if that photo already fills another slot of the same Space.

"Same photo" is decided in `similarity.py`, because backups are cropped and resized. It uses SIFT features matched with a RANSAC homography, then checks pixel correlation (NCC) and coverage after aligning the two images. Every match is also checked by eye on the sheet.

## How the copy is chosen

- Among the Drive files that match a reference, the highest NCC wins. A flat surface, such as a living wall, lines up under a homography even across different shots, so lower-scoring hits can be other photos of the same wall. Another file replaces the winner only if it is the same photo at the same framing and has more pixels.
- If the archived copy has at least 1.5× the pixels of the best Drive copy, the archived copy is used. #14 asks for the best copy available, and for a few photos imgix served a bigger file than Drive holds.
- Where the reference shows less than 60% of its Drive original (a tight crop), the original is cut to the reference's framing at full resolution and saved in `crops/`. That was the developer's call on #16, so the slot shows what it used to, but sharper. Each crop is checked against its reference.
- The sheet's "Check these first" list links to rows that need a look: a weak match (NCC below 0.93), a crop that doesn't line up cleanly, a conversion that points at a pre-edit file, and a backup photo that already fills another slot of the same Space (left empty).
- Photos from a Space's imgix folder are named `<space-slug>-<NN>.jpg`, wherever they're used. Others are named after the first slot they fill, e.g. `about-grid-06.jpg`.

## The plan file

`restore-plan.json` has one row per image slot. `restore-plan.csv` is the same data, flattened for a spreadsheet.

| Field | Meaning |
|---|---|
| `slot_id`, `slot`, `owner` | The image slot: the post or page, and a readable label |
| `image_field` | The ACF field to set, as a REST path, e.g. `image_sections[1].images[3].image` |
| `link_field`, `old_link_value`, `old_imgix_path` | The link field the slot used and its value |
| `source_type` | `drive_original`, `archived_copy`, `backup`, `existing_media` (the three newer Spaces' WordPress URLs), `empty`, or `none` (an old path that fills no slot) |
| `source` | Where the photo is: `file` (relative to the work folder) or `media_id` and `url`. A crop also has `cropped_from` and `crop_box` |
| `target_filename` | The upload's filename, or empty when nothing is uploaded |
| `current_image_id` | The slot's image field when the plan was built |
| `clear_image_field` | `true` for an empty row whose image field still holds an image. The writer must clear it, or that old backup keeps showing |
| `evidence`, `references`, `flags` | Why this photo, what it was compared with, and what to check |
