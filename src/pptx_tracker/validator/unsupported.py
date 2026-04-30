"""
Unsupported element detection for pptx-tracker.

Uses an allowlist approach: shapes whose type is NOT in SUPPORTED_SHAPE_TYPES
are flagged as unsupported and block the commit. This is deliberately strict
(fail-safe) — silent data loss at commit time is worse than a clear error.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

if TYPE_CHECKING:
    import pptx.shapes.base


# Allowlist of python-pptx MSO_SHAPE_TYPE integer values that are safe to commit.
# Any shape whose type is NOT in this set blocks the commit.
#
# Supported types:
#   13 = MSO_SHAPE_TYPE.PICTURE    — images/photos
#   17 = MSO_SHAPE_TYPE.TEXT_BOX   — user-created text boxes
#
# Note: Placeholders (type 14 = PLACEHOLDER) are handled separately below
# because they contain text and are safe, but their sub-type must be checked.
SUPPORTED_SHAPE_TYPES: frozenset[int] = frozenset({13, 17})

# Placeholder types (PP_PLACEHOLDER integer values) that contain only text and are safe.
# Any placeholder whose type is NOT in this set is treated as unsupported.
#   1  = TITLE
#   2  = BODY
#   3  = CENTER_TITLE
#   4  = SUBTITLE
#   10 = DATE
#   11 = FOOTER
#   12 = SLIDE_NUMBER
SUPPORTED_PLACEHOLDER_TYPES: frozenset[int] = frozenset({1, 2, 3, 4, 10, 11, 12})

# MSO_SHAPE_TYPE integer for placeholder shapes
_PLACEHOLDER_SHAPE_TYPE = 14  # MSO_SHAPE_TYPE.PLACEHOLDER

# Human-readable names for common MSO_SHAPE_TYPE integer values.
# Used in error messages — e.g., "chart on Slide 3" instead of "type=3".
_SHAPE_TYPE_NAMES: dict[int, str] = {
    1: "auto shape",
    2: "callout",
    3: "chart",
    4: "comment",
    5: "freeform",
    6: "group",
    7: "embedded OLE object",
    8: "form control",
    9: "line",
    10: "linked OLE object",
    11: "linked picture",
    12: "OLE control object",
    13: "picture",
    14: "placeholder",
    15: "media",
    16: "script anchor",
    17: "text box",
    18: "table",
    19: "canvas",
    20: "diagram",
    21: "ink",
    22: "ink comment",
    23: "SmartArt",
    24: "web video",
    25: "content app",
    26: "graphic frame",
}


@dataclass(frozen=True)
class UnsupportedElement:
    """
    Describes a single unsupported shape found during validation.

    Used to build a complete list of all problems before raising an error,
    so the user can fix all issues at once rather than discovering them one at a time.
    """

    slide_number: int  # 1-based for user-facing messages
    shape_name: str  # Shape name from the Selection Pane (e.g., "Chart 3")
    shape_type: str  # Human-readable type name (e.g., "chart", "table")


class UnsupportedElementError(Exception):
    """
    Raised when one or more unsupported elements are found in a PPTX.

    Collects all offending elements into a single error so the user can
    fix everything at once. Never raised with an empty elements list.

    Attributes:
        _elements: List of UnsupportedElement instances describing each offender.
        _message:  Pre-formatted plain-English message suitable for display.
    """

    def __init__(self, elements: list[UnsupportedElement]) -> None:
        """
        Build the error from a list of detected unsupported elements.

        Formats a plain-English message listing the first few offenders.

        Args:
            elements: Non-empty list of detected unsupported elements.
        """
        self._elements = elements

        # Build a compact list of examples for the error message (show up to 3)
        examples = []
        for el in elements[:3]:
            examples.append(f"{el.shape_type} on Slide {el.slide_number}")

        example_str = ", ".join(examples)
        if len(elements) > 3:
            example_str += f", and {len(elements) - 3} more"

        self._message = (
            f"Your deck contains elements that pptx-tracker doesn't support yet "
            f"(e.g., {example_str}). "
            f"Remove or replace them before committing."
        )

        super().__init__(self._message)

    @property
    def elements(self) -> list[UnsupportedElement]:
        """The list of unsupported elements that triggered this error."""
        return self._elements

    @property
    def message(self) -> str:
        """
        Plain-English error message.

        Example:
            "Your deck contains elements that pptx-tracker doesn't support
             yet (e.g., chart on Slide 3, table on Slide 5). Remove or
             replace them before committing."
        """
        return self._message


class UnsupportedElementChecker:
    """
    Scans a PPTX for shapes that cannot be round-tripped safely.

    Uses an allowlist approach: if a shape's type is not in SUPPORTED_SHAPE_TYPES
    (or it's a placeholder not in SUPPORTED_PLACEHOLDER_TYPES), it is flagged.
    Collects ALL unsupported elements before raising so the user sees the complete list.
    """

    def check(self, pptx_path: Path) -> None:
        """
        Validate that all shapes in the PPTX are in the supported set.

        Iterates over every shape on every slide. Uses an allowlist approach:
        if a shape's type is not in SUPPORTED_SHAPE_TYPES (or it's a placeholder
        whose type is not in SUPPORTED_PLACEHOLDER_TYPES), it is flagged.

        Collects all unsupported elements before raising so the user sees the
        full list in one error message.

        Args:
            pptx_path: Path to the .pptx file to validate.

        Raises:
            FileNotFoundError: If pptx_path does not exist.
            UnsupportedElementError: If any unsupported shape is found.
                Contains the full list of offending elements.
        """
        if not pptx_path.exists():
            raise FileNotFoundError(f"PPTX file not found: {pptx_path}")

        prs = Presentation(str(pptx_path))
        unsupported: list[UnsupportedElement] = []

        for slide_index, slide in enumerate(prs.slides):
            slide_number = slide_index + 1  # 1-based for user messages

            for shape in slide.shapes:
                if not self._is_supported(shape):
                    unsupported.append(
                        UnsupportedElement(
                            slide_number=slide_number,
                            shape_name=shape.name,
                            shape_type=self._shape_type_name(shape),
                        )
                    )

        if unsupported:
            raise UnsupportedElementError(unsupported)

    def _is_supported(self, shape: "pptx.shapes.base.BaseShape") -> bool:
        """
        Check whether a single shape is in the supported set.

        Handles the special case of placeholder shapes (type 14), which require
        checking their sub-type against SUPPORTED_PLACEHOLDER_TYPES.

        Args:
            shape: python-pptx shape object.

        Returns:
            True if the shape can be safely committed and round-tripped.
        """
        shape_type_int = int(shape.shape_type)

        # Direct match against the supported types set
        if shape_type_int in SUPPORTED_SHAPE_TYPES:
            return True

        # Placeholder shapes have shape_type=14 but need their sub-type checked
        if shape_type_int == _PLACEHOLDER_SHAPE_TYPE:
            try:
                ph_type = shape.placeholder_format.type
                if ph_type is not None and int(ph_type) in SUPPORTED_PLACEHOLDER_TYPES:
                    return True
            except Exception:
                pass
            return False

        return False

    def _shape_type_name(self, shape: "pptx.shapes.base.BaseShape") -> str:
        """
        Return a human-readable name for a shape's type.

        Used in error messages so users see "chart" instead of "type=3".
        Falls back to "unknown (type=N)" for unrecognized type integers.

        Args:
            shape: python-pptx shape object.

        Returns:
            Lowercase string suitable for plain-English error messages.
            Examples: "chart", "table", "SmartArt", "group", "unknown (type=99)".
        """
        try:
            shape_type_int = int(shape.shape_type)
            return _SHAPE_TYPE_NAMES.get(shape_type_int, f"unknown (type={shape_type_int})")
        except Exception:
            return "unknown"
