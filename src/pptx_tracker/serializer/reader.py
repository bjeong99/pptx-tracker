"""
PPTX → DeckSnapshot serializer.

Reads a .pptx file using python-pptx and converts it to a DeckSnapshot model.
Image binaries are extracted to an assets/ directory as a side effect.
"""

from __future__ import annotations

import hashlib
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pptx.util import Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE_TYPE

from pptx_tracker.serializer.schema import (
    DeckSnapshot,
    ImageElement,
    Paragraph,
    ParagraphAlignment,
    PlaceholderType,
    Position,
    CropRect,
    Run,
    Size,
    SlideSnapshot,
    TextBoxElement,
    VerticalAlignment,
)

if TYPE_CHECKING:
    import pptx.slide
    import pptx.shapes.base


# Map from python-pptx PP_ALIGN enum values to our ParagraphAlignment enum.
# PP_ALIGN values that are not in this map are treated as None (inherit).
_ALIGNMENT_MAP: dict[object, ParagraphAlignment] = {
    PP_ALIGN.LEFT: ParagraphAlignment.LEFT,
    PP_ALIGN.CENTER: ParagraphAlignment.CENTER,
    PP_ALIGN.RIGHT: ParagraphAlignment.RIGHT,
    PP_ALIGN.JUSTIFY: ParagraphAlignment.JUSTIFY,
    PP_ALIGN.DISTRIBUTE: ParagraphAlignment.DISTRIBUTE,
}

# Map from python-pptx MSO_VERTICAL_ANCHOR enum values to VerticalAlignment.
# Import lazily to avoid issues if the enum is not available.
_VERTICAL_ALIGNMENT_MAP: dict[int, VerticalAlignment] = {
    1: VerticalAlignment.TOP,     # MSO_ANCHOR.TOP
    3: VerticalAlignment.MIDDLE,  # MSO_ANCHOR.MIDDLE
    4: VerticalAlignment.BOTTOM,  # MSO_ANCHOR.BOTTOM
}

# Map from PP_PLACEHOLDER enum integer values to PlaceholderType.
# Source: https://python-pptx.readthedocs.io/en/latest/api/enum/PpPlaceholderType.html
_PLACEHOLDER_TYPE_MAP: dict[int, PlaceholderType] = {
    1: PlaceholderType.TITLE,
    2: PlaceholderType.BODY,
    3: PlaceholderType.CENTER_TITLE,
    4: PlaceholderType.SUBTITLE,
    10: PlaceholderType.DATE,
    11: PlaceholderType.FOOTER,
    12: PlaceholderType.SLIDE_NUMBER,
}

# Map from MIME/content-type strings to file extensions for image assets.
_CONTENT_TYPE_EXT: dict[str, str] = {
    "image/png": "png",
    "image/jpeg": "jpeg",
    "image/jpg": "jpeg",
    "image/gif": "gif",
    "image/x-emf": "emf",
    "image/x-wmf": "wmf",
    "image/bmp": "bmp",
    "image/tiff": "tiff",
}


