"""
Shared pytest fixtures for pptx-tracker tests.

Provides:
  - tmp_repo: A temporary directory initialized as a pptx-tracker git repo.
  - simple_deck_path: Path to the two-slide test fixture PPTX.
  - unsupported_deck_path: Path to the fixture PPTX that contains a chart.
  - expected_simple_json: The expected DeckSnapshot for simple_deck.pptx.

Note: The fixture .pptx files are built programmatically by the fixtures below
so the test suite can run without pre-built binary fixtures. See the README in
tests/fixtures/ for details.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pptx import Presentation
from pptx.util import Emu, Pt
from pptx.dml.color import RGBColor

from pptx_tracker.serializer.schema import DeckSnapshot
from pptx_tracker.serializer.writer import DeckSnapshotSerializer


# ---------------------------------------------------------------------------
# Repository fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def tmp_repo(tmp_path: Path) -> Path:
    """
    Create a temporary directory initialized as a pptx-tracker repo.

    Runs `git init`, writes a .gitignore, and creates the
    .pptx-tracker/ directory. Does not stage or commit anything.

    Returns:
        Path to the temporary repo root.
    """
    from git import Repo

    # Initialize a bare git repo
    repo = Repo.init(str(tmp_path))

    # Write a .gitignore
    gitignore = tmp_path / ".gitignore"
    gitignore.write_text("*.pptx\n*.pptx~\n~$*.pptx\n")

    # Create the .pptx-tracker directory (but no config.json)
    (tmp_path / ".pptx-tracker").mkdir()

    return tmp_path


# ---------------------------------------------------------------------------
# PPTX fixture builders
# ---------------------------------------------------------------------------


def _build_simple_deck(output_path: Path) -> None:
    """
    Build a simple two-slide test PPTX programmatically.

    Slide 1: title text box + body text box with mixed formatting + image with crop
    Slide 2: single title text box with a blank paragraph spacer

    This lets the test suite run without pre-committed binary .pptx files.

    Args:
        output_path: Where to write the generated PPTX.
    """
    from PIL import Image as PILImage
    import io

    prs = Presentation()
    blank_layout = prs.slide_layouts[6]  # Blank layout

    # --- Slide 1 ---
    slide1 = prs.slides.add_slide(blank_layout)

    # Title text box
    txBox1 = slide1.shapes.add_textbox(Emu(457200), Emu(274638), Emu(8229600), Emu(1143000))
    tf1 = txBox1.text_frame
    tf1.word_wrap = True
    tf1._txBody.set("anchor", "ctr")  # vertical center
    p1 = tf1.paragraphs[0]
    p1.alignment = 2  # PP_ALIGN.CENTER = 2
    run1 = p1.add_run()
    run1.text = "Q3 2024 Earnings Summary"
    run1.font.bold = True
    run1.font.size = Pt(36)
    run1.font.color.rgb = RGBColor(0x1F, 0x38, 0x64)

    # Body text box with mixed formatting and multi-paragraph content
    txBox2 = slide1.shapes.add_textbox(Emu(457200), Emu(1600200), Emu(4114800), Emu(3200400))
    tf2 = txBox2.text_frame
    tf2.word_wrap = True
    tf2._txBody.set("anchor", "t")  # vertical top

    # Paragraph 1: mixed bold run
    p2 = tf2.paragraphs[0]
    p2.alignment = 1  # PP_ALIGN.LEFT = 1
    r2a = p2.add_run()
    r2a.text = "Revenue grew "
    r2b = p2.add_run()
    r2b.text = "43%"
    r2b.font.bold = True
    r2c = p2.add_run()
    r2c.text = " year-over-year"

    # Paragraph 2: blank spacer
    p3 = tf2.add_paragraph()
    p3.level = 0

    # Paragraph 3: EBITDA with italic bold colored text
    p4 = tf2.add_paragraph()
    p4.alignment = 1  # LEFT
    p4.level = 1
    r4a = p4.add_run()
    r4a.text = "EBITDA margin expanded to "
    r4b = p4.add_run()
    r4b.text = "28%"
    r4b.font.bold = True
    r4b.font.italic = True
    r4b.font.color.rgb = RGBColor(0x2E, 0x75, 0xB6)

    # Image: a small solid-color PNG
    img_buf = io.BytesIO()
    img = PILImage.new("RGB", (100, 100), color=(200, 100, 50))
    img.save(img_buf, format="PNG")
    img_buf.seek(0)

    pic = slide1.shapes.add_picture(
        img_buf,
        Emu(4800600),
        Emu(1600200),
        Emu(3886200),
        Emu(3200400),
    )
    # Apply a small crop
    pic.crop.left = 0.05
    pic.crop.right = 0.05
    pic.crop.bottom = 0.1

    # --- Slide 2 ---
    slide2 = prs.slides.add_slide(blank_layout)

    txBox3 = slide2.shapes.add_textbox(Emu(457200), Emu(274638), Emu(8229600), Emu(1143000))
    tf3 = txBox3.text_frame
    tf3._txBody.set("anchor", "ctr")
    p5 = tf3.paragraphs[0]
    p5.alignment = 1  # LEFT
    r5 = p5.add_run()
    r5.text = "Appendix"

    # Blank spacer paragraph
    p6 = tf3.add_paragraph()
    p6.level = 0

    # Supporting data italic
    p7 = tf3.add_paragraph()
    p7.alignment = 1  # LEFT
    r7 = p7.add_run()
    r7.text = "Supporting data"
    r7.font.italic = True
    r7.font.size = Pt(18)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))


def _build_unsupported_deck(output_path: Path) -> None:
    """
    Build a test PPTX that contains an unsupported element (a chart placeholder).

    In practice, python-pptx cannot easily add real chart shapes programmatically
    without low-level XML manipulation. Instead, we use a graphic frame shape
    (type 26 = GRAPHIC_FRAME which is what charts live in) by patching the XML.

    This is a test-only utility. The resulting PPTX is not a valid deck for
    real use, but it reliably triggers the unsupported element validator.

    Args:
        output_path: Where to write the generated PPTX.
    """
    from lxml import etree
    import copy

    prs = Presentation()
    blank_layout = prs.slide_layouts[6]
    slide = prs.slides.add_slide(blank_layout)

    # Add a regular text box first (so the slide is not completely empty)
    txBox = slide.shapes.add_textbox(Emu(100000), Emu(100000), Emu(2000000), Emu(500000))
    tf = txBox.text_frame
    tf.paragraphs[0].add_run().text = "Title"

    # Inject a fake chart graphicFrame element into the slide XML.
    # Charts in PPTX live inside <p:graphicFrame> elements. Adding one with
    # the right namespace makes it appear as shape_type=GRAPHIC_FRAME (type 26)
    # which is not in our supported set.
    sp_tree = slide.shapes._spTree

    chart_xml = """<p:graphicFrame xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
      xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
      xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
      <p:nvGraphicFramePr>
        <p:cNvPr id="99" name="Chart 1"/>
        <p:cNvGraphicFramePr/>
        <p:nvPr/>
      </p:nvGraphicFramePr>
      <p:xfrm>
        <a:off x="1000000" y="1000000"/>
        <a:ext cx="2000000" cy="1000000"/>
      </p:xfrm>
      <a:graphic>
        <a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart">
        </a:graphicData>
      </a:graphic>
    </p:graphicFrame>"""

    chart_elem = etree.fromstring(chart_xml)
    sp_tree.append(chart_elem)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))


@pytest.fixture
def simple_deck_path(tmp_path: Path) -> Path:
    """
    Return the path to a programmatically-generated two-slide test PPTX.

    The deck contains: two slides, one title text box per slide, one body
    text box with multi-paragraph mixed formatting, one image with crop.

    We generate the PPTX in tmp_path so the fixture is self-contained and
    does not require a pre-built binary file to be checked into git.

    Returns:
        Path to the generated simple_deck.pptx.
    """
    # First, check if the checked-in fixture exists (preferred for regression testing)
    fixture_path = Path(__file__).parent / "fixtures" / "simple_deck.pptx"
    if fixture_path.exists():
        return fixture_path

    # Fall back to generating it programmatically
    generated_path = tmp_path / "simple_deck.pptx"
    _build_simple_deck(generated_path)
    return generated_path


@pytest.fixture
def unsupported_deck_path(tmp_path: Path) -> Path:
    """
    Return the path to a PPTX that contains an unsupported element (chart frame).

    We generate the PPTX in tmp_path so the fixture is self-contained.

    Returns:
        Path to the generated unsupported_deck.pptx.
    """
    # First, check if the checked-in fixture exists
    fixture_path = Path(__file__).parent / "fixtures" / "unsupported_deck.pptx"
    if fixture_path.exists():
        return fixture_path

    # Fall back to generating it programmatically
    generated_path = tmp_path / "unsupported_deck.pptx"
    _build_unsupported_deck(generated_path)
    return generated_path


@pytest.fixture
def expected_simple_json(tmp_path: Path, simple_deck_path: Path) -> DeckSnapshot:
    """
    Load and return the expected DeckSnapshot for simple_deck.pptx.

    If tests/fixtures/expected/simple_deck.json exists, load it from disk.
    Otherwise, serialize simple_deck.pptx and return the result (used for
    bootstrapping the expected fixture).

    Returns:
        DeckSnapshot representing the expected serialization of simple_deck.pptx.
    """
    expected_path = Path(__file__).parent / "fixtures" / "expected" / "simple_deck.json"

    serializer = DeckSnapshotSerializer()

    if expected_path.exists():
        return serializer.from_json_file(expected_path)

    # Bootstrap: serialize the deck and return it
    # (first run will not compare against a fixture — subsequent runs will)
    from pptx_tracker.serializer.reader import PptxReader

    assets_dir = tmp_path / "assets"
    reader = PptxReader()
    snapshot = reader.read(simple_deck_path, assets_dir)
    return snapshot
