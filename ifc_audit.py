"""Independent structural inspection of IFC4 extruded building solids.

This reads generated STEP entities rather than the writer's input. It does not
replace an IFC schema parser, tessellator, or the benchmark's geometry grader.
"""
from __future__ import annotations

import json
import math
import re


class IFCInspectionError(ValueError):
    pass


ENTITY = re.compile(r"^\s*#(\d+)\s*=\s*([A-Z][A-Z0-9_]*)\s*\((.*)\)\s*$", re.S | re.I)
REF = re.compile(r"#\d+")


def _split(value, separator=","):
    parts, start, depth, quoted = [], 0, 0, False
    i = 0
    while i < len(value):
        c = value[i]
        if c == "'":
            if quoted and i + 1 < len(value) and value[i + 1] == "'":
                i += 2
                continue
            quoted = not quoted
        elif not quoted:
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
                if depth < 0:
                    raise IFCInspectionError("unbalanced parentheses")
            elif c == separator and depth == 0:
                parts.append(value[start:i].strip())
                start = i + 1
        i += 1
    if quoted or depth != 0:
        raise IFCInspectionError("unterminated STEP string or parentheses")
    parts.append(value[start:].strip())
    return parts


def _statements(text):
    # Strip comments without losing semicolons inside quoted STEP strings.
    code = re.sub(r"/\*[\s\S]*?\*/", " ", text)
    return [part.strip() for part in _split(code, ";") if part.strip()]


def _string(value):
    if not value.startswith("'") or not value.endswith("'"):
        raise IFCInspectionError("expected STEP string")
    return value[1:-1].replace("''", "'").replace("\\\\", "\\")


def _number(value):
    try:
        result = float(value)
    except ValueError:
        raise IFCInspectionError("expected finite STEP number") from None
    if not math.isfinite(result):
        raise IFCInspectionError("non-finite STEP number")
    return result


def _entity(entities, reference, kind):
    row = entities.get(reference.strip())
    if row is None or row[0] != kind:
        raise IFCInspectionError(f"{kind} relationship missing at {reference[:20]}")
    return row[1]


def _refs(value):
    return REF.findall(value)


