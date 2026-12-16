"""Генераторы фасонных частей: отводы, тройники, переходы, адаптеры, заглушки.

Отводы и переходы строятся протяжкой кольцевого сечения (без булевых
операций), тройники, адаптеры и заглушки — объединением/вычитанием
замкнутых тел на движке ``manifold``.
"""
from __future__ import annotations

import ifcopenshell.api
import numpy as np
import trimesh

from ifc_core import assign_mesh_representation

from .geometry import (
    BEND_SEGMENTS,
    CUT_EPS,
    arc_path,
    box,
    circle_section,
    conical_shell,
    cylinder,
    difference,
    mm_to_m,
    param_mm,
    rect_section,
    sweep_shell,
    union,
    wall_thickness,
)

# Значения по умолчанию (мм) — совпадают с формой на странице bim.html.
DEFAULT_DIAMETER_MM = 315.0
DEFAULT_WIDTH_MM = 400.0
DEFAULT_HEIGHT_MM = 200.0
DEFAULT_THICKNESS_MM = 0.7
# Радиус изгиба по осевой линии отвода (передаётся в поле «Длина»).
DEFAULT_BEND_RADIUS_MM = 500.0
DEFAULT_BEND_ANGLE_DEG = 90.0
# Длина магистрали тройника; ответвление по умолчанию — половина магистрали.
DEFAULT_TEE_LENGTH_MM = 600.0
DEFAULT_REDUCER_LENGTH_MM = 300.0
DEFAULT_ADAPTER_LENGTH_MM = 300.0
DEFAULT_PLUG_LENGTH_MM = 100.0
DEFAULT_COLLAR_LENGTH_MM = 15.0
# Коэффициент сужения по умолчанию для перехода (второй конец).
DEFAULT_REDUCER_RATIO = 0.7


def _new_fitting(model, body, storey, ifc_class: str, name: str, mesh: trimesh.Trimesh):
    """Создаёт фасонную часть (``IfcDuctFitting`` и т.п.) с геометрией."""
    fit_type = ifcopenshell.api.run(
        "root.create_entity", model, ifc_class=f"Ifc{ifc_class}Type", name=name
    )
    fit = ifcopenshell.api.run("root.create_entity", model, ifc_class=f"Ifc{ifc_class}", name=name)
    ifcopenshell.api.run("type.assign_type", model, related_objects=[fit], relating_type=fit_type)
    ifcopenshell.api.run("spatial.assign_container", model, products=[fit], relating_structure=storey)
    assign_mesh_representation(model, body, fit, mesh)
    return fit


# ---------------------------------------------------------------------------
# Отвод
# ---------------------------------------------------------------------------
def _elbow_mesh(params: dict, is_rect: bool) -> trimesh.Trimesh:
    """Отвод: кольцевое сечение, протянутое по дуге в плоскости XZ.

    Внутренний радиус дуги всегда остаётся положительным, поэтому стенка
    не самопересекается даже при малом радиусе изгиба.
    """
    thickness = param_mm(params, "thickness", DEFAULT_THICKNESS_MM)
    angle = np.deg2rad(param_mm(params, "angle", DEFAULT_BEND_ANGLE_DEG))
    bend_radius = mm_to_m(param_mm(params, "length", DEFAULT_BEND_RADIUS_MM))

    if is_rect:
        width = param_mm(params, "width", DEFAULT_WIDTH_MM)
        height = param_mm(params, "height", DEFAULT_HEIGHT_MM)
        wall = wall_thickness(min(width, height), thickness)
        w, h = mm_to_m(width), mm_to_m(height)
        # В плоскости изгиба лежит высота сечения
        bend_radius = max(bend_radius, h / 2.0 * 1.1 + wall)
        outer = rect_section(w, h)
        inner = rect_section(w - 2.0 * wall, h - 2.0 * wall)
    else:
        diameter = param_mm(params, "diameter", DEFAULT_DIAMETER_MM)
        wall = wall_thickness(diameter, thickness)
        radius = mm_to_m(diameter) / 2.0
        bend_radius = max(bend_radius, radius * 1.1 + wall)
        outer = circle_section(radius)
        inner = circle_section(radius - wall)

    steps = int(round(BEND_SEGMENTS * angle / (np.pi / 2.0))) + 1
    return sweep_shell(outer, inner, arc_path(bend_radius, angle), steps=steps)


def generate_elbow(model, body, storey, params, is_rect=False):
    """Круглый или прямоугольный отвод."""
    name = "Rect Elbow" if is_rect else "Round Elbow"
    return _new_fitting(model, body, storey, "DuctFitting", name, _elbow_mesh(params, is_rect))


