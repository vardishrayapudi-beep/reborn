"""Opt-in local OCR. No networking, execution, or raw text logging.

Tesseract is invoked with image bytes on stdin and TSV on stdout, so this
adapter does not write screenshot or OCR files. Its executable is an explicit
trusted configuration, never a string derived from screen content.
"""
import csv
import io
import math
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Callable
from PIL import Image, ImageOps
from reborn.domain.world_state import Screenshot, VisualState, VisualText

MAX_PIXELS = 24_000_000
MAX_WORDS = 10_000


def prepare_image(screenshot: Screenshot, region=None):
    if (screenshot.width < 1 or screenshot.height < 1
            or screenshot.width * screenshot.height > MAX_PIXELS):
        raise ValueError("Invalid screenshot dimensions")
    with Image.open(io.BytesIO(screenshot.image_bytes)) as source:
        if source.size != (screenshot.width, screenshot.height):
            raise ValueError("Screenshot dimensions mismatch")
        box = region if region is not None else (0, 0, source.width, source.height)
        if len(box) != 4 or not all(isinstance(v, int) for v in box):
            raise ValueError("Invalid region")
        l, t, r, b = box
        if not (0 <= l < r <= source.width and 0 <= t < b <= source.height):
            raise ValueError("Region outside screenshot")
        image = ImageOps.grayscale(source.crop(box))
        image = ImageOps.autocontrast(image)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
    return buffer.getvalue(), box


def parse_words(tsv, *, width, height, origin_x=0, origin_y=0, min_confidence=50):
    if not math.isfinite(min_confidence) or not 0 <= min_confidence <= 100:
        raise ValueError("Invalid confidence threshold")
    words = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        try:
            if row["level"] != "5":
                continue
            text = row["text"].strip()
            conf = float(row["conf"])
            l, t, w, h = (int(row[k]) for k in ("left", "top", "width", "height"))
            if not text or not math.isfinite(conf) or not min_confidence <= conf <= 100:
                continue
            if w <= 0 or h <= 0 or l < 0 or t < 0 or l+w > width or t+h > height:
                continue
            words.append(VisualText(text[:512], (origin_x+l, origin_y+t,
                                                 origin_x+l+w, origin_y+t+h), conf))
            if len(words) >= MAX_WORDS:
                break
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return tuple(words)


class TesseractOCR:
    def __init__(self, executable, *, timeout=15, min_confidence=50, runner=subprocess.run):
        path = Path(executable)
        if not path.is_absolute() or not path.is_file():
            raise ValueError("Supply an existing absolute Tesseract executable path")
        if not math.isfinite(timeout) or not 0 < timeout <= 60:
            raise ValueError("Invalid OCR timeout")
        if not math.isfinite(min_confidence) or not 0 <= min_confidence <= 100:
            raise ValueError("Invalid confidence threshold")
        self.executable = str(path)
        self.timeout = timeout
        self.min_confidence = min_confidence
        self.runner = runner

    def recognize(self, screenshot, region=None):
        try:
            data, (l, t, r, b) = prepare_image(screenshot, region)
            result = self.runner([self.executable, "stdin", "stdout", "-l", "eng",
                                  "--psm", "11", "tsv"], input=data,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 timeout=self.timeout, check=True, shell=False)
            words = parse_words(result.stdout.decode("utf-8", errors="replace"),
                                width=r-l, height=b-t,
                                origin_x=screenshot.origin_x+l,
                                origin_y=screenshot.origin_y+t,
                                min_confidence=self.min_confidence)
            return VisualState(words, "ok" if words else "no_text")
        except subprocess.TimeoutExpired:
            return VisualState((), "timeout")
        except (OSError, ValueError, subprocess.SubprocessError):
            return VisualState((), "ocr_failed")


def enrich_visual(state, engine, *, region=None):
    """OCR only the existing local fallback snapshot; never capture again."""
    if state.mode != "local_screenshot" or state.screenshot is None:
        return state
    return replace(state, visual=engine.recognize(state.screenshot, region))
