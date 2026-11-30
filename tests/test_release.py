"""Release-evidence and scientific-figure regression checks."""

import struct
from pathlib import Path
from xml.etree import ElementTree

from sentinel.experiments.verify import verify_results

ROOT = Path(__file__).resolve().parents[1]


def _png_dpi(path: Path) -> tuple[float, float]:
    content = path.read_bytes()
    assert content.startswith(b"\x89PNG\r\n\x1a\n")
    offset = 8
    while offset < len(content):
        length = struct.unpack(">I", content[offset : offset + 4])[0]
        kind = content[offset + 4 : offset + 8]
        data = content[offset + 8 : offset + 8 + length]
        if kind == b"pHYs":
            x_pixels_per_metre, y_pixels_per_metre, unit = struct.unpack(">IIB", data)
            assert unit == 1
            return x_pixels_per_metre * 0.0254, y_pixels_per_metre * 0.0254
        offset += length + 12
    raise AssertionError(f"PNG has no physical-resolution metadata: {path}")


def test_stored_release_evidence_recomputes_exactly():
    report = verify_results(ROOT / "results" / "phase06_07", repository_root=ROOT)
    assert report["verified"] is True
    assert report["trace_count"] == 460
    assert report["metric_records_recomputed"] == 50


def test_release_figures_have_png_300_dpi_and_svg_pairs():
    directory = ROOT / "visualizations"
    pngs = sorted(directory.glob("[0-9][0-9]-*.png"))
    svgs = sorted(directory.glob("[0-9][0-9]-*.svg"))
    assert len(pngs) == len(svgs) == 11
    assert [path.stem for path in pngs] == [path.stem for path in svgs]
    for png in pngs:
        x_dpi, y_dpi = _png_dpi(png)
        assert x_dpi == y_dpi
        assert abs(x_dpi - 300) < 0.1
    for svg in svgs:
        root = ElementTree.parse(svg).getroot()
        assert root.tag.endswith("svg")
