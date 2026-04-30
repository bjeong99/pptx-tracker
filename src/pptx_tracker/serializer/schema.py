"""
Pydantic v2 models defining the JSON schema for serialized PPTX snapshots.

Design decisions:
- Elements sorted by shape_id (not z-order) for stable diffs. See ARCHITECTURE.md §2.2.
- Images stored as sidecar files; JSON holds path + hash. See ARCHITECTURE.md §2.3.
- Null fields omitted on serialization. See ARCHITECTURE.md §2.5.
- shape_id is stable within a single-user file; multi-user collision is a v2 concern.
"""

from __future__ import annotations

from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field, ConfigDict


# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------


class PlaceholderType(str, Enum):
    """
    Maps python-pptx PP_PLACEHOLDER enum values to stable string tokens.

    Each value corresponds to a specific role that a placeholder shape plays
    in a PowerPoint layout (e.g., the slide title, the body content area).
    CUSTOM is used for user-created text boxes that are not placeholders.
    """

    TITLE = "title"
    BODY = "body"
    CENTER_TITLE = "center_title"
    SUBTITLE = "subtitle"
    DATE = "date"
    FOOTER = "footer"
    SLIDE_NUMBER = "slide_number"
    CUSTOM = "custom"  # User-created text box (not a placeholder)


class ParagraphAlignment(str, Enum):
    """
    Horizontal paragraph alignment options within a text frame.

    Maps to the PP_ALIGN enum values in python-pptx.
    """

    LEFT = "left"
    CENTER = "center"
    RIGHT = "right"
    JUSTIFY = "justify"
    DISTRIBUTE = "distribute"


class VerticalAlignment(str, Enum):
    """
    Vertical text anchor within a text frame.

    Controls whether text is aligned to the top, middle, or bottom of
    the text frame bounding box.
    """

    TOP = "top"
    MIDDLE = "middle"
    BOTTOM = "bottom"


# ---------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------


class Position(BaseModel):
    """
    Absolute position of a shape's top-left corner in EMUs.

    EMU = English Metric Unit. 914400 EMUs = 1 inch. PowerPoint uses EMUs
    internally for all measurements so positions are losslessly stored as
    integers.
    """

    model_config = ConfigDict(frozen=True)

    left: int = Field(..., description="Distance from slide left edge in EMUs.")
    top: int = Field(..., description="Distance from slide top edge in EMUs.")


class Size(BaseModel):
    """
    Bounding box dimensions of a shape in EMUs.

    See Position for EMU explanation.
    """

    model_config = ConfigDict(frozen=True)

    width: int = Field(..., description="Shape width in EMUs.")
    height: int = Field(..., description="Shape height in EMUs.")


class CropRect(BaseModel):
    """
    Crop offsets for an image, expressed as fractions (0.0–1.0) of the
    original image dimension.

    A value of 0.1 on the left field means 10% of the left edge is hidden.
    All four fields default to 0.0 (no crop applied). Crops are symmetric:
    left + right must be < 1.0 for the image to remain visible.
    """

    model_config = ConfigDict(frozen=True)

    left: float = Field(0.0, ge=0.0, le=1.0)
    top: float = Field(0.0, ge=0.0, le=1.0)
    right: float = Field(0.0, ge=0.0, le=1.0)
    bottom: float = Field(0.0, ge=0.0, le=1.0)


# ---------------------------------------------------------------------------
# Text model
# ---------------------------------------------------------------------------


class Run(BaseModel):
    """
    A single text run within a paragraph — the smallest unit of formatting.

    A paragraph may contain multiple runs when different words or characters
    within the same paragraph have different formatting (e.g., bold mid-sentence).
    All formatting fields are optional; absent (None) means "inherit from paragraph
    or theme defaults" and is omitted from the JSON.
    """

    model_config = ConfigDict(frozen=True)

    text: str = Field(..., description="The literal text content of this run.")
    bold: Optional[bool] = Field(None, description="True/False override; None = inherit.")
    italic: Optional[bool] = Field(None, description="True/False override; None = inherit.")
    underline: Optional[bool] = Field(None, description="True/False override; None = inherit.")
    font_name: Optional[str] = Field(None, description="Font family name, e.g. 'Calibri'.")
    font_size_pt: Optional[float] = Field(None, description="Font size in points.")
    color_rgb: Optional[str] = Field(
        None,
        description="RGB hex string without '#', e.g. '1F3864'. None = inherit from theme.",
        pattern=r"^[0-9A-Fa-f]{6}$",
    )
    hyperlink_url: Optional[str] = Field(None, description="Hyperlink URL if this run is linked.")


class Paragraph(BaseModel):
    """
    A single paragraph within a text frame.

    Blank paragraphs (runs=[]) are preserved as spacers — they represent
    the blank lines a user inserts in PowerPoint for visual spacing. Dropping
    them would change the visual appearance of the reconstructed deck.
    """

    model_config = ConfigDict(frozen=True)

    runs: list[Run] = Field(
        default_factory=list,
        description="Ordered list of runs. Empty list = blank paragraph spacer.",
    )
    alignment: Optional[ParagraphAlignment] = Field(
        None,
        description="Horizontal alignment override. None = inherit.",
    )
    space_before_pt: Optional[float] = Field(
        None,
        description="Space before paragraph in points.",
    )
    space_after_pt: Optional[float] = Field(
        None,
        description="Space after paragraph in points.",
    )
    level: int = Field(
        0,
        ge=0,
        le=8,
        description="Indent level (0 = no indent, 1–8 = bulleted sub-levels).",
    )


