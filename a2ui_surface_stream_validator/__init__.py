"""A2UI Surface Stream Validator: validates A2UI v0.9 JSONL UI streams."""
from .core import (
    DEFAULT_A2UI_CATALOG,
    CatalogComponentSpec,
    StreamFinding,
    StreamValidationReport,
    SurfaceState,
    validate_a2ui_stream,
)

__version__ = "0.1.0"
__all__ = [
    "DEFAULT_A2UI_CATALOG",
    "CatalogComponentSpec",
    "StreamFinding",
    "StreamValidationReport",
    "SurfaceState",
    "validate_a2ui_stream",
]
