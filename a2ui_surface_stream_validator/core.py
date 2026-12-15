"""Core validator for A2UI v0.9 JSONL surfaceUpdate, dataModelUpdate, beginRendering, and deleteSurface streams."""
import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple


ALLOWED_ENVELOPE_KEYS: Set[str] = {
    "surfaceUpdate",
    "dataModelUpdate",
    "beginRendering",
    "deleteSurface",
}


@dataclass(frozen=True)
class CatalogComponentSpec:
    """Definition of an allowed A2UI catalog component."""

    name: str
    required_props: Tuple[str, ...] = ()
    allowed_props: Tuple[str, ...] = ()
    child_list_props: Tuple[str, ...] = ()
    child_single_props: Tuple[str, ...] = ()


DEFAULT_A2UI_CATALOG: Dict[str, CatalogComponentSpec] = {
    "Column": CatalogComponentSpec("Column", ("children",), ("children", "alignment", "distribution"), child_list_props=("children",)),
    "Row": CatalogComponentSpec("Row", ("children",), ("children", "alignment", "distribution"), child_list_props=("children",)),
    "List": CatalogComponentSpec("List", ("children",), ("children", "direction", "alignment"), child_list_props=("children",)),
    "Card": CatalogComponentSpec("Card", ("child",), ("child",), child_single_props=("child",)),
    "Modal": CatalogComponentSpec("Modal", ("entryPointChild", "contentChild"), ("entryPointChild", "contentChild"), child_single_props=("entryPointChild", "contentChild")),
    "Text": CatalogComponentSpec("Text", ("text",), ("text", "usageHint")),
    "Image": CatalogComponentSpec("Image", ("url",), ("url", "fit", "usageHint")),
    "Icon": CatalogComponentSpec("Icon", ("name",), ("name",)),
    "Button": CatalogComponentSpec("Button", ("child", "action"), ("child", "action", "primary"), child_single_props=("child",)),
    "TextField": CatalogComponentSpec("TextField", ("label",), ("label", "text", "textFieldType", "validationRegexp")),
    "CheckBox": CatalogComponentSpec("CheckBox", ("label", "value"), ("label", "value")),
    "Divider": CatalogComponentSpec("Divider", (), ("axis",)),
    "Tabs": CatalogComponentSpec("Tabs", ("tabItems",), ("tabItems",)),
}


@dataclass(frozen=True)
class StreamFinding:
    """Single validation diagnostic tied to a JSONL line and surface."""

    severity: str
    code: str
    message: str
    line: int
    surface_id: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "line": self.line,
            "surface_id": self.surface_id,
        }


@dataclass
class SurfaceState:
    """Tracked state for a single A2UI surfaceId across the stream."""

    surface_id: str
    components: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    data_model: Dict[str, Any] = field(default_factory=dict)
    rendered: bool = False
    root_id: Optional[str] = None
    deleted: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "surface_id": self.surface_id,
            "component_count": len(self.components),
            "rendered": self.rendered,
            "root_id": self.root_id,
            "deleted": self.deleted,
        }


@dataclass(frozen=True)
class StreamValidationReport:
    """Complete result of validating an A2UI v0.9 JSONL stream."""

    valid: bool
    events_processed: int
    surfaces: Dict[str, SurfaceState]
    findings: Tuple[StreamFinding, ...]

    @property
    def errors(self) -> List[StreamFinding]:
        return [f for f in self.findings if f.severity == "error"]

    @property
    def warnings(self) -> List[StreamFinding]:
        return [f for f in self.findings if f.severity == "warning"]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": self.valid,
            "events_processed": self.events_processed,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "surfaces": {k: v.to_dict() for k, v in self.surfaces.items()},
            "findings": [f.to_dict() for f in self.findings],
        }


def _unescape_pointer(token: str) -> str:
    return token.replace("~1", "/").replace("~0", "~")


def _set_json_pointer(root: Dict[str, Any], path: str, value: Dict[str, Any]) -> None:
    if not path or path == "/":
        root.update(value)
        return
    parts = [_unescape_pointer(p) for p in path.lstrip("/").split("/")]
    cursor = root
    for part in parts[:-1]:
        nxt = cursor.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            cursor[part] = nxt
        cursor = nxt
    last = parts[-1]
    existing = cursor.get(last)
    if isinstance(existing, dict):
        existing.update(value)
    else:
        cursor[last] = value


def _pointer_exists(root: Dict[str, Any], path: str) -> bool:
    if path == "/":
        return True
    if not path.startswith("/"):
        return False
    parts = [_unescape_pointer(p) for p in path.lstrip("/").split("/")]
    cursor: Any = root
    for part in parts:
        if isinstance(cursor, dict) and part in cursor:
            cursor = cursor[part]
        elif isinstance(cursor, list) and part.isdigit() and int(part) < len(cursor):
            cursor = cursor[int(part)]
        else:
            return False
    return True


