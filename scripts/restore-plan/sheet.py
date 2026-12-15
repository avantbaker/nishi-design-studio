"""Step 5: build the side-by-side sheet from the restore plan.

Writes WORK_DIR/sheet/index.html: for each image slot, its references
(archived copy, backup) next to the chosen photo, with the evidence. Open it
in a browser to approve the plan.
"""

import html
from collections import Counter, defaultdict

from PIL import Image, ImageOps

from common import PLAN_JSON, SHEET_DIR, WORK_DIR, load_json

Image.MAX_IMAGE_PIXELS = None
THUMB = 520

SOURCE_LABEL = {
    "drive_original": "Drive original",
    "archived_copy": "Archived copy",
    "backup": "Backup",
    "existing_media": "Existing media item",
    "empty": "Empty",
    "none": "No slot",
}


def thumb(rel):
    if not rel:
        return None
    out = SHEET_DIR / "thumbs" / (rel.replace("/", "__") + ".jpg")
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(WORK_DIR / rel) as img:
            img.draft("RGB", (THUMB * 2, THUMB * 2))
            img = ImageOps.exif_transpose(img).convert("RGB")
            img.thumbnail((THUMB, THUMB), Image.LANCZOS)
            img.save(out, quality=82)
    return str(out.relative_to(SHEET_DIR))


def figure(label, rel=None, url=None, meta=""):
    src = thumb(rel) if rel else url
    img = f'<img loading="lazy" src="{html.escape(src)}">' if src else '<div class="none">nothing</div>'
    return f"<figure>{img}<figcaption><b>{html.escape(label)}</b><br>{html.escape(meta)}</figcaption></figure>"


def dims(d):
    return f"{d['width']}×{d['height']}" if d.get("width") else ""


def anchor(r):
    return "slot-" + "".join(ch if ch.isalnum() else "-" for ch in (r["slot_id"] or r["old_imgix_path"]))


# Flags worth a look before approving, with a short label for the checklist.
CHECK_FIRST = [
    ("Weakest kind of match", "weak match"),
    ("doesn't line up cleanly", "crop doesn't line up cleanly with the reference"),
    ("pre-edit file", "conversion points at a pre-edit file"),
    ("duplicates", "backup photo already used elsewhere in the Space; left empty"),
]


def row_html(r):
    refs = "".join(
        figure(
            {"archived_copy": "Archived copy (what imgix showed)", "backup": "Backup (WordPress image)"}.get(ref["kind"], ref["kind"]),
            ref.get("file"),
            meta=f"{dims(ref)} {ref.get('note', '')}",
        )
        for ref in r["references"]
    ) or figure("No reference")
    src = r.get("source") or {}
    chosen = figure(
        f"Chosen: {SOURCE_LABEL[r['source_type']]}",
        src.get("file"),
        src.get("url"),
        meta=" · ".join(x for x in [dims(src), src.get("file") or src.get("url") or ""] if x),
    )
    flags = "".join(f'<li class="flag">{html.escape(f)}</li>' for f in r.get("flags", []))
    return f"""
<section class="slot {r['source_type']}" id="{anchor(r)}">
  <header>
    <h3>{html.escape(r['slot'])}</h3>
    <span class="badge {r['source_type']}">{SOURCE_LABEL[r['source_type']]}</span>
    <code>{html.escape(r.get('old_imgix_path') or r.get('old_link_value') or '')}</code>
    <span class="target">→ {html.escape(r.get('target_filename') or '—')}</span>
  </header>
  <div class="pair"><div class="refs">{refs}</div><div class="arrow">→</div><div class="chosen">{chosen}</div></div>
  <p class="evidence">{html.escape(r['evidence'])}</p>
  <ul>{flags}</ul>
</section>"""