# ---------------------------------------------------------------------------
# Тройник
# ---------------------------------------------------------------------------
def _tee_mesh(params: dict, is_rect: bool) -> trimesh.Trimesh:
    """Тройник: магистраль по оси X и ответвление вверх (ось Z).

    Магистраль центрирована в начале координат, ответвление идёт от её оси
    до ``branch_length`` (по умолчанию половина длины магистрали).
    Внутренняя полость длиннее наружного контура на ``CUT_EPS`` — так
    получаются чистые торцевые отверстия.
    """
    thickness = param_mm(params, "thickness", DEFAULT_THICKNESS_MM)
    length_mm = param_mm(params, "length", DEFAULT_TEE_LENGTH_MM)
    length = mm_to_m(length_mm)
    branch_length = mm_to_m(param_mm(params, "branch_length", length_mm / 2.0))

    if is_rect:
        width = param_mm(params, "width", DEFAULT_WIDTH_MM)
        height = param_mm(params, "height", DEFAULT_HEIGHT_MM)
        wall = wall_thickness(min(width, height), thickness)
        w, h = mm_to_m(width), mm_to_m(height)

        outer = union([
            box(length, w, h),
            box(h, w, branch_length, center=(0.0, 0.0, branch_length / 2.0)),
        ])
        inner = union([
            box(length + 2.0 * CUT_EPS, w - 2.0 * wall, h - 2.0 * wall),
            box(h - 2.0 * wall, w - 2.0 * wall, branch_length + 2.0 * CUT_EPS,
                center=(0.0, 0.0, branch_length / 2.0)),
        ])
    else:
        diameter = param_mm(params, "diameter", DEFAULT_DIAMETER_MM)
        wall = wall_thickness(diameter, thickness)
        radius = mm_to_m(diameter) / 2.0

        outer = union([
            cylinder(radius, length, axis="x"),
            cylinder(radius, branch_length, center=(0.0, 0.0, branch_length / 2.0), axis="z"),
        ])
        inner = union([
            cylinder(radius - wall, length + 2.0 * CUT_EPS, axis="x"),
            cylinder(radius - wall, branch_length + CUT_EPS,
                     center=(0.0, 0.0, (branch_length + CUT_EPS) / 2.0), axis="z"),
        ])

    return difference(outer, inner)


def generate_tee(model, body, storey, params, is_rect=False):
    """Круглый или прямоугольный тройник."""
    name = "Rect Tee" if is_rect else "Round Tee"
    return _new_fitting(model, body, storey, "DuctFitting", name, _tee_mesh(params, is_rect))


# ---------------------------------------------------------------------------
# Переход
# ---------------------------------------------------------------------------
def _reducer_mesh(params: dict) -> trimesh.Trimesh:
    """Переход: коническая (или пирамидальная) оболочка с разными торцами.

    ``diameter`` (``width``/``height``) — входной торец (x=0),
    ``diameter2`` (``width2``/``height2``) — выходной торец (x=length).
    Если второй размер не задан, он берётся как 70 % от первого.
    """
    thickness = param_mm(params, "thickness", DEFAULT_THICKNESS_MM)
    length = mm_to_m(param_mm(params, "length", DEFAULT_REDUCER_LENGTH_MM))

    if params.get("width") is not None or params.get("height") is not None:
        w1 = param_mm(params, "width", DEFAULT_WIDTH_MM)
        h1 = param_mm(params, "height", DEFAULT_HEIGHT_MM)
        w2 = param_mm(params, "width2", w1 * DEFAULT_REDUCER_RATIO)
        h2 = param_mm(params, "height2", h1 * DEFAULT_REDUCER_RATIO)
        wall = wall_thickness(min(w1, h1, w2, h2), thickness)
        outer_start = rect_section(mm_to_m(w1), mm_to_m(h1))
        outer_end = rect_section(mm_to_m(w2), mm_to_m(h2))
        inner_start = rect_section(mm_to_m(w1) - 2.0 * wall, mm_to_m(h1) - 2.0 * wall)
        inner_end = rect_section(mm_to_m(w2) - 2.0 * wall, mm_to_m(h2) - 2.0 * wall)
    else:
        d1 = param_mm(params, "diameter", DEFAULT_DIAMETER_MM)
        d2 = param_mm(params, "diameter2", d1 * DEFAULT_REDUCER_RATIO)
        wall = wall_thickness(min(d1, d2), thickness)
        outer_start = circle_section(mm_to_m(d1) / 2.0)
        outer_end = circle_section(mm_to_m(d2) / 2.0)
        inner_start = circle_section(mm_to_m(d1) / 2.0 - wall)
        inner_end = circle_section(mm_to_m(d2) / 2.0 - wall)

    return conical_shell(outer_start, outer_end, inner_start, inner_end, length)


