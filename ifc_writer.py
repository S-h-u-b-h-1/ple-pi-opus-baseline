"""General IFC4 extruded-site writer for task-provided layouts.

The caller supplies every footprint, height, storey and property. This module
does not choose a layout, infer code requirements, or read any task grader.
"""
from __future__ import annotations

import hashlib
import json
import math


class IFCError(ValueError):
    pass


_GUID_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"


def _real(value):
    if type(value) not in (int, float) or abs(value) > 1e7 or not math.isfinite(value):
        raise IFCError("coordinate or real value is not finite or within bounds")
    result = repr(float(value))
    return (result if "." in result or "e" in result else result + ".").replace("e", "E")


def _string(value):
    if not isinstance(value, str) or len(value) > 100_000:
        raise IFCError("IFC text must be bounded UTF-8 text")
    if any(ord(c) < 32 or ord(c) > 126 for c in value):
        raise IFCError("IFC text must use printable ASCII; JSON can use Unicode escapes")
    return "'" + value.replace("\\", "\\\\").replace("'", "''") + "'"


def _area(points):
    return abs(sum(x * points[(i + 1) % len(points)][1] -
                   points[(i + 1) % len(points)][0] * y
                   for i, (x, y) in enumerate(points))) / 2


def _cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _intersects(a, b, c, d):
    eps = 1e-9
    ac, ad, ca, cb = _cross(a, b, c), _cross(a, b, d), _cross(c, d, a), _cross(c, d, b)
    if ((ac > eps and ad < -eps or ac < -eps and ad > eps) and
            (ca > eps and cb < -eps or ca < -eps and cb > eps)):
        return True
    for p, u, v, turn in ((c, a, b, ac), (d, a, b, ad),
                          (a, c, d, ca), (b, c, d, cb)):
        if abs(turn) <= eps and min(u[0], v[0]) - eps <= p[0] <= max(u[0], v[0]) + eps and \
                min(u[1], v[1]) - eps <= p[1] <= max(u[1], v[1]) + eps:
            return True
    return False


def _polygon(raw):
    if not isinstance(raw, list) or not 3 <= len(raw) <= 1000:
        raise IFCError("footprint must have 3 to 1000 vertices")
    points = []
    for item in raw:
        if not isinstance(item, (tuple, list)) or len(item) != 2:
            raise IFCError("footprint vertex must be an [x, y] pair in metres")
        points.append((float(_real(item[0])), float(_real(item[1]))))
    if points[0] == points[-1]:
        points.pop()
    if len(points) < 3 or len(set(points)) != len(points) or _area(points) <= 1e-8:
        raise IFCError("footprint has zero area or repeated vertices")
    for i in range(len(points)):
        a, b = points[i], points[(i + 1) % len(points)]
        if a == b:
            raise IFCError("footprint has a zero-length edge")
        for j in range(i + 1, len(points)):
            if j == i + 1 or (i == 0 and j == len(points) - 1):
                continue
            if _intersects(a, b, points[j], points[(j + 1) % len(points)]):
                raise IFCError("footprint is self-intersecting or self-touching")
    return points


