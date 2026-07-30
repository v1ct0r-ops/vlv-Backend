from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from core.database import get_db
from core.deps import require_roles
from core.roles import Rol
from models.usuario import Usuario
from schemas.paginacion import Pagina
from schemas.venta_revendedor import (
    VentaRevendedorCreate, VentaRevendedorRead, VentaRevendedorResumen,
)
from services.venta_revendedor_service import VentaRevendedorService
from services.pdf_service import generar_pdf_venta_revendedor

# venta mayorista: solo admin y operador (el chofer no participa)
router = APIRouter(
    prefix="/ventas-revendedor",
    tags=["Ventas a Revendedor"],
    dependencies=[Depends(require_roles(Rol.ADMIN, Rol.OPERADOR))],
)


@router.post("/", response_model=VentaRevendedorRead, status_code=201)
def registrar_venta(
    datos: VentaRevendedorCreate,
    current: Usuario = Depends(require_roles(Rol.ADMIN, Rol.OPERADOR)),
    db: Session = Depends(get_db),
):
    """Registra la venta mayorista y descuenta stock; si una línea supera el stock se rechaza todo"""
    try:
        servicio = VentaRevendedorService(db)
        venta = servicio.registrar_venta(datos, current.empresa_id)
        return servicio.formatear_venta(venta)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/", response_model=Pagina[VentaRevendedorResumen])
def listar_ventas(
    page: int = Query(default=1, ge=1),
    current: Usuario = Depends(require_roles(Rol.ADMIN, Rol.OPERADOR)),
    db: Session = Depends(get_db),
):
    """Historial paginado de 10, más recientes primero"""
    return VentaRevendedorService(db).listar_paginado(current.empresa_id, page)


@router.get("/{venta_id}", response_model=VentaRevendedorRead)
def obtener_venta(
    venta_id: int,
    current: Usuario = Depends(require_roles(Rol.ADMIN, Rol.OPERADOR)),
    db: Session = Depends(get_db),
):
    try:
        servicio = VentaRevendedorService(db)
        venta = servicio.obtener_venta(venta_id, current.empresa_id)
        return servicio.formatear_venta(venta)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/{venta_id}/pdf")
def descargar_pdf_venta(
    venta_id: int,
    current: Usuario = Depends(require_roles(Rol.ADMIN, Rol.OPERADOR)),
    db: Session = Depends(get_db),
):
    """Descarga el PDF con el detalle completo de la venta al revendedor"""
    try:
        servicio = VentaRevendedorService(db)
        venta = servicio.obtener_venta(venta_id, current.empresa_id)
        datos = servicio.formatear_venta(venta)
        pdf = generar_pdf_venta_revendedor(datos)
        nombre = datos["revendedor"].replace(" ", "_")
        return Response(
            content=pdf,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f"attachment; filename=venta_revendedor_{venta_id}_{nombre}.pdf"
            },
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.delete("/{venta_id}")
def eliminar_venta(
    venta_id: int,
    current: Usuario = Depends(require_roles(Rol.ADMIN, Rol.OPERADOR)),
    db: Session = Depends(get_db),
):
    """Borra la venta y repone el stock (trazado como movimiento DEVOLUCION)"""
    try:
        VentaRevendedorService(db).eliminar_venta(venta_id, current.empresa_id)
        return {"detail": "Venta eliminada y stock repuesto"}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
