from datetime import datetime, timezone
import io
import subprocess
from types import SimpleNamespace
from PIL import Image
import pytest
from reborn.domain.world_state import Screenshot, DesktopWorldState
from reborn.perception.visual import prepare_image, parse_words, TesseractOCR, enrich_visual

HEADER = "level\tleft\ttop\twidth\theight\tconf\ttext\n"
TSV = HEADER + "5\t1\t2\t3\t4\t91.5\tprivate\n5\t0\t0\t2\t2\t10\tnoise\n"


def shot():
    buf = io.BytesIO()
    Image.new("RGB", (20, 20), "white").save(buf, format="PNG")
    return Screenshot(buf.getvalue(), 20, 20, origin_x=-100, origin_y=30)


def test_region_and_preprocessing():
    data, box = prepare_image(shot(), (2, 3, 12, 13))
    assert box == (2, 3, 12, 13)
    with Image.open(io.BytesIO(data)) as img:
        assert img.size == (10, 10) and img.mode == "L"
    with pytest.raises(ValueError):
        prepare_image(shot(), (-1, 0, 3, 3))


def test_parse_confidence_coordinates_and_privacy():
    words = parse_words(TSV, width=10, height=10, origin_x=-98, origin_y=33)
    assert len(words) == 1 and words[0].bounds == (-97, 35, -94, 39)
    assert words[0].confidence == 91.5 and "private" not in repr(words)


def test_reject_invalid_rows():
    bad = HEADER + "5\t0\t0\t2\t2\tnan\tx\n5\t9\t9\t2\t2\t99\tx\n5\t0\t0\t0\t2\t99\tx\n"
    assert parse_words(bad, width=10, height=10) == ()


def test_local_adapter(tmp_path):
    exe = tmp_path / "tesseract.exe"
    exe.touch()
    def runner(cmd, **kwargs):
        assert cmd[1:3] == ["stdin", "stdout"]
        assert kwargs["shell"] is False and kwargs["timeout"] == 15
        assert kwargs["input"].startswith(b"\x89PNG")
        return SimpleNamespace(stdout=TSV.encode())
    state = TesseractOCR(exe, runner=runner).recognize(shot(), (2, 3, 12, 13))
    assert state.status == "ok" and state.words[0].bounds == (-97, 35, -94, 39)


def test_timeout_and_failure(tmp_path):
    exe = tmp_path / "tesseract.exe"
    exe.touch()
    def timeout(*a, **kw):
        raise subprocess.TimeoutExpired(a[0], 15)
    def failure(*a, **kw):
        raise OSError("private")
    assert TesseractOCR(exe, runner=timeout).recognize(shot()).status == "timeout"
    assert TesseractOCR(exe, runner=failure).recognize(shot()).status == "ocr_failed"


def test_no_ocr_on_uia():
    state = DesktopWorldState(datetime.now(timezone.utc), "uia")
    assert enrich_visual(state, None) is state


def test_fallback_enrichment(tmp_path):
    exe = tmp_path / "tesseract.exe"
    exe.touch()
    state = DesktopWorldState(datetime.now(timezone.utc), "local_screenshot", screenshot=shot())
    engine = TesseractOCR(exe, runner=lambda *a, **kw: SimpleNamespace(stdout=TSV.encode()))
    result = enrich_visual(state, engine)
    assert result.visual.status == "ok" and result.screenshot is state.screenshot
    assert state.visual is None and "private" not in repr(result)


def test_missing_executable(tmp_path):
    with pytest.raises(ValueError):
        TesseractOCR(tmp_path / "missing.exe")
