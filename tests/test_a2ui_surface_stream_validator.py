"""Unit tests for a2ui_surface_stream_validator."""
import io
import json
import unittest
from contextlib import redirect_stdout

from a2ui_surface_stream_validator import validate_a2ui_stream
from a2ui_surface_stream_validator.cli import main


class TestA2uiSurfaceStreamValidator(unittest.TestCase):
    def test_valid_stream_passes(self) -> None:
        stream = "\n".join(
            [
                json.dumps(
                    {
                        "surfaceUpdate": {
                            "surfaceId": "card-1",
                            "components": [
                                {"id": "root", "component": {"Card": {"child": "txt"}}},
                                {"id": "txt", "component": {"Text": {"text": {"path": "/profile/display"}}}},
                            ],
                        }
                    }
                ),
                json.dumps(
                    {
                        "dataModelUpdate": {
                            "surfaceId": "card-1",
                            "path": "/profile",
                            "contents": [{"key": "display", "valueString": "Hello"}],
                        }
                    }
                ),
                json.dumps({"beginRendering": {"surfaceId": "card-1", "root": "root"}}),
            ]
        )
        report = validate_a2ui_stream(stream)
        self.assertTrue(report.valid)
        self.assertEqual(report.events_processed, 3)
        self.assertTrue(report.surfaces["card-1"].rendered)
        self.assertEqual(len(report.warnings), 0)

    def test_detects_unknown_component_cycle_and_use_after_delete(self) -> None:
        stream = "\n".join(
            [
                "{not-json}",
                json.dumps(
                    {
                        "surfaceUpdate": {
                            "surfaceId": "s1",
                            "components": [
                                {"id": "a", "component": {"Card": {"child": "b"}}},
                                {"id": "b", "component": {"Card": {"child": "a"}}},
                                {"id": "x", "component": {"CustomAlien": {}}},
                            ],
                        }
                    }
                ),
                json.dumps({"beginRendering": {"surfaceId": "s1", "root": "a"}}),
                json.dumps({"deleteSurface": {"surfaceId": "s1"}}),
                json.dumps({"beginRendering": {"surfaceId": "s1", "root": "a"}}),
            ]
        )
        report = validate_a2ui_stream(stream)
        self.assertFalse(report.valid)
        codes = {f.code for f in report.findings}
        self.assertIn("INVALID_JSON", codes)
        self.assertIn("UNKNOWN_CATALOG_COMPONENT", codes)
        self.assertIn("COMPONENT_CYCLE", codes)
        self.assertIn("USE_AFTER_DELETE", codes)

    def test_unbound_data_path_emits_warning(self) -> None:
        stream = "\n".join(
            [
                json.dumps(
                    {
                        "surfaceUpdate": {
                            "surfaceId": "s2",
                            "components": [{"id": "root", "component": {"Text": {"text": {"path": "/missing/key"}}}}],
                        }
                    }
                ),
                json.dumps({"beginRendering": {"surfaceId": "s2", "root": "root"}}),
            ]
        )
        report = validate_a2ui_stream(stream)
        self.assertTrue(report.valid)
        self.assertEqual(len(report.warnings), 1)
        self.assertEqual(report.warnings[0].code, "UNBOUND_DATA_PATH")

    def test_cli_demo(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["--demo", "--strict-warnings"])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertTrue(data["valid"])


if __name__ == "__main__":
    unittest.main()
