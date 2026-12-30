"""Measure eye depth in the final, shaped head's local XY projection."""
import math


def _surface(points, faces):
    triangles = []
    for indices in faces:
        for i in range(0, len(indices)-2, 3):
            a, b, c = (points[indices[i+j]] for j in range(3))
            dx, dy = b[0]-a[0], b[1]-a[1]
            ex, ey = c[0]-a[0], c[1]-a[1]
            det = dx*ey - dy*ex
            if abs(det) > 1e-13:
                triangles.append((min(a[0], b[0], c[0]), max(a[0], b[0], c[0]),
                                  min(a[1], b[1], c[1]), max(a[1], b[1], c[1]),
                                  a, ey/det, -ex/det, -dy/det, dx/det, b[2]-a[2], c[2]-a[2]))
    return triangles


def _front(triangles, x, y):
    front = -math.inf
    for left, right, bottom, top, a, ux, uy, vx, vy, dz1, dz2 in triangles:
        if left <= x <= right and bottom <= y <= top:
            dx, dy = x-a[0], y-a[1]
            u, v = ux*dx+uy*dy, vx*dx+vy*dy
            if u >= -1e-6 and v >= -1e-6 and u+v <= 1.000001:
                front = max(front, a[2]+u*dz1+v*dz2)
    return front


def iris_correction(white, iris):
    """Return metres to lift only a deeply buried iris. The head faces +Z.

    AABB extrema often belong to different vertices. Compare both actual
    surfaces at the same positions; reject partial overlap and eyelid edges.
    """
    if not white or not iris:
        return 0.
    w, wf = white
    p, pf = iris
    if not w or not p or any(sum(map(len, faces)) > 60000 for faces in (wf, pf)):
        return 0.
    whites, pupils = _surface(w, wf), _surface(p, pf)
    if not whites or not pupils:
        return 0.
    x0, x1 = min(t[0] for t in whites), max(t[1] for t in whites)
    y0, y1 = min(t[2] for t in whites), max(t[3] for t in whites)
    gaps = []
    samples = 0
    for a in range(9):
        x = x0+(x1-x0)*(a+1)/10
        for b in range(7):
            y = y0+(y1-y0)*(b+1)/8
            wz = _front(whites, x, y)
            if math.isfinite(wz):
                samples += 1
                z = _front(pupils, x, y)
                if math.isfinite(z):
                    gaps.append(wz-z)
    if len(gaps) < max(10, samples*.55):
        return 0.
    gaps.sort()
    median = gaps[len(gaps)//2]
    if median < .0015 or gaps[len(gaps)//10] < .0005 or median > .015:
        return 0.
    # Preserve curvature and UVs. No sorting or depth-test overrides. Reject
    # wildly different surfaces, where lifting the sphere could pierce the face.
    limit = gaps[int(.9*len(gaps))]
    if limit-gaps[len(gaps)//10] > .004:
        return 0.
    return min(limit, median+.001) + .00008
