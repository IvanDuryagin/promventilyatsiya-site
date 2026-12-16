"""Генераторы фасонных частей по типам палитры калькулятора.

* ``elbow_exact`` — отвод круглый: D, R_oc (радиус гиба), alpha (угол);
* ``elbow_rect`` — отвод прямоугольный: A, B, R_oc, alpha;
* ``adapter_rect`` — переход с круглого на прямоугольный: D, L, A, B;
* ``adapter_round`` — переход круглый: D, L, D2;
* ``tee`` — тройник круглый: D, L, d, L1;
* ``tee_rect`` — тройник прямоугольный: A, B, a, b, L1, L2;
* ``cross`` — крестовина круглая: D, L, d, d2, L1, L2;
* ``cross_rect`` — крестовина прямоугольная: A, B, a, b, c, d, L, L1, L2;
* ``duck`` — утка круглая: D, L, l1 (смещение), P;
* ``cap`` — заглушка круглая: D, P (глубина стакана);
* ``hood`` — зонт вытяжной: D, L, d1, l1/h1 (конус).

Отводы, переходы и утка строятся протяжкой кольцевого сечения (без булевых
операций), тройники, крестовины, заглушка и зонт — объединением/вычитанием
замкнутых тел на движке ``manifold`` и сборкой колец.
"""
from __future__ import annotations

import ifcopenshell.api
import numpy as np
import trimesh

from ifc_core import assign_mesh_representation

from .geometry import (
    BEND_SEGMENTS,
    CUT_EPS,
    DEFAULT_WALL_MM,
    arc_path,
    box,
    build_shell,
    circle_ring,
    circle_section,
    conical_shell,
    cylinder,
    difference,
    line_path,
    mm_to_m,
    param_mm,
    param_mm_optional,
    rect_section,
    rect_section_resampled,
    sweep_shell,
    union,
    wall_thickness,
)

# Значения по умолчанию (мм) — совпадают с дефолтами панели на bim.html.
DEFAULT_DIAMETER_MM = 315.0
DEFAULT_SIDE_A_MM = 400.0
DEFAULT_SIDE_B_MM = 200.0
DEFAULT_LENGTH_MM = 1500.0
DEFAULT_TEE_STEM_MM = 1000.0
DEFAULT_BRANCH_MM = 500.0
DEFAULT_BEND_ANGLE_DEG = 90.0
# Глубина стакана заглушки, если припуск P не задан (мм).
DEFAULT_CAP_DEPTH_MM = 50.0


def _new_fitting(model, body, storey, name: str, mesh: trimesh.Trimesh):
    """Создаёт фасонную часть (``IfcDuctFitting``) с геометрией."""
    fit_type = ifcopenshell.api.run(
        "root.create_entity", model, ifc_class="IfcDuctFittingType", name=name
    )
    fit = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcDuctFitting", name=name)
    ifcopenshell.api.run("type.assign_type", model, related_objects=[fit], relating_type=fit_type)
    ifcopenshell.api.run("spatial.assign_container", model, products=[fit], relating_structure=storey)
    assign_mesh_representation(model, body, fit, mesh)
    return fit


def _bend_steps(angle: float) -> int:
    """Число шагов разбиения дуги отвода (на 90° — ``BEND_SEGMENTS``)."""
    return max(int(round(BEND_SEGMENTS * angle / (np.pi / 2.0))) + 1, 2)


def _bend_angle(params: dict) -> float:
    """Угол гиба в радианах (ограничен 180°, как в палитре)."""
    alpha_deg = param_mm(params, "alpha", DEFAULT_BEND_ANGLE_DEG)
    if alpha_deg > 180.0:
        alpha_deg = DEFAULT_BEND_ANGLE_DEG
    return float(np.deg2rad(alpha_deg))


# ---------------------------------------------------------------------------
# Отводы
# ---------------------------------------------------------------------------
def generate_elbow_exact(model, body, storey, params):
    """``elbow_exact`` — отвод круглый: D, R_oc (по умолчанию D), alpha (90°).

    Осевая длина ``L = π · R_oc · alpha / 180°`` — расчётная величина.
    """
    diameter = param_mm(params, "diameter", DEFAULT_DIAMETER_MM)
    wall = wall_thickness(diameter, DEFAULT_WALL_MM)
    radius = mm_to_m(diameter) / 2.0
    bend_radius_mm = param_mm(params, "R_oc", diameter)
    angle = _bend_angle(params)
    bend_radius = max(mm_to_m(bend_radius_mm), radius * 1.1 + wall)

    mesh = sweep_shell(
        circle_section(radius),
        circle_section(radius - wall),
        arc_path(bend_radius, angle),
        steps=_bend_steps(angle),
    )
    return _new_fitting(model, body, storey, "Round Elbow", mesh)