class _Entities:
    def __init__(self, payload):
        self.rows = []
        self.seed = json.dumps(payload, sort_keys=True, ensure_ascii=True, allow_nan=False).encode()

    def add(self, kind, args):
        self.rows.append(f"#{len(self.rows) + 1}={kind}({args});")
        return f"#{len(self.rows)}"

    def guid(self):
        number = int.from_bytes(hashlib.sha256(self.seed + str(len(self.rows)).encode()).digest()[:16], "big")
        encoded = []
        for _ in range(22):
            encoded.append(_GUID_ALPHABET[number % 64])
            number //= 64
        return _string("".join(reversed(encoded)))

    def pset(self, owner, title, properties):
        if not isinstance(properties, dict) or not properties or len(properties) > 64:
            raise IFCError("property set must have 1 to 64 properties")
        refs = []
        for key, value in properties.items():
            if isinstance(value, (dict, list)):
                value = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                                   allow_nan=False)
            if isinstance(value, str):
                nominal = f"IFCTEXT({_string(value)})"
            elif isinstance(value, bool):
                nominal = "IFCBOOLEAN(.T.)" if value else "IFCBOOLEAN(.F.)"
            elif type(value) is int:
                nominal = f"IFCINTEGER({value})"
            else:
                nominal = f"IFCREAL({_real(value)})"
            refs.append(self.add("IFCPROPERTYSINGLEVALUE", f"{_string(key)},$,{nominal},$"))
        pset = self.add("IFCPROPERTYSET", f"{self.guid()},$,{_string(title)},$,(" + ",".join(refs) + ")")
        self.add("IFCRELDEFINESBYPROPERTIES", f"{self.guid()},$,$,$,({owner}),{pset}")


