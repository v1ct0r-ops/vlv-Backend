from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from core.database import get_db
from core.deps import get_current_admin, require_roles
from core.roles import Rol
from models.usuario import Usuario
from models.revendedor import Revendedor
from models.venta_revendedor import VentaRevendedor
from schemas.revendedor import RevendedorCreate, RevendedorRead, RevendedorUpdate

# el chofer no participa de la venta mayorista: solo admin y operador entran
router = APIRouter(
    prefix="/revendedores",
    tags=["Revendedores"],
    dependencies=[Depends(require_roles(Rol.ADMIN, Rol.OPERADOR))],
)


def _revendedor_del_tenant(db: Session, revendedor_id: int, empresa_id: int) -> Revendedor:
    revendedor = db.query(Revendedor).filter(
        Revendedor.id == revendedor_id,
        Revendedor.empresa_id == empresa_id,
    ).first()
    if not revendedor:
        raise HTTPException(status_code=404, detail="Revendedor no encontrado")
    return revendedor


@router.post("/", response_model=RevendedorRead, status_code=201)
def crear_revendedor(
    datos: RevendedorCreate,
    current: Usuario = Depends(get_current_admin),  # alta de cartera: solo admin
    db: Session = Depends(get_db),
):
    existe = db.query(Revendedor).filter(
        Revendedor.nombre == datos.nombre,
        Revendedor.empresa_id == current.empresa_id,
    ).first()
    if existe:
        raise HTTPException(
            status_code=409,
            detail=f"Ya existe un revendedor con el nombre {datos.nombre}",
        )

    nuevo = Revendedor(**datos.model_dump(), empresa_id=current.empresa_id)
    db.add(nuevo)
    db.commit()
    db.refresh(nuevo)
    return nuevo


@router.get("/", response_model=List[RevendedorRead])
def listar_revendedores(
    current: Usuario = Depends(require_roles(Rol.ADMIN, Rol.OPERADOR)),
    db: Session = Depends(get_db),
):
    return db.query(Revendedor).filter(
        Revendedor.empresa_id == current.empresa_id
    ).order_by(Revendedor.nombre).all()


@router.get("/{revendedor_id}", response_model=RevendedorRead)
def obtener_revendedor(
    revendedor_id: int,
    current: Usuario = Depends(require_roles(Rol.ADMIN, Rol.OPERADOR)),
    db: Session = Depends(get_db),
):
    return _revendedor_del_tenant(db, revendedor_id, current.empresa_id)


@router.put("/{revendedor_id}", response_model=RevendedorRead)
def actualizar_revendedor(
    revendedor_id: int,
    datos: RevendedorUpdate,
    current: Usuario = Depends(get_current_admin),  # editar cartera: solo admin
    db: Session = Depends(get_db),
):
    revendedor = _revendedor_del_tenant(db, revendedor_id, current.empresa_id)

    cambios = datos.model_dump(exclude_unset=True)
    if "nombre" in cambios and cambios["nombre"] != revendedor.nombre:
        duplicado = db.query(Revendedor).filter(
            Revendedor.nombre == cambios["nombre"],
            Revendedor.empresa_id == current.empresa_id,
            Revendedor.id != revendedor.id,
        ).first()
        if duplicado:
            raise HTTPException(
                status_code=409,
                detail=f"Ya existe un revendedor con el nombre {cambios['nombre']}",
            )

    for campo, valor in cambios.items():
        setattr(revendedor, campo, valor)

    db.commit()
    db.refresh(revendedor)
    return revendedor


@router.delete("/{revendedor_id}")
def eliminar_revendedor(
    revendedor_id: int,
    current: Usuario = Depends(get_current_admin),  # borrar cartera: solo admin
    db: Session = Depends(get_db),
):
    revendedor = _revendedor_del_tenant(db, revendedor_id, current.empresa_id)

    tiene_ventas = db.query(VentaRevendedor).filter(
        VentaRevendedor.revendedor_id == revendedor.id,
    ).first()
    if tiene_ventas:
        raise HTTPException(
            status_code=400,
            detail="No se puede eliminar: el revendedor tiene ventas asociadas. Desactívalo en su lugar.",
        )

    db.delete(revendedor)
    db.commit()
    return {"detail": "Revendedor eliminado"}