def main():
    plan = load_json(PLAN_JSON)
    rows = plan["rows"]
    groups = defaultdict(list)
    for r in rows:
        groups[r["group"]].append(r)
    counts = Counter(r["source_type"] for r in rows)
    nr = plan["numbering_rule"]
    summary = "".join(f"<li>{SOURCE_LABEL[k]}: <b>{v}</b></li>" for k, v in counts.most_common())
    numbering = (
        f"<p><b>Numbering rule:</b> checked on {nr['checked']} photos with both a Drive number match and an archived copy; "
        f"{nr['correct']} correct, {len(nr['wrong'])} wrong. "
        f"{'Trusted' if nr['trusted'] else 'Not trusted'} for the {len(nr['applies_to'])} photos with a number match and no archived copy.</p>"
    )
    checks = []
    for r in rows:
        for needle, label in CHECK_FIRST:
            if any(needle in f for f in r.get("flags", [])):
                checks.append(f'<li><a href="#{anchor(r)}">{html.escape(r["slot"])}</a>: {html.escape(label)}</li>')
    policy = (
        "<p><b>Backups:</b> backups show the photo a slot held before imgix (March 2022), usually not the photo imgix "
        "showed. Slots whose imgix photo can't be identified keep their own backup photo, from Drive where Drive has "
        "it, cut to the backup's framing where the backup is a tight crop.</p>"
    )
    toc = " · ".join(f'<a href="#{html.escape(g)}">{html.escape(g)}</a>' for g in groups)
    body = "".join(
        f'<h2 id="{html.escape(g)}">{html.escape(g)}</h2>' + "".join(row_html(r) for r in rs) for g, rs in groups.items()
    )
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Photo restore plan: side-by-side sheet</title>
<style>
  body {{ font: 14px/1.45 -apple-system, system-ui, sans-serif; margin: 0 auto; max-width: 1280px; padding: 24px; color: #222; }}
  h1 {{ margin: 0 0 8px; }} h2 {{ margin-top: 40px; border-bottom: 2px solid #222; padding-bottom: 4px; }}
  .slot {{ border: 1px solid #ddd; border-radius: 6px; padding: 12px; margin: 14px 0; }}
  .slot header {{ display: flex; gap: 12px; align-items: baseline; flex-wrap: wrap; }}
  .slot h3 {{ margin: 0; font-size: 15px; }}
  .badge {{ padding: 1px 8px; border-radius: 10px; font-size: 12px; font-weight: 600; color: #fff; }}
  .badge.drive_original {{ background: #1a7f37; }} .badge.archived_copy {{ background: #0969da; }}
  .badge.backup {{ background: #9a6700; }} .badge.empty {{ background: #cf222e; }}
  .badge.existing_media {{ background: #6e40c9; }} .badge.none {{ background: #6e7781; }}
  .target {{ color: #555; }}
  .pair {{ display: flex; gap: 12px; align-items: center; margin-top: 10px; }}
  .refs, .chosen {{ display: flex; gap: 10px; }}
  .arrow {{ font-size: 28px; color: #888; }}
  figure {{ margin: 0; width: 260px; }}
  figure img {{ width: 260px; height: 260px; object-fit: contain; background: #f4f4f4; display: block; }}
  figure .none {{ width: 260px; height: 260px; background: #fafafa; border: 1px dashed #ccc; display: grid; place-items: center; color: #999; }}
  figcaption {{ font-size: 12px; color: #444; word-break: break-all; }}
  .evidence {{ margin: 8px 0 0; color: #333; }}
  .flag {{ color: #9a3412; }}
</style></head><body>
<h1>Photo restore plan: side-by-side sheet</h1>
<p>Each image slot shows its references on the left and the photo the plan puts in the slot on the right.
Nothing has been written to WordPress. Plan file: <code>{html.escape(str(PLAN_JSON))}</code></p>
<ul>{summary}</ul>
{numbering}
{policy}
<h2>Check these first ({len(checks)})</h2>
<ul>{"".join(checks)}</ul>
<p>{toc}</p>
{body}
</body></html>"""
    SHEET_DIR.mkdir(parents=True, exist_ok=True)
    (SHEET_DIR / "index.html").write_text(page)
    print(f"wrote {SHEET_DIR / 'index.html'} ({len(rows)} rows)")


if __name__ == "__main__":
    main()
