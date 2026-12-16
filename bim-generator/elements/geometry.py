"""Общие геометрические утилиты для генераторов BIM-элементов.

Все размеры на входе — в миллиметрах, внутри и на выходе — в метрах
(единицы измерения IFC4 и glTF).

Модуль даёт три группы примитивов:

* сечения (``circle_section``, ``rect_section``);
* протяжка кольцевого сечения вдоль траектории (``sweep_shell``,
  ``conical_shell``) — так строятся воздуховоды, отводы и переходы;
* булевы операции над замкнутыми телами (``union``, ``difference``) на
  движке ``manifold`` — так строятся тройники, заглушки и адаптеры.
"""
from __future__ import annotations

from typing import Callable, Iterable

import numpy as np
import trimesh

# Толщина стенки по умолчанию (мм). В палитре калькулятора толщина не задаётся,
# поэтому геометрия BIM строится стенкой 0.7 мм (как было в генераторе).
DEFAULT_WALL_MM = 0.7
# Сегментов аппроксимации окружности (круглые сечения, врезки).
CIRCLE_SEGMENTS = 32
# Сегментов разбиения дуги отвода (на 90°).
BEND_SEGMENTS = 24
# Зазор, на который режущий инструмент выходит за торец детали при вычитании.
CUT_EPS = 0.001
# Движок булевых операций (пакет manifold3d объявляется в requirements.txt).
BOOLEAN_ENGINE = "manifold"

# Локальный базис сечения: e1 — поперёк, e2 — «второй» поперечный вектор.
Frame = tuple[np.ndarray, np.ndarray, np.ndarray]
# Функция траектории: параметр t из [0, 1] -> (точка, e1, e2).
PathFn = Callable[[float], Frame]


# ---------------------------------------------------------------------------
# Размеры и параметры запроса
# ---------------------------------------------------------------------------
def mm_to_m(value: float) -> float:
    """Переводит миллиметры в метры."""
    return float(value) / 1000.0


def param_mm(params: dict, key: str, default: float) -> float:
    """Возвращает положительный числовой параметр (мм) либо ``default``."""
    try:
        value = float(params.get(key))
    except (TypeError, ValueError):
        return float(default)
    return value if value > 0.0 else float(default)


def param_mm_optional(params: dict, key: str, default: float) -> float:
    """Числовой параметр (мм/°), где 0 — допустимое значение.

    В отличие от ``param_mm`` нулевое значение не подменяется значением по
    умолчанию: припуск ``P`` и смещение ``l1`` в палитре могут быть нулевыми.
    """
    try:
        value = float(params.get(key))
    except (TypeError, ValueError):
        return float(default)
    return value if value >= 0.0 else float(default)


def wall_thickness(diameter_mm: float, thickness_mm: float) -> float:
    """Толщина стенки (м) с ограничением, чтобы сечение не выродилось."""
    return min(mm_to_m(thickness_mm), mm_to_m(diameter_mm) * 0.45)


# ---------------------------------------------------------------------------
# Плоские сечения
# ---------------------------------------------------------------------------
def circle_section(radius: float, segments: int = CIRCLE_SEGMENTS) -> np.ndarray:
    """Круглое сечение: массив (N, 2) координат по осям e1/e2 базиса."""
    angles = np.linspace(0.0, 2.0 * np.pi, segments, endpoint=False)
    return np.column_stack([np.cos(angles), np.sin(angles)]) * radius


def rect_section(width: float, height: float) -> np.ndarray:
    """Прямоугольное сечение (углы против часовой стрелки): массив (4, 2)."""
    half_w, half_h = width / 2.0, height / 2.0
    return np.array(
        [
            [half_w, half_h],
            [half_w, -half_h],
            [-half_w, -half_h],
            [-half_w, half_h],
        ],
        dtype=float,
    )


def resample_closed(section: np.ndarray, segments: int = CIRCLE_SEGMENTS) -> np.ndarray:
    """Пересэмплирует замкнутый контур в ``segments`` точек равномерно по периметру.

    Нужен для перехода «круг ↔ прямоугольник»: у круга и прямоугольника
    разное число точек, а протяжка требует одинаковое.
    """
    points = np.asarray(section, dtype=float)
    if len(points) == 0:
        return points
    closed = np.vstack([points, points[:1]])
    edge_lengths = np.linalg.norm(np.diff(closed, axis=0), axis=1)
    total = float(edge_lengths.sum())
    if total <= 0.0:
        return np.repeat(points[:1], segments, axis=0)
    cumulative = np.concatenate([[0.0], np.cumsum(edge_lengths)])
    targets = np.linspace(0.0, total, segments, endpoint=False)
    result = np.empty((segments, 2), dtype=float)
    for index, target in enumerate(targets):
        edge = int(np.searchsorted(cumulative, target, side="right") - 1)
        edge = min(max(edge, 0), len(edge_lengths) - 1)
        length = edge_lengths[edge]
        local = (target - cumulative[edge]) / length if length > 0.0 else 0.0
        result[index] = closed[edge] + (closed[edge + 1] - closed[edge]) * local
    return result