# ---------------------------------------------------------------------------
# Shape elements
# ---------------------------------------------------------------------------


class TextBoxElement(BaseModel):
    """
    Represents a text box or placeholder shape.

    shape_id is the authoritative stable identifier (see ARCHITECTURE.md §2.2).
    Note on shape_id: values are assigned locally by PowerPoint and are unique
    within a single-user file. For multi-user scenarios (v2), two users could
    independently create shapes with the same ID on different machines.
    """

    model_config = ConfigDict(frozen=True)

    type: Literal["text_box"] = "text_box"
    shape_id: int = Field(..., description="PowerPoint shape ID. Stable within a file.")
    name: str = Field(..., description="Shape name as shown in the Selection Pane.")
    placeholder_type: PlaceholderType = Field(
        PlaceholderType.CUSTOM,
        description=(
            "Placeholder role. CUSTOM for user-created text boxes. "
            "Always included (never omitted) to distinguish custom from placeholder shapes."
        ),
    )
    position: Position
    size: Size
    z_order: int = Field(
        ...,
        description=(
            "Z-order index (0 = furthest back). Not used for JSON array ordering "
            "(elements are sorted by shape_id), but preserved for accurate reconstruction."
        ),
    )
    vertical_alignment: Optional[VerticalAlignment] = Field(
        None,
        description="Vertical text anchor within the text frame.",
    )
    paragraphs: list[Paragraph] = Field(
        ...,
        min_length=0,
        description="Ordered list of paragraphs. Must contain at least one entry.",
    )


class ImageElement(BaseModel):
    """
    Represents a picture/image shape.

    The image binary is stored in assets/<shape_id>.<ext>; this record
    carries only metadata and a content hash for change detection.
    The actual image file is referenced by asset_path and can be
    diffed by git as a binary file.
    """

    model_config = ConfigDict(frozen=True)

    type: Literal["image"] = "image"
    shape_id: int = Field(..., description="PowerPoint shape ID. Stable within a file.")
    name: str = Field(..., description="Shape name as shown in the Selection Pane.")
    position: Position
    size: Size
    z_order: int = Field(..., description="Z-order index (0 = furthest back).")
    asset_path: str = Field(
        ...,
        description=(
            "Relative path from repo root to the extracted image file, "
            "e.g. 'assets/3.png'. Filename format: <shape_id>.<ext>."
        ),
    )
    content_hash: str = Field(
        ...,
        description=(
            "First 16 hex characters of the SHA-256 digest of the raw image bytes. "
            "Used for change detection without reading the binary asset."
        ),
        min_length=16,
        max_length=16,
    )
    crop: Optional[CropRect] = Field(
        None,
        description="Crop offsets. Omitted (None) when the image has no crop applied.",
    )


# Union type used for slide element lists.
# Pydantic uses the `type` Literal field as a discriminator to determine
# which model to use when deserializing a list of mixed elements.
ShapeElement = TextBoxElement | ImageElement


# ---------------------------------------------------------------------------
# Slide and deck
# ---------------------------------------------------------------------------


class SlideSnapshot(BaseModel):
    """
    Snapshot of a single slide's supported content.

    Captures all text boxes and images. Unsupported elements (charts, tables,
    SmartArt) are not represented — their presence blocks commits entirely.
    """

    model_config = ConfigDict(frozen=True)

    slide_index: int = Field(
        ...,
        ge=0,
        description="Zero-based slide index within the deck.",
    )
    slide_id: int = Field(
        ...,
        description=(
            "PowerPoint's internal slide ID (from the slide collection). "
            "More stable than slide_index across reorders; used for future diff enhancements."
        ),
    )
    width_emu: int = Field(..., description="Slide width in EMUs.")
    height_emu: int = Field(..., description="Slide height in EMUs.")
    elements: list[ShapeElement] = Field(
        ...,
        description=(
            "All supported elements on this slide, sorted ascending by shape_id. "
            "See ARCHITECTURE.md §2.2 for ordering rationale."
        ),
    )


class DeckSnapshot(BaseModel):
    """
    Root model. Represents the complete serialized state of a PPTX file.

    This is what gets written to slides/<deck-name>.json and committed to git.
    The schema_version field must be checked by the deserializer to ensure
    forward compatibility.
    """

    model_config = ConfigDict(frozen=True)

    schema_version: str = Field(
        "1.0",
        description=(
            "Schema version string. Increment minor for additive changes, "
            "major for breaking changes. Deserializer must reject versions it cannot handle."
        ),
    )
    source_filename: str = Field(
        ...,
        description="Original PPTX filename (basename only, no path), e.g. 'my-deck.pptx'.",
    )
    slides: list[SlideSnapshot] = Field(
        ...,
        description="Ordered list of slides matching the deck's slide order.",
    )
