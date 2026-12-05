"""Synthetic checks of tools and file integrity; not PLE benchmark results."""
import asyncio
import base64
import json
import os
from pathlib import Path
import subprocess
import stat
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from engineering_tools import ToolRouter, MAX_PATHS, MAX_IMAGE_BYTES


class LocalTask:
    """Test evaluator substitute executes only synthetic fixtures locally."""
    mcp_servers = []

    def __init__(self, root):
        self.root = root
        self.commands = []

    async def exec(self, command, timeout_sec=120):
        self.commands.append(command)
        proc = await asyncio.to_thread(subprocess.run, command, shell=True,
                                       cwd=self.root, capture_output=True, text=True,
                                       timeout=timeout_sec)
        return {"exit_code": proc.returncode, "output": proc.stdout,
                "truncated": False, "timed_out": False}

    async def read_file(self, path):
        return (self.root / path).read_bytes()

    async def write_file(self, path, content):
        dest = self.root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content)
        return dest.stat().st_size


class ArtifactTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="axis-tools-test-")
        self.root = Path(self.temp.name)
        self.session = LocalTask(self.root)
        self.router = ToolRouter(self.session)

    def tearDown(self):
        self.temp.cleanup()

    async def test_valid_structured_files_and_hash_change(self):
        (self.root / "a.json").write_text('{"force": 42}')
        (self.root / "a.csv").write_text("name,force\na,42\n")
        (self.root / "a.xml").write_text("<forces><force>42</force></forces>")
        first = await self.router.check_artifacts(["a.json", "a.csv", "a.xml"])
        self.assertTrue(first["ok"])
        self.assertEqual(len(first["files"][0]["sha256"]), 64)
        (self.root / "a.json").write_text('{"force": 43}')
        second = await self.router.check_artifacts(["a.json"])
        self.assertNotEqual(first["files"][0]["sha256"], second["files"][0]["sha256"])

    async def test_missing_empty_and_malformed_fail(self):
        (self.root / "empty.txt").write_text("")
        (self.root / "bad.json").write_text('{"n":NaN}')
        (self.root / "ragged.csv").write_text("a,b\n1,2,3\n")
        report = await self.router.check_artifacts(["missing.txt", "empty.txt", "bad.json", "ragged.csv"])
        self.assertFalse(report["ok"])
        self.assertTrue(all(not row["ok"] and row["errors"] for row in report["files"]))
        self.assertFalse(report["files"][0]["exists"])

    async def test_rejects_symlink_and_directory(self):
        (self.root / "real.txt").write_text("evidence")
        (self.root / "link.txt").symlink_to("real.txt")
        (self.root / "dir").mkdir()
        report = await self.router.check_artifacts(["link.txt", "dir"])
        self.assertFalse(report["ok"])
        self.assertTrue(all(not row["ok"] for row in report["files"]))

    async def test_directory_snapshot_changes_with_deliverable(self):
        folder = self.root / "outputs"
        folder.mkdir()
        (folder / "source.txt").write_text("input")
        first = (await self.router.check_artifacts(["outputs/"]))["files"][0]
        self.assertTrue(first["ok"])
        self.assertEqual(first["validation"], "directory_inventory_only")
        (folder / "report.txt").write_text("computed result")
        second = (await self.router.check_artifacts(["outputs/"]))["files"][0]
        self.assertNotEqual(first["sha256"], second["sha256"])
        self.assertEqual(second["file_count"], 2)

    async def test_unit_calculation_tool_checks_dimensions(self):
        arguments = {"expression": "load / area", "quantities": {
            "load": {"value": 10, "unit": "kN", "source": "loads.csv row 4"},
            "area": {"value": 2, "unit": "m^2", "source": "plan S2"}},
            "output_unit": "kPa"}
        good = json.loads(await self.router.execute("unit_calculate", arguments, "verifier"))
        self.assertAlmostEqual(good["value"], 5)
        self.assertEqual(good["sources"]["load"], "loads.csv row 4")
        arguments["output_unit"] = "m"
        self.assertIn("incompatible dimensions", await self.router.execute(
            "unit_calculate", arguments, "verifier"))

    async def test_ifc_writer_creates_native_solids_and_rejects_bad_geometry(self):
        layout = {"project_name": "Synthetic site", "site_name": "Synthetic parcel",
                  "buildings": [
                      {"name": "HALL_A", "polygon": [[0, 0], [40, 0], [40, 25], [0, 25]],
                       "height_m": 9, "storey_elevations_m": [0, 4.5],
                       "psets": {"Layout": {"Id": "HALL_A", "GrossFloorAreaM2": 2000}}},
                      {"name": "BASIN", "polygon": [[45, 0], [55, 0], [55, 10], [45, 10]],
                       "height_m": 0, "base_z_m": -0.3, "psets": {"Layout": {"Id": "BASIN"}}}],
                  "site_psets": {"Networks": {"json": {"networks": [], "graph": {"nodes": ["HALL_A", "BASIN"], "edges": []}}}}}
        result = json.loads(await self.router.execute(
            "write_ifc", {"path": "model.ifc", "layout": layout}, "worker"))
        self.assertEqual(result["geometry_preflight"]["building_count"], 2)
        audit = result["serialized_audit"]
        self.assertEqual(audit["building_count"], 2)
        self.assertEqual(audit["buildings"][0]["area_m2"], 1000)
        self.assertEqual(audit["buildings"][0]["storey_count"], 2)
        self.assertTrue(audit["relationships_ok"])
        self.assertTrue(audit["placements_linked"])
        self.assertIn("Networks", audit["site_psets"])
        file_check = (await self.router.check_artifacts(["model.ifc"]))["files"][0]
        self.assertTrue(file_check["ok"])
        self.assertEqual(file_check["ifc_inventory"]["buildings"], 2)
        self.assertEqual(file_check["ifc_inventory"]["selected_geometry_entities"], 2)
        self.assertIn("IFCRELAGGREGATES", (self.root / "model.ifc").read_text())
        self.assertIn("IFCINDEXEDPOLYCURVE", (self.root / "model.ifc").read_text())
        self.assertNotIn("IFCLINEINDEX", (self.root / "model.ifc").read_text())
        layout["buildings"][0]["polygon"] = [[0, 0], [4, 4], [0, 4], [4, 0]]
        error = await self.router.execute("write_ifc", {"path": "model.ifc", "layout": layout}, "worker")
        self.assertIn("IFCError", error)

    async def test_path_cannot_inject_shell_code(self):
        name = "report'; $(touch INJECTED); echo '.json"
        (self.root / name).write_text('{"value":1}')
        report = await self.router.check_artifacts([name])
        self.assertTrue(report["ok"])
        self.assertFalse((self.root / "INJECTED").exists())

    async def test_signatures_are_explicitly_not_semantic_validation(self):
        (self.root / "a.pdf").write_bytes(b"%PDF-1.7\nnot a real PDF object tree\n%%EOF")
        (self.root / "a.ifc").write_text("ISO-10303-21;\nHEADER;FILE_SCHEMA(('IFC4'));ENDSEC;\nEND-ISO-10303-21;")
        report = await self.router.check_artifacts(["a.pdf", "a.ifc"])
        self.assertTrue(report["ok"])
        self.assertEqual([f["validation"] for f in report["files"]], ["signature_only", "signature_only"])
        self.assertIn("not established", report["scope"])

    async def test_office_container_requires_package_parts(self):
        with zipfile.ZipFile(self.root / "good.xlsx", "w") as z:
            z.writestr("[Content_Types].xml", "<Types/>")
            z.writestr("xl/workbook.xml", "<workbook/>")
        with zipfile.ZipFile(self.root / "bad.xlsx", "w") as z:
            z.writestr("wrong.xml", "<x/>")
        report = await self.router.check_artifacts(["good.xlsx", "bad.xlsx"])
        self.assertTrue(report["files"][0]["ok"])
        self.assertFalse(report["files"][1]["ok"])

    async def test_ifc_inventory_exposes_empty_starter_without_claiming_design_failure(self):
        (self.root/'starter.ifc').write_text("ISO-10303-21;\nHEADER;FILE_SCHEMA(('IFC4'));ENDSEC;\nDATA;\n#1=IFCPROJECT('starter');\nENDSEC;END-ISO-10303-21;")
        report=await self.router.check_artifacts(['starter.ifc'])
        row=report['files'][0]
        self.assertTrue(row['ok'])
        self.assertEqual(row['validation'],'signature_only')
        self.assertEqual(row['ifc_inventory']['entity_count'],1)
        self.assertEqual(row['ifc_inventory']['buildings'],0)
        self.assertEqual(row['ifc_inventory']['selected_geometry_entities'],0)
        self.assertTrue(row['warnings'])

    async def test_ifc_inventory_does_not_count_comments_or_quoted_fake_objects(self):
        (self.root/'model.ifc').write_text("ISO-10303-21;\nHEADER;FILE_SCHEMA(('IFC4'));ENDSEC;\nDATA;\n/* #99=IFCBUILDING(); */\n#1=IFCLABEL('fake #98=IFCBUILDING(); O''Brien /* still a string */');\n#2 = IFCBUILDING($);\n#3=IFCBUILDINGSTOREY($);\n#4=IFCEXTRUDEDAREASOLID($);\nENDSEC;END-ISO-10303-21;")
        row=(await self.router.check_artifacts(['model.ifc']))['files'][0]
        self.assertTrue(row['ok'])
        self.assertEqual(row['ifc_inventory']['entity_count'],4)
        self.assertEqual(row['ifc_inventory']['buildings'],1)
        self.assertEqual(row['ifc_inventory']['building_storeys'],1)
        self.assertEqual(row['ifc_inventory']['selected_geometry_entities'],1)
        self.assertEqual(row['warnings'],[])
        self.assertIn('no schema',row['ifc_inventory']['scope'])

    async def test_header_only_ifc_has_explicit_inventory_warning(self):
        (self.root/'header.ifc').write_text("ISO-10303-21;\nHEADER;FILE_SCHEMA(('IFC4'));ENDSEC;\nEND-ISO-10303-21;")
        row=(await self.router.check_artifacts(['header.ifc']))['files'][0]
        self.assertTrue(row['ok'])
        self.assertEqual(row['ifc_inventory']['entity_count'],0)
        self.assertIn('starter/header',row['warnings'][0])

    async def test_general_submission_zip_and_unsafe_members(self):
        with zipfile.ZipFile(self.root / "submission.zip", "w") as z:
            z.writestr("report.md", "Synthetic task report")
            z.writestr("calculations/result.json", '{"force":42}')
        with zipfile.ZipFile(self.root / "traversal.zip", "w") as z:
            z.writestr("../outside.txt", "bad")
        with zipfile.ZipFile(self.root / "symlink.zip", "w") as z:
            entry = zipfile.ZipInfo("link")
            entry.create_system = 3
            entry.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(entry, "../../outside.txt")
        with zipfile.ZipFile(self.root / "empty.zip", "w"):
            pass
        report = await self.router.check_artifacts(["submission.zip", "traversal.zip", "symlink.zip", "empty.zip"])
        self.assertTrue(report["files"][0]["ok"])
        self.assertEqual(report["files"][0]["validation"], "container_format_only")
        self.assertTrue(all(not item["ok"] for item in report["files"][1:]))

    async def test_python_syntax_is_checked_without_execution(self):
        (self.root / "valid.py").write_text("raise RuntimeError('must not execute')\n")
        (self.root / "bad.py").write_text("def missing(:\n")
        report = await self.router.check_artifacts(["valid.py", "bad.py"])
        self.assertTrue(report["files"][0]["ok"])
        self.assertFalse(report["files"][1]["ok"])

    async def test_xml_entity_declarations_rejected(self):
        (self.root / "bad.xml").write_text('<!DOCTYPE x [<!ENTITY e "x">]><x>&e;</x>')
        report = await self.router.check_artifacts(["bad.xml"])
        self.assertFalse(report["ok"])

    async def test_path_limits_fail_before_execution(self):
        for paths in ([], ["x"] * 2, ["x\x00"], ["x"] * (MAX_PATHS + 1)):
            with self.assertRaises(ValueError):
                await self.router.check_artifacts(paths)
        self.assertEqual(self.session.commands, [])

    async def test_invalid_and_truncated_inspection_output_fails_closed(self):
        async def broken(command, timeout_sec=120):
            return {"exit_code": 0, "output": '{"files":[],"ok":true}', "truncated": False}
        self.session.exec = broken
        self.assertFalse((await self.router.check_artifacts(["expected.txt"]))["ok"])
        async def cut(command, timeout_sec=120):
            return {"exit_code": 0, "output": "{}", "truncated": True}
        self.session.exec = cut
        self.assertFalse((await self.router.check_artifacts(["expected.txt"]))["ok"])

    async def test_roles_block_explicit_writes_and_mcp_calls(self):
        for role in ("planner", "verifier"):
            names = {d["function"]["name"] for d in self.router.definitions(role)}
            self.assertNotIn("write_file", names)
            self.assertNotIn("call_mcp_tool", names)
            result = await self.router.execute("write_file", {"path": "x", "content": "bad"}, role)
            self.assertIn("unavailable", result)
        self.assertFalse((self.root / "x").exists())
        result = await self.router.execute("write_file", {"path": "x", "content": "ok"}, "worker")
        self.assertEqual(json.loads(result)["written_bytes"], 2)
        self.assertEqual(await self.router.execute("read_file", {"path": "x"}, "verifier"), "ok")

    async def test_image_tool_returns_model_image_block_and_rejects_text(self):
        data = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j3uoAAAAASUVORK5CYII=")
        (self.root / "drawing.png").write_bytes(data)
        (self.root / "fake.png").write_text("not an image")
        result = await self.router.execute("read_image", {"path": "drawing.png"}, "verifier")
        self.assertEqual(result["path"], "drawing.png")
        self.assertEqual(result["_image"]["type"], "image_url")
        self.assertTrue(result["_image"]["image_url"]["url"].startswith("data:image/png;base64,"))
        report = await self.router.check_artifacts(["drawing.png"])
        self.assertTrue(report["ok"])
        self.assertEqual(report["files"][0]["validation"], "signature_only")
        error = await self.router.execute("read_image", {"path": "fake.png"}, "worker")
        self.assertIn("signature", error)

    async def test_image_tool_caps_size(self):
        (self.root / "large.jpg").write_bytes(b"\xff\xd8\xff" + b"a" * MAX_IMAGE_BYTES + b"\xff\xd9")
        result = await self.router.execute("read_image", {"path": "large.jpg"}, "planner")
        self.assertIn("5 MiB", result)