def generate_elbow_rect(model, body, storey, params):
    """``elbow_rect`` — отвод прямоугольный: A, B, R_oc (по умолчанию A), alpha.

    В плоскости изгиба лежит сторона ``A``: по ней по умолчанию считается радиус
    гиба (R_oc = A) и длина осевой линии L = π·R_oc·alpha/180°, как в
    калькуляторе. Сторона ``B`` — высота сечения по оси Y.
    """
    side_a = param_mm(params, "A", DEFAULT_SIDE_A_MM)
    side_b = param_mm(params, "B", DEFAULT_SIDE_B_MM)
    wall = wall_thickness(min(side_a, side_b), DEFAULT_WALL_MM)
    # rect_section(ширина, высота): ширина — по оси Y, высота — в плоскости гиба.
    out_of_plane, in_plane = mm_to_m(side_b), mm_to_m(side_a)
    bend_radius_mm = param_mm(params, "R_oc", side_a)
    angle = _bend_angle(params)
    bend_radius = max(mm_to_m(bend_radius_mm), in_plane / 2.0 * 1.1 + wall)

    mesh = sweep_shell(
        rect_section(out_of_plane, in_plane),
        rect_section(out_of_plane - 2.0 * wall, in_plane - 2.0 * wall),
        arc_path(bend_radius, angle),
        steps=_bend_steps(angle),
    )
    return _new_fitting(model, body, storey, "Rect Elbow", mesh)


# ---------------------------------------------------------------------------
# Переходы
# ---------------------------------------------------------------------------
def generate_adapter_round(model, body, storey, params):
    """``adapter_round`` — переход круглый: D (вход), D2 (выход), L.

    Если ``D2`` не задан — строится прямая труба диаметром ``D``.
    """
    d1 = param_mm(params, "diameter", DEFAULT_DIAMETER_MM)
    d2 = param_mm(params, "D2", d1)
    length = mm_to_m(param_mm(params, "length", DEFAULT_LENGTH_MM))
    wall = wall_thickness(min(d1, d2), DEFAULT_WALL_MM)

    mesh = conical_shell(
        circle_section(mm_to_m(d1) / 2.0),
        circle_section(mm_to_m(d2) / 2.0),
        circle_section(mm_to_m(d1) / 2.0 - wall),
        circle_section(mm_to_m(d2) / 2.0 - wall),
        length,
    )
    return _new_fitting(model, body, storey, "Round Reducer", mesh)


def generate_adapter_rect(model, body, storey, params):
    """``adapter_rect`` — переход с круглого (D) на прямоугольный (A × B).

    Круглый торец — при x=0, прямоугольный — при x=L. Если ``A``/``B`` не
    заданы, прямоугольный торец получается квадратом D × D. Прямоугольное
    сечение пересэмплируется под число точек круга, чтобы протяжка была
    корректной.
    """
    diameter = param_mm(params, "diameter", DEFAULT_DIAMETER_MM)
    length = mm_to_m(param_mm(params, "length", DEFAULT_LENGTH_MM))
    side_a = param_mm(params, "A", diameter)
    side_b = param_mm(params, "B", diameter)
    wall = wall_thickness(min(diameter, side_a, side_b), DEFAULT_WALL_MM)

    outer_start = circle_section(mm_to_m(diameter) / 2.0)
    outer_end = rect_section_resampled(mm_to_m(side_a), mm_to_m(side_b))
    inner_start = circle_section(mm_to_m(diameter) / 2.0 - wall)
    inner_end = rect_section_resampled(
        mm_to_m(side_a) - 2.0 * wall, mm_to_m(side_b) - 2.0 * wall
    )
    mesh = conical_shell(outer_start, outer_end, inner_start, inner_end, length)
    return _new_fitting(model, body, storey, "Rect-Round Adapter", mesh)


