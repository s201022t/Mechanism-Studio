"""Thin wrapper over Open CASCADE (OCP). All lengths are millimetres.

Only this module and ``features`` import OCP, so the kernel can be replaced
without touching the design or verification logic.
"""
from __future__ import annotations

import math
from pathlib import Path

from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Builder
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon,
                                BRepBuilderAPI_MakeVertex,
                                BRepBuilderAPI_Transform)
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
from OCP.BRepGProp import BRepGProp
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
from OCP.collections import List_TopoDS_Shape
from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_ReturnStatus
from OCP.Interface import Interface_Static
from OCP.Message import Message, Message_Printer
from OCP.STEPControl import STEPControl_Reader, STEPControl_StepModelType, STEPControl_Writer
from OCP.StlAPI import StlAPI_Writer
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_IN, TopAbs_REVERSED, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Compound, TopoDS_Shape

# the STEP translator prints statistics for every file; they bury real output
Message.DefaultMessenger_s().RemovePrinters(Message_Printer.get_type_descriptor_s())

Vec = tuple[float, float, float]


class CadError(RuntimeError):
    """A kernel operation failed; never treat the result as usable geometry."""


def box(x0: float, y0: float, z0: float, x1: float, y1: float, z1: float) -> TopoDS_Shape:
    """Axis-aligned box from two opposite corners."""
    if not (x1 > x0 and y1 > y0 and z1 > z0):
        raise CadError(f"degenerate box {(x0, y0, z0)} - {(x1, y1, z1)}")
    return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()


def cylinder(base: Vec, axis: Vec, radius: float, height: float) -> TopoDS_Shape:
    if radius <= 0 or height <= 0:
        raise CadError(f"degenerate cylinder r={radius} h={height}")
    frame = gp_Ax2(gp_Pnt(*base), gp_Dir(*axis))
    return BRepPrimAPI_MakeCylinder(frame, radius, height).Shape()


def _boolean(op_class, a: TopoDS_Shape, b: TopoDS_Shape) -> TopoDS_Shape:
    op = op_class(a, b)
    if not op.IsDone():
        raise CadError(f"{op_class.__name__} failed")
    return op.Shape()


def compound(shapes: list[TopoDS_Shape]) -> TopoDS_Shape:
    builder = BRep_Builder()
    result = TopoDS_Compound()
    builder.MakeCompound(result)
    for shape in shapes:
        builder.Add(result, shape)
    return result


def fuse(shapes: list[TopoDS_Shape]) -> TopoDS_Shape:
    """Union of all shapes in one operation (much faster than pairwise unions)."""
    if not shapes:
        raise CadError("nothing to fuse")
    if len(shapes) == 1:
        return shapes[0]
    arguments, tools = List_TopoDS_Shape(), List_TopoDS_Shape()
    arguments.Append(shapes[0])
    for shape in shapes[1:]:
        tools.Append(shape)
    operation = BRepAlgoAPI_Fuse()
    operation.SetArguments(arguments)
    operation.SetTools(tools)
    operation.Build()
    if not operation.IsDone():
        raise CadError("union failed")
    return operation.Shape()


def cut(base: TopoDS_Shape, tools: list[TopoDS_Shape]) -> TopoDS_Shape:
    """Subtract all tools in one operation (tools may overlap each other)."""
    if not tools:
        return base
    arguments, subtract = List_TopoDS_Shape(), List_TopoDS_Shape()
    arguments.Append(base)
    for tool in tools:
        subtract.Append(tool)
    op = BRepAlgoAPI_Cut()
    op.SetArguments(arguments)
    op.SetTools(subtract)
    op.Build()
    if not op.IsDone():
        raise CadError("boolean cut failed")
    return op.Shape()


def common(a: TopoDS_Shape, b: TopoDS_Shape) -> TopoDS_Shape:
    return _boolean(BRepAlgoAPI_Common, a, b)


def translate(shape: TopoDS_Shape, offset: Vec) -> TopoDS_Shape:
    trsf = gp_Trsf()
    trsf.SetTranslation(gp_Vec(*offset))
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


def rotate(shape: TopoDS_Shape, origin: Vec, axis: Vec, degrees: float) -> TopoDS_Shape:
    trsf = gp_Trsf()
    trsf.SetRotation(gp_Ax1(gp_Pnt(*origin), gp_Dir(*axis)), math.radians(degrees))
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


def mirror_z(shape: TopoDS_Shape) -> TopoDS_Shape:
    trsf = gp_Trsf()
    trsf.SetMirror(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)))
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


def mirror_x(shape: TopoDS_Shape, x: float = 0.0) -> TopoDS_Shape:
    """Mirror across the YZ plane at ``x`` (the robot's left/right plane)."""
    trsf = gp_Trsf()
    trsf.SetMirror(gp_Ax2(gp_Pnt(x, 0, 0), gp_Dir(1, 0, 0)))
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


def solids(shape: TopoDS_Shape) -> list[TopoDS_Shape]:
    found = []
    explorer = TopExp_Explorer(shape, TopAbs_SOLID)
    while explorer.More():
        found.append(TopoDS.Solid(explorer.Current()))
        explorer.Next()
    return found


