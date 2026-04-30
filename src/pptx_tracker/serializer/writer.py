"""
DeckSnapshot → JSON file serializer and PPTX reconstructor.

DeckSnapshotSerializer handles writing DeckSnapshot objects to JSON files
and reading them back, following the exact serialization rules in ARCHITECTURE.md §2.8.

PptxWriter handles reconstructing a .pptx file from a DeckSnapshot. This is
a lossy operation — only supported elements are written back.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pptx import Presentation
from pptx.util import Emu, Pt
from pptx.dml.color import RGBColor

from pptx_tracker.serializer.schema import (
    DeckSnapshot,
    ImageElement,
    Paragraph,
    ParagraphAlignment,
    PlaceholderType,
    Run,
    SlideSnapshot,
    TextBoxElement,
    VerticalAlignment,
)

if TYPE_CHECKING:
    import pptx.slide
    import pptx.shapes.base


# Schema versions this version of pptx-tracker can read.
# See ARCHITECTURE.md §7.5. Raise ValueError on unknown versions.
SUPPORTED_SCHEMA_VERSIONS: frozenset[str] = frozenset({"1.0"})

# Map from ParagraphAlignment enum to python-pptx PP_ALIGN values
from pptx.enum.text import PP_ALIGN

_ALIGNMENT_TO_PP: dict[ParagraphAlignment, object] = {
    ParagraphAlignment.LEFT: PP_ALIGN.LEFT,
    ParagraphAlignment.CENTER: PP_ALIGN.CENTER,
    ParagraphAlignment.RIGHT: PP_ALIGN.RIGHT,
    ParagraphAlignment.JUSTIFY: PP_ALIGN.JUSTIFY,
    ParagraphAlignment.DISTRIBUTE: PP_ALIGN.DISTRIBUTE,
}

# Map from VerticalAlignment enum to XML anchor attribute values
_VERTICAL_TO_ANCHOR: dict[VerticalAlignment, str] = {
    VerticalAlignment.TOP: "t",
    VerticalAlignment.MIDDLE: "ctr",
    VerticalAlignment.BOTTOM: "b",
}


class DeckSnapshotSerializer:
    """
    Handles serialization of DeckSnapshot to/from JSON on disk.

    Enforces all serialization rules from ARCHITECTURE.md §2.8:
    - 2-space indentation
    - Declaration-order keys (no sort_keys)
    - Null fields omitted (exclude_none=True)
    - Run objects on single lines
    - Trailing newline
    - Schema version validation on read
    """

    def to_json_file(self, snapshot: DeckSnapshot, output_path: Path) -> None:
        """
        Write a DeckSnapshot to a JSON file following all serialization rules.

        Serialization rules enforced (see ARCHITECTURE.md §2.8):
        - 2-space indentation
        - Declaration-order keys (no sort_keys)
        - Null fields omitted (exclude_none=True)
        - Run objects on single lines (compact run representation)
        - Trailing newline

        The parent directory of output_path must already exist.

        Args:
            snapshot:    The DeckSnapshot to serialize.
            output_path: Destination file path. Parent directory must exist.

        Raises:
            OSError: If the file cannot be written.
        """
        output_path.parent.mkdir(parents=True, exist_ok=True)
        json_str = self._compact_runs_encoder(self._build_json_dict(snapshot))
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(json_str + "\n")  # Rule 5: trailing newline

    def from_json_file(self, json_path: Path) -> DeckSnapshot:
        """
        Read a JSON file and deserialize it to a DeckSnapshot.

        Validates the schema_version field against SUPPORTED_SCHEMA_VERSIONS
        and raises ValueError if the version is not recognized.

        Args:
            json_path: Path to the JSON file on disk.

        Returns:
            Validated DeckSnapshot instance.

        Raises:
            FileNotFoundError: If json_path does not exist.
            pydantic.ValidationError: If the JSON does not conform to the schema.
            ValueError: If schema_version is not in SUPPORTED_SCHEMA_VERSIONS.
            json.JSONDecodeError: If the file is not valid JSON.
        """
        if not json_path.exists():
            raise FileNotFoundError(f"JSON file not found: {json_path}")

        with open(json_path, "r", encoding="utf-8") as f:
            json_str = f.read()

        return self.from_json_string(json_str)

    def from_json_string(self, json_str: str) -> DeckSnapshot:
        """
        Deserialize a DeckSnapshot from a JSON string.

        Used when reading committed JSON from git (e.g., `git show HEAD:file.json`)
        without writing to a temporary file. Validates schema_version.

        Args:
            json_str: Raw JSON string.

        Returns:
            Validated DeckSnapshot instance.

        Raises:
            pydantic.ValidationError: If the JSON is invalid or missing required fields.
            json.JSONDecodeError: If the string is not valid JSON.
            ValueError: If schema_version is not in SUPPORTED_SCHEMA_VERSIONS.
        """
        data = json.loads(json_str)
        snapshot = DeckSnapshot.model_validate(data)

        # Schema version check — see ARCHITECTURE.md §7.5 and §5 invariant 13
        if snapshot.schema_version not in SUPPORTED_SCHEMA_VERSIONS:
            raise ValueError(
                f"This JSON was created with schema version '{snapshot.schema_version}', "
                f"which this version of pptx-tracker does not support. "
                f"Update pptx-tracker to read this file."
            )

        return snapshot

    def _build_json_dict(self, snapshot: DeckSnapshot) -> dict[str, Any]:
        """
        Export snapshot to a dict with null fields omitted.

        Uses Pydantic's model_dump(exclude_none=True) to drop None fields,
        then returns the result. Pydantic preserves declaration order by default
        in Python 3.7+ (dicts are ordered), so key order matches the model definition.

        Returns:
            dict ready for JSON encoding.
        """
        # exclude_none=True implements Rule 4: null fields omitted
        return snapshot.model_dump(exclude_none=True)

    def _compact_runs_encoder(self, obj: dict[str, Any]) -> str:
        """
        Custom JSON encoding that renders Run-level dicts on a single line.

        Run dicts are identified by the presence of a "text" key at the dict level
        inside a "runs" array. All other dicts use normal 2-space indentation.

        The algorithm:
        1. Serialize the full dict with json.dumps(indent=2) to get a baseline.
        2. Use a regex to find multi-line run objects (dicts inside "runs" arrays)
           and collapse them to a single line each.

        This approach is more robust than a custom encoder class because python's
        json module doesn't provide per-object indent control.

        Args:
            obj: The dict produced by _build_json_dict.

        Returns:
            JSON string with Run objects on single lines, all other objects indented.
        """
        # First pass: serialize with normal 2-space indentation
        json_str = json.dumps(obj, indent=2, ensure_ascii=False)

        # Second pass: collapse multi-line run objects to single lines.
        # A run object starts with { followed by optional whitespace and "text":
        # and ends with }.  We need to handle nested structures carefully.
        json_str = _collapse_run_objects(json_str)

        return json_str


def _collapse_run_objects(json_str: str) -> str:
    """
    Post-process a JSON string to collapse Run objects onto single lines.

    Run objects are identified as dicts that contain a "text" field.
    This function scans the JSON string line by line and collapses any
    multi-line object that starts with { and contains "text": onto one line.

    The approach: find all occurrences of an opening brace on a line that
    is inside a "runs" array context, then collect lines until the matching
    closing brace, and compact them.

    Args:
        json_str: Full JSON string with 2-space indentation.

    Returns:
        JSON string with run objects collapsed to single lines.
    """
    lines = json_str.split("\n")
    result: list[str] = []
    i = 0

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # Detect start of a run object: a line containing only "{" (possibly with comma)
        # that follows being inside a runs array. We identify run objects by looking
        # ahead to see if the next non-empty line contains "text":
        if stripped in ("{", "{,") or stripped == "{":
            # Look ahead to check if this is a run object (contains "text" key)
            # Collect all lines until the matching closing brace
            indent = len(line) - len(line.lstrip())
            block_lines = [line]
            j = i + 1
            depth = 1
            is_run = False

            while j < len(lines) and depth > 0:
                next_line = lines[j]
                next_stripped = next_line.strip()
                block_lines.append(next_line)

                # Check if this block contains a "text" key (making it a Run object)
                if '"text"' in next_stripped:
                    is_run = True

                # Track nesting depth
                for ch in next_stripped:
                    if ch == "{":
                        depth += 1
                    elif ch == "}":
                        depth -= 1

                j += 1

            if is_run and depth == 0:
                # Collapse this block to a single line
                # Extract all key-value pairs from the block
                inner_parts: list[str] = []
                for bl in block_lines[1:-1]:  # Skip opening { and closing }
                    bl_stripped = bl.strip().rstrip(",")
                    if bl_stripped:
                        inner_parts.append(bl_stripped)

                # Reconstruct as a single-line object
                # Get the trailing comma from the closing brace line if present
                closing_line = block_lines[-1].strip()
                trailing_comma = "," if closing_line.endswith(",") else ""

                inner_json = ", ".join(inner_parts)
                compact_line = " " * indent + "{" + inner_json + "}" + trailing_comma
                result.append(compact_line)
                i = j
                continue

        result.append(line)
        i += 1

    return "\n".join(result)


class PptxWriter:
    """
    Reconstructs a .pptx file from a DeckSnapshot.

    This is a lossy operation: only supported elements (text boxes, images)
    are written. Unsupported elements that were in the original file are not
    present in the reconstruction. This is consistent with the commit-time
    block that prevents unsupported elements from being committed in the first place.
    """

    def write(self, snapshot: DeckSnapshot, output_path: Path, assets_dir: Path) -> None:
        """
        Reconstruct a PPTX from a DeckSnapshot and write it to disk.

        Creates a new Presentation, sets the slide dimensions to match the
        snapshot, adds slides matching the snapshot's slide list, writes
        supported elements back to their original positions and sizes, and
        saves the file.

        Args:
            snapshot:    The DeckSnapshot to reconstruct.
            output_path: Where to write the reconstructed .pptx file.
            assets_dir:  Directory containing extracted image assets
                         (must match paths in snapshot.slides[*].elements).

        Raises:
            FileNotFoundError: If an image asset referenced in the snapshot
                is not found in assets_dir.
            OSError: If the output file cannot be written.
        """
        prs = Presentation()

        # Set slide dimensions to match the original deck
        # Use the first slide's dimensions (all slides share the same dimensions)
        if snapshot.slides:
            first_slide = snapshot.slides[0]
            prs.slide_width = Emu(first_slide.width_emu)
            prs.slide_height = Emu(first_slide.height_emu)

        # Use a blank slide layout (no placeholders) for all slides
        # Index 6 is typically the blank layout in the default python-pptx template
        blank_layout = prs.slide_layouts[6]

        for slide_snapshot in snapshot.slides:
            slide = prs.slides.add_slide(blank_layout)

            # Sort elements by z_order before adding them to the slide so that
            # layering (which shape is on top) is reconstructed correctly
            elements_by_z = sorted(slide_snapshot.elements, key=lambda e: e.z_order)

            for element in elements_by_z:
                if isinstance(element, TextBoxElement):
                    self._write_text_box(slide, element)
                elif isinstance(element, ImageElement):
                    self._write_image(slide, element, assets_dir)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        prs.save(str(output_path))

    def _write_text_box(
        self,
        slide: "pptx.slide.Slide",
        element: TextBoxElement,
    ) -> None:
        """
        Add a text box shape to a slide from a TextBoxElement.

        Creates a new text box at the exact position and size specified by the
        element, then applies all paragraph and run formatting. Vertical alignment
        is applied to the text frame via the XML anchor attribute.

        Args:
            slide:   python-pptx Slide to add the shape to.
            element: TextBoxElement data source.
        """
        from pptx.util import Emu, Pt
        from pptx.dml.color import RGBColor

        txBox = slide.shapes.add_textbox(
            Emu(element.position.left),
            Emu(element.position.top),
            Emu(element.size.width),
            Emu(element.size.height),
        )

        tf = txBox.text_frame
        tf.word_wrap = True

        # Apply vertical alignment via XML anchor attribute on the txBody element
        if element.vertical_alignment is not None:
            anchor_val = _VERTICAL_TO_ANCHOR.get(element.vertical_alignment)
            if anchor_val:
                tf._txBody.set("anchor", anchor_val)

        # Write paragraphs — python-pptx creates one empty paragraph by default,
        # so we overwrite the first paragraph and add the rest
        for para_index, para_data in enumerate(element.paragraphs):
            if para_index == 0:
                # Use the existing paragraph that python-pptx created
                para = tf.paragraphs[0]
            else:
                # Add a new paragraph
                para = tf.add_paragraph()

            self._write_paragraph(para, para_data)

    def _write_paragraph(
        self,
        para: "pptx.text.text._Paragraph",
        para_data: Paragraph,
    ) -> None:
        """
        Apply paragraph-level formatting and write all runs.

        For blank paragraphs (runs=[]), we add a single run with empty text
        to preserve the visual spacing. python-pptx needs at least one run
        per paragraph to render the spacing correctly.

        Args:
            para:      python-pptx paragraph object to write into.
            para_data: Source Paragraph model.
        """
        from pptx.util import Pt

        # Clear any existing runs in this paragraph
        # (The first paragraph from add_textbox may have pre-existing XML)
        p_element = para._p
        # Remove all 'a:r' (run) elements from the paragraph XML
        from lxml import etree

        nsmap = "http://schemas.openxmlformats.org/drawingml/2006/main"
        for r_elem in p_element.findall(f"{{{nsmap}}}r"):
            p_element.remove(r_elem)

        # Apply paragraph alignment
        if para_data.alignment is not None:
            para.alignment = _ALIGNMENT_TO_PP.get(para_data.alignment)

        # Apply paragraph spacing
        if para_data.space_before_pt is not None:
            para.space_before = Pt(para_data.space_before_pt)
        if para_data.space_after_pt is not None:
            para.space_after = Pt(para_data.space_after_pt)

        # Apply indent level
        para.level = para_data.level

        # Write runs
        if para_data.runs:
            for run_data in para_data.runs:
                run = para.add_run()
                run.text = run_data.text
                self._apply_run_formatting(run, run_data)
        # Blank paragraphs (spacers) need no runs — the empty paragraph element is enough

    def _write_image(
        self,
        slide: "pptx.slide.Slide",
        element: ImageElement,
        assets_dir: Path,
    ) -> None:
        """
        Add a picture shape to a slide from an ImageElement.

        Reads the image binary from assets_dir (using the filename derived from
        shape_id), inserts it at the recorded position and size, then re-applies
        any crop offsets stored in the element.

        Args:
            slide:      python-pptx Slide to add the image to.
            element:    ImageElement data source.
            assets_dir: Directory containing the image binary.

        Raises:
            FileNotFoundError: If the asset file is missing from assets_dir.
        """
        from pptx.util import Emu
        import io

        # The asset_path in the element is a repo-relative POSIX path like "assets/7.png"
        # We construct the actual file path from assets_dir + the filename part
        asset_filename = Path(element.asset_path).name
        asset_file = assets_dir / asset_filename

        if not asset_file.exists():
            raise FileNotFoundError(
                f"Image asset not found: {asset_file}. "
                f"Expected for shape '{element.name}' (shape_id={element.shape_id})."
            )

        # Add the picture to the slide at the specified position and size
        pic = slide.shapes.add_picture(
            str(asset_file),
            Emu(element.position.left),
            Emu(element.position.top),
            Emu(element.size.width),
            Emu(element.size.height),
        )

        # Re-apply crop if present
        if element.crop is not None:
            crop = pic.crop
            crop.left = element.crop.left
            crop.top = element.crop.top
            crop.right = element.crop.right
            crop.bottom = element.crop.bottom

    def _apply_run_formatting(
        self,
        run: "pptx.text.run.Run",
        run_data: Run,
    ) -> None:
        """
        Apply formatting fields from a Run model to a python-pptx run object.

        Fields that are None in the Run model are skipped (leaves them as
        inherited from parent paragraph or theme). This matches the null-omission
        strategy in the JSON schema.

        Args:
            run:      python-pptx run object to modify in-place.
            run_data: Source Run model with formatting to apply.
        """
        font = run.font

        if run_data.bold is not None:
            font.bold = run_data.bold
        if run_data.italic is not None:
            font.italic = run_data.italic
        if run_data.underline is not None:
            font.underline = run_data.underline
        if run_data.font_name is not None:
            font.name = run_data.font_name
        if run_data.font_size_pt is not None:
            font.size = Pt(run_data.font_size_pt)
        if run_data.color_rgb is not None:
            # Parse 6-character hex string to RGBColor
            r = int(run_data.color_rgb[0:2], 16)
            g = int(run_data.color_rgb[2:4], 16)
            b = int(run_data.color_rgb[4:6], 16)
            font.color.rgb = RGBColor(r, g, b)
        if run_data.hyperlink_url is not None:
            run.hyperlink.address = run_data.hyperlink_url
