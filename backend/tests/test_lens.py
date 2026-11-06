import numpy as np

from app.lens import MAX_PULL, REACH, fix_close_distortion, strength


def grid_image(h=400, w=400):
    img = np.zeros((h, w, 3), np.float32)
    img[::20, :] = 1.0
    img[:, ::20] = 1.0
    return img


def test_no_face_or_far_face_changes_nothing():
    img = grid_image()
    out, k = fix_close_distortion(img, None)
    assert k == 0 and out is img
    out, k = fix_close_distortion(img, (150, 150, 40, 40))          # face is 10% of the frame: far away
    assert k == 0 and np.array_equal(out, img)


def test_close_face_is_pulled_in_but_the_rim_and_outside_stay_put():
    img = grid_image()
    face = (100, 80, 200, 240)                                       # 60% of the frame height
    out, k = fix_close_distortion(img, face)
    assert 0 < k <= MAX_PULL and out.shape == img.shape
    cx, cy, R = 200, 80 + 240 * 0.55, REACH * 240
    assert not np.array_equal(out[int(cy) - 40:int(cy) + 40, 160:240], img[int(cy) - 40:int(cy) + 40, 160:240])
    yy, xx = np.mgrid[0:400, 0:400]
    outside = (xx - cx) ** 2 + (yy - cy) ** 2 > (R + 2) ** 2
    assert np.array_equal(out[outside], img[outside])                # nothing outside the warp radius moves


def test_strength_is_capped_and_grows_with_closeness():
    assert strength(0.1) == 0 and strength(0.9) == MAX_PULL
    assert strength(0.3) < strength(0.45) < strength(0.6)


def test_centre_shrinks_by_about_the_strength():
    img = np.zeros((400, 400, 3), np.float32)
    cx, cy = 200, 200
    yy, xx = np.mgrid[0:400, 0:400]
    img[(xx - cx) ** 2 + (yy - cy) ** 2 < 40 ** 2] = 1.0           # a bright disc at the face centre
    face = (100, int(200 - 0.55 * 240), 200, 240)
    out, k = fix_close_distortion(img, face)
    before, after = img[..., 0].sum(), out[..., 0].sum()
    assert after < before and abs(np.sqrt(after / before) - 1 / (1 + k)) < 0.02