def faces(shape: TopoDS_Shape) -> list:
    found = []
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        found.append(TopoDS.Face(explorer.Current()))
        explorer.Next()
    return found


def volume(shape: TopoDS_Shape) -> float:
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    return props.Mass()


def center_of_volume(shape: TopoDS_Shape) -> Vec:
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props)
    point = props.CentreOfMass()
    return (point.X(), point.Y(), point.Z())


_BOXES: dict[int, tuple] = {}      # id -> (shape, box); holding the shape keeps the id its own


def bbox(shape: TopoDS_Shape) -> tuple[Vec, Vec]:
    # shapes are never changed in place here, so an exact box is computed once
    known = _BOXES.get(id(shape))
    if known is not None and known[0] is shape:
        return known[1]
    if len(_BOXES) > 4000:
        _BOXES.clear()
    box_ = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box_, False, False)
    if box_.IsVoid():
        raise CadError("shape has no extent")
    lo, hi = box_.CornerMin(), box_.CornerMax()
    result = (lo.X(), lo.Y(), lo.Z()), (hi.X(), hi.Y(), hi.Z())
    _BOXES[id(shape)] = (shape, result)
    return result


def size(shape: TopoDS_Shape) -> Vec:
    lo, hi = bbox(shape)
    return (hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2])


def is_valid(shape: TopoDS_Shape) -> bool:
    return BRepCheck_Analyzer(shape).IsValid()


_FACE_BOXES: dict[int, tuple] = {}


def _face_in_box(shape: TopoDS_Shape, lo: Vec, hi: Vec) -> bool:
    """Whether any face may pass through the open box. Errs towards True."""
    known = _FACE_BOXES.get(id(shape))
    if known is None or known[0] is not shape:
        if len(_FACE_BOXES) > 4000:
            _FACE_BOXES.clear()
        found = []
        for face in faces(shape):
            box_ = Bnd_Box()
            BRepBndLib.Add_s(face, box_, False)
            a, b = box_.CornerMin(), box_.CornerMax()
            found.append((a.X(), a.Y(), a.Z(), b.X(), b.Y(), b.Z()))
        known = _FACE_BOXES[id(shape)] = (shape, found)
    x0, y0, z0, x1, y1, z1 = lo[0] + 1e-6, lo[1] + 1e-6, lo[2] + 1e-6, hi[0] - 1e-6, hi[1] - 1e-6, hi[2] - 1e-6
    return any(f[3] > x0 and f[0] < x1 and f[4] > y0 and f[1] < y1 and f[5] > z0 and f[2] < z1 for f in known[1])


_CLASSIFIERS: dict[int, tuple] = {}      # id -> (shape, one classifier per solid)


def inside(shape: TopoDS_Shape, point: Vec) -> bool:
    """Whether the point lies strictly inside one of the solids of the shape.

    Loading a solid into a classifier costs far more than asking it about a point,
    so the classifiers are kept with the shape, like the bounding box.
    """
    known = _CLASSIFIERS.get(id(shape))
    if known is None or known[0] is not shape:
        if len(_CLASSIFIERS) > 500:
            _CLASSIFIERS.clear()
        known = _CLASSIFIERS[id(shape)] = (shape, [BRepClass3d_SolidClassifier(s) for s in solids(shape)])
    at = gp_Pnt(*point)
    for probe in known[1]:
        probe.Perform(at, 1e-7)
        if probe.State() == TopAbs_IN:
            return True
    return False


_ENVELOPES: dict[int, tuple] = {}       # id -> (shape, a simpler shape that contains all of it)


def enclose(shape: TopoDS_Shape, envelope: TopoDS_Shape) -> None:
    """Record that ``shape`` lies wholly inside ``envelope``, which has far fewer faces.

    A plate with pockets cut out of it lies inside the same plate without them:
    whatever stays clear of the plain plate is clear of the pocketed one.
    """
    if len(_ENVELOPES) > 400:
        _ENVELOPES.clear()
    _ENVELOPES[id(shape)] = (shape, envelope)


def interference_volume(a: TopoDS_Shape, b: TopoDS_Shape) -> float:
    """Volume shared by two solids; 0.0 when they only touch or are apart."""
    lo_a, hi_a = bbox(a)
    lo_b, hi_b = bbox(b)
    if any(hi_a[i] <= lo_b[i] or hi_b[i] <= lo_a[i] for i in range(3)):
        return 0.0
    # Exact shortcut: when no face of one shape enters the box of the other, that
    # box is wholly inside or wholly outside it, and one point decides which.
    for inner, outer, lo, hi in ((a, b, lo_a, hi_a), (b, a, lo_b, hi_b)):
        if not _face_in_box(outer, lo, hi):
            centre = tuple((lo[i] + hi[i]) / 2 for i in range(3))
            return volume(inner) if inside(outer, centre) else 0.0
    for whole, other in ((a, b), (b, a)):
        known = _ENVELOPES.get(id(whole))
        if known is not None and known[0] is whole and interference_volume(known[1], other) == 0.0:
            return 0.0
    shared = common(a, b)
    return sum(volume(s) for s in solids(shared))


