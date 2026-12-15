"""Regenerates tests/fixtures/base_rgb.png (run only if you really mean to change the input).

The image is built from closed-form formulas (no RNG) so it is reproducible on any
numpy/OpenCV version. It is committed as a PNG so the test input is frozen: if this
script drifts, nothing in the suite changes until the PNG is deliberately re-committed.

Features, chosen so each operation has something to bite on:
  * horizontal gradient background            -> threshold has a visible edge
  * solid dark rectangle                      -> survives morph open, grows/shrinks
  * 1px bright line                           -> removed by open, kept by close
  * 1px dark pinholes inside a bright patch   -> filled by close, kept by open
  * isolated bright speck                     -> removed by open
"""
from pathlib import Path

import cv2
import numpy as np

H, W = 48, 64


def build() -> np.ndarray:
    _y, x = np.mgrid[0:H, 0:W]
    gray = (x * 255 // (W - 1)).astype(np.uint8)  # 0..255 gradient
    img = np.stack([gray, gray, gray], axis=-1)

    img[10:26, 8:24] = (20, 20, 20)            # solid dark rectangle
    img[30, 4:60] = (250, 250, 250)            # 1px bright line
    img[34:44, 36:56] = (240, 240, 240)        # bright patch...
    for py, px in [(37, 40), (39, 46), (41, 52)]:
        img[py, px] = (10, 10, 10)             # ...with pinholes
    img[5, 50] = (255, 255, 255)               # isolated speck
    # tint channels differently so RGB<->BGR mixups are detectable
    img[..., 0] = np.clip(img[..., 0].astype(int) + 10, 0, 255)
    img[..., 2] = np.clip(img[..., 2].astype(int) - 10, 0, 255)
    return img


if __name__ == "__main__":
    out = Path(__file__).parent / "fixtures" / "base_rgb.png"
    cv2.imwrite(str(out), cv2.cvtColor(build(), cv2.COLOR_RGB2BGR))
    print("wrote", out)
