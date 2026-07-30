"""Tests del módulo Venta a Revendedor.

Cubre:
- CRUD de revendedores (maestro por empresa).
- Registro de venta mayorista: descuento por kilo, desglose IVA (precios brutos),
  descuento de stock y trazabilidad en movimientos.
- Atomicidad: stock insuficiente rechaza TODO (rollback, nada a medias).
- Borrado físico: repone stock y lo traza como DEVOLUCION.
- Permisos: el chofer no participa de la venta mayorista (403).
"""
from fastapi.testclient import TestClient

import main
from tests.conftest import cargar_stock, id_por_formato


def _crear_revendedor(client, nombre="Distribuidora Sur", rut="76.111.222-3"):
    r = client.post("/revendedores/", json={"nombre": nombre, "rut": rut})
    assert r.status_code == 201, r.text
    return r.json()


def _crear_chofer(client) -> TestClient:
    password = "clave-chofer-123456"
    r = client.post("/usuarios/", json={
        "email": "chofer@test.cl",
        "nombre": "Chofer Test",
        "rol": "chofer",
        "password": password,
    })
    assert r.status_code == 201, r.text
    otro = TestClient(main.app)
    tok = otro.post(
        "/token", data={"username": "chofer@test.cl", "password": password},
    ).json()["access_token"]
    otro.headers.update({"Authorization": f"Bearer {tok}"})
    return otro


# --- CRUD revendedores ---

def test_crud_revendedor(client):
    creado = _crear_revendedor(client)
    assert creado["activo"] is True

    # nombre duplicado en el mismo tenant: rechazado
    r = client.post("/revendedores/", json={"nombre": "Distribuidora Sur"})
    assert r.status_code == 409

    # actualización parcial + baja lógica
    r = client.put(f"/revendedores/{creado['id']}", json={"telefono": "+56911112222", "activo": False})
    assert r.status_code == 200
    assert r.json()["activo"] is False

    # borrado físico permitido solo sin ventas asociadas
    r = client.delete(f"/revendedores/{creado['id']}")
    assert r.status_code == 200
    assert client.get(f"/revendedores/{creado['id']}").status_code == 404


# --- Registro de venta ---

def test_registrar_venta_calcula_totales_y_descuenta_stock(client):
    ids = cargar_stock(client, {"15kg": 20, "45kg": 10})
    revendedor = _crear_revendedor(client)

    r = client.post("/ventas-revendedor/", json={
        "revendedor_id": revendedor["id"],
        "descuento_por_kilo": 10,
        "lineas": [
            {"producto_id": ids["15kg"], "cantidad": 10, "precio_unitario": 25000},
            {"producto_id": ids["45kg"], "cantidad": 2, "precio_unitario": 60000},
        ],
    })
    assert r.status_code == 201, r.text
    venta = r.json()

    # kilos: 10*15 + 2*45 = 240
    assert venta["total_kg"] == 240
    # subtotal bruto: 250.000 + 120.000
    assert venta["subtotal_bruto"] == 370000
    # descuento: 240 kg * $10/kg
    assert venta["descuento_total"] == 2400
    assert venta["total_bruto"] == 367600
    # desglose IVA (precios incluyen IVA): neto = 367600/1.19 redondeado al peso
    assert venta["neto"] == 308908
    assert venta["iva"] == 367600 - 308908
    assert venta["neto"] + venta["iva"] == venta["total_bruto"]
    assert venta["revendedor"] == "Distribuidora Sur"

    # stock descontado
    productos = {p["formato"]: p for p in client.get("/productos/").json()}
    assert productos["15kg"]["stock_actual"] == 10
    assert productos["45kg"]["stock_actual"] == 8

    # trazabilidad: la venta genera movimientos VENTA
    movimientos = client.get("/movimientos/").json()["items"]
    tipos = [m["tipo"] for m in movimientos]
    assert tipos.count("VENTA") == 2


def test_venta_stock_insuficiente_hace_rollback_total(client):
    ids = cargar_stock(client, {"15kg": 5, "45kg": 10})
    revendedor = _crear_revendedor(client)

    r = client.post("/ventas-revendedor/", json={
        "revendedor_id": revendedor["id"],
        "descuento_por_kilo": 10,
        "lineas": [
            # la primera línea SÍ tiene stock: debe revertirse igual
            {"producto_id": ids["45kg"], "cantidad": 2, "precio_unitario": 60000},
            {"producto_id": ids["15kg"], "cantidad": 6, "precio_unitario": 25000},
        ],
    })
    assert r.status_code == 400
    assert "Stock insuficiente" in r.json()["detail"]

    # rollback total: ningún stock cambió, no quedó venta ni movimiento
    productos = {p["formato"]: p for p in client.get("/productos/").json()}
    assert productos["45kg"]["stock_actual"] == 10
    assert productos["15kg"]["stock_actual"] == 5
    assert client.get("/ventas-revendedor/").json()["total"] == 0
    movimientos = client.get("/movimientos/").json()["items"]
    assert all(m["tipo"] != "VENTA" for m in movimientos)


