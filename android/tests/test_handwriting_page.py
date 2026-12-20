"""The phone's whole-page handwriting route: heocr uses the bundled page segmenter through the native runtime."""

import numpy as np
from heocr import handwriting_page

from heocr_mobile import device


def test_packaged_page_segmenter():
    device.prepare()
    phone = handwriting_page._phone
    assert phone is not None, "heocr has no phone runtime: the page route is off"
    config = handwriting_page.manuscript_config(None)
    assert config is not None and config.segmenter_model == phone.segmenter_model
    assert phone.segmenter_model.name == "segmenter.ort"
    # One small invented page through the native session: the maps are a quarter of the input, four channels.
    session = phone.session(phone.segmenter_model)
    maps, = session.run(["maps"], {"image": np.full((1, 3, 128, 96), 0.5, dtype=np.float32)})
    assert maps.shape == (1, 4, 32, 24) and np.isfinite(maps).all()
