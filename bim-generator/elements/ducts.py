"""Генераторы прямых участков воздуховодов (круглых и прямоугольных).

Геометрия: замкнутая оболочка постоянной толщины, протянутая вдоль оси X
от 0 до ``length``. Сечение — кольцо (круг/прямоугольник с вычетом
внутреннего контура), поэтому модель получается watertight и корректно
отображается в Revit/ArchiCAD.
"""
from __future__ import annotations

import ifcopenshell.api
import trimesh

from ifc_core import assign_mesh_representation

from .geometry import (
    circle_section,
    mm_to_m,
    param_mm,
    rect_section,
    straight_path,
    sweep_shell,
    wall_thickness,
)

# Значения по умолчанию (мм) — совпадают с формой на странице bim.html.
DEFAULT_DIAMETER_MM = 315.0
DEFAULT_WIDTH_MM = 400.0
DEFAULT_HEIGHT_MM = 200.0
DEFAULT_LENGTH_MM = 1500.0
DEFAULT_THICKNESS_MM = 0.7


def _new_duct(model, body, storey, name: str, mesh: trimesh.Trimesh):
    """Создаёт IfcDuctSegment, привязывает его к этажу и задаёт геометрию."""
    duct_type = ifcopenshell.api.run(
        "root.create_entity", model, ifc_class="IfcDuctSegmentType", name=name
    )
    duct = ifcopenshell.api.run(
        "root.create_entity", model, ifc_class="IfcDuctSegment", name=name
    )
    ifcopenshell.api.run("type.assign_type", model, related_objects=[duct], relating_type=duct_type)
    ifcopenshell.api.run("spatial.assign_container", model, products=[duct], relating_structure=storey)
    assign_mesh_representation(model, body, duct, mesh)
    return duct


def generate_round_duct(model, body, storey, params):
    """Круглый воздуховод: кольцевая стенка вдоль оси X."""
    diameter = param_mm(params, "diameter", DEFAULT_DIAMETER_MM)
    length = param_mm(params, "length", DEFAULT_LENGTH_MM)
    wall = wall_thickness(diameter, param_mm(params, "thickness", DEFAULT_THICKNESS_MM))
    radius = mm_to_m(diameter) / 2.0

    mesh = sweep_shell(
        circle_section(radius),
        circle_section(radius - wall),
        straight_path(mm_to_m(length)),
        steps=2,
    )
    return _new_duct(model, body, storey, "Round Duct", mesh)


def generate_rect_duct(model, body, storey, params):
    """Прямоугольный воздуховод: коробчатая стенка вдоль оси X.

    Ширина сечения — по оси Y, высота — по оси Z, длина — по оси X.
    """
    width = param_mm(params, "width", DEFAULT_WIDTH_MM)
    height = param_mm(params, "height", DEFAULT_HEIGHT_MM)
    length = param_mm(params, "length", DEFAULT_LENGTH_MM)
    wall = wall_thickness(min(width, height), param_mm(params, "thickness", DEFAULT_THICKNESS_MM))

    w, h = mm_to_m(width), mm_to_m(height)
    mesh = sweep_shell(
        rect_section(w, h),
        rect_section(w - 2.0 * wall, h - 2.0 * wall),
        straight_path(mm_to_m(length)),
        steps=2,
    )
    return _new_duct(model, body, storey, "Rect Duct", mesh)