def rect_section_resampled(
    width: float, height: float, segments: int = CIRCLE_SEGMENTS
) -> np.ndarray:
    """Прямоугольное сечение, пересэмплированное в ``segments`` точек.

    Обход начинается с середины правой стороны (ось e1, как у ``circle_section``)
    и идёт против часовой стрелки — тогда при протяжке круг и прямоугольник
    соединяются без «закрутки».
    """
    half_w, half_h = width / 2.0, height / 2.0
    contour = np.array(
        [
            [half_w, 0.0],
            [half_w, half_h],
            [-half_w, half_h],
            [-half_w, -half_h],
            [half_w, -half_h],
        ],
        dtype=float,
    )
    return resample_closed(contour, segments)


# ---------------------------------------------------------------------------
# Траектории протяжки
# ---------------------------------------------------------------------------
def straight_path(length: float) -> PathFn:
    """Прямая траектория вдоль оси X: от 0 до ``length``."""
    e1 = np.array([0.0, 1.0, 0.0])
    e2 = np.array([0.0, 0.0, 1.0])

    def path(t: float) -> Frame:
        return np.array([t * length, 0.0, 0.0]), e1, e2

    return path


def line_path(start: np.ndarray, end: np.ndarray) -> PathFn:
    """Прямая траектория между точками ``start`` и ``end`` (для утки со смещением).

    Ось лежит в плоскости XZ, поэтому поперечный базис остаётся прежним:
    e1 — по оси Y, e2 — перпендикуляр к оси в плоскости XZ.
    """
    start = np.asarray(start, dtype=float)
    end = np.asarray(end, dtype=float)
    direction = end - start
    length = float(np.linalg.norm(direction))
    if length <= 0.0:
        direction = np.array([0.0, 0.0, 1.0])
        length = 1.0
    unit = direction / length
    e1 = np.array([0.0, 1.0, 0.0])
    e2 = np.cross(unit, e1)
    norm = float(np.linalg.norm(e2))
    e2 = e2 / norm if norm > 0.0 else np.array([0.0, 0.0, 1.0])

    def path(t: float) -> Frame:
        return start + unit * (t * length), e1, e2

    return path


def arc_path(radius: float, angle: float) -> PathFn:
    """Дуга отвода в плоскости XZ: старт на оси X, поворот на ``angle`` к Z.

    Осевая линия лежит на окружности радиуса ``radius`` с центром в точке
    (0, 0, radius); e2 всегда направлен по касательной к дуге, e1 — по оси Y,
    поэтому сечение не «закручивается» по траектории.
    """
    e1 = np.array([0.0, 1.0, 0.0])

    def path(t: float) -> Frame:
        theta = t * angle
        origin = np.array([radius * np.sin(theta), 0.0, radius * (1.0 - np.cos(theta))])
        e2 = np.array([-np.sin(theta), 0.0, np.cos(theta)])
        return origin, e1, e2

    return path


def section_ring(section: np.ndarray, origin: np.ndarray, e1: np.ndarray, e2: np.ndarray) -> np.ndarray:
    """Размещает плоское сечение (N, 2) в 3D по локальному базису (N, 3)."""
    return origin + section[:, 0:1] * e1 + section[:, 1:2] * e2


def circle_ring(radius: float, z: float, segments: int = CIRCLE_SEGMENTS) -> np.ndarray:
    """Кольцо окружности радиуса ``radius`` в плоскости XY на высоте ``z`` (N, 3)."""
    angles = np.linspace(0.0, 2.0 * np.pi, segments, endpoint=False)
    return np.column_stack(
        [
            np.cos(angles) * radius,
            np.sin(angles) * radius,
            np.full(segments, float(z)),
        ]
    )


