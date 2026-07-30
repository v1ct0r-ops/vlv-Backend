from sqlalchemy import Column, Integer, String, Boolean, ForeignKey, UniqueConstraint
from core.database import Base


class Revendedor(Base):
    """Cliente mayorista (subdistribuidor). Compra por volumen con descuento
    por kilo. Maestro por empresa: cada tenant maneja su propia cartera."""
    __tablename__ = "revendedores"

    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String(100), nullable=False)
    rut = Column(String(20), nullable=True)        # identificador legal, opcional
    telefono = Column(String(30), nullable=True)
    activo = Column(Boolean, nullable=False, default=True)  # baja lógica: conserva historial de ventas
    empresa_id = Column(Integer, ForeignKey("empresas.id"), nullable=False, index=True)  # tenant

    # el mismo nombre puede existir en dos tenants distintos, pero no repetido dentro de uno
    __table_args__ = (
        UniqueConstraint("empresa_id", "nombre", name="uq_revendedor_empresa_nombre"),
    )
