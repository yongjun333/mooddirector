import os, sys
import cv2
import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.retouch import retouch, roll_off  # noqa: E402
from app.skin import skin_mask, smooth_skin  # noqa: E402
from make_shotset import base_portrait, jpg  # noqa: E402


@pytest.fixture(scope="module")
def portrait():
    """Studio portrait plus fine grain, standing in for pores and stubble on a phone photo."""
    p = base_portrait()
    rng = np.random.default_rng(7)
    grain = cv2.GaussianBlur(rng.normal(0, 0.035, p.shape[:2]).astype(np.float32), (0, 0), 0.8)
    return np.clip(p + grain[..., None], 0, 1).astype(np.float32)


def _hf(img, m, thr=0.5):
    g = cv2.cvtColor((img * 255).astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32)
    d = g - cv2.GaussianBlur(g, (0, 0), 1.6)
    sel = m > thr
    return float(np.abs(d[sel]).mean())


def test_mask_found_on_a_face_and_none_without(portrait):
    m = skin_mask(portrait)
    assert m is not None and m.shape == portrait.shape[:2] and 0.0 <= m.min() and m.max() <= 1.0
    assert 0.02 < float(m.mean()) < 0.5
    rng = np.random.default_rng(0)
    assert skin_mask(rng.random((600, 450, 3)).astype(np.float32)) is None


def test_fine_texture_drops_inside_mask_but_not_outside(portrait):
    m = skin_mask(portrait)
    out = smooth_skin(portrait, m, strength=0.8)
    assert _hf(out, m) < 0.8 * _hf(portrait, m)                  # pores / stubble softened
    outside = m < 0.01
    assert np.abs(out - portrait)[outside].max() < 0.01           # hair, clothes, background untouched


def test_smoothing_keeps_some_texture_so_skin_is_not_plastic(portrait):
    m = skin_mask(portrait)
    out = smooth_skin(portrait, m, strength=0.8)
    assert _hf(out, m) > 0.25 * _hf(portrait, m)


def test_no_mask_or_zero_strength_is_identity(portrait):
    assert smooth_skin(portrait, None) is portrait
    assert smooth_skin(portrait, skin_mask(portrait), strength=0.0) is portrait


def test_pipeline_reports_smoothing_and_survives_no_face():
    rng = np.random.default_rng(1)
    noise = jpg(np.clip(rng.normal(0.5, 0.2, (600, 450, 3)), 0, 1).astype(np.float32))
    _, rep = retouch(noise)
    assert rep.skin_smoothed is False
    _, rep2 = retouch(jpg(base_portrait()))
    assert rep2.skin_smoothed is True


def test_roll_off_keeps_highlight_detail_and_hue():
    ramp = np.linspace(0.7, 1.0, 100, dtype=np.float32)
    img = np.stack([ramp, ramp * 0.95, ramp * 0.9], -1)[None].repeat(4, 0)
    out = roll_off(img)
    assert out.max() < 0.99 and np.all(np.diff(out[0, :, 0]) > 0)       # no clipping, still monotonic (detail kept)
    assert np.allclose(out[..., 1] / out[..., 0], img[..., 1] / img[..., 0], atol=1e-3)   # hue unchanged


def _lab(img):
    return cv2.cvtColor(img.astype(np.float32), cv2.COLOR_RGB2LAB)


def test_red_pimple_removed_but_dark_mole_kept(portrait):
    from app.retouch import remove_blemishes
    m = skin_mask(portrait)
    ys, xs = np.where(m > 0.9)
    cy, cx = int(np.median(ys)), int(np.median(xs))
    r = max(3, int(np.sqrt((m > 0.5).sum()) * 0.02))
    img = portrait.copy()
    yy, xx = np.mgrid[:img.shape[0], :img.shape[1]]
    pim = (yy - cy) ** 2 + (xx - (cx - 5 * r)) ** 2 < r * r
    mole = (yy - cy) ** 2 + (xx - (cx + 5 * r)) ** 2 < r * r
    lab = _lab(img); lab[pim, 1] += 14; lab[pim, 0] -= 3
    img = np.clip(cv2.cvtColor(lab, cv2.COLOR_LAB2RGB), 0, 1)
    img[mole] = img[mole] * 0.45                                    # dark, not red
    before_a = _lab(img)[pim, 1].mean()
    out = remove_blemishes(img, m)
    assert _lab(out)[pim, 1].mean() < before_a - 6                   # the red spot is gone
    assert _lab(out)[mole, 0].mean() < _lab(img)[mole, 0].mean() + 6  # the mole stays dark
