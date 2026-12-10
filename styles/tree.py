"""Tree trace: the shortest tree that connects all dots (a minimum spanning tree), drawn by
walking round it: out along every branch and back. It grows from the start point like a
plant or a river network. Every branch is drawn twice, so it uses half the dots."""
import math

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import minimum_spanning_tree
from scipy.spatial import Delaunay, QhullError

from engine.types import PathJumps, Points
from engine.style_registry import LineStyle, StyleInputs, register


def spanning_tree(pts: Points) -> list[list[int]]:
    """Neighbour lists of a minimum spanning tree over the Delaunay edges of pts."""
    n = len(pts)
    tri = Delaunay(pts).simplices
    e = np.concatenate([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])
    e = np.unique(np.sort(e, axis=1), axis=0)
    w = np.linalg.norm(pts[e[:, 0]] - pts[e[:, 1]], axis=1) + 1e-9
    mst = minimum_spanning_tree(coo_matrix((w, (e[:, 0], e[:, 1])), shape=(n, n))).tocoo()
    adj = [[] for _ in range(n)]
    for a, b in zip(mst.row.tolist(), mst.col.tolist()):
        adj[a].append(b)
        adj[b].append(a)
    return adj


def walk(pts: Points, adj: list[list[int]], root: int) -> np.ndarray:
    """Visit order of a walk round the tree from root (each edge out and back). At every
    fork the branch turning most to the left is taken first, so the line never crosses
    itself."""
    out = [root]
    heading = {root: math.pi / 2}
    seen = np.zeros(len(pts), bool)
    seen[root] = True

    def children(v: int, parent: int) -> list[tuple[float, int, float]]:
        h = heading[v]
        kids = []
        for c in adj[v]:
            if c != parent and not seen[c]:
                a = math.atan2(pts[c, 1] - pts[v, 1], pts[c, 0] - pts[v, 0])
                kids.append(((h - a) % (2 * math.pi), c, a))
        kids.sort()
        return kids

    stack = [(root, -1, iter(children(root, -1)))]
    while stack:
        v, parent, it = stack[-1]
        nxt = next(it, None)
        if nxt is None:
            stack.pop()
            if stack:
                out.append(stack[-1][0])           # back to the fork
            continue
        _, c, a = nxt
        if seen[c]:
            continue
        seen[c] = True
        heading[c] = a
        out.append(c)
        stack.append((c, v, iter(children(c, v))))
    return np.array(out)


def make(inp: StyleInputs) -> PathJumps:
    pts = inp.stipple(max(10, inp.n // 2))
    root = inp.endpoint(pts, inp.settings.get('start_at', 'auto'))
    if root is None:
        root = int(np.argmax(pts[:, 1]))           # the bottom: trees grow up
    try:
        adj = spanning_tree(pts)
    except (QhullError, ValueError):                # too few or all-in-a-line dots
        path = pts[inp.tsp(pts)]
        return path, inp.jump_mask(path)
    path = pts[walk(pts, adj, root)]
    return path, inp.jump_mask(path)


register(LineStyle('tree', 'Tree trace (branches)', 'tsp', make,
                   'The shortest tree through the dots, walked out and back along each branch.',
                   order=22))
