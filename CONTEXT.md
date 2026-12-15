# Nishi Design Studio

The marketing and portfolio website for Nishi Design Studio, an interior design studio. Nishi manages the site's content, including its photos, in WordPress; this site displays it.

## Language

### Site

**Space**:
A finished interior design project in Nishi's portfolio, with its own page on the site.
_Avoid_: project, post

**Image slot**:
One place on the site where a single photo appears, such as a Space's featured image or one position in its gallery. Each image slot has exactly one photo, chosen by Nishi.
_Avoid_: image field, picture

### Restore

**Restore**:
Putting each of Nishi's existing photos back into the image slot it filled before imgix stopped serving it: same photo, same order, or the slot's backup when that photo can't be identified. Choosing different photos is not part of a restore.
_Avoid_: migration, refresh, re-curation

**Drive original**:
The full-resolution file of a photo in Nishi's Google Drive folder. The preferred source for every restored photo.
_Avoid_: source image, raw

**Archived copy**:
A copy of a former imgix photo saved by the Wayback Machine. Used as the photo itself when no Drive original exists.
_Avoid_: cached image, snapshot

**Backup**:
The photo an image slot held in WordPress before the site switched to imgix, often at low resolution. It is usually a different photo from the one imgix later showed in that slot.
_Avoid_: fallback, placeholder

**Reference**:
Any image that shows which photo used to fill an image slot, used to find the matching Drive original. An archived copy shows the photo imgix showed; a backup shows only the photo the slot held before imgix.
_Avoid_: thumbnail, preview
