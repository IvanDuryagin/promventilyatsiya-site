"""FastAPI-микросервис генерации BIM-деталей (IFC4 + glTF-превью).

Эндпоинты:
* ``POST /generate`` — IFC-файл детали;
* ``POST /generate-glb`` — GLB-превью для ``<model-viewer>``;
* ``GET /health`` — проверка живости сервиса.

Все размеры в запросе — в миллиметрах, в модель записываются метры.
"""
from __future__ import annotations

import os
import tempfile
import traceback
import uuid
from typing import Callable

import ifcopenshell.geom
import numpy as np
import trimesh
from fastapi import FastAPI, HTTPException, Response

import ifc_core
from elements import ducts, fittings
from schemas import GenerateRequest

app = FastAPI(title="BIM Generator API")

# Фирменный синий цвет превью «ПромВентиляция» (RGBA)
PREVIEW_COLOR_RGBA = [37, 99, 235, 255]

# Карта: тип детали -> (генератор, дополнительные аргументы генератора)
ELEMENT_BUILDERS: dict[str, tuple[Callable[..., object], dict]] = {
    "round-duct": (ducts.generate_round_duct, {}),
    "rect-duct": (ducts.generate_rect_duct, {}),
    "round-elbow": (fittings.generate_elbow, {"is_rect": False}),
    "rect-elbow": (fittings.generate_elbow, {"is_rect": True}),
    "round-tee": (fittings.generate_tee, {"is_rect": False}),
    "rect-tee": (fittings.generate_tee, {"is_rect": True}),
    "reducer": (fittings.generate_reducer, {}),
    "adapter": (fittings.generate_adapter, {}),
    "plug": (fittings.generate_plug, {}),
}

# Устаревшие имена типов, которые ещё может прислать фронтенд
LEGACY_TYPE_ALIASES = {"elbow": "round-elbow", "tee": "round-tee"}


def build_model(req: GenerateRequest):
    """Строит IFC-модель: проект + элемент + наборы свойств."""
    model, body, storey = ifc_core.create_project()
    actual_type = LEGACY_TYPE_ALIASES.get(req.type, req.type)

    builder = ELEMENT_BUILDERS.get(actual_type)
    if builder is None:
        raise HTTPException(status_code=400, detail="Этот тип пока не реализован")
    generate, extra_kwargs = builder

    element = generate(model, body, storey, req.params, **extra_kwargs)
    ifc_core.add_psets(model, element, actual_type, req.params)
    return model, element


def _ifc_bytes(model) -> bytes:
    """Сохраняет модель IFC во временный файл и возвращает её содержимое."""
    temp_path = os.path.join(tempfile.gettempdir(), f"{uuid.uuid4().hex}.ifc")
    try:
        model.write(temp_path)
        with open(temp_path, "rb") as file:
            return file.read()
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


def _shape_to_mesh(element) -> trimesh.Trimesh:
    """Переводит геометрию IFC-элемента в треугольную сетку trimesh."""
    settings = ifcopenshell.geom.settings()
    settings.set(settings.USE_WORLD_COORDS, True)
    shape = ifcopenshell.geom.create_shape(settings, element)

    verts = np.array(shape.geometry.verts, dtype=np.float64).reshape(-1, 3)
    faces = np.array(shape.geometry.faces, dtype=np.int32).reshape(-1, 3)
    if len(verts) == 0 or len(faces) == 0:
        raise ValueError("Геометрия пуста! Нечего отдавать в браузер.")

    mesh = trimesh.Trimesh(vertices=verts, faces=faces, process=True)
    # Склеиваем вершины и разворачиваем нормали наружу — превью выглядит гладко
    mesh.merge_vertices()
    trimesh.repair.fix_normals(mesh)
    return mesh


@app.post("/generate")
async def generate_ifc(req: GenerateRequest):
    """Возвращает IFC-файл детали, описанной в запросе."""
    print(f"--> Получен запрос на IFC: {req.type}")
    try:
        model, _element = build_model(req)
        ifc_bytes = _ifc_bytes(model)
        return Response(
            content=ifc_bytes,
            media_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="PV-{req.type}.ifc"'},
        )
    except HTTPException:
        raise
    except Exception as exc:
        print(f"!!! ОШИБКА IFC: {exc}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/generate-glb")
async def generate_glb(req: GenerateRequest):
    """Возвращает GLB-превью детали для просмотра в браузере."""
    print(f"--> Получен запрос на GLB (превью): {req.type}")
    try:
        _model, element = build_model(req)
        mesh = _shape_to_mesh(element)
        print(f"--> Геометрия: вершин {len(mesh.vertices)}, граней {len(mesh.faces)}")

        mesh.visual.face_colors = PREVIEW_COLOR_RGBA
        glb_bytes = mesh.export(file_type="glb")
        print(f"<-- GLB создан, размер: {len(glb_bytes)} байт")
        return Response(content=glb_bytes, media_type="model/gltf-binary")
    except HTTPException:
        raise
    except Exception as exc:
        print(f"!!! ОШИБКА GLB: {exc}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/health")
def health():
    """Проверка живости сервиса (используется docker-compose/мониторингом)."""
    return {"status": "ok"}