class PptxReader:
    """
    Converts a .pptx file on disk into a DeckSnapshot.

    This is a read-only operation on the PPTX file. The only write side-effect
    is extracting image binaries to the assets_dir.
    """

    def read(self, pptx_path: Path, assets_dir: Path) -> DeckSnapshot:
        """
        Parse a PPTX file and return a complete DeckSnapshot.

        Extracts image binaries to assets_dir as a side effect. Each image
        is written to assets_dir/<shape_id>.<ext>. Elements within each slide
        are sorted by shape_id ascending before being placed in SlideSnapshot.elements.

        Args:
            pptx_path:  Absolute or repo-relative path to the .pptx file.
            assets_dir: Directory where image assets are written.
                        Created if it does not exist.

        Returns:
            DeckSnapshot with all supported elements captured.

        Raises:
            FileNotFoundError: If pptx_path does not exist.
            ValueError: If the PPTX contains no slides.
        """
        if not pptx_path.exists():
            raise FileNotFoundError(f"PPTX file not found: {pptx_path}")

        # Create assets directory if it doesn't exist yet
        assets_dir.mkdir(parents=True, exist_ok=True)

        prs = Presentation(str(pptx_path))

        if len(prs.slides) == 0:
            raise ValueError(f"The PPTX file '{pptx_path.name}' contains no slides.")

        slide_snapshots: list[SlideSnapshot] = []
        for slide_index, slide in enumerate(prs.slides):
            # python-pptx stores the slide's XML ID in the slide collection
            # We access the rId-based slide ID via the slide's internal _element
            slide_id = slide.slide_id
            snapshot = self._read_slide(slide, slide_index, slide_id, assets_dir)
            slide_snapshots.append(snapshot)

        return DeckSnapshot(
            source_filename=pptx_path.name,
            slides=slide_snapshots,
        )

    def _read_slide(
        self,
        slide: "pptx.slide.Slide",
        slide_index: int,
        slide_id: int,
        assets_dir: Path,
    ) -> SlideSnapshot:
        """
        Serialize a single slide into a SlideSnapshot.

        Skips unsupported shape types silently. The validator is responsible
        for blocking commits when unsupported elements are present; by the time
        the reader is called, validation has already passed.

        Elements are sorted by shape_id ascending before being placed in the
        snapshot, satisfying ARCHITECTURE.md §2.2 (stable diff ordering).

        Args:
            slide:       python-pptx Slide object.
            slide_index: Zero-based position in the deck.
            slide_id:    PowerPoint internal slide ID.
            assets_dir:  Target directory for extracted images.

        Returns:
            SlideSnapshot with elements sorted by shape_id.
        """
        # Get slide dimensions from the presentation (all slides share the same size)
        prs = slide.part.package.presentation_part.presentation
        width_emu = prs.sldSz.cx
        height_emu = prs.sldSz.cy

        elements: list[TextBoxElement | ImageElement] = []

        # slide.shapes is ordered by z-order (index 0 = furthest back)
        for z_order, shape in enumerate(slide.shapes):
            element = self._read_shape(shape, z_order, assets_dir)
            if element is not None:
                elements.append(element)

        # Sort by shape_id ascending for stable JSON diffs (see ARCHITECTURE.md §2.2)
        # shape_id is stable within a file and never changes for the lifetime of a shape.
        elements.sort(key=lambda e: e.shape_id)

        return SlideSnapshot(
            slide_index=slide_index,
            slide_id=slide_id,
            width_emu=int(width_emu),
            height_emu=int(height_emu),
            elements=elements,
        )

    def _read_shape(
        self,
        shape: "pptx.shapes.base.BaseShape",
        z_order: int,
        assets_dir: Path,
    ) -> "TextBoxElement | ImageElement | None":
        """
        Dispatch a shape to the appropriate reader based on its type.

        Returns None for shapes that are not in the supported set (unsupported
        shapes are silently skipped here — the validator catches them earlier).

        Args:
            shape:      python-pptx shape object.
            z_order:    Shape's index in the slide's shape collection (z-order position).
            assets_dir: Target directory for image extraction.

        Returns:
            TextBoxElement, ImageElement, or None for unsupported shapes.
        """
        # Pictures / images
        if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
            return self._read_image(shape, z_order, assets_dir)

        # Text boxes (free-form) and placeholders with text frames
        if shape.has_text_frame:
            return self._read_text_box(shape, z_order)

        # Unsupported shape — skip silently
        return None

    def _read_text_box(
        self,
        shape: "pptx.shapes.base.BaseShape",
        z_order: int,
    ) -> TextBoxElement:
        """
        Convert a text-bearing shape to a TextBoxElement.

        Captures all paragraphs and runs, including blank paragraph spacers
        (empty runs=[]) which represent visual spacing the user added in PowerPoint.

        Args:
            shape:   python-pptx shape object (must have a text_frame).
            z_order: Shape's index in the slide's shape collection.

        Returns:
            TextBoxElement with all paragraphs and runs captured.

        Raises:
            ValueError: If shape has no text_frame.
        """
        if not shape.has_text_frame:
            raise ValueError(f"Shape '{shape.name}' has no text frame.")

        tf = shape.text_frame

        # Determine vertical alignment from the text frame's word_wrap attribute
        # python-pptx stores vertical anchor on the text frame element
        vertical_alignment: VerticalAlignment | None = None
        try:
            anchor_val = tf.word_wrap  # This is not the right attribute; use _txBody
            # Access the actual vertical anchor via the XML element
            txBody = tf._txBody
            anchor_attr = txBody.get("anchor")
            if anchor_attr:
                anchor_map = {
                    "t": VerticalAlignment.TOP,
                    "ctr": VerticalAlignment.MIDDLE,
                    "b": VerticalAlignment.BOTTOM,
                }
                vertical_alignment = anchor_map.get(anchor_attr)
        except Exception:
            vertical_alignment = None

        paragraphs = [self._read_paragraph(para) for para in tf.paragraphs]

        return TextBoxElement(
            shape_id=shape.shape_id,
            name=shape.name,
            placeholder_type=self._placeholder_type_from_shape(shape),
            position=Position(left=int(shape.left), top=int(shape.top)),
            size=Size(width=int(shape.width), height=int(shape.height)),
            z_order=z_order,
            vertical_alignment=vertical_alignment,
            paragraphs=paragraphs,
        )

    def _read_paragraph(self, para: "pptx.text.text._Paragraph") -> Paragraph:
        """
        Convert a python-pptx paragraph to a Paragraph model.

        Reads all runs, alignment, spacing, and indent level. Blank paragraphs
        (no runs, or runs with empty text) are preserved as spacers.

        Args:
            para: python-pptx paragraph object.

        Returns:
            Paragraph model instance.
        """
        runs = [self._read_run(run) for run in para.runs]

        # Map alignment enum value to our schema
        alignment: ParagraphAlignment | None = None
        if para.alignment is not None:
            alignment = _ALIGNMENT_MAP.get(para.alignment)

        # Space before/after in points — python-pptx returns Emu or None
        space_before_pt: float | None = None
        space_after_pt: float | None = None
        try:
            if para.space_before is not None:
                # space_before is in EMU; convert to points (1 pt = 12700 EMU)
                space_before_pt = round(para.space_before / 12700.0, 4)
        except Exception:
            pass
        try:
            if para.space_after is not None:
                space_after_pt = round(para.space_after / 12700.0, 4)
        except Exception:
            pass

        # Indent level (0–8); default 0
        level = getattr(para, "level", 0) or 0

        return Paragraph(
            runs=runs,
            alignment=alignment,
            space_before_pt=space_before_pt,
            space_after_pt=space_after_pt,
            level=level,
        )

    def _read_run(self, run: "pptx.text.text.Run") -> Run:
        """
        Convert a python-pptx run to a Run model.

        Reads text content, bold/italic/underline flags, font name, font size,
        color, and hyperlink URL. Fields that are None (inherit from parent)
        are left as None and will be omitted from the serialized JSON.

        Args:
            run: python-pptx Run object.

        Returns:
            Run model instance.
        """
        font = run.font

        # Bold, italic, underline — None means "inherit"
        bold: bool | None = font.bold
        italic: bool | None = font.italic
        underline: bool | None = font.underline

        # Font name
        font_name: str | None = font.name

        # Font size — python-pptx returns Emu (in 100-nanometer units); convert to points
        font_size_pt: float | None = None
        if font.size is not None:
            font_size_pt = round(font.size.pt, 4)

        # Color — python-pptx returns an RGBColor object or None
        color_rgb: str | None = None
        try:
            if font.color and font.color.type is not None:
                from pptx.dml.color import MSO_THEME_COLOR
                # Only capture explicit RGB colors, not theme color references
                rgb = font.color.rgb
                if rgb is not None:
                    color_rgb = str(rgb).upper()  # e.g. "1F3864"
        except Exception:
            pass

        # Hyperlink URL
        hyperlink_url: str | None = None
        try:
            if run.hyperlink and run.hyperlink.address:
                hyperlink_url = run.hyperlink.address
        except Exception:
            pass

        return Run(
            text=run.text,
            bold=bold,
            italic=italic,
            underline=underline,
            font_name=font_name,
            font_size_pt=font_size_pt,
            color_rgb=color_rgb,
            hyperlink_url=hyperlink_url,
        )

    def _read_image(
        self,
        shape: "pptx.shapes.base.BaseShape",
        z_order: int,
        assets_dir: Path,
    ) -> ImageElement:
        """
        Convert a picture shape to an ImageElement and write the image binary to assets_dir.

        The asset filename is <shape_id>.<ext> where ext is derived from the
        image content type. If the same shape is read multiple times (e.g., during
        an in-memory comparison), the file is overwritten in place.

        Args:
            shape:      python-pptx shape object (must be a picture).
            z_order:    Shape's index in the slide's shape collection.
            assets_dir: Directory to write the extracted image.

        Returns:
            ImageElement with asset_path (POSIX relative path) and content_hash populated.
        """
        image = shape.image
        image_bytes = image.blob
        content_type = image.content_type

        # Determine file extension from content type
        ext = _CONTENT_TYPE_EXT.get(content_type.lower(), "bin")

        # Asset filename: <shape_id>.<ext>
        # shape_id is stable for the lifetime of the shape (see ARCHITECTURE.md §2.2)
        filename = f"{shape.shape_id}.{ext}"
        asset_path = assets_dir / filename

        # Write image binary to assets directory
        asset_path.write_bytes(image_bytes)

        # Compute content hash (first 16 hex chars of SHA-256)
        content_hash = self._content_hash(image_bytes)

        # Asset path stored as POSIX-style relative path from repo root
        # assets_dir is expected to be <repo_root>/assets/
        # We store just "assets/<filename>" as the relative path
        asset_path_posix = str(PurePosixPath("assets") / filename)

        # Extract crop information if the image has been cropped
        crop: CropRect | None = self._read_crop(shape)

        return ImageElement(
            shape_id=shape.shape_id,
            name=shape.name,
            position=Position(left=int(shape.left), top=int(shape.top)),
            size=Size(width=int(shape.width), height=int(shape.height)),
            z_order=z_order,
            asset_path=asset_path_posix,
            content_hash=content_hash,
            crop=crop,
        )

    def _read_crop(self, shape: "pptx.shapes.base.BaseShape") -> CropRect | None:
        """
        Extract crop offsets from a picture shape if any crop is applied.

        python-pptx exposes crop via shape.crop which has left_pct, top_pct,
        right_pct, bottom_pct attributes representing fractional crop amounts.
        Returns None if no crop is applied (all values are 0.0).

        Args:
            shape: python-pptx picture shape.

        Returns:
            CropRect with non-zero values, or None if no crop is applied.
        """
        try:
            crop = shape.crop
            left = round(crop.left, 4)
            top = round(crop.top, 4)
            right = round(crop.right, 4)
            bottom = round(crop.bottom, 4)

            # Only include crop if at least one value is non-zero
            if left != 0.0 or top != 0.0 or right != 0.0 or bottom != 0.0:
                return CropRect(left=left, top=top, right=right, bottom=bottom)
        except Exception:
            pass
        return None

    def _placeholder_type_from_shape(
        self,
        shape: "pptx.shapes.base.BaseShape",
    ) -> PlaceholderType:
        """
        Map a shape's placeholder format to a PlaceholderType enum value.

        Returns PlaceholderType.CUSTOM for non-placeholder shapes (regular text boxes
        created by the user, not inherited from a slide layout).

        Args:
            shape: python-pptx shape object.

        Returns:
            Corresponding PlaceholderType enum member, or CUSTOM if not a placeholder.
        """
        if not shape.is_placeholder:
            return PlaceholderType.CUSTOM

        try:
            # placeholder_format.type is a PP_PLACEHOLDER enum value (integer)
            ph_type_int = shape.placeholder_format.type
            if ph_type_int is not None:
                # The enum value has an integer representation
                return _PLACEHOLDER_TYPE_MAP.get(int(ph_type_int), PlaceholderType.CUSTOM)
        except Exception:
            pass

        return PlaceholderType.CUSTOM

    def _content_hash(self, image_bytes: bytes) -> str:
        """
        Compute the first 16 hex characters of the SHA-256 digest.

        Used as a compact change-detection signal in the JSON — if the hash
        changes between commits, the image binary has changed. The 16-character
        prefix gives 64 bits of collision resistance, sufficient for this use case.

        Args:
            image_bytes: Raw bytes of the image file.

        Returns:
            16-character lowercase hex string (first 16 chars of SHA-256 hex digest).
        """
        digest = hashlib.sha256(image_bytes).hexdigest()
        return digest[:16]