def _decode_value_contents(contents: List[Any], line: int, surface_id: str, findings: List[StreamFinding]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for entry in contents:
        if not isinstance(entry, dict) or "key" not in entry:
            findings.append(StreamFinding("error", "INVALID_DATA_ENTRY", "dataModelUpdate contents item must have 'key'.", line, surface_id))
            continue
        key = str(entry["key"])
        if "valueString" in entry:
            out[key] = str(entry["valueString"])
        elif "valueNumber" in entry:
            out[key] = entry["valueNumber"]
        elif "valueBoolean" in entry:
            out[key] = bool(entry["valueBoolean"])
        elif "valueMap" in entry and isinstance(entry["valueMap"], list):
            out[key] = _decode_value_contents(entry["valueMap"], line, surface_id, findings)
        else:
            findings.append(
                StreamFinding("error", "MISSING_TYPED_VALUE", f"Data entry '{key}' missing valueString/Number/Boolean/Map.", line, surface_id)
            )
    return out


def _extract_child_refs(comp_def: Dict[str, Any], spec: CatalogComponentSpec) -> List[str]:
    refs: List[str] = []
    for prop in spec.child_single_props:
        if isinstance(comp_def.get(prop), str):
            refs.append(comp_def[prop])
    for prop in spec.child_list_props:
        val = comp_def.get(prop)
        if isinstance(val, dict) and isinstance(val.get("explicitList"), list):
            refs.extend(str(x) for x in val["explicitList"])
    if spec.name == "Tabs" and isinstance(comp_def.get("tabItems"), list):
        for tab in comp_def["tabItems"]:
            if isinstance(tab, dict) and isinstance(tab.get("child"), str):
                refs.append(tab["child"])
    return refs


def _collect_bound_paths(obj: Any) -> List[str]:
    paths: List[str] = []
    if isinstance(obj, dict):
        if set(obj.keys()) == {"path"} and isinstance(obj["path"], str):
            paths.append(obj["path"])
        else:
            for v in obj.values():
                paths.extend(_collect_bound_paths(v))
    elif isinstance(obj, list):
        for item in obj:
            paths.extend(_collect_bound_paths(item))
    return paths


def _check_tree_integrity(
    surface: SurfaceState,
    root_id: str,
    catalog: Dict[str, CatalogComponentSpec],
    line: int,
    findings: List[StreamFinding],
) -> None:
    if root_id not in surface.components:
        findings.append(
            StreamFinding("error", "MISSING_ROOT_COMPONENT", f"beginRendering root '{root_id}' does not exist.", line, surface.surface_id)
        )
        return

    visiting: Set[str] = set()
    visited: Set[str] = set()

    def dfs(cid: str) -> None:
        if cid in visiting:
            findings.append(
                StreamFinding("error", "COMPONENT_CYCLE", f"Cycle detected at component '{cid}'.", line, surface.surface_id)
            )
            return
        if cid in visited:
            return
        comp_wrapper = surface.components.get(cid)
        if comp_wrapper is None:
            findings.append(
                StreamFinding("error", "DANGLING_CHILD_REF", f"Referenced component '{cid}' is not defined.", line, surface.surface_id)
            )
            return
        visiting.add(cid)
        comp_type, comp_props = next(iter(comp_wrapper.items()))
        spec = catalog.get(comp_type)
        if spec is not None and isinstance(comp_props, dict):
            for child_id in _extract_child_refs(comp_props, spec):
                dfs(child_id)
            for bound_path in _collect_bound_paths(comp_props):
                if not _pointer_exists(surface.data_model, bound_path):
                    findings.append(
                        StreamFinding(
                            "warning",
                            "UNBOUND_DATA_PATH",
                            f"Component '{cid}' binds to unpopulated path '{bound_path}'.",
                            line,
                            surface.surface_id,
                        )
                    )
        visiting.remove(cid)
        visited.add(cid)

    dfs(root_id)


def validate_a2ui_stream(
    jsonl_stream: str,
    catalog: Optional[Dict[str, CatalogComponentSpec]] = None,
) -> StreamValidationReport:
    """Validate an A2UI v0.9 JSONL stream line by line."""
    active_catalog = catalog if catalog is not None else DEFAULT_A2UI_CATALOG
    surfaces: Dict[str, SurfaceState] = {}
    findings: List[StreamFinding] = []
    events_processed = 0

    for line_no, raw_line in enumerate(jsonl_stream.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            event = json.loads(stripped)
        except json.JSONDecodeError as exc:
            findings.append(StreamFinding("error", "INVALID_JSON", f"Malformed JSONL line: {exc.msg}", line_no))
            continue

        if not isinstance(event, dict):
            findings.append(StreamFinding("error", "INVALID_EVENT_OBJECT", "A2UI line must be a JSON object.", line_no))
            continue

        matched_keys = [k for k in event.keys() if k in ALLOWED_ENVELOPE_KEYS]
        if len(matched_keys) != 1 or len(event.keys()) != 1:
            findings.append(
                StreamFinding("error", "INVALID_ENVELOPE", "Event must have exactly one A2UI v0.9 envelope key.", line_no)
            )
            continue

        events_processed += 1
        kind = matched_keys[0]
        payload = event[kind]
        if not isinstance(payload, dict):
            findings.append(StreamFinding("error", "INVALID_PAYLOAD", f"'{kind}' payload must be an object.", line_no))
            continue

        surface_id = payload.get("surfaceId")
        if not isinstance(surface_id, str) or not surface_id.strip():
            findings.append(StreamFinding("error", "MISSING_SURFACE_ID", f"'{kind}' requires non-empty surfaceId.", line_no))
            continue

        surface = surfaces.setdefault(surface_id, SurfaceState(surface_id=surface_id))
        if surface.deleted and kind != "surfaceUpdate":
            findings.append(
                StreamFinding("error", "USE_AFTER_DELETE", f"Event '{kind}' targets deleted surface '{surface_id}'.", line_no, surface_id)
            )
            continue

        if kind == "surfaceUpdate":
            surface.deleted = False
            comps = payload.get("components")
            if not isinstance(comps, list) or not comps:
                findings.append(StreamFinding("error", "EMPTY_COMPONENTS", "surfaceUpdate requires non-empty components list.", line_no, surface_id))
                continue
            for item in comps:
                if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not isinstance(item.get("component"), dict):
                    findings.append(StreamFinding("error", "INVALID_COMPONENT_ITEM", "Component entry requires 'id' and 'component' object.", line_no, surface_id))
                    continue
                cid = item["id"]
                comp_obj = item["component"]
                if len(comp_obj) != 1:
                    findings.append(StreamFinding("error", "AMBIGUOUS_COMPONENT_TYPE", f"Component '{cid}' must define exactly one widget type.", line_no, surface_id))
                    continue
                ctype, cprops = next(iter(comp_obj.items()))
                spec = active_catalog.get(ctype)
                if spec is None:
                    findings.append(StreamFinding("error", "UNKNOWN_CATALOG_COMPONENT", f"Component '{cid}' uses unregistered type '{ctype}'.", line_no, surface_id))
                    continue
                if not isinstance(cprops, dict):
                    findings.append(StreamFinding("error", "INVALID_COMPONENT_PROPS", f"Component '{cid}' props must be an object.", line_no, surface_id))
                    continue
                for req in spec.required_props:
                    if req not in cprops:
                        findings.append(StreamFinding("error", "MISSING_REQUIRED_PROP", f"{ctype} '{cid}' missing required prop '{req}'.", line_no, surface_id))
                if spec.allowed_props:
                    for prop_key in cprops.keys():
                        if prop_key not in spec.allowed_props:
                            findings.append(StreamFinding("warning", "UNKNOWN_COMPONENT_PROP", f"{ctype} '{cid}' has uncatalogued prop '{prop_key}'.", line_no, surface_id))
                surface.components[cid] = comp_obj

        elif kind == "dataModelUpdate":
            path = payload.get("path", "/")
            if not isinstance(path, str) or not path.startswith("/"):
                findings.append(StreamFinding("error", "INVALID_DATA_PATH", f"dataModelUpdate path must start with '/': '{path}'.", line_no, surface_id))
                continue
            contents = payload.get("contents")
            if not isinstance(contents, list):
                findings.append(StreamFinding("error", "INVALID_DATA_CONTENTS", "dataModelUpdate requires 'contents' array.", line_no, surface_id))
                continue
            decoded = _decode_value_contents(contents, line_no, surface_id, findings)
            _set_json_pointer(surface.data_model, path, decoded)

        elif kind == "beginRendering":
            root_id = payload.get("root")
            if not isinstance(root_id, str) or not root_id.strip():
                findings.append(StreamFinding("error", "MISSING_ROOT_ID", "beginRendering requires non-empty 'root'.", line_no, surface_id))
                continue
            surface.root_id = root_id
            surface.rendered = True
            _check_tree_integrity(surface, root_id, active_catalog, line_no, findings)

        elif kind == "deleteSurface":
            if not surface.components and not surface.rendered:
                findings.append(StreamFinding("warning", "DELETE_UNKNOWN_SURFACE", f"Deleting uninitialized surface '{surface_id}'.", line_no, surface_id))
            surface.components.clear()
            surface.data_model.clear()
            surface.rendered = False
            surface.root_id = None
            surface.deleted = True

    valid = not any(f.severity == "error" for f in findings)
    return StreamValidationReport(
        valid=valid,
        events_processed=events_processed,
        surfaces=surfaces,
        findings=tuple(findings),
    )
