"""Ядро IFC-модели: проект, единицы измерения, контекст геометрии, Pset'ы.

Единицы модели — метры (IFC4, без префикса MILLI), поэтому вся геометрия
передаётся сюда уже в метрах.
"""
from __future__ import annotations

import ifcopenshell
import ifcopenshell.api
import trimesh

DEFAULT_MATERIAL = "galvanized"
DEFAULT_THICKNESS_MM = 0.7


def create_project(name: str = "PromVent BIM Model"):
    """Создаёт пустую модель IFC4 с проектом, зданием и этажом.

    Возвращает кортеж ``(model, body, storey)``: файл IFC, контекст
    геометрии ``Body`` и этаж, к которому привязываются элементы.
    """
    model = ifcopenshell.file(schema="IFC4")

    # 1. Проект
    project = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcProject", name=name)

    # 2. Единицы измерения — метры
    length_unit = ifcopenshell.api.run("unit.add_si_unit", model, unit_type="LENGTHUNIT")
    ifcopenshell.api.run("unit.assign_unit", model, units=[length_unit])

    # 3. Контекст геометрии (Model/Body)
    model3d = ifcopenshell.api.run("context.add_context", model, context_type="Model")
    body = ifcopenshell.api.run(
        "context.add_context",
        model,
        context_type="Model",
        context_identifier="Body",
        target_view="MODEL_VIEW",
        parent=model3d,
    )

    # 4. Пространственная структура (её требуют Revit и ArchiCAD)
    site = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcSite", name="Site")
    building = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuilding", name="Building")
    storey = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuildingStorey", name="Storey")

    ifcopenshell.api.run("aggregate.assign_object", model, products=[site], relating_object=project)
    ifcopenshell.api.run("aggregate.assign_object", model, products=[building], relating_object=site)
    ifcopenshell.api.run("aggregate.assign_object", model, products=[storey], relating_object=building)

    return model, body, storey


def assign_mesh_representation(model, body, product, mesh: trimesh.Trimesh) -> None:
    """Записывает треугольную сетку в продукт как ``IfcFacetedBrep``.

    Сетка должна быть замкнутой (watertight) с нормалями наружу — тогда
    ``IfcClosedShell`` и ``IfcFaceBound`` с ``orientation=True`` корректны,
    а модель открывается в Revit/ArchiCAD как сплошное тело.
    """
    if len(mesh.vertices) == 0 or len(mesh.faces) == 0:
        return

    points = [
        model.createIfcCartesianPoint((float(x), float(y), float(z)))
        for x, y, z in mesh.vertices
    ]
    faces = []
    for face_indices in mesh.faces:
        loop = model.createIfcPolyLoop([points[int(i)] for i in face_indices])
        bound = model.createIfcFaceBound(loop, True)
        faces.append(model.createIfcFace([bound]))

    shell = model.createIfcClosedShell(faces)
    brep = model.createIfcFacetedBrep(shell)
    shape_rep = model.createIfcShapeRepresentation(body, "Body", "Brep", [brep])
    ifcopenshell.api.run(
        "geometry.assign_representation", model, product=product, representation=shape_rep
    )


def add_ports(model, element, positions, flow_direction: str = "SOURCE") -> None:
    """Добавляет MEP-порты к элементу (зарезервировано под будущие задачи).

    ``positions`` — список координат портов. Размещение портов пока не
    задаётся: API ifcopenshell не позволяет назначить матрицу напрямую,
    поэтому порты создаются в локальном начале координат элемента.
    """
    for index in range(len(positions)):
        port = ifcopenshell.api.run(
            "system.add_port", model, element=element, port_name=f"Port_{index + 1}"
        )
        port.FlowDirection = flow_direction


def _main_length(params: dict) -> float:
    """Основная длина детали из ключей палитры (L / L1 / L2 / length)."""
    for key in ("length", "L", "L1", "L2"):
        if key in params:
            return float(params[key])
    return 0.0


def _article_number(element_type: str, params: dict) -> str:
    """Артикул вида ``PV-ELBOW_EXACT-D315-R_OC315`` по ключам палитры."""
    parts = [f"PV-{element_type.upper()}"]
    if "diameter" in params:
        parts.append(f"D{float(params['diameter']):g}")
    if "A" in params and "B" in params:
        parts.append(f"{float(params['A']):g}x{float(params['B']):g}")
    if "length" in params:
        parts.append(f"L{float(params['length']):g}")
    return "-".join(parts)


def add_psets(model, element, element_type: str, params: dict) -> None:
    """Добавляет ``Pset_DuctSegmentCommon``, ``Pset_PromVent_Product`` и ``Pset_PromVent_Params``.

    ``element_type`` — идентификатор типа из палитры калькулятора
    (``cylinder``, ``elbow_exact``, ``tee_rect`` и т.д.). В ``Pset_PromVent_Params``
    попадают все переданные ключи палитры в мм/градусах.
    """
    # Общие данные по ГОСТ/IFC
    pset_common = ifcopenshell.api.run(
        "pset.add_pset", model, product=element, name="Pset_DuctSegmentCommon"
    )
    ifcopenshell.api.run(
        "pset.edit_pset",
        model,
        pset=pset_common,
        properties={
            "NominalDiameter": float(params.get("diameter", params.get("A", 0.0))),
            "Length": _main_length(params),
        },
    )

    # Фирменные данные
    pset_pv = ifcopenshell.api.run(
        "pset.add_pset", model, product=element, name="Pset_PromVent_Product"
    )
    ifcopenshell.api.run(
        "pset.edit_pset",
        model,
        pset=pset_pv,
        properties={
            "Manufacturer": "ООО «ПромВентиляция»",
            "ArticleNumber": _article_number(element_type, params),
            "ElementType": element_type,
            "Material": DEFAULT_MATERIAL,
            "Thickness": DEFAULT_THICKNESS_MM,
            "Website": "promvent.ru",
            "GOST": "ГОСТ 14918-2020",
        },
    )

    # Все параметры палитры (мм / градусы) — для проверки и обмена с калькулятором
    if params:
        pset_params = ifcopenshell.api.run(
            "pset.add_pset", model, product=element, name="Pset_PromVent_Params"
        )
        ifcopenshell.api.run(
            "pset.edit_pset",
            model,
            pset=pset_params,
            properties={key: float(value) for key, value in params.items()},
        )
