from sqlalchemy import Column, Integer, String, Numeric, DateTime, ForeignKey
from core.database import Base
from core.timezone import ahora_utc


class VentaRevendedor(Base):
    """Venta mayorista a un revendedor. El descuento comercial se calcula por
    kilo total vendido ($/kg) y se aplica ANTES del desglose tributario.

    Los precios de venta incluyen IVA (así se manejan en todo el sistema), por
    lo que el desglose es: bruto_final -> neto = bruto/1.19 -> iva = diferencia.
    """
    __tablename__ = "ventas_revendedor"

    id = Column(Integer, primary_key=True, index=True)
    revendedor_id = Column(Integer, ForeignKey("revendedores.id"), nullable=False, index=True)
    fecha = Column(DateTime(timezone=True), default=ahora_utc)
    descuento_por_kilo = Column(Numeric(10, 2), nullable=False, default=0)  # $/kg pactado para esta venta
    total_kg = Column(Integer, nullable=False, default=0)
    subtotal_bruto = Column(Numeric(12, 2), nullable=False, default=0)   # suma de líneas, IVA incluido
    descuento_total = Column(Numeric(12, 2), nullable=False, default=0)  # total_kg * descuento_por_kilo
    neto = Column(Numeric(12, 2), nullable=False, default=0)             # (subtotal_bruto - descuento) / 1.19
    iva = Column(Numeric(12, 2), nullable=False, default=0)              # bruto final - neto
    total_bruto = Column(Numeric(12, 2), nullable=False, default=0)      # subtotal_bruto - descuento_total
    observaciones = Column(String(500), nullable=True)
    empresa_id = Column(Integer, ForeignKey("empresas.id"), nullable=False, index=True)  # tenant


class VentaRevendedorDetalle(Base):
    __tablename__ = "ventas_revendedor_detalles"

    id = Column(Integer, primary_key=True, index=True)
    venta_id = Column(Integer, ForeignKey("ventas_revendedor.id"), nullable=False)
    producto_id = Column(Integer, ForeignKey("productos.id"), nullable=False)
    cantidad = Column(Integer, nullable=False)
    precio_unitario = Column(Numeric(10, 2), nullable=False)  # snapshot del precio negociado (IVA incluido)
    kg = Column(Integer, nullable=False)                      # kg_por_unidad * cantidad
    subtotal = Column(Numeric(12, 2), nullable=False)         # precio_unitario * cantidad