def test_venta_rechaza_revendedor_inactivo(client):
    ids = cargar_stock(client, {"15kg": 10})
    revendedor = _crear_revendedor(client)
    client.put(f"/revendedores/{revendedor['id']}", json={"activo": False})

    r = client.post("/ventas-revendedor/", json={
        "revendedor_id": revendedor["id"],
        "lineas": [{"producto_id": ids["15kg"], "cantidad": 1, "precio_unitario": 25000}],
    })
    assert r.status_code == 400
    assert "inactivo" in r.json()["detail"]


def test_venta_rechaza_descuento_mayor_al_subtotal(client):
    ids = cargar_stock(client, {"15kg": 10})
    revendedor = _crear_revendedor(client)

    r = client.post("/ventas-revendedor/", json={
        "revendedor_id": revendedor["id"],
        "descuento_por_kilo": 999999,  # descuento absurdo: supera el subtotal
        "lineas": [{"producto_id": ids["15kg"], "cantidad": 1, "precio_unitario": 25000}],
    })
    assert r.status_code == 400
    # y no descontó stock
    ids_check = {p["formato"]: p for p in client.get("/productos/").json()}
    assert ids_check["15kg"]["stock_actual"] == 10


# --- Borrado con reposición de stock ---

def test_eliminar_venta_repone_stock_y_traza_devolucion(client):
    ids = cargar_stock(client, {"15kg": 20})
    revendedor = _crear_revendedor(client)

    venta = client.post("/ventas-revendedor/", json={
        "revendedor_id": revendedor["id"],
        "descuento_por_kilo": 10,
        "lineas": [{"producto_id": ids["15kg"], "cantidad": 5, "precio_unitario": 25000}],
    }).json()

    r = client.delete(f"/ventas-revendedor/{venta['id']}")
    assert r.status_code == 200

    # stock repuesto y venta desaparecida
    productos = {p["formato"]: p for p in client.get("/productos/").json()}
    assert productos["15kg"]["stock_actual"] == 20
    assert client.get(f"/ventas-revendedor/{venta['id']}").status_code == 404

    # la reposición queda trazada como DEVOLUCION
    movimientos = client.get("/movimientos/").json()["items"]
    assert any(m["tipo"] == "DEVOLUCION" for m in movimientos)


def test_eliminar_revendedor_con_ventas_bloqueado(client):
    ids = cargar_stock(client, {"15kg": 10})
    revendedor = _crear_revendedor(client)
    client.post("/ventas-revendedor/", json={
        "revendedor_id": revendedor["id"],
        "lineas": [{"producto_id": ids["15kg"], "cantidad": 1, "precio_unitario": 25000}],
    })

    r = client.delete(f"/revendedores/{revendedor['id']}")
    assert r.status_code == 400
    assert "ventas asociadas" in r.json()["detail"]


# --- Permisos ---

def test_chofer_no_accede_a_venta_mayorista(client):
    revendedor = _crear_revendedor(client)
    chofer = _crear_chofer(client)

    assert chofer.get("/revendedores/").status_code == 403
    assert chofer.get("/ventas-revendedor/").status_code == 403
    r = chofer.post("/ventas-revendedor/", json={
        "revendedor_id": revendedor["id"],
        "lineas": [{"producto_id": 1, "cantidad": 1, "precio_unitario": 25000}],
    })
    assert r.status_code == 403


def test_pdf_venta_revendedor(client):
    ids = cargar_stock(client, {"15kg": 10})
    revendedor = _crear_revendedor(client)
    venta = client.post("/ventas-revendedor/", json={
        "revendedor_id": revendedor["id"],
        "descuento_por_kilo": 10,
        "lineas": [{"producto_id": ids["15kg"], "cantidad": 2, "precio_unitario": 25000}],
    }).json()

    r = client.get(f"/ventas-revendedor/{venta['id']}/pdf")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")
    assert "venta_revendedor_" in r.headers["content-disposition"]

    # venta inexistente: 404
    assert client.get("/ventas-revendedor/9999/pdf").status_code == 404


def test_detalle_venta_encontrable_por_id(client):
    ids = cargar_stock(client, {"5kg": 10})
    revendedor = _crear_revendedor(client)
    venta = client.post("/ventas-revendedor/", json={
        "revendedor_id": revendedor["id"],
        "lineas": [{"producto_id": ids["5kg"], "cantidad": 3, "precio_unitario": 9000}],
    }).json()

    detalle = client.get(f"/ventas-revendedor/{venta['id']}").json()
    assert detalle["total_kg"] == 15  # 3 * 5kg
    assert detalle["lineas"][0]["formato"] == "5kg"
    # sin descuento: neto + iva reconstruyen el bruto
    assert detalle["neto"] + detalle["iva"] == 27000
