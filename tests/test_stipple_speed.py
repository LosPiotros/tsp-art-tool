"""The faster dot placement must give exactly the same dots as the plain one."""
import numpy as np
from scipy.spatial import cKDTree

from engine import stipple as cs
def test_block_labels_match_the_full_lookup():
    rng = np.random.default_rng(3)
    for W, H, n in ((301, 207, 300), (640, 480, 2000), (97, 403, 150)):
        dens = rng.random((H, W)) * (rng.random((H, W)) > 0.2)
        ys, xs = np.nonzero(dens > 0)
        pix = np.c_[xs + 0.5, ys + 0.5]
        tree = cKDTree(rng.random((n, 2)) * [W, H])
        assert np.array_equal(cs._Blocks(xs, ys, W, H).labels(tree, pix), tree.query(pix)[1])


def test_same_dots_with_and_without_blocks(monkeypatch):
    yy, xx = np.mgrid[0:400, 0:300]
    dens = np.exp(-((xx - 150) ** 2 + (yy - 200) ** 2) / 8000.0)
    fast = cs.stipple(dens, 800, 12)
    monkeypatch.setattr(cs, 'BLOCK_MIN_CELL', 10 ** 9)
    assert np.array_equal(fast, cs.stipple(dens, 800, 12))
