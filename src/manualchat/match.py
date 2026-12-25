"""Find a user's picture among the figures of the manuals by comparing the pictures themselves.

SIFT marks small details such as corners in both pictures. When many details of one picture lie in the same arrangement in a
figure, it is that figure, also when it is cropped or seen at an angle. No model is needed.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

ENOUGH = 15      # details that must agree. Unrelated pictures agree in fewer than 10


def details(image, most=500):
    """The positions of the details in a picture, and a description of each as a unit vector."""
    grey = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    zoom = 1000 / max(grey.shape)
    grey = cv2.resize(grey, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_AREA if zoom < 1 else cv2.INTER_CUBIC)
    points, vectors = cv2.SIFT_create(nfeatures=most).detectAndCompute(grey, None)
    if vectors is None:
        return np.zeros((0, 2), np.float32), np.zeros((0, 128), np.float32)
    return np.array([p.pt for p in points], np.float32), np.sqrt(vectors / (vectors.sum(1, keepdims=True) + 1e-7)).astype(np.float32)


def agreement(one, two):
    """How many details of two pictures agree in what they look like and in how they are arranged."""
    (p, a), (q, b) = one, two
    if len(a) < 8 or len(b) < 8:
        return 0
    alike = a @ b.T
    best = np.argpartition(-alike, 1, axis=1)[:, :2]
    value = np.take_along_axis(alike, best, 1)
    first = np.where(value[:, 0] >= value[:, 1], best[:, 0], best[:, 1])
    clear = 1 - value.max(1) < 0.64 * (1 - value.min(1))        # clearly closer than the second best
    if clear.sum() < 6:
        return 0
    p, q = p[clear], q[first[clear]]
    move, kept = cv2.estimateAffine2D(p, q, ransacReprojThreshold=15)
    if move is None:
        return 0
    large, small = np.linalg.svd(move[:, :2], compute_uv=False)
    if small < 0.3 or large > 3.5 or large / small > 1.8:      # no camera squeezes a picture like that
        return 0
    return len(np.unique(np.round(q[kept.ravel() > 0] / 4), axis=0))


def known(library, folder):
    """The details of all figures. They are saved, because it takes about half a minute to find them."""
    if getattr(library, "details", None):
        return library.details
    file, names = Path(folder) / "details.npz", [f.file for f in library.figures]
    if file.exists():
        saved = np.load(file)
        if list(saved["names"]) == names:
            ends = np.cumsum(saved["counts"])[:-1]
            vectors = saved["vectors"].astype(np.float32) / 255
            library.details = list(zip(np.split(saved["points"], ends), np.split(vectors, ends)))
            return library.details
    found = [details(cv2.imread(str(Path(folder) / "figures" / name))) for name in names]
    np.savez(file, names=np.array(names), counts=[len(p) for p, _ in found], points=np.concatenate([p for p, _ in found]),
             vectors=np.round(np.concatenate([v for _, v in found]) * 255).astype(np.uint8))
    library.details = found
    return found


def find(picture, library, folder):
    """The figure that a PNG or JPEG picture shows, or None."""
    if not library.figures:
        return None
    asked = details(cv2.imdecode(np.frombuffer(picture, np.uint8), cv2.IMREAD_COLOR))
    scores = [agreement(asked, figure) for figure in known(library, folder)]
    best = int(np.argmax(scores))
    return library.figures[best] if scores[best] >= ENOUGH else None
