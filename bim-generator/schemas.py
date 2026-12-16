"""Pydantic-схемы запросов к API генератора BIM.

Допустимые диапазоны параметров (мм) проверяются до запуска генерации,
чтобы FastAPI возвращал 422 с понятным текстом вместо ошибки геометрии.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, field_validator

# Типы деталей; "elbow"/"tee" — устаревшие алиасы, оставлены для совместимости.
ElementType = Literal[
    "round-duct", "rect-duct", "reducer", "round-elbow", "rect-elbow",
    "round-tee", "rect-tee", "adapter", "plug",
    "elbow", "tee",
]

# Типы, у которых проверяются круглые/прямоугольные размеры
ROUND_TYPES = ("round-duct", "round-elbow", "round-tee")
RECT_TYPES = ("rect-duct", "rect-elbow", "rect-tee", "adapter")

# Допустимые диапазоны (мм)
THICKNESS_RANGE = (0.4, 2.0)
DIAMETER_RANGE = (50, 2000)
WIDTH_RANGE = (50, 2000)
HEIGHT_RANGE = (50, 2000)
LENGTH_RANGE = (100, 6000)


def _check_range(value, bounds: tuple[float, float], name: str):
    """Проверяет, что значение попадает в диапазон; ``None`` пропускается."""
    if value is None:
        return value
    low, high = bounds
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return value


class GenerateRequest(BaseModel):
    """Запрос на генерацию детали: тип и параметры в миллиметрах."""

    type: ElementType
    params: dict

    @field_validator("params")
    @classmethod
    def validate_params(cls, v: dict, info) -> dict:
        """Проверяет толщину и габариты в зависимости от типа детали."""
        req_type = info.data.get("type")

        _check_range(v.get("thickness"), THICKNESS_RANGE, "thickness")

        if req_type in ROUND_TYPES:
            _check_range(v.get("diameter"), DIAMETER_RANGE, "diameter")
            _check_range(v.get("length"), LENGTH_RANGE, "length")
        elif req_type in RECT_TYPES:
            _check_range(v.get("width"), WIDTH_RANGE, "width")
            _check_range(v.get("height"), HEIGHT_RANGE, "height")
            _check_range(v.get("length"), LENGTH_RANGE, "length")
        return v
