"""opencv_support.py - the one place that imports OpenCV.

OpenCV (opencv-python) is needed for the cut-out, faces, the detail boost and the edge-based
styles. The engine still starts without it, so that a broken or missing install gives a
clear message where it is needed instead of a crash at start-up. Every module takes `cv2`
from here and calls require_cv2() before using it.

Blurring: the engine uses both scipy's gaussian_filter and OpenCV's GaussianBlur. They
round differently at the edges, and every drawing (and so every G-code file) depends on
which one each step uses, so each step keeps the one it was tuned with; the golden tests
pin the result. New code should prefer scipy.ndimage.gaussian_filter, which is always there.
"""
from types import ModuleType
from typing import Optional

cv2: Optional[ModuleType]
try:
    import cv2
except ImportError:          # the engine runs; the features below say what is missing
    cv2 = None

INSTALL_HINT = 'pip install opencv-python'


class OpenCVMissing(ValueError):
    """A feature that needs OpenCV was used without it. A ValueError, like the engine's
    other plain-language problems, so the window shows it as a message."""


def has_cv2() -> bool:
    return cv2 is not None


def require_cv2(feature: str) -> ModuleType:
    """OpenCV, or OpenCVMissing naming the feature that needs it."""
    if cv2 is None:
        raise OpenCVMissing(f'{feature} needs opencv-python ({INSTALL_HINT}).')
    return cv2