# ---------------------------------------------------------------------------
# Тройники
# ---------------------------------------------------------------------------
def generate_tee(model, body, storey, params):
    """``tee`` — тройник круглый: D, L (магистраль), d (ответвление), L1.

    Магистраль — вдоль оси X (центрирована), ответвление — вверх по оси Z.
    Если ``d`` не задан, ответвление равно диаметру магистрали; если не
    задана ``L1`` — длине магистрали.
    """
    diameter = param_mm(params, "diameter", DEFAULT_DIAMETER_MM)
    stem_mm = param_mm(params, "length", DEFAULT_TEE_STEM_MM)
    branch_d = param_mm(params, "d", diameter)
    branch_mm = param_mm(params, "L1", stem_mm)
    wall = wall_thickness(min(diameter, branch_d), DEFAULT_WALL_MM)

    radius = mm_to_m(diameter) / 2.0
    branch_radius = mm_to_m(branch_d) / 2.0
    stem = mm_to_m(stem_mm)
    branch = mm_to_m(branch_mm)

    outer = union([
        cylinder(radius, stem, axis="x"),
        cylinder(branch_radius, branch, center=(0.0, 0.0, branch / 2.0), axis="z"),
    ])
    inner = union([
        cylinder(radius - wall, stem + 2.0 * CUT_EPS, axis="x"),
        cylinder(
            branch_radius - wall,
            branch + CUT_EPS,
            center=(0.0, 0.0, (branch + CUT_EPS) / 2.0),
            axis="z",
        ),
    ])
    return _new_fitting(model, body, storey, "Round Tee", difference(outer, inner))


def generate_tee_rect(model, body, storey, params):
    """``tee_rect`` — тройник прямоугольный: A, B (магистраль), a, b (ответвление), L1, L2.

    Магистраль — вдоль оси X с сечением ``A`` (ось Y) × ``B`` (ось Z),
    ответвление — вверх по оси Z с сечением ``a`` (ось Y) × ``b`` (ось X).
    Если ``a``/``b`` не заданы, ответвление равно сечению магистрали.
    """
    side_a = param_mm(params, "A", DEFAULT_SIDE_A_MM)
    side_b = param_mm(params, "B", DEFAULT_SIDE_B_MM)
    branch_a = param_mm(params, "a", side_a)
    branch_b = param_mm(params, "b", side_b)
    stem_mm = param_mm(params, "L1", DEFAULT_TEE_STEM_MM)
    branch_mm = param_mm(params, "L2", stem_mm)
    wall = wall_thickness(min(side_a, side_b, branch_a, branch_b), DEFAULT_WALL_MM)

    w, h = mm_to_m(side_a), mm_to_m(side_b)
    ba, bb = mm_to_m(branch_a), mm_to_m(branch_b)
    stem = mm_to_m(stem_mm)
    branch = mm_to_m(branch_mm)

    outer = union([
        box(stem, w, h),
        box(bb, ba, branch, center=(0.0, 0.0, branch / 2.0)),
    ])
    inner = union([
        box(stem + 2.0 * CUT_EPS, w - 2.0 * wall, h - 2.0 * wall),
        box(
            bb - 2.0 * wall,
            ba - 2.0 * wall,
            branch + CUT_EPS,
            center=(0.0, 0.0, (branch + CUT_EPS) / 2.0),
        ),
    ])
    return _new_fitting(model, body, storey, "Rect Tee", difference(outer, inner))


