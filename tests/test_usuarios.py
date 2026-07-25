"""Tests de gestión de usuarios: alta por admin, permisos y tenant scoping."""
from fastapi.testclient import TestClient

import main

OPERADOR = {
    "email": "operador@test.cl",
    "nombre": "Operador Uno",
    "rol": "operador",
    "password": "clave-operador-123",
}


def test_admin_crea_usuario(client):
    r = client.post("/usuarios/", json=OPERADOR)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["email"] == OPERADOR["email"]
    assert body["empresa_id"] == 1
    # El hash y la password jamás salen en la respuesta.
    assert "password" not in body
    assert "hashed_password" not in body


def test_usuario_creado_puede_loguear(client):
    client.post("/usuarios/", json=OPERADOR)
    r = client.post(
        "/token",
        data={"username": OPERADOR["email"], "password": OPERADOR["password"]},
    )
    assert r.status_code == 200


def test_email_duplicado_en_empresa_409(client):
    client.post("/usuarios/", json=OPERADOR)
    r = client.post("/usuarios/", json=OPERADOR)
    assert r.status_code == 409


def test_operador_no_puede_crear_usuarios(client):
    # admin crea un operador
    client.post("/usuarios/", json=OPERADOR)

    # cliente autenticado como ese operador (mismo app/DB, otro token)
    oc = TestClient(main.app)
    tok = oc.post(
        "/token",
        data={"username": OPERADOR["email"], "password": OPERADOR["password"]},
    ).json()["access_token"]
    oc.headers.update({"Authorization": f"Bearer {tok}"})

    r = oc.post("/usuarios/", json={
        "email": "otro@test.cl",
        "nombre": "Otro",
        "password": "otra-clave-123",
    })
    assert r.status_code == 403  # rol operador no autorizado


def test_listar_usuarios_de_la_empresa(client):
    client.post("/usuarios/", json=OPERADOR)
    r = client.get("/usuarios/")
    assert r.status_code == 200
    emails = {u["email"] for u in r.json()}
    assert emails == {"admin@test.cl", OPERADOR["email"]}
    # todos del mismo tenant
    assert all(u["empresa_id"] == 1 for u in r.json())



# CRUD de choferes: filtro por rol, detalle, edición, baja lógica, password.


CHOFER = {
    "email": "chofer@test.cl",
    "nombre": "Chofer Uno",
    "rol": "chofer",
    "password": "clave-chofer-123",
}


def _crear_chofer(client) -> int:
    r = client.post("/usuarios/", json=CHOFER)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_filtrar_por_rol_chofer(client):
    client.post("/usuarios/", json=OPERADOR)
    _crear_chofer(client)
    r = client.get("/usuarios/", params={"rol": "chofer"})
    assert r.status_code == 200
    roles = {u["rol"] for u in r.json()}
    assert roles == {"chofer"}  # ni admin ni operador


def test_obtener_usuario_por_id(client):
    uid = _crear_chofer(client)
    r = client.get(f"/usuarios/{uid}")
    assert r.status_code == 200
    assert r.json()["email"] == CHOFER["email"]


def test_obtener_usuario_inexistente_404(client):
    r = client.get("/usuarios/9999")
    assert r.status_code == 404


def test_editar_usuario_parcial(client):
    uid = _crear_chofer(client)
    r = client.patch(f"/usuarios/{uid}", json={"nombre": "Chofer Renombrado"})
    assert r.status_code == 200
    assert r.json()["nombre"] == "Chofer Renombrado"
    assert r.json()["rol"] == "chofer"  # lo no enviado no cambia


def test_editar_rol_invalido_422(client):
    uid = _crear_chofer(client)
    r = client.patch(f"/usuarios/{uid}", json={"rol": "superadmin"})
    assert r.status_code == 422


def test_baja_logica_desactiva_y_bloquea_login(client):
    uid = _crear_chofer(client)
    r = client.delete(f"/usuarios/{uid}")
    assert r.status_code == 200
    assert r.json()["activo"] is False

    # login del chofer desactivado: rechazado
    login = client.post(
        "/token",
        data={"username": CHOFER["email"], "password": CHOFER["password"]},
    )
    assert login.status_code == 403


def test_reset_password_por_admin(client):
    uid = _crear_chofer(client)
    nueva = "nueva-clave-999"
    r = client.post(f"/usuarios/{uid}/password", json={"password": nueva})
    assert r.status_code == 204

    # clave vieja ya no sirve, la nueva sí
    vieja = client.post(
        "/token",
        data={"username": CHOFER["email"], "password": CHOFER["password"]},
    )
    assert vieja.status_code == 401
    ok = client.post(
        "/token",
        data={"username": CHOFER["email"], "password": nueva},
    )
    assert ok.status_code == 200


def test_admin_no_puede_autodesactivarse(client):
    # admin sembrado tiene id 1
    r = client.delete("/usuarios/1")
    assert r.status_code == 400


def test_admin_no_puede_quitarse_rol_admin(client):
    r = client.patch("/usuarios/1", json={"rol": "operador"})
    assert r.status_code == 400


def test_crud_cross_tenant_no_expone(client):
    """Un id de otra empresa devuelve 404 (no se distingue de inexistente)."""
    from core.database import SessionLocal
    from models.empresa import Empresa
    from models.usuario import Usuario
    from core.security import hash_password

    with SessionLocal() as db:
        otra = Empresa(nombre="Otra SpA", rut="99999999-9", activo=True)
        db.add(otra)
        db.commit()
        db.refresh(otra)
        ajeno = Usuario(
            email="ajeno@otra.cl",
            hashed_password=hash_password("clave-ajena-123"),
            nombre="Ajeno",
            rol="chofer",
            empresa_id=otra.id,
        )
        db.add(ajeno)
        db.commit()
        db.refresh(ajeno)
        ajeno_id = ajeno.id

    assert client.get(f"/usuarios/{ajeno_id}").status_code == 404
    assert client.patch(f"/usuarios/{ajeno_id}", json={"nombre": "Hack"}).status_code == 404
    assert client.delete(f"/usuarios/{ajeno_id}").status_code == 404