def _polygon(points):
    if len(points) < 4 or points[0] != points[-1]:
        raise IFCInspectionError("footprint ring is not closed")
    points = points[:-1]
    area = abs(sum(x * points[(i + 1) % len(points)][1] -
                   points[(i + 1) % len(points)][0] * y
                   for i, (x, y) in enumerate(points))) / 2
    if area <= 1e-8 or len(set(points)) != len(points):
        raise IFCInspectionError("footprint ring has zero area or repeated vertices")
    def orientation(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    for i in range(len(points)):
        a, b = points[i], points[(i + 1) % len(points)]
        for j in range(i + 1, len(points)):
            if j == i + 1 or (i == 0 and j == len(points) - 1):
                continue
            c, d = points[j], points[(j + 1) % len(points)]
            ab_c, ab_d = orientation(a, b, c), orientation(a, b, d)
            cd_a, cd_b = orientation(c, d, a), orientation(c, d, b)
            if ((ab_c * ab_d < 0 and cd_a * cd_b < 0) or
                    (abs(ab_c) < 1e-9 and min(a[0], b[0]) <= c[0] <= max(a[0], b[0]) and
                     min(a[1], b[1]) <= c[1] <= max(a[1], b[1])) or
                    (abs(ab_d) < 1e-9 and min(a[0], b[0]) <= d[0] <= max(a[0], b[0]) and
                     min(a[1], b[1]) <= d[1] <= max(a[1], b[1])) or
                    (abs(cd_a) < 1e-9 and min(c[0], d[0]) <= a[0] <= max(c[0], d[0]) and
                     min(c[1], d[1]) <= a[1] <= max(c[1], d[1])) or
                    (abs(cd_b) < 1e-9 and min(c[0], d[0]) <= b[0] <= max(c[0], d[0]) and
                     min(c[1], d[1]) <= b[1] <= max(c[1], d[1]))):
                raise IFCInspectionError("serialized footprint is self-intersecting")
    return area


def _property_sets(entities, owner):
    result = {}
    for kind, args in entities.values():
        if kind != "IFCRELDEFINESBYPROPERTIES" or owner not in _refs(args[4]):
            continue
        pset = _entity(entities, args[5], "IFCPROPERTYSET")
        title = _string(pset[2])
        values = {}
        for ref in _refs(pset[4]):
            prop = _entity(entities, ref, "IFCPROPERTYSINGLEVALUE")
            name, typed = _string(prop[0]), prop[2]
            if typed.startswith(("IFCTEXT(", "IFCLABEL(")):
                values[name] = _string(typed[typed.find("(") + 1:-1])
            elif typed.startswith(("IFCREAL(", "IFCINTEGER(")):
                values[name] = _number(typed[typed.find("(") + 1:-1])
            elif typed == "IFCBOOLEAN(.T.)":
                values[name] = True
            elif typed == "IFCBOOLEAN(.F.)":
                values[name] = False
        result[title] = values
    return result


def inspect_ifc(data):
    if not isinstance(data, bytes) or len(data) > 10_000_000:
        raise IFCInspectionError("IFC must be a file of at most 10 MB")
    text = data.decode("utf-8-sig")
    if not text.startswith("ISO-10303-21;") or "FILE_SCHEMA(('IFC4'))" not in text:
        raise IFCInspectionError("not an IFC4 STEP file")
    match = re.search(r"\bDATA\s*;(.*?)\bENDSEC\s*;", text, re.S | re.I)
    if not match:
        raise IFCInspectionError("no complete DATA section")
    entities = {}
    for statement in _statements(match.group(1)):
        found = ENTITY.match(statement)
        if not found or "#" + found.group(1) in entities:
            raise IFCInspectionError("malformed or duplicate STEP entity")
        entities["#" + found.group(1)] = (found.group(2).upper(), _split(found.group(3)))
    if len(entities) > 100_000:
        raise IFCInspectionError("IFC has too many entities for bounded inspection")
    projects = [k for k, v in entities.items() if v[0] == "IFCPROJECT"]
    sites = [k for k, v in entities.items() if v[0] == "IFCSITE"]
    buildings = [k for k, v in entities.items() if v[0] == "IFCBUILDING"]
    if len(projects) != 1 or len(sites) != 1 or not buildings:
        raise IFCInspectionError("expected one project, one site and at least one building")
    units = [args for kind, args in entities.values() if kind == "IFCSIUNIT"]
    if not any(".LENGTHUNIT." in args and ".METRE." in args for args in units):
        raise IFCInspectionError("project has no metre length unit")
    aggregates = [(args[4], set(_refs(args[5]))) for kind, args in entities.values()
                  if kind == "IFCRELAGGREGATES" and len(args) >= 6]
    if not any(parent == projects[0] and sites[0] in children for parent, children in aggregates):
        raise IFCInspectionError("site is not aggregated under project")
    if not all(any(parent == sites[0] and ref in children for parent, children in aggregates)
               for ref in buildings):
        raise IFCInspectionError("one or more buildings are not aggregated under site")
    site_row = _entity(entities, sites[0], "IFCSITE")
    site_placement = site_row[5]
    if site_placement != "$":
        _entity(entities, site_placement, "IFCLOCALPLACEMENT")
    details = []
    for ref in buildings:
        geometry_warnings = []
        row = _entity(entities, ref, "IFCBUILDING")
        building_placement = row[5]
        placement_parent = None
        if building_placement != "$":
            local = _entity(entities, building_placement, "IFCLOCALPLACEMENT")
            placement_parent = local[0]
            _entity(entities, local[1], "IFCAXIS2PLACEMENT3D")
        shape = _entity(entities, row[6], "IFCPRODUCTDEFINITIONSHAPE")
        representations = _refs(shape[2])
        if len(representations) != 1:
            raise IFCInspectionError("building requires one Body representation")
        representation = _entity(entities, representations[0], "IFCSHAPEREPRESENTATION")
        if representation[1] != "'Body'" or representation[2] != "'SweptSolid'":
            raise IFCInspectionError("building is not a swept Body solid")
        solids = _refs(representation[3])
        if len(solids) != 1:
            raise IFCInspectionError("building requires one extruded solid")
        solid = _entity(entities, solids[0], "IFCEXTRUDEDAREASOLID")
        depth = _number(solid[3])
        if depth <= 0:
            raise IFCInspectionError("building extrusion has nonpositive depth")
        profile = _entity(entities, solid[0], "IFCARBITRARYCLOSEDPROFILEDEF")
        curve = _entity(entities, profile[2], "IFCINDEXEDPOLYCURVE")
        point_list = _entity(entities, curve[0], "IFCCARTESIANPOINTLIST2D")
        points = []
        for pair in _split(point_list[0][1:-1]):
            coords = _split(pair[1:-1])
            if len(coords) != 2:
                raise IFCInspectionError("footprint has non-2D coordinate")
            points.append(tuple(_number(v) for v in coords))
        if curve[1] != "$":
            segment = re.fullmatch(r"\(IFCLINEINDEX\(\((\d+(?:,\d+)+)\)\)\)",
                                   curve[1], re.I)
            if not segment:
                raise IFCInspectionError("subset audit supports only a single straight profile segment")
            indices = [int(v) for v in segment.group(1).split(",")]
            if any(i < 1 or i > len(points) for i in indices):
                raise IFCInspectionError("profile segment index is out of bounds")
            points = [points[i - 1] for i in indices]
            if (len(points) >= 5 and indices[-1] == indices[0] and
                    points[-1] == points[-2]):
                # Some published worked files repeat the closing index after
                # already duplicating the first coordinate. Do not pretend
                # this redundant zero edge is clean geometry.
                points.pop()
                geometry_warnings.append("redundant closing index makes a zero-length segment")
        if any(a == b for a, b in zip(points, points[1:])):
            raise IFCInspectionError("profile has a zero-length edge")
        area = _polygon(points)
        axis = _entity(entities, solid[1], "IFCAXIS2PLACEMENT3D")
        origin = _entity(entities, axis[0], "IFCCARTESIANPOINT")
        z = _number(_split(origin[0][1:-1])[2])
        storey_refs = set().union(*(children for parent, children in aggregates if parent == ref))
        storeys = []
        for storey_ref in storey_refs:
            storey = _entity(entities, storey_ref, "IFCBUILDINGSTOREY")
            storeys.append(_number(storey[-1]))
        if len(storeys) != len(set(storeys)) or any(v < z - 1e-8 or v > z + depth + 1e-8 for v in storeys):
            raise IFCInspectionError("invalid building storey elevations")
        psets = _property_sets(entities, ref)
        for props in psets.values():
            for name, value in props.items():
                if name.lower() == "grossflooraream2" and (not storeys or
                        abs(value - area * len(storeys)) > max(0.01, area * len(storeys) * .01)):
                    raise IFCInspectionError("serialized GFA disagrees with measured area and storeys")
        details.append({"name": _string(row[2]), "area_m2": area, "base_z_m": z,
                        "top_z_m": z + depth, "storey_count": len(storeys),
                        "storey_elevations_m": sorted(storeys), "psets": psets,
                        "geometry_warnings": geometry_warnings,
                        "placement_parent_is_site": placement_parent == site_placement and
                        site_placement != "$"})
    return {"project_count": len(projects), "site_count": len(sites),
            "building_count": len(buildings), "buildings": details,
            "site_psets": _property_sets(entities, sites[0]),
            "entity_count": len(entities), "relationships_ok": True,
            "placements_linked": site_placement != "$" and all(
                b["placement_parent_is_site"] for b in details),
            "scope": "Subset STEP relationship/footprint audit; independent IFC tessellation and engineering constraints remain unverified."}
