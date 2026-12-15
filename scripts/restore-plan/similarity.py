"""Image-similarity check used to match references to Drive originals.

References are often crops (WordPress backups were cut to the gallery grid's
proportions) and resized, so a whole-image hash isn't enough. Instead:

1. SIFT keypoints, Lowe ratio test, RANSAC homography -> inlier count.
2. Warp the candidate onto the reference with that homography and measure
   normalized cross-correlation (NCC) over the overlap, plus how much of the
   reference the candidate covers.

The same photo gives many inliers, NCC near 1 and full coverage. A different
shot of the same room gives fewer inliers, or a warped geometry with low NCC.
"""

import hashlib
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

from common import FEATURE_CACHE, WORK_DIR

Image.MAX_IMAGE_PIXELS = None

FEATURE_SIDE = 1000  # longest side, in pixels, that features are computed at
SAME_PHOTO = {"inliers": 40, "ncc": 0.6, "coverage": 0.85}

_sift = cv2.SIFT_create(nfeatures=4000)


def load_gray(path, max_side=FEATURE_SIDE):
    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img)
        img = img.convert("L")
        scale = max_side / max(img.size)
        if scale < 1:
            img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
        return np.asarray(img)


class Features:
    def __init__(self, path, cache_dir):
        self.path = str(path)
        st = Path(path).stat()
        key = hashlib.sha1(f"{self.path}|{st.st_size}|{st.st_mtime}|{FEATURE_SIDE}".encode()).hexdigest()
        cache = Path(cache_dir) / f"{key}.npz"
        if cache.exists():
            d = np.load(cache)
            self.gray, self.pts, self.desc = d["gray"], d["pts"], d["desc"]
            return
        self.gray = load_gray(path)
        kps, desc = _sift.detectAndCompute(self.gray, None)
        self.pts = np.float32([k.pt for k in kps]) if kps else np.zeros((0, 2), np.float32)
        self.desc = desc if desc is not None else np.zeros((0, 128), np.float32)
        cache.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(cache, gray=self.gray, pts=self.pts, desc=self.desc)


_features = {}


def features(rel):
    """Features of a file in the work folder, computed once and cached on disk."""
    if rel not in _features:
        _features[rel] = Features(WORK_DIR / rel, FEATURE_CACHE)
    return _features[rel]


_matcher = cv2.FlannBasedMatcher({"algorithm": 1, "trees": 5}, {"checks": 64})


def _homography(ref, cand):
    """(H, inliers) mapping candidate points onto the reference, or (None, 0)."""
    if len(ref.desc) < 8 or len(cand.desc) < 8:
        return None, 0
    pairs = _matcher.knnMatch(cand.desc, ref.desc, k=2)
    good = [m for m, n in (p for p in pairs if len(p) == 2) if m.distance < 0.75 * n.distance]
    if len(good) < 8:
        return None, 0
    src = cand.pts[[m.queryIdx for m in good]]
    dst = ref.pts[[m.trainIdx for m in good]]
    H, mask = cv2.findHomography(src, dst, cv2.RANSAC, 5.0)
    return (H, int(mask.sum())) if H is not None else (None, 0)


def _ref_corners_in_cand(H, ref):
    """The reference's four corners in the candidate's pixels, or None."""
    h, w = ref.gray.shape
    corners = np.float32([[0, 0], [w, 0], [w, h], [0, h]]).reshape(-1, 1, 2)
    try:
        return cv2.perspectiveTransform(corners, np.linalg.inv(H)).reshape(-1, 2)
    except np.linalg.LinAlgError:
        return None


def locate(ref, cand):
    """Where the reference sits inside the candidate: its four corners as
    fractions of the candidate's width and height, or None."""
    H, _ = _homography(ref, cand)
    pts = _ref_corners_in_cand(H, ref) if H is not None else None
    if pts is None:
        return None
    ch, cw = cand.gray.shape
    return [(float(x) / cw, float(y) / ch) for x, y in pts]


def compare(ref, cand):
    """How well `cand` matches `ref`: {inliers, ncc, coverage, crop, same}.

    coverage is the share of the reference the candidate covers once aligned;
    crop is the share of the candidate the reference shows (the sheet calls it
    framing: 1.0 when both show the same frame)."""
    out = {"inliers": 0, "ncc": 0.0, "coverage": 0.0, "crop": None}
    H, inliers = _homography(ref, cand)
    if H is None:
        return out | {"same": False}
    out["inliers"] = inliers

    h, w = ref.gray.shape
    # How much of the candidate the reference shows: 1.0 for the whole photo, 0.3 for a tight crop.
    in_cand = _ref_corners_in_cand(H, ref)
    if in_cand is not None:
        ch, cw = cand.gray.shape
        out["crop"] = round(min(1.0, abs(cv2.contourArea(in_cand)) / (cw * ch)), 3)
    warped = cv2.warpPerspective(cand.gray, H, (w, h), flags=cv2.INTER_AREA)
    valid = cv2.warpPerspective(np.full(cand.gray.shape, 255, np.uint8), H, (w, h), flags=cv2.INTER_NEAREST) > 0
    # Ignore a thin border, where resampling and JPEG edges disagree.
    valid = cv2.erode(valid.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    out["coverage"] = round(float(valid.mean()), 3)
    if valid.sum() > 1000:
        a = ref.gray[valid].astype(np.float32)
        b = warped[valid].astype(np.float32)
        a -= a.mean()
        b -= b.mean()
        denom = float(np.sqrt((a * a).sum() * (b * b).sum()))
        out["ncc"] = round(float((a * b).sum() / denom), 3) if denom else 0.0
    out["same"] = (
        out["inliers"] >= SAME_PHOTO["inliers"]
        and out["ncc"] >= SAME_PHOTO["ncc"]
        and out["coverage"] >= SAME_PHOTO["coverage"]
    )
    return out
