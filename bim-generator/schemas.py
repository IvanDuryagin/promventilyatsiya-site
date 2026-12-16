"""Схемы запросов BIM-генератора.

Типы деталей и ключи параметров полностью совпадают с палитрой калькулятора
заказа (``elementsData`` в ``server.js``, ``CARD_UI``/``extraDimDef`` в
``order.js``). В запросе размеры задаются в миллиметрах и углах (градусы),
внутри генератора переводятся в метры.

Ключи палитры:

* ``diameter`` — D, ``length`` — L (основные поля карточки);
* ``A``, ``B`` — стороны прямоугольного сечения / перехода;
* ``R_oc`` — радиус гиба отвода, ``alpha`` — угол гиба (1…180°);
* ``D2`` — конечный диаметр круглого перехода;
* ``d``, ``d2`` — диаметры ответвлений (круглые тройник/крестовина);
* ``a``, ``b``, ``c``, ``d`` — стороны ответвлений (прямоугольные тройник/крестовина);
* ``L1``, ``L2`` — длины ответвлений, ``L`` — длина ствола прямоугольной крестовины;
* ``l1`` — смещение утки / высота конуса зонта, ``h1`` — высота конуса зонта;
* ``P`` — припуск заглушки / утки.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, model_validator

ElementType = Literal[
    "cylinder",
    "rect",
    "elbow_exact",
    "elbow_rect",
    "adapter_rect",
    "adapter_round",
    "tee",
    "tee_rect",
    "cross",
    "cross_rect",
    "duck",
    "cap",
    "hood",
]

ELEMENT_TYPES: tuple[str, ...] = (
    "cylinder",
    "rect",
    "elbow_exact",
    "elbow_rect",
    "adapter_rect",
    "adapter_round",
    "tee",
    "tee_rect",
    "cross",
    "cross_rect",
    "duck",
    "cap",
    "hood",
)

# Диапазоны допустимых значений (мм / градусы) по ключам палитры.
PARAM_RANGES: dict[str, tuple[float, float]] = {
    "diameter": (50.0, 2000.0),
    "length": (100.0, 6000.0),
    "A": (50.0, 2000.0),
    "B": (50.0, 2000.0),
    "a": (50.0, 2000.0),
    "b": (50.0, 2000.0),
    "c": (50.0, 2000.0),
    "d": (50.0, 2000.0),
    "D2": (50.0, 2000.0),
    "d2": (50.0, 2000.0),
    "R_oc": (50.0, 6000.0),
    "alpha": (1.0, 180.0),
    "L": (50.0, 6000.0),
    "L1": (50.0, 6000.0),
    "L2": (50.0, 6000.0),
    "P": (0.0, 500.0),
    "d1": (50.0, 4000.0),
    "l1": (0.0, 6000.0),
    "h1": (0.0, 3000.0),
}

# Ключи параметров, которые показывает карточка свойств order.js для каждого типа.
TYPE_KEYS: dict[str, tuple[str, ...]] = {
    "cylinder": ("diameter", "length"),
    "rect": ("length", "A", "B"),
    "elbow_exact": ("diameter", "length", "R_oc", "alpha"),
    "elbow_rect": ("length", "A", "B", "R_oc", "alpha"),
    "adapter_rect": ("diameter", "length", "A", "B"),
    "adapter_round": ("diameter", "length", "D2"),
    "tee": ("diameter", "length", "d", "L1"),
    "tee_rect": ("A", "B", "a", "b", "L1", "L2"),
    "cross": ("diameter", "length", "d", "d2", "L1", "L2"),
    "cross_rect": ("A", "B", "a", "b", "c", "d", "L", "L1", "L2"),
    "duck": ("diameter", "length", "l1", "P"),
    "cap": ("diameter", "P"),
    "hood": ("diameter", "length", "d1", "l1", "h1"),
}

# Обязательные параметры (как в required у ELEMENT_INPUTS и в проверках
# calculatePosition/collectExtraParams в order.js).
REQUIRED_KEYS: dict[str, tuple[str, ...]] = {
    "cylinder": ("diameter", "length"),
    "rect": ("length", "A", "B"),
    "elbow_exact": ("diameter",),
    "elbow_rect": ("A", "B"),
    "adapter_rect": ("diameter", "length"),
    "adapter_round": ("diameter", "length"),
    "tee": ("diameter", "length"),
    "tee_rect": ("A", "B", "L1", "L2"),
    "cross": ("diameter", "length"),
    "cross_rect": ("A", "B", "L", "L1", "L2"),
    "duck": ("diameter", "length"),
    "cap": ("diameter",),
    "hood": ("diameter", "length"),
}


def _to_number(key: str, value) -> float:
    """Приводит значение параметра к числу, отклоняя bool и мусор."""
    if isinstance(value, bool):
        raise ValueError(f"Параметр '{key}' должен быть числом")
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value.strip().replace(",", "."))
        except ValueError as exc:
            raise ValueError(f"Параметр '{key}' должен быть числом, получено '{value}'") from exc
    else:
        raise ValueError(f"Параметр '{key}' должен быть числом")
    return number


class GenerateRequest(BaseModel):
    """Запрос на генерацию детали: тип из палитры + параметры в мм."""

    type: ElementType
    params: dict = {}

    @model_validator(mode="after")
    def validate_params(self) -> "GenerateRequest":
        raw = self.params if isinstance(self.params, dict) else {}

        # Поддерживаем и плоские ключи палитры, и вложенный extra_params.
        merged: dict = {key: value for key, value in raw.items() if key != "extra_params"}
        extra = raw.get("extra_params")
        if isinstance(extra, dict):
            for key, value in extra.items():
                merged.setdefault(key, value)

        allowed_keys = TYPE_KEYS[self.type]
        clean: dict[str, float] = {}
        for key, value in merged.items():
            if value is None or (isinstance(value, str) and not value.strip()):
                continue
            if key not in allowed_keys:
                if key in PARAM_RANGES:
                    raise ValueError(
                        f"Параметр '{key}' не используется для типа '{self.type}'. "
                        f"Допустимые ключи: {', '.join(allowed_keys)}"
                    )
                raise ValueError(
                    f"Неизвестный параметр '{key}'. BIM использует ключи палитры: "
                    f"{', '.join(allowed_keys)}"
                )
            number = _to_number(key, value)
            low, high = PARAM_RANGES[key]
            if not (low <= number <= high):
                raise ValueError(
                    f"Параметр '{key}' должен быть в диапазоне {low:g}–{high:g}, получено {number:g}"
                )
            clean[key] = number

        for key in REQUIRED_KEYS[self.type]:
            if clean.get(key, 0.0) <= 0.0:
                raise ValueError(f"Для типа '{self.type}' обязателен параметр '{key}'")

        self.params = clean
        return self