# ---------------------------------------------------------------------------
# Оболочки
# ---------------------------------------------------------------------------
def build_shell(outer_rings: np.ndarray, inner_rings: np.ndarray) -> trimesh.Trimesh:
    """Собирает замкнутую стенку между наружными и внутренними кольцами.

    ``outer_rings`` и ``inner_rings`` имеют форму (steps, segments, 3).
    Наружная и внутренняя поверхности соединяются торцами, поэтому на выходе
    получается watertight-оболочка постоянной толщины.
    """
    steps, segments, _ = outer_rings.shape
    vertices = np.vstack([outer_rings.reshape(-1, 3), inner_rings.reshape(-1, 3)])
    inner_offset = steps * segments

    def outer_id(step: int, seg: int) -> int:
        return step * segments + seg % segments

    def inner_id(step: int, seg: int) -> int:
        return inner_offset + step * segments + seg % segments

    faces: list[list[int]] = []
    for step in range(steps - 1):
        for seg in range(segments):
            # Наружная поверхность
            faces.append([
                outer_id(step, seg),
                outer_id(step, seg + 1),
                outer_id(step + 1, seg + 1),
                outer_id(step + 1, seg),
            ])
            # Внутренняя поверхность (обратное направление обхода)
            faces.append([
                inner_id(step, seg),
                inner_id(step + 1, seg),
                inner_id(step + 1, seg + 1),
                inner_id(step, seg + 1),
            ])

    # Торцы: кольца между наружным и внутренним контурами
    for seg in range(segments):
        faces.append([
            outer_id(0, seg),
            inner_id(0, seg),
            inner_id(0, seg + 1),
            outer_id(0, seg + 1),
        ])
        faces.append([
            outer_id(steps - 1, seg),
            outer_id(steps - 1, seg + 1),
            inner_id(steps - 1, seg + 1),
            inner_id(steps - 1, seg),
        ])

    mesh = trimesh.Trimesh(vertices=vertices, faces=np.asarray(faces), process=True)
    return finalize(mesh)


def sweep_shell(
    outer_section: np.ndarray,
    inner_section: np.ndarray,
    path: PathFn,
    steps: int,
) -> trimesh.Trimesh:
    """Протягивает кольцевое сечение (наружное минус внутреннее) по траектории."""
    steps = max(int(steps), 2)
    outer_rings: list[np.ndarray] = []
    inner_rings: list[np.ndarray] = []
    for step in range(steps):
        origin, e1, e2 = path(step / (steps - 1))
        outer_rings.append(section_ring(outer_section, origin, e1, e2))
        inner_rings.append(section_ring(inner_section, origin, e1, e2))
    return build_shell(np.asarray(outer_rings), np.asarray(inner_rings))


def conical_shell(
    outer_start: np.ndarray,
    outer_end: np.ndarray,
    inner_start: np.ndarray,
    inner_end: np.ndarray,
    length: float,
) -> trimesh.Trimesh:
    """Оболочка перехода: сечения на входе (x=0) и выходе (x=length) разные."""
    e1 = np.array([0.0, 1.0, 0.0])
    e2 = np.array([0.0, 0.0, 1.0])
    start_origin = np.array([0.0, 0.0, 0.0])
    end_origin = np.array([length, 0.0, 0.0])
    outer_rings = np.asarray([
        section_ring(outer_start, start_origin, e1, e2),
        section_ring(outer_end, end_origin, e1, e2),
    ])
    inner_rings = np.asarray([
        section_ring(inner_start, start_origin, e1, e2),
        section_ring(inner_end, end_origin, e1, e2),
    ])
    return build_shell(outer_rings, inner_rings)


# ---------------------------------------------------------------------------
# Примитивы и булевы операции
# ---------------------------------------------------------------------------
def finalize(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """Склеивает вершины, убирает вырожденные грани и выставляет нормали наружу."""
    mesh.merge_vertices()
    mesh.update_faces(mesh.unique_faces())
    mesh.update_faces(mesh.nondegenerate_faces())
    mesh.remove_unreferenced_vertices()
    trimesh.repair.fix_normals(mesh)
    if not mesh.is_watertight:
        trimesh.repair.fill_holes(mesh)
        trimesh.repair.fix_normals(mesh)
    return mesh


def cylinder(
    radius: float,
    length: float,
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    axis: str = "x",
) -> trimesh.Trimesh:
    """Замкнутый цилиндр вдоль оси ``axis`` с центром в ``center``."""
    mesh = trimesh.creation.cylinder(radius=radius, height=length, sections=CIRCLE_SEGMENTS)
    if axis == "x":
        mesh.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2.0, [0.0, 1.0, 0.0]))
    elif axis == "y":
        mesh.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2.0, [1.0, 0.0, 0.0]))
    mesh.apply_translation(np.asarray(center, dtype=float))
    return finalize(mesh)


def box(
    size_x: float,
    size_y: float,
    size_z: float,
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> trimesh.Trimesh:
    """Замкнутый параллелепипед с размерами по осям X/Y/Z."""
    mesh = trimesh.creation.box(extents=[size_x, size_y, size_z])
    mesh.apply_translation(np.asarray(center, dtype=float))
    return finalize(mesh)


def union(meshes: Iterable[trimesh.Trimesh]) -> trimesh.Trimesh:
    """Объединение замкнутых тел."""
    parts = [finalize(part) for part in meshes]
    if len(parts) == 1:
        return parts[0]
    return finalize(trimesh.boolean.union(parts, engine=BOOLEAN_ENGINE))


def difference(base: trimesh.Trimesh, tool: trimesh.Trimesh) -> trimesh.Trimesh:
    """Вычитание тела ``tool`` из тела ``base``."""
    return finalize(trimesh.boolean.difference([finalize(base), finalize(tool)], engine=BOOLEAN_ENGINE))