class FakeMCPTask:
    mcp_servers = [{"name": "apps", "url": "http://127.0.0.1:8000/mcp/"}]

    def __init__(self):
        self.calls = []

    async def http(self, url, method, headers, body, timeout_sec=120):
        request = json.loads(body)
        self.calls.append((request, dict(headers)))
        if request["method"] == "initialize":
            result = {"protocolVersion": "2025-06-18"}
        elif request["method"] == "notifications/initialized":
            return {"status": 202, "headers": {}, "body": b"", "truncated": False}
        elif request["method"] == "tools/list":
            cursor = request.get("params", {}).get("cursor")
            indices = range(12) if cursor is None else range(12, 23)
            result = {"tools": [{"name": f"tool_{i}", "description": "calculation" if i % 2 else "document", "inputSchema": {"type": "object"}} for i in indices]}
            if cursor is None:
                result["nextCursor"] = "page2"
        else:
            result = {"content": [{"type": "text", "text": "done"}]}
        message = json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result})
        # Actual upstream MCP parser is exercised on SSE, session headers and pages.
        data = ("event: message\ndata: " + message + "\n\n").encode()
        return {"status": 200, "headers": {"mcp-session-id": "synthetic-session"}, "body": data, "truncated": False}


class MCPTests(unittest.IsolatedAsyncioTestCase):
    async def test_discovery_paginated_filtered_cached_and_call_exact_name(self):
        session = FakeMCPTask()
        router = ToolRouter(session)
        servers = json.loads(await router.execute("list_mcp_tools", {"server": ""}, "planner"))
        self.assertEqual(servers["servers"], ["apps"])
        first = json.loads(await router.execute("list_mcp_tools", {"server": "apps"}, "planner"))
        self.assertEqual(len(first["tools"]), 10)
        self.assertEqual(first["next_offset"], 10)
        self.assertEqual(first["total"], 23)
        second = json.loads(await router.execute("list_mcp_tools", {"server": "apps", "offset": 20}, "worker"))
        self.assertEqual(len(second["tools"]), 3)
        self.assertIsNone(second["next_offset"])
        filtered = json.loads(await router.execute("list_mcp_tools", {"server": "apps", "query": "calculation"}, "worker"))
        self.assertEqual(filtered["total"], 11)
        self.assertEqual(sum(r["method"] == "initialize" for r, h in session.calls), 1)
        self.assertEqual(sum(r["method"] == "tools/list" for r, h in session.calls), 2)
        for request, headers in session.calls[1:]:
            self.assertEqual(headers.get("Mcp-Session-Id"), "synthetic-session")
            self.assertEqual(headers.get("MCP-Protocol-Version"), "2025-06-18")
        result = json.loads(await router.execute("call_mcp_tool", {"server": "apps", "name": "tool_2", "arguments": {}}, "worker"))
        self.assertEqual(result["content"][0]["text"], "done")
        result = await router.execute("call_mcp_tool", {"server": "apps", "name": "invented", "arguments": {}}, "worker")
        self.assertIn("not found", result)

    async def test_unknown_server_does_not_make_request(self):
        session = FakeMCPTask()
        router = ToolRouter(session)
        result = await router.execute("list_mcp_tools", {"server": "https://outside.example"}, "worker")
        self.assertIn("not a task-provided", result)
        self.assertEqual(session.calls, [])

    async def test_negative_offset_is_rejected(self):
        router = ToolRouter(FakeMCPTask())
        result = await router.execute("list_mcp_tools", {"server": "apps", "offset": -1}, "worker")
        self.assertIn("nonnegative", result)


if __name__ == "__main__":
    unittest.main()