# ---------------------------------------------------------------------------
# Крестовины
# ---------------------------------------------------------------------------
def generate_cross(model, body, storey, params):
    """``cross`` — крестовина круглая: D, L (ствол), d/d2 и L1/L2 (патрубки).

    Ствол — вдоль оси X, патрубки — вверх (+Z, d/L1) и вниз (−Z, d2/L2).
    По умолчанию патрубки равны стволу по диаметру и длине.
    """
    diameter = param_mm(params, "diameter", DEFAULT_DIAMETER_MM)
    stem_mm = param_mm(params, "length", DEFAULT_TEE_STEM_MM)
    branch1_d = param_mm(params, "d", diameter)
    branch2_d = param_mm(params, "d2", branch1_d)
    branch1_mm = param_mm(params, "L1", stem_mm)
    branch2_mm = param_mm(params, "L2", branch1_mm)
    wall = wall_thickness(min(diameter, branch1_d, branch2_d), DEFAULT_WALL_MM)

    radius = mm_to_m(diameter) / 2.0
    r1 = mm_to_m(branch1_d) / 2.0
    r2 = mm_to_m(branch2_d) / 2.0
    stem = mm_to_m(stem_mm)
    b1 = mm_to_m(branch1_mm)
    b2 = mm_to_m(branch2_mm)

    outer = union([
        cylinder(radius, stem, axis="x"),
        cylinder(r1, b1, center=(0.0, 0.0, b1 / 2.0), axis="z"),
        cylinder(r2, b2, center=(0.0, 0.0, -b2 / 2.0), axis="z"),
    ])
    inner = union([
        cylinder(radius - wall, stem + 2.0 * CUT_EPS, axis="x"),
        cylinder(r1 - wall, b1 + CUT_EPS, center=(0.0, 0.0, (b1 + CUT_EPS) / 2.0), axis="z"),
        cylinder(r2 - wall, b2 + CUT_EPS, center=(0.0, 0.0, -(b2 + CUT_EPS) / 2.0), axis="z"),
    ])
    return _new_fitting(model, body, storey, "Round Cross", difference(outer, inner))


def generate_cross_rect(model, body, storey, params):
    """``cross_rect`` — крестовина прямоугольная.

    Параметры: ``A``, ``B`` — сечение ствола, ``L`` — длина ствола (ось X);
    ``a``/``b`` + ``L1`` — верхний патрубок (+Z), ``c``/``d`` + ``L2`` — нижний (−Z).
    Стороны ``c``/``d`` по умолчанию равны ``a``/``b``.
    """
    side_a = param_mm(params, "A", DEFAULT_SIDE_A_MM)
    side_b = param_mm(params, "B", DEFAULT_SIDE_B_MM)
    branch_a = param_mm(params, "a", side_a)
    branch_b = param_mm(params, "b", side_b)
    side_c = param_mm(params, "c", branch_a)
    side_d = param_mm(params, "d", branch_b)
    stem_mm = param_mm(params, "L", DEFAULT_TEE_STEM_MM)
    branch1_mm = param_mm(params, "L1", DEFAULT_BRANCH_MM)
    branch2_mm = param_mm(params, "L2", branch1_mm)
    wall = wall_thickness(
        min(side_a, side_b, branch_a, branch_b, side_c, side_d), DEFAULT_WALL_MM
    )

    w, h = mm_to_m(side_a), mm_to_m(side_b)
    ba, bb = mm_to_m(branch_a), mm_to_m(branch_b)
    bc, bd = mm_to_m(side_c), mm_to_m(side_d)
    stem = mm_to_m(stem_mm)
    b1 = mm_to_m(branch1_mm)
    b2 = mm_to_m(branch2_mm)

    outer = union([
        box(stem, w, h),
        box(bb, ba, b1, center=(0.0, 0.0, b1 / 2.0)),
        box(bd, bc, b2, center=(0.0, 0.0, -b2 / 2.0)),
    ])
    inner = union([
        box(stem + 2.0 * CUT_EPS, w - 2.0 * wall, h - 2.0 * wall),
        box(bb - 2.0 * wall, ba - 2.0 * wall, b1 + CUT_EPS,
            center=(0.0, 0.0, (b1 + CUT_EPS) / 2.0)),
        box(bd - 2.0 * wall, bc - 2.0 * wall, b2 + CUT_EPS,
            center=(0.0, 0.0, -(b2 + CUT_EPS) / 2.0)),
    ])
    return _new_fitting(model, body, storey, "Rect Cross", difference(outer, inner))


# ---------------------------------------------------------------------------
# Утка
# ---------------------------------------------------------------------------
def generate_duck(model, body, storey, params):
    """``duck`` — утка круглая: D, L (длина по горизонтали), l1 (смещение), P.

    Ось идёт по диагонали от (0, 0, 0) до (L, 0, l1): осевая длина совпадает
    с формулой калькулятора ``√(L² + l1²)``. При ``l1 = 0`` получается прямая
    труба. Припуск ``P`` на геометрию не влияет (учитывается только в
    площади заказа).
    """
    diameter = param_mm(params, "diameter", DEFAULT_DIAMETER_MM)
    length_mm = param_mm(params, "length", DEFAULT_LENGTH_MM)
    offset_mm = param_mm_optional(params, "l1", 0.0)
    wall = wall_thickness(diameter, DEFAULT_WALL_MM)
    radius = mm_to_m(diameter) / 2.0

    start = np.array([0.0, 0.0, 0.0])
    end = np.array([mm_to_m(length_mm), 0.0, mm_to_m(offset_mm)])
    if float(np.linalg.norm(end - start)) <= 0.0:
        end = np.array([mm_to_m(length_mm), 0.0, 0.0])
    mesh = sweep_shell(
        circle_section(radius),
        circle_section(radius - wall),
        line_path(start, end),
        steps=2,
    )
    return _new_fitting(model, body, storey, "Duck", mesh)