def generate_reducer(model, body, storey, params):
    """Круглый или прямоугольный переход."""
    return _new_fitting(model, body, storey, "DuctFitting", "Reducer", _reducer_mesh(params))


# ---------------------------------------------------------------------------
# Адаптер (участок с круглой врезкой) и заглушка
# ---------------------------------------------------------------------------
def _adapter_mesh(params: dict) -> trimesh.Trimesh:
    """Адаптер: прямоугольный участок с круглым патрубком (врезкой) сверху.

    Патрубок выходит из верхней грани (z = +height/2), его ось совпадает
    с серединой участка. Диаметр патрубка — ``diameter`` (по умолчанию
    0,8 от меньшей стороны сечения), длина — ``branch_length`` (по
    умолчанию равна высоте сечения).
    """
    thickness = param_mm(params, "thickness", DEFAULT_THICKNESS_MM)
    width = param_mm(params, "width", DEFAULT_WIDTH_MM)
    height = param_mm(params, "height", DEFAULT_HEIGHT_MM)
    length = param_mm(params, "length", DEFAULT_ADAPTER_LENGTH_MM)
    w, h, l = mm_to_m(width), mm_to_m(height), mm_to_m(length)

    branch_diameter = min(mm_to_m(param_mm(params, "diameter", min(width, height) * 0.8)), min(w, h) * 0.95)
    branch_radius = branch_diameter / 2.0
    branch_length = mm_to_m(param_mm(params, "branch_length", height))
    # Стенка должна быть тоньше и короба, и патрубка
    wall = min(wall_thickness(min(width, height), thickness), branch_radius * 0.45, w * 0.45, h * 0.45)
    top = h / 2.0

    outer = union([
        box(l, w, h),
        cylinder(branch_radius, branch_length + wall,
                 center=(0.0, 0.0, top + (branch_length - wall) / 2.0), axis="z"),
    ])
    inner = union([
        box(l + 2.0 * CUT_EPS, w - 2.0 * wall, h - 2.0 * wall),
        cylinder(branch_radius - wall, top + branch_length + CUT_EPS,
                 center=(0.0, 0.0, (top + branch_length + CUT_EPS) / 2.0), axis="z"),
    ])
    return difference(outer, inner)


def generate_adapter(model, body, storey, params):
    """Адаптер — прямоугольный участок с круглой врезкой."""
    return _new_fitting(model, body, storey, "DuctFitting", "Adapter", _adapter_mesh(params))


def _plug_mesh(params: dict) -> trimesh.Trimesh:
    """Круглая заглушка: стакан с донышком толщиной в стенку.

    С открытого торца выполнен обжимной поясок радиусом ``R + толщина``
    длиной ``collar_length`` (по умолчанию 15 мм, но не более половины
    длины заглушки); ``collar_length = 0`` отключает поясок.
    """
    thickness = param_mm(params, "thickness", DEFAULT_THICKNESS_MM)
    diameter = param_mm(params, "diameter", DEFAULT_DIAMETER_MM)
    length_mm = param_mm(params, "length", DEFAULT_PLUG_LENGTH_MM)
    wall = wall_thickness(diameter, thickness)
    radius = mm_to_m(diameter) / 2.0
    length = mm_to_m(length_mm)
    collar_length = min(
        mm_to_m(param_mm(params, "collar_length", min(DEFAULT_COLLAR_LENGTH_MM, length_mm / 2.0))),
        length,
    )

    outer_parts = [cylinder(radius, length, center=(length / 2.0, 0.0, 0.0), axis="x")]
    if collar_length > 0.0:
        outer_parts.append(cylinder(radius + wall, collar_length,
                                    center=(collar_length / 2.0, 0.0, 0.0), axis="x"))
    inner = cylinder(radius - wall, length + CUT_EPS,
                     center=(wall + (length + CUT_EPS) / 2.0, 0.0, 0.0), axis="x")
    return difference(union(outer_parts), inner)


def generate_plug(model, body, storey, params):
    """Заглушка (круглая)."""
    return _new_fitting(model, body, storey, "DuctFitting", "Plug", _plug_mesh(params))


