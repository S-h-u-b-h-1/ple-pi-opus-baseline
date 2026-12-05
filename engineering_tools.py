"""Protocol-backed engineering tools and format checks for AXIS-PLE.

Inspection roles cannot call the explicit write or MCP mutation tools. Their
shell is still prompt-constrained, NOT an operating-system read-only sandbox.
Checks establish file presence and basic format integrity, not engineering
correctness. Task contents are never written to harness logs.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import posixpath
import shlex
import struct
from typing import Any

import taskbridge
from ifc_audit import inspect_ifc
from ifc_writer import render_ifc
from unit_math import calculate

MAX_RESULT_CHARS = 24000
MAX_PATHS = 32
PAGE_SIZE = 10
MAX_IMAGE_BYTES = 5 * 1024 * 1024

# Kept static: model-supplied paths are passed separately as base64 JSON, never
# interpolated into Python or shell source. -I ignores task-local Python modules.
ARTIFACT_SCRIPT = r'''
import ast, base64, csv, hashlib, io, json, os, re, stat, struct, sys, zipfile
from collections import Counter
from pathlib import PurePosixPath
import xml.etree.ElementTree as ET

MAX_FILE = 64 * 1024 * 1024
MAX_TOTAL = 256 * 1024 * 1024
MAX_PARSE = 16 * 1024 * 1024
MAX_ZIP = 128 * 1024 * 1024
paths = json.loads(base64.b64decode(sys.argv[1]))
files, used = [], 0

def xml_check(data):
    if b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper():
        raise ValueError('XML declarations with DTD/entities are not accepted')
    ET.fromstring(data)

def ifc_inventory(data):
    # Lexical inventory, not an IFC schema/geometry validator. Ignore quoted
    # strings and STEP comments so a label cannot masquerade as an entity.
    text = data.decode('utf-8-sig')
    code = re.sub(r"'(?:''|[^'])*'|/\*[\s\S]*?\*/", ' ', text)
    sections = re.findall(r'\bDATA\s*(?:\([^;]*\))?\s*;(.*?)\bENDSEC\s*;', code,
                          re.IGNORECASE | re.DOTALL)
    counts = Counter(name.upper() for section in sections for name in
                     re.findall(r'#\d+\s*=\s*(IFC[A-Z0-9_]+)\s*\(', section, re.IGNORECASE))
    geometry = ('IFCEXTRUDEDAREASOLID', 'IFCREVOLVEDAREASOLID', 'IFCFACETEDBREP',
                'IFCADVANCEDBREP', 'IFCTRIANGULATEDFACESET', 'IFCPOLYGONALFACESET',
                'IFCBOOLEANRESULT', 'IFCBOOLEANCLIPPINGRESULT', 'IFCMAPPEDITEM',
                'IFCSWEPTDISKSOLID', 'IFCSHELLBASEDSURFACEMODEL', 'IFCFACEBASEDSURFACEMODEL')
    summary = dict(entity_count=sum(counts.values()),
                   entity_types=dict(counts.most_common(64)),
                   entity_types_truncated=len(counts)>64,
                   buildings=counts['IFCBUILDING'], spaces=counts['IFCSPACE'],
                   building_storeys=counts['IFCBUILDINGSTOREY'],
                   selected_geometry_entities=sum(counts[n] for n in geometry),
                   scope='Lexical STEP entity inventory only; no schema, geometry, units or design validation.')
    warnings=[]
    if not summary['entity_count']:
        warnings.append('No IFC entity assignments found in DATA sections; inspect whether this is only a starter/header.')
    elif not summary['selected_geometry_entities']:
        warnings.append('No common solid/surface geometry entities found; inspect the required objects with an IFC reader.')
    return summary,warnings

def check_format(path, data):
    suffix = os.path.splitext(path)[1].lower()
    if suffix == '.pdf':
        if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-4096:]:
            raise ValueError('missing PDF header or final EOF marker')
        return 'signature_only'
    if suffix == '.ifc':
        text = data.decode('utf-8-sig')
        if not text.lstrip().startswith('ISO-10303-21;') or 'END-ISO-10303-21;' not in text[-4096:]:
            raise ValueError('missing IFC STEP header or terminator')
        if 'FILE_SCHEMA' not in text[:65536]:
            raise ValueError('missing IFC FILE_SCHEMA')
        return 'signature_only'
    if suffix in ('.png', '.jpg', '.jpeg', '.webp'):
        if suffix == '.png':
            if len(data) < 33 or not data.startswith(b'\x89PNG\r\n\x1a\n') or data[12:16] != b'IHDR':
                raise ValueError('missing PNG signature or IHDR')
            width, height = struct.unpack('>II', data[16:24])
            if not width or not height or width * height > 100_000_000:
                raise ValueError('invalid or oversized image dimensions')
        elif suffix in ('.jpg', '.jpeg'):
            if not data.startswith(b'\xff\xd8\xff') or not data.endswith(b'\xff\xd9'):
                raise ValueError('missing JPEG signature or terminator')
        else:
            if len(data) < 20 or data[:4] != b'RIFF' or data[8:12] != b'WEBP' or int.from_bytes(data[4:8], 'little') + 8 != len(data):
                raise ValueError('invalid WebP container signature or length')
        return 'signature_only'
    if suffix in ('.docx', '.xlsx', '.pptx', '.zip'):
        target = {'.docx': 'word/document.xml', '.xlsx': 'xl/workbook.xml', '.pptx': 'ppt/presentation.xml'}.get(suffix)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            info = z.infolist()
            if len(info) > 10000 or sum(i.file_size for i in info) > MAX_ZIP:
                raise ValueError('ZIP expansion exceeds validation limit')
            if not any(not i.is_dir() for i in info):
                raise ValueError('ZIP contains no files')
            names = z.namelist()
            if len(names) != len(set(names)):
                raise ValueError('ZIP has duplicate entries')
            for item in info:
                parts = PurePosixPath(item.filename).parts
                if item.filename.startswith('/') or '\\' in item.filename or '..' in parts or (parts and ':' in parts[0]):
                    raise ValueError('ZIP member has unsafe path')
                if stat.S_ISLNK(item.external_attr >> 16):
                    raise ValueError('ZIP symbolic links are rejected')
                if item.flag_bits & 1:
                    raise ValueError('encrypted ZIP members cannot be inspected')
            if any(i.file_size > (MAX_PARSE if target else MAX_FILE) for i in info):
                raise ValueError('ZIP member exceeds validation limit')
            if z.testzip() is not None:
                raise ValueError('ZIP failed CRC integrity check')
            if target:
                if '[Content_Types].xml' not in names or target not in names:
                    raise ValueError('Office ZIP is missing required package parts')
                xml_check(z.read('[Content_Types].xml'))
                xml_check(z.read(target))
        return 'container_format_only'
    if len(data) > MAX_PARSE:
        raise ValueError('text exceeds 16 MiB parsing limit')
    text = data.decode('utf-8-sig')
    if not text.strip() or '\x00' in text:
        raise ValueError('empty text or embedded NUL bytes')
    if suffix == '.json':
        def invalid_constant(value):
            raise ValueError('non-finite JSON constant')
        json.loads(text, parse_constant=invalid_constant)
        return 'parsed_json'
    if suffix == '.py':
        ast.parse(text)
        return 'parsed_python_syntax'
    if suffix in ('.xml', '.svg'):
        xml_check(data)
        return 'parsed_xml'
    if suffix in ('.csv', '.tsv'):
        rows = csv.reader(io.StringIO(text), delimiter='\t' if suffix == '.tsv' else ',', strict=True)
        width, count = None, 0
        for row in rows:
            if not row:
                continue
            if width is None:
                width = len(row)
            elif len(row) != width:
                raise ValueError('tabular rows have inconsistent column counts')
            count += 1
        if not count:
            raise ValueError('table has no rows')
        return 'parsed_tabular'
    return 'nonempty_utf8_only'

def directory_snapshot(path):
    # Directories are common rubric deliverables; compare their metadata with
    # the pre-work snapshot. This is inventory, not a format or content check.
    digest = hashlib.sha256()
    count = total = 0
    examples = []
    for root, dirs, names in os.walk(path, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(root, d)) and d != '.git')
        for name in sorted(names):
            item = os.path.join(root, name)
            st = os.lstat(item)
            if not stat.S_ISREG(st.st_mode):
                continue
            count += 1
            if count > 10000:
                raise ValueError('directory inventory exceeds 10000 files')
            relative = os.path.relpath(item, path)
            digest.update(json.dumps((relative, st.st_size, st.st_mtime_ns)).encode())
            total += st.st_size
            if len(examples) < 20:
                examples.append(relative)
    if not count or not total:
        raise ValueError('directory has no nonempty files')
    return dict(file_count=count, size=total, sha256=digest.hexdigest(), examples=examples)

for path in paths:
    row = dict(path=path, exists=False, size=0, sha256=None, format_ok=False,
               ok=False, errors=[], error=None, validation='not_checked')
    fd = None
    try:
        st = os.lstat(path)
        row['exists'] = True
        row['size'] = st.st_size
        if stat.S_ISDIR(st.st_mode):
            row.update(directory_snapshot(path))
            row['validation'] = 'directory_inventory_only'
            row['format_ok'] = row['ok'] = True
            files.append(row)
            continue
        if not stat.S_ISREG(st.st_mode):
            raise ValueError('not a regular file; symbolic links are rejected')
        if st.st_size <= 0:
            raise ValueError('file is empty')
        if st.st_size > MAX_FILE or used + st.st_size > MAX_TOTAL:
            raise ValueError('file or total byte validation limit exceeded')
        fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode):
            raise ValueError('not a regular file')
        with os.fdopen(fd, 'rb') as f:
            fd = None
            data = f.read(MAX_FILE + 1)
            after = os.fstat(f.fileno())
        if len(data) > MAX_FILE:
            raise ValueError('file byte validation limit exceeded')
        used += len(data)
        row['size'] = len(data)
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns) or len(data) != after.st_size:
            raise ValueError('file changed during validation')
        row['sha256'] = hashlib.sha256(data).hexdigest()
        row['validation'] = check_format(path, data)
        if os.path.splitext(path)[1].lower()=='.ifc':
            row['ifc_inventory'],row['warnings']=ifc_inventory(data)
        row['format_ok'] = row['ok'] = True
    except (OSError, ValueError, UnicodeError, zipfile.BadZipFile, ET.ParseError, csv.Error, RuntimeError, SyntaxError) as exc:
        # Paths are already an explicit field; OS exception strings may contain
        # extra environmental data, so return only their class for OS failures.
        error = type(exc).__name__ if isinstance(exc, OSError) else str(exc)[:300]
        row['errors'] = [error]
        row['error'] = error
    finally:
        if fd is not None:
            os.close(fd)
    files.append(row)
print(json.dumps(dict(files=files, ok=bool(files) and all(r['ok'] for r in files),
                     scope='File integrity only; engineering correctness is not established.'), allow_nan=False))
'''


def _definition(name: str, description: str, properties: dict, required: list) -> dict:
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties,
                           "required": required, "additionalProperties": False}}}


TOOL_DEFINITIONS = {
    "bash": _definition("bash", "Run a command in the task container (120 seconds). Inspection roles must not modify files; this is a prompt constraint, not a shell sandbox.", {"command": {"type": "string"}}, ["command"]),
    "read_file": _definition("read_file", "Read a UTF-8 text file in the task container; use bash for binary inspection.", {"path": {"type": "string"}}, ["path"]),
    "read_image": _definition("read_image", "Read a PNG, JPEG or WebP image (at most 5 MiB) for visual inspection of drawings. Render a specific PDF page to an image using existing task tools first. Images are sent to the model, not logged.", {"path": {"type": "string"}}, ["path"]),
    "write_file": _definition("write_file", "Write UTF-8 text in the task container, creating parents.", {"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
    "run_script": _definition("run_script", "Execute a generated Python or shell script in the task container, inspect its exit code, then reread and validate the exact expected outputs. Existing files must change. On failure, preserve any valid partial files and repair the observed error.", {"path": {"type": "string"}, "expected_outputs": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": MAX_PATHS}, "args": {"type": "array", "items": {"type": "string"}, "maxItems": 16}}, ["path", "expected_outputs"]),
    "check_artifacts": _definition("check_artifacts", "Check up to 32 deliverable files for existence, basic format integrity and SHA256. IFC also reports a lexical entity inventory and missing-geometry warnings; inspect these against the task with an IFC reader. PDF/IFC acceptance checks are signatures only and do not establish engineering correctness.", {"paths": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": MAX_PATHS}}, ["paths"]),
    "write_ifc": _definition("write_ifc", "Construct a native IFC4 STEP site model from source-derived geometry. Supply each building's name, polygon [[x,y],...], height_m, optional base_z_m/storey_elevations_m and psets; site_psets can carry network JSON. This checks simple footprint geometry and GFA declarations, but does not select a feasible layout or prove IFC tessellation. Use a real IFC reader and task constraints to review the result.", {"path": {"type": "string"}, "layout": {"type": "object"}}, ["path", "layout"]),
    "inspect_ifc": _definition("inspect_ifc", "Independently parse an IFC4 STEP site's project/site/building relationships, extruded footprint area, base and top elevations, storeys and property sets. This subset audit is not an IFC tessellation or engineering feasibility verdict.", {"path": {"type": "string"}}, ["path"]),
    "unit_calculate": _definition("unit_calculate", "Evaluate bounded arithmetic and convert SI/imperial units with dimensional checks. Supply each variable as {value,unit,source}; formula choice and input truth still require independent review. Example: force / area with force=10 kN, area=2 m^2, output_unit=kPa gives 5.", {"expression": {"type": "string"}, "quantities": {"type": "object"}, "output_unit": {"type": "string"}}, ["expression", "quantities", "output_unit"]),
    "list_mcp_tools": _definition("list_mcp_tools", "Discover task MCP tools. Returns at most 10 schemas and a next offset. Empty server lists available task servers.", {"server": {"type": "string"}, "query": {"type": "string"}, "offset": {"type": "integer", "minimum": 0}}, ["server"]),
    "call_mcp_tool": _definition("call_mcp_tool", "Call an exactly named tool discovered on a task-provided MCP server. Never call an invented tool.", {"server": {"type": "string"}, "name": {"type": "string"}, "arguments": {"type": "object"}}, ["server", "name", "arguments"]),
}


def _clip(text: str) -> str:
    if len(text) <= MAX_RESULT_CHARS:
        return text
    half = MAX_RESULT_CHARS // 2
    return text[:half] + "\n[Result truncated; inspect smaller sections.]\n" + text[-half:]


class ToolRouter:
    """A per-session router; never runs commands on the harness host."""

    def __init__(self, session: Any):
        self.session = session
        self.clients: dict[str, Any] = {}
        self.catalogs: dict[str, list[dict]] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self.server_urls: dict[str, str] = {}
        for item in getattr(session, "mcp_servers", []):
            name, url = item.get("name"), item.get("url")
            if isinstance(name, str) and name and isinstance(url, str) and url:
                # Duplicate server names are ambiguous; do not pick one silently.
                if name in self.server_urls and self.server_urls[name] != url:
                    raise ValueError("ambiguous task MCP server names")
                self.server_urls[name] = url

    def definitions(self, role: str) -> list[dict]:
        names = ["bash", "read_file", "read_image", "check_artifacts", "inspect_ifc", "unit_calculate", "list_mcp_tools"]
        if role in ("worker", "repair"):
            names.extend(["write_file", "run_script", "write_ifc", "call_mcp_tool"])
        elif role not in ("planner", "verifier"):
            raise ValueError("unknown tool role")
        return [TOOL_DEFINITIONS[name] for name in names]

    async def _catalog(self, server: str) -> tuple[Any, list[dict]]:
        if server not in self.server_urls:
            raise ValueError("server is not a task-provided MCP server")
        lock = self._locks.setdefault(server, asyncio.Lock())
        async with lock:
            if server not in self.clients:
                client = taskbridge.MCPClient(self.session, self.server_urls[server], client="axis-ple", timeout_sec=120)
                await client.initialize()
                catalog = await client.list_tools(max_pages=100)
                self.clients[server] = client
                self.catalogs[server] = catalog
            return self.clients[server], self.catalogs[server]

    async def check_artifacts(self, paths: list[str]) -> dict:
        if not isinstance(paths, list) or not 1 <= len(paths) <= MAX_PATHS:
            raise ValueError("paths must contain 1 to 32 file paths")
        if any(not isinstance(p, str) or not p or len(p) > 4096 or "\x00" in p for p in paths):
            raise ValueError("invalid artifact path")
        if len(set(paths)) != len(paths):
            raise ValueError("artifact paths must be unique")
        payload = base64.b64encode(json.dumps(paths, allow_nan=False).encode()).decode()
        command = "python3 -I -c " + shlex.quote(ARTIFACT_SCRIPT) + " " + shlex.quote(payload)
        result = await self.session.exec(command, timeout_sec=120)
        if result.get("exit_code") != 0 or result.get("truncated") or result.get("timed_out"):
            return {"ok": False, "files": [], "error": "artifact inspection did not complete"}
        try:
            report = json.loads(result.get("output", ""))
            rows = report["files"]
            if not isinstance(rows, list) or [r.get("path") for r in rows] != paths:
                raise ValueError("unexpected artifact result")
            if not all(isinstance(row.get("ok"), bool) and isinstance(row.get("errors"), list) for row in rows):
                raise ValueError("invalid artifact result")
            report["ok"] = bool(rows) and all(row["ok"] for row in rows)
            return report
        except (ValueError, TypeError, KeyError, AttributeError):
            return {"ok": False, "files": [], "error": "invalid artifact inspection response"}

    async def execute(self, name: str, args: dict, role: str) -> str | dict:
        allowed = {item["function"]["name"] for item in self.definitions(role)}
        if name not in allowed:
            return "error: tool is unavailable for this role"
        if not isinstance(args, dict):
            return "error: tool arguments must be an object"
        try:
            if name == "bash":
                command = args.get("command")
                if not isinstance(command, str) or not command.strip():
                    raise ValueError("command must be nonempty text")
                reply = await self.session.exec(command, timeout_sec=120)
                return _clip(json.dumps(reply, ensure_ascii=False))
            if name == "read_file":
                path = args.get("path")
                if not isinstance(path, str) or not path:
                    raise ValueError("path must be nonempty text")
                return _clip((await self.session.read_file(path)).decode("utf-8"))
            if name == "read_image":
                path = args.get("path")
                if not isinstance(path, str) or not path:
                    raise ValueError("path must be nonempty text")
                data = await self.session.read_file(path)
                if not data or len(data) > MAX_IMAGE_BYTES:
                    raise ValueError("image must contain 1 byte to 5 MiB")
                if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 33 and data[12:16] == b"IHDR":
                    width, height = struct.unpack(">II", data[16:24])
                    if not width or not height or width * height > 100_000_000:
                        raise ValueError("image pixel dimensions exceed limit")
                    mime = "image/png"
                elif data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9"):
                    mime = "image/jpeg"
                elif len(data) >= 20 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
                    if int.from_bytes(data[4:8], "little") + 8 != len(data):
                        raise ValueError("invalid WebP container length")
                    mime = "image/webp"
                else:
                    raise ValueError("image signature must be PNG, JPEG or WebP")
                return {"path": path, "_image": {"type": "image_url", "image_url": {
                    "url": f"data:{mime};base64," + base64.b64encode(data).decode()}}}
            if name == "write_file":
                path, content = args.get("path"), args.get("content")
                if not isinstance(path, str) or not path or not isinstance(content, str):
                    raise ValueError("path and content must be text")
                size = await self.session.write_file(path, content)
                return json.dumps({"written_bytes": size, "path": path})
            if name == "run_script":
                path, outputs, argv = args.get("path"), args.get("expected_outputs"), args.get("args", [])
                if (not isinstance(path, str) or not path or len(path) > 4096 or "\x00" in path
                        or posixpath.splitext(path)[1].lower() not in (".py", ".sh")):
                    raise ValueError("script path must end in .py or .sh")
                if (not isinstance(outputs, list) or not 1 <= len(outputs) <= MAX_PATHS
                        or any(not isinstance(p, str) or not p or len(p) > 4096 or "\x00" in p for p in outputs)):
                    raise ValueError("expected_outputs must contain 1 to 32 file paths")
                if (not isinstance(argv, list) or len(argv) > 16 or
                        any(not isinstance(a, str) or len(a) > 4096 or "\x00" in a for a in argv)):
                    raise ValueError("args must be bounded strings")
                root = self.session.workdir
                script = posixpath.normpath(posixpath.join(root, path))
                targets = [posixpath.normpath(posixpath.join(root, p)) for p in outputs]
                if len(set(targets)) != len(targets):
                    raise ValueError("expected output paths must be distinct")
                source = await self.check_artifacts([script])
                if not source.get("ok"):
                    return json.dumps({"ok": False, "script": script,
                                       "error": "script missing or has invalid basic format", "source": source})
                before = await self.check_artifacts(targets)
                command = ("python3" if script.endswith(".py") else "sh") + " " + shlex.quote(script)
                if argv:
                    command += " " + " ".join(shlex.quote(a) for a in argv)
                execution = await self.session.exec(command, timeout_sec=120)
                after = await self.check_artifacts(targets)
                prior = {r["path"]: r.get("sha256") for r in before.get("files", [])}
                files = [{"path": r["path"], "exists": r.get("exists"),
                          "format_ok": r.get("format_ok"), "sha256": r.get("sha256"),
                          "changed": bool(r.get("sha256") and r["sha256"] != prior.get(r["path"])),
                          "errors": r.get("errors", [])}
                         for r in after.get("files", [])]
                succeeded = (execution.get("exit_code") == 0 and
                             not execution.get("timed_out") and not execution.get("truncated") and
                             after.get("ok") and len(files) == len(targets) and
                             all(r["changed"] for r in files))
                return json.dumps({"ok": bool(succeeded), "script": script,
                                   "exit_code": execution.get("exit_code"),
                                   "timed_out": execution.get("timed_out", False),
                                   "output": str(execution.get("output", ""))[:2000],
                                   "artifacts": files,
                                   "error": None if succeeded else
                                   "Script failed, output check failed, or an expected file is unchanged; inspect and repair only the failed part."})
            if name == "write_ifc":
                path = args.get("path")
                if not isinstance(path, str) or not path.lower().endswith(".ifc") or len(path) > 4096:
                    raise ValueError("path must be a bounded IFC filename")
                content, summary = render_ifc(args.get("layout"))
                size = await self.session.write_file(path, content)
                audited = inspect_ifc(await self.session.read_file(path))
                compact = {"project_count": audited["project_count"],
                           "site_count": audited["site_count"],
                           "building_count": audited["building_count"],
                           "relationships_ok": audited["relationships_ok"],
                           "placements_linked": audited["placements_linked"],
                           "buildings": [{key: b[key] for key in
                                          ("name", "area_m2", "base_z_m", "top_z_m", "storey_count")}
                                         for b in audited["buildings"]],
                           "geometry_warnings": {b["name"]: b["geometry_warnings"]
                                                 for b in audited["buildings"] if b["geometry_warnings"]},
                           "site_psets": {name: list(props) for name, props in audited["site_psets"].items()},
                           "scope": audited["scope"]}
                return json.dumps({"path": path, "written_bytes": size,
                                   "sha256": hashlib.sha256(content.encode()).hexdigest(),
                                   "geometry_preflight": summary,
                                   "serialized_audit": compact})
            if name == "check_artifacts":
                return json.dumps(await self.check_artifacts(args.get("paths")), ensure_ascii=False)
            if name == "inspect_ifc":
                path = args.get("path")
                if not isinstance(path, str) or not path.lower().endswith(".ifc") or len(path) > 4096:
                    raise ValueError("path must be a bounded IFC filename")
                return _clip(json.dumps(inspect_ifc(await self.session.read_file(path)), ensure_ascii=False))
            if name == "unit_calculate":
                return json.dumps(calculate(args.get("expression"), args.get("quantities"),
                                            args.get("output_unit")), allow_nan=False)
            server = args.get("server")
            if not isinstance(server, str):
                raise ValueError("server must be text")
            if name == "list_mcp_tools" and not server:
                return json.dumps({"servers": list(self.server_urls)})
            client, catalog = await self._catalog(server)
            if name == "list_mcp_tools":
                query, offset = args.get("query", ""), args.get("offset", 0)
                if not isinstance(query, str) or isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
                    raise ValueError("query must be text and offset a nonnegative integer")
                matches = [t for t in catalog if query.lower() in (t["name"] + " " + t.get("description", "")).lower()]
                selected = matches[offset:offset + PAGE_SIZE]
                # Do not clip JSON/schema bytes: oversized individual schemas are
                # returned as summaries that explicitly require task-side discovery.
                rows, result_size = [], 0
                for tool in selected:
                    if len(json.dumps(tool)) > 16000:
                        row = {"name": tool["name"], "description": tool.get("description", "")[:1000], "schema_omitted": True,
                               "notice": "Schema exceeds context limit; inspect this server with task-side MCP before calling."}
                    else:
                        row = tool
                    row_size = len(json.dumps(row))
                    if rows and result_size + row_size > 20000:
                        break
                    rows.append(row)
                    result_size += row_size
                return json.dumps({"server": server, "tools": rows, "total": len(matches),
                                   "next_offset": offset + len(rows) if offset + len(rows) < len(matches) else None})
            tool_name, arguments = args.get("name"), args.get("arguments")
            if not isinstance(tool_name, str) or not isinstance(arguments, dict):
                raise ValueError("tool name must be text and arguments an object")
            if tool_name not in {t["name"] for t in catalog}:
                raise ValueError("tool was not found in the task MCP catalog")
            return _clip(json.dumps(await client.call_tool(tool_name, arguments), ensure_ascii=False))
        except (ValueError, TypeError, KeyError, UnicodeError, taskbridge.TaskError, taskbridge.MCPError) as exc:
            # Return short diagnostic to the model, never log task arguments or
            # server exception bodies, which can include document contents.
            if isinstance(exc, (taskbridge.TaskError, taskbridge.MCPError)):
                return "error: " + type(exc).__name__ + "; inspect a smaller file or retry the task tool"
            return "error: " + type(exc).__name__ + ": " + str(exc)[:200]
