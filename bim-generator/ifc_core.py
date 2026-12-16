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


def add_psets(model, element, element_type: str, params: dict) -> None:
    """Добавляет ``Pset_DuctSegmentCommon`` и фирменный ``Pset_PromVent_Product``."""
    # Общие данные по ГОСТ/IFC
    pset_common = ifcopenshell.api.run(
        "pset.add_pset", model, product=element, name="Pset_DuctSegmentCommon"
    )
    ifcopenshell.api.run(
        "pset.edit_pset",
        model,
        pset=pset_common,
        properties={
            "NominalDiameter": params.get("diameter", 0),
            "Length": params.get("length", 0),
        },
    )

    # Фирменные данные
    pset_pv = ifcopenshell.api.run(
        "pset.add_pset", model, product=element, name="Pset_PromVent_Product"
    )
    size = params.get("diameter", params.get("width", 0))
    article = f"PV-{element_type.upper()}-{size}x{params.get('length', 0)}"
    ifcopenshell.api.run(
        "pset.edit_pset",
        model,
        pset=pset_pv,
        properties={
            "Manufacturer": "ООО «ПромВентиляция»",
            "ArticleNumber": article,
            "Material": params.get("material", DEFAULT_MATERIAL),
            "Thickness": params.get("thickness", DEFAULT_THICKNESS_MM),
            "Website": "promvent.ru",
            "GOST": "ГОСТ 14918-2020",
        },
    )
