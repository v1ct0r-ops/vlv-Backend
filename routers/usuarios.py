from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from core.database import get_db
from core.deps import get_current_admin
from core.roles import Rol
from models.usuario import Usuario
from schemas.usuario import UsuarioCreate, UsuarioRead, UsuarioUpdate, PasswordUpdate
from services.usuario_service import UsuarioService

# Todas las rutas exigen rol admin (get_current_admin encadena get_current_user).
router = APIRouter(
    prefix="/usuarios",
    tags=["Usuarios"],
    dependencies=[Depends(get_current_admin)],
)


@router.post("/", response_model=UsuarioRead, status_code=status.HTTP_201_CREATED)
def crear_usuario(
    datos: UsuarioCreate,
    admin: Usuario = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Alta de usuario dentro de la empresa del admin.

    empresa_id se toma de admin.empresa_id (el usuario autenticado), NUNCA del
    cliente: así un admin no puede crear usuarios en una empresa ajena aunque
    manipule el body.
    """
    servicio = UsuarioService(db)

    # Email único dentro de la empresa (respeta el UniqueConstraint del modelo).
    if servicio.obtener_por_email(datos.email, admin.empresa_id) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe un usuario con ese email en tu empresa",
        )

    return servicio.crear(datos, empresa_id=admin.empresa_id)


@router.get("/", response_model=List[UsuarioRead])
def listar_usuarios(
    rol: Optional[str] = Query(default=None, description="Filtra por rol, ej: chofer"),
    admin: Usuario = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Lista los usuarios de la empresa del admin (filtrado multi-tenant).
    Con ?rol=chofer devuelve solo los choferes (vista de gestión de choferes)."""
    return UsuarioService(db).listar_por_empresa(admin.empresa_id, rol=rol)


@router.get("/{usuario_id}", response_model=UsuarioRead)
def obtener_usuario(
    usuario_id: int,
    admin: Usuario = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Detalle de un usuario de la propia empresa. 404 si no existe o es de otro
    tenant (no se distingue: no revelamos existencia cross-tenant)."""
    usuario = UsuarioService(db).obtener_por_id(usuario_id, admin.empresa_id)
    if usuario is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")
    return usuario


@router.patch("/{usuario_id}", response_model=UsuarioRead)
def actualizar_usuario(
    usuario_id: int,
    datos: UsuarioUpdate,
    admin: Usuario = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Edición parcial (nombre / rol / activo). Solo dentro de la propia empresa.

    Anti-lockout: un admin no puede quitarse a sí mismo el rol admin ni
    desactivarse. Si fuera el único admin, la empresa quedaría sin nadie que
    gestione usuarios.
    """
    servicio = UsuarioService(db)
    usuario = servicio.obtener_por_id(usuario_id, admin.empresa_id)
    if usuario is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")

    if usuario.id == admin.id:
        if datos.rol is not None and datos.rol != Rol.ADMIN:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No puedes quitarte tu propio rol de administrador",
            )
        if datos.activo is False:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No puedes desactivar tu propia cuenta",
            )

    return servicio.actualizar(usuario, datos)


@router.delete("/{usuario_id}", response_model=UsuarioRead)
def desactivar_usuario(
    usuario_id: int,
    admin: Usuario = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Baja lógica (activo=False), NO borrado físico: conserva el histórico y
    bloquea el acceso. Un admin no puede darse de baja a sí mismo (anti-lockout).
    """
    servicio = UsuarioService(db)
    usuario = servicio.obtener_por_id(usuario_id, admin.empresa_id)
    if usuario is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")

    if usuario.id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No puedes desactivar tu propia cuenta",
        )

    return servicio.desactivar(usuario)


@router.post("/{usuario_id}/password", status_code=status.HTTP_204_NO_CONTENT)
def resetear_password(
    usuario_id: int,
    datos: PasswordUpdate,
    admin: Usuario = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Reseteo de contraseña por el admin (usuario olvidó su clave). Solo dentro
    de la propia empresa. Devuelve 204 sin cuerpo: no se expone hash ni datos."""
    servicio = UsuarioService(db)
    usuario = servicio.obtener_por_id(usuario_id, admin.empresa_id)
    if usuario is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado")

    servicio.cambiar_password(usuario, datos.password)
