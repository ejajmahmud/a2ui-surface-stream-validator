"""CLI entrypoint for a2ui-surface-stream-validator."""
import argparse
import json
from pathlib import Path
from typing import List, Optional

from .core import validate_a2ui_stream


DEMO_STREAM = "\n".join(
    [
        json.dumps(
            {
                "surfaceUpdate": {
                    "surfaceId": "booking",
                    "components": [
                        {"id": "root", "component": {"Column": {"children": {"explicitList": ["hdr", "cta"]}}}},
                        {"id": "hdr", "component": {"Text": {"text": {"path": "/hotel/name"}}}},
                        {"id": "cta", "component": {"Button": {"child": "cta_lbl", "action": {"name": "confirm"}}}},
                        {"id": "cta_lbl", "component": {"Text": {"text": {"literalString": "Reserve"}}}},
                    ],
                }
            }
        ),
        json.dumps(
            {
                "dataModelUpdate": {
                    "surfaceId": "booking",
                    "path": "/hotel",
                    "contents": [{"key": "name", "valueString": "Grand Meridian"}],
                }
            }
        ),
        json.dumps({"beginRendering": {"surfaceId": "booking", "root": "root"}}),
    ]
)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="a2ui-surface-stream-validator",
        description="Validate A2UI v0.9 JSONL surface streams against component catalogs and data bindings.",
    )
    parser.add_argument("--stream-file", default=None, help="Path to A2UI JSONL file")
    parser.add_argument("--strict-warnings", action="store_true", help="Fail with exit code 1 if warnings exist")
    parser.add_argument("--demo", action="store_true", help="Validate built-in A2UI v0.9 demo stream")
    args = parser.parse_args(argv)

    stream = DEMO_STREAM if (args.demo or args.stream_file is None) else Path(args.stream_file).read_text(encoding="utf-8")
    report = validate_a2ui_stream(stream)
    print(json.dumps(report.to_dict(), indent=2))
    if not report.valid:
        return 1
    if args.strict_warnings and report.warnings:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