# ---------------------------------------------------------------------------
# Заглушка
# ---------------------------------------------------------------------------
def generate_cap(model, body, storey, params):
    """``cap`` — заглушка круглая: D, P (припуск = глубина стакана).

    Стакан с донышком толщиной в стенку, открытый торец — при x = depth.
    Если ``P`` не задан или равен нулю, глубина берётся ``DEFAULT_CAP_DEPTH_MM``.
    """
    diameter = param_mm(params, "diameter", DEFAULT_DIAMETER_MM)
    depth_mm = param_mm_optional(params, "P", 0.0)
    if depth_mm <= 0.0:
        depth_mm = DEFAULT_CAP_DEPTH_MM
    wall = wall_thickness(diameter, DEFAULT_WALL_MM)
    radius = mm_to_m(diameter) / 2.0
    depth = mm_to_m(depth_mm)

    outer = cylinder(radius, depth, center=(depth / 2.0, 0.0, 0.0), axis="x")
    inner = cylinder(
        radius - wall,
        depth + CUT_EPS,
        center=(wall + (depth + CUT_EPS) / 2.0, 0.0, 0.0),
        axis="x",
    )
    return _new_fitting(model, body, storey, "Plug", difference(outer, inner))


# ---------------------------------------------------------------------------
# Зонт вытяжной
# ---------------------------------------------------------------------------
def generate_hood(model, body, storey, params):
    """``hood`` — зонт вытяжной: D, L (патрубок), d1 (диаметр зонта), l1/h1 (конус).

    Геометрия — единая watertight-оболочка: цилиндрический патрубок по оси Z
    высотой ``L`` и конический раструб высотой ``h1`` (из ``h1`` или ``l1``)
    от диаметра ``D`` к ``d1``. Если задан только ``h1`` — ``d1 = 2·D``;
    если задан только ``d1`` — ``h1 = |d1 − D| / 2`` (конус 45°).
    """
    diameter = param_mm(params, "diameter", DEFAULT_DIAMETER_MM)
    length_mm = param_mm(params, "length", DEFAULT_LENGTH_MM)
    cone_d_mm = param_mm_optional(params, "d1", 0.0)
    cone_h_mm = param_mm_optional(params, "h1", 0.0)
    if cone_h_mm <= 0.0:
        cone_h_mm = param_mm_optional(params, "l1", 0.0)
    if cone_h_mm > 0.0 and cone_d_mm <= 0.0:
        cone_d_mm = 2.0 * diameter
    if cone_d_mm > 0.0 and cone_h_mm <= 0.0:
        cone_h_mm = max(abs(cone_d_mm - diameter) / 2.0, diameter * 0.25)

    min_size = min(diameter, cone_d_mm) if cone_d_mm > 0.0 else diameter
    wall = wall_thickness(min_size, DEFAULT_WALL_MM)
    pipe_radius = mm_to_m(diameter) / 2.0
    pipe_top = mm_to_m(length_mm)

    outer_rings = [circle_ring(pipe_radius, 0.0), circle_ring(pipe_radius, pipe_top)]
    inner_rings = [
        circle_ring(pipe_radius - wall, 0.0),
        circle_ring(pipe_radius - wall, pipe_top),
    ]
    if cone_d_mm > 0.0 and cone_h_mm > 0.0:
        cone_radius = mm_to_m(cone_d_mm) / 2.0
        cone_top = pipe_top + mm_to_m(cone_h_mm)
        outer_rings.append(circle_ring(cone_radius, cone_top))
        inner_rings.append(circle_ring(max(cone_radius - wall, cone_radius * 0.1), cone_top))

    mesh = build_shell(np.asarray(outer_rings), np.asarray(inner_rings))
    return _new_fitting(model, body, storey, "Exhaust Hood", mesh)
