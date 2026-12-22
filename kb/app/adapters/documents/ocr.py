"""OCR with RapidOCR (PP-OCRv6 small models on ONNX Runtime, Apache-2.0).

Only the model files that ship inside the rapidocr package are used. They are pinned by the
package's SHA-256 in uv.lock, and RapidOCR is given their paths, so it never downloads anything.
The models read English letters (Hinglish typed in English too); other scripts are not read.
"""

from __future__ import annotations

import re
from pathlib import Path

import cv2
import numpy as np
import rapidocr
from PIL import Image
from rapidocr import RapidOCR

from app.adapters.documents.reader import OcrReading, PageOcr

MODELS = Path(rapidocr.__file__).parent / "models"
FILES = {
    "Det.model_path": "PP-OCRv6_det_small.onnx",  # finds the lines of text
    "Rec.model_path": "PP-OCRv6_rec_small.onnx",  # reads each line
    "Cls.model_path": "ch_ppocr_mobile_v2.0_cls_mobile.onnx",  # turns upside-down lines
}


# OCR often reads a capital I at the start of a word as a small l ("lyer" for "Iyer", "lnc" for
# "Inc"). An English word starting with l is followed by a vowel (later, lives), so an l followed
# by a consonant is turned back into I. This matters for privacy: "Ramesh lyer" hides as a name
# only when it reads "Ramesh Iyer".
# "ly" also starts real words (lying, lyrics), so it is fixed only right after a capitalised word,
# where a surname sits ("Ramesh lyer").
_MISREAD_I = re.compile(r"\bl(?=[bcdfghjkmnpqrstvwxz])")
_MISREAD_IY = re.compile(r"(\b[A-Z][a-z]+ )l(?=y)")


def fix_misread_i(text: str) -> str:
    return _MISREAD_IY.sub(r"\1I", _MISREAD_I.sub("I", text))


# Measured 2026-12-19 on made-up pages: clear print reads at 0.95-0.99 confidence per line;
# blurred lines that came out wrong ("We sell sed its o 00 farmers") scored 0.84-0.86.
LOW_LINE = 0.9  # a line below this is probably misread, and is left out of the text
MIN_MEAN = 0.93  # below this on average, or...
MAX_LOW_SHARE = 0.25  # ...more than a quarter of lines low: the page is too unclear to trust
# The model also knows Chinese, Japanese and Korean letters; on a blurred page it "sees" them.
# Only English letters are read, so a line with them counts as misread.
_OTHER_SCRIPT = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff]")
# With no lines at all: a sharp or plain picture has no text; a blurred one with some contrast
# (sharpness under 50; clear pages measured about 5,000, blurred ones under 5) is unclear.
BLURRED = 50.0
SOME_CONTRAST = 10.0


class RapidPageOcr(PageOcr):
    def __init__(self, threads: int) -> None:
        """Loads the three small models and reads one blank picture, so the first upload does
        not wait. Missing files stop the start (fail closed) instead of triggering a download."""
        params: dict[str, object] = {"Global.log_level": "error",
                                     "Global.text_score": 0.3,  # low lines are judged, not lost
                                     # Text is found on a copy at most 1,280 px long: about 30%
                                     # faster, and print down to about 5 pt is still found.
                                     "Det.limit_type": "max", "Det.limit_side_len": 1280,
                                     "EngineConfig.onnxruntime.intra_op_num_threads": threads,
                                     "EngineConfig.onnxruntime.inter_op_num_threads": 1}
        for key, name in FILES.items():
            path = MODELS / name
            if not path.is_file():
                raise FileNotFoundError(f"OCR model file missing: {name}")
            params[key] = str(path)
        self._engine = RapidOCR(params=params)
        self.read(Image.new("RGB", (64, 64), "white"))

    def read(self, image: Image.Image) -> OcrReading:
        pixels = np.asarray(image)
        result = self._engine(pixels)
        scores = [0.0 if _OTHER_SCRIPT.search(line) else float(score)
                  for line, score in zip(result.txts or (), result.scores or (), strict=True)]
        if not scores:
            gray = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
            sharpness = cv2.Laplacian(gray, cv2.CV_64F).var()
            if sharpness < BLURRED and gray.std() > SOME_CONTRAST:
                return OcrReading("unclear")
            return OcrReading("no_text")
        low_share = sum(score < LOW_LINE for score in scores) / len(scores)
        if sum(scores) / len(scores) < MIN_MEAN or low_share > MAX_LOW_SHARE:
            return OcrReading("unclear")
        lines = [line for line, score in zip(result.txts, scores, strict=True)
                 if score >= LOW_LINE]
        return OcrReading("ok", fix_misread_i("\n".join(lines)))