def render_ifc(payload):
    """Return (STEP text, geometry summary) from a source-derived layout."""
    if not isinstance(payload, dict):
        raise IFCError("layout must be a JSON object")
    buildings = payload.get("buildings")
    if not isinstance(buildings, list) or not 1 <= len(buildings) <= 128:
        raise IFCError("layout must contain 1 to 128 buildings")
    names = [b.get("name") if isinstance(b, dict) else None for b in buildings]
    if any(not isinstance(n, str) or not n for n in names) or len(names) != len(set(names)):
        raise IFCError("buildings need unique nonempty names")
    e = _Entities(payload)
    metre = e.add("IFCSIUNIT", "*,.LENGTHUNIT.,$,.METRE.")
    area_unit = e.add("IFCSIUNIT", "*,.AREAUNIT.,$,.SQUARE_METRE.")
    volume_unit = e.add("IFCSIUNIT", "*,.VOLUMEUNIT.,$,.CUBIC_METRE.")
    assignment = e.add("IFCUNITASSIGNMENT", f"({metre},{area_unit},{volume_unit})")
    origin = e.add("IFCCARTESIANPOINT", "(0.,0.,0.)")
    up = e.add("IFCDIRECTION", "(0.,0.,1.)")
    east = e.add("IFCDIRECTION", "(1.,0.,0.)")
    placement = e.add("IFCAXIS2PLACEMENT3D", f"{origin},{up},{east}")
    site_placement = e.add("IFCLOCALPLACEMENT", f"$,{placement}")
    building_placement = e.add("IFCLOCALPLACEMENT", f"{site_placement},{placement}")
    context = e.add("IFCGEOMETRICREPRESENTATIONCONTEXT", f"$,'Model',3,0.00001,{placement},$")
    body = e.add("IFCGEOMETRICREPRESENTATIONSUBCONTEXT", f"'Body','Model',*,*,*,*,{context},$,.MODEL_VIEW.,$")
    project = e.add("IFCPROJECT", f"{e.guid()},$,{_string(payload.get('project_name', 'Engineering site'))},$,$,$,$,({context}),{assignment}")
    site = e.add("IFCSITE", f"{e.guid()},$,{_string(payload.get('site_name', 'Site'))},$,$,{site_placement},$,$,$,$,$,$,$,$")
    e.add("IFCRELAGGREGATES", f"{e.guid()},$,$,$,{project},({site})")
    building_refs, details = [], []
    for building in buildings:
        points = _polygon(building.get("polygon"))
        area = _area(points)
        height = float(_real(building.get("height_m")))
        base = float(_real(building.get("base_z_m", 0)))
        if height < 0 or (height == 0 and base >= 0):
            raise IFCError("height must be positive or a zero-height work must start below grade")
        if height > 0 and base + height <= 0:
            raise IFCError("building solid must reach above grade")
        depth = height if height > 0 else -base
        raw_storeys = building.get("storey_elevations_m", [])
        if not isinstance(raw_storeys, list) or len(raw_storeys) > 100:
            raise IFCError("storey elevations must be a bounded list")
        storeys = [float(_real(z)) for z in raw_storeys]
        if len(set(storeys)) != len(storeys) or any(z < base - 1e-8 or z > base + depth + 1e-8 for z in storeys):
            raise IFCError("storey elevations must be distinct and within the solid")
        psets = building.get("psets", {})
        if not isinstance(psets, dict):
            raise IFCError("building psets must be an object")
        for properties in psets.values():
            if not isinstance(properties, dict):
                raise IFCError("building pset properties must be an object")
            for key, value in properties.items():
                if key.lower() == "grossflooraream2" and (not storeys or
                        type(value) not in (int, float) or
                        abs(value - area * len(storeys)) > max(0.01, area * len(storeys) * .01)):
                    raise IFCError("declared gross floor area disagrees with footprint and storeys")
        polygon = points + [points[0]]
        point_list = e.add("IFCCARTESIANPOINTLIST2D", "(" + ",".join(
            f"({_real(x)},{_real(y)})" for x, y in polygon) + ")")
        # With no explicit Segments, the closed point list defines the exact
        # polyline; repeating the first index would create a zero-length edge.
        curve = e.add("IFCINDEXEDPOLYCURVE", f"{point_list},$,.F.")
        profile = e.add("IFCARBITRARYCLOSEDPROFILEDEF", f".AREA.,$,{curve}")
        base_point = e.add("IFCCARTESIANPOINT", f"(0.,0.,{_real(base)})")
        axis = e.add("IFCAXIS2PLACEMENT3D", f"{base_point},{up},{east}")
        solid = e.add("IFCEXTRUDEDAREASOLID", f"{profile},{axis},{up},{_real(depth)}")
        representation = e.add("IFCSHAPEREPRESENTATION", f"{body},'Body','SweptSolid',({solid})")
        shape = e.add("IFCPRODUCTDEFINITIONSHAPE", f"$,$,({representation})")
        ref = e.add("IFCBUILDING", f"{e.guid()},$,{_string(building['name'])},$,$,{building_placement},{shape},$,$,$,$,$")
        building_refs.append(ref)
        storey_refs = [e.add("IFCBUILDINGSTOREY", f"{e.guid()},$,{_string(building['name'] + '_S' + str(i))},$,$,{building_placement},$,$,$,{_real(z)}")
                       for i, z in enumerate(storeys, 1)]
        if storey_refs:
            e.add("IFCRELAGGREGATES", f"{e.guid()},$,$,$,{ref},(" + ",".join(storey_refs) + ")")
        for title, properties in psets.items():
            e.pset(ref, title, properties)
        details.append({"name": building["name"], "footprint_area_m2": area,
                        "height_m": max(base + depth, 0), "storeys": len(storeys),
                        "property_sets": sorted(psets)})
    e.add("IFCRELAGGREGATES", f"{e.guid()},$,$,$,{site},(" + ",".join(building_refs) + ")")
    site_psets = payload.get("site_psets", {})
    if not isinstance(site_psets, dict):
        raise IFCError("site psets must be an object")
    for title, properties in site_psets.items():
        e.pset(site, title, properties)
    header = ("ISO-10303-21;\nHEADER;\n"
              "FILE_DESCRIPTION(('ViewDefinition[DesignTransferView]'),'2;1');\n"
              "FILE_NAME('model.ifc','1970-01-01T00:00:00',(''),(''),'AXIS IFC Writer','AXIS IFC Writer','');\n"
              "FILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n")
    text = header + "\n".join(e.rows) + "\nENDSEC;\nEND-ISO-10303-21;\n"
    if len(text.encode()) > 2_000_000:
        raise IFCError("IFC output exceeds 2 MB writer limit")
    return text, {"building_count": len(buildings), "buildings": details,
                  "entity_count": len(e.rows),
                  "scope": "STEP serialization and polygon preflight only; no IFC tessellation or engineering feasibility proof."}