def min_distance(a: TopoDS_Shape, b: TopoDS_Shape) -> float:
    probe = BRepExtrema_DistShapeShape(a, b)
    if not probe.IsDone():
        raise CadError("distance computation failed")
    return probe.Value()


def surface_distance(shape: TopoDS_Shape, point: Vec) -> float:
    """Distance from a point to the boundary of a shape (0 only on the surface)."""
    vertex = BRepBuilderAPI_MakeVertex(gp_Pnt(*point)).Vertex()
    return min_distance(vertex, compound(faces(shape)))


def read_step(path: str | Path) -> TopoDS_Shape:
    reader = STEPControl_Reader()
    if reader.ReadFile(str(path)) != IFSelect_ReturnStatus.IFSelect_RetDone:
        raise CadError(f"cannot read STEP file: {path}")
    reader.TransferRoots()
    shape = reader.OneShape()
    if shape.IsNull():
        raise CadError(f"STEP file has no geometry: {path}")
    return shape


def write_step(shape: TopoDS_Shape, path: str | Path) -> None:
    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.unit", "MM")
    writer.Transfer(shape, STEPControl_StepModelType.STEPControl_AsIs)
    if writer.Write(str(path)) != IFSelect_ReturnStatus.IFSelect_RetDone:
        raise CadError(f"cannot write STEP file: {path}")


def write_stl(shape: TopoDS_Shape, path: str | Path, tolerance: float = 0.05) -> None:
    BRepMesh_IncrementalMesh(shape, tolerance, False, 0.3, True)
    writer = StlAPI_Writer()
    writer.ASCIIMode = False
    if not writer.Write(shape, str(path)):
        raise CadError(f"cannot write STL file: {path}")


def mesh(shape: TopoDS_Shape, tolerance: float = 0.15) -> dict:
    """Triangulate for display only. Verification never reads this mesh."""
    BRepMesh_IncrementalMesh(shape, tolerance, False, 0.35, True)
    from OCP.BRep import BRep_Tool

    positions: list[float] = []
    indices: list[int] = []
    for face in faces(shape):
        location = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, location)
        if tri is None:
            continue
        trsf = location.Transformation()
        start = len(positions) // 3
        for i in range(1, tri.NbNodes() + 1):
            p = tri.Node(i).Transformed(trsf)
            positions.extend((round(p.X(), 3), round(p.Y(), 3), round(p.Z(), 3)))
        reverse = face.Orientation() == TopAbs_REVERSED
        for i in range(1, tri.NbTriangles() + 1):
            a, b, c = tri.Triangle(i).Get()
            if reverse:
                b, c = c, b
            indices.extend((start + a - 1, start + b - 1, start + c - 1))
    return {"positions": positions, "indices": indices}


def round_uprights(shape: TopoDS_Shape, radius: float) -> TopoDS_Shape:
    """``shape`` with its vertical straight edges rounded, or unchanged if OCCT cannot."""
    try:
        maker = BRepFilletAPI_MakeFillet(shape)
        explorer = TopExp_Explorer(shape, TopAbs_EDGE)
        seen, count = set(), 0
        while explorer.More():
            edge = TopoDS.Edge_s(explorer.Current())
            explorer.Next()
            (x0, y0, z0), (x1, y1, z1) = bbox(edge)
            key = (round(x0, 3), round(y0, 3), round(z0, 3))
            if x1 - x0 < 1e-3 and y1 - y0 < 1e-3 and z1 - z0 > 1e-3 and key not in seen:
                seen.add(key)
                maker.Add(radius, edge)
                count += 1
        if not count:
            return shape
        result = maker.Shape()
        return result if maker.IsDone() and is_valid(result) else shape
    except Exception:           # short edges make some radii impossible
        return shape


def prism_xy(points: list[tuple[float, float]], z0: float, z1: float) -> TopoDS_Shape:
    """Extrude a closed polygon given in the XY plane from z0 to z1."""
    if len(points) < 3 or z1 <= z0:
        raise CadError("degenerate prism")
    polygon = BRepBuilderAPI_MakePolygon()
    for x, y in points:
        polygon.Add(gp_Pnt(x, y, z0))
    polygon.Close()
    face = BRepBuilderAPI_MakeFace(polygon.Wire(), True)
    if not face.IsDone():
        raise CadError("profile is not a planar face")
    return BRepPrimAPI_MakePrism(face.Face(), gp_Vec(0, 0, z1 - z0)).Shape()


def prism_xz(points: list[tuple[float, float]], y0: float, y1: float) -> TopoDS_Shape:
    """Extrude a closed polygon given in the XZ plane from y0 to y1."""
    if len(points) < 3 or y1 <= y0:
        raise CadError("degenerate prism")
    polygon = BRepBuilderAPI_MakePolygon()
    for x, z in points:
        polygon.Add(gp_Pnt(x, y0, z))
    polygon.Close()
    face = BRepBuilderAPI_MakeFace(polygon.Wire(), True)
    if not face.IsDone():
        raise CadError("profile is not a planar face")
    return BRepPrimAPI_MakePrism(face.Face(), gp_Vec(0, y1 - y0, 0)).Shape()
