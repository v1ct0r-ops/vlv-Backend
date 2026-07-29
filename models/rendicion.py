from sqlalchemy import Column, Integer, String, Numeric, DateTime, ForeignKey, Boolean
from core.database import Base
from core.timezone import ahora_utc
from enum import Enum as PyEnum

class TipoAjuste(PyEnum):
    TARJETA = "TARJETA"
    DESCUENTO = "DESCUENTO"

class Rendicion(Base):
    __tablename__ = "rendiciones"

    id = Column(Integer, primary_key=True, index=True)
    chofer = Column(String(100), nullable=False, index=True)  # nombre libre, se conserva para display/back-compat
    # Enlace opcional a la cuenta de usuario chofer (misma empresa). Nullable:
    # rendiciones viejas (o de un nombre sin cuenta) quedan con chofer_id NULL.
    chofer_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True, index=True)
    fecha = Column(DateTime(timezone=True), default=ahora_utc)
    bencina = Column(Numeric(12,2), nullable=False, default=0) # un solo campo, se descuenta del efectivo a rendir
    total_ventas = Column(Numeric(12,2), nullable=False, default=0)
    total_kg = Column(Integer, nullable=False, default=0)
    total_tarjetas = Column(Numeric(12,2), nullable=False, default=0)
    total_descuentos = Column(Numeric(12,2), nullable=False, default=0)
    total_vales = Column(Numeric(12,2), nullable=False, default=0)  # monto de vales, se resta del efectivo (medio de pago)
    total_descuento_vales = Column(Numeric(12,2), nullable=False, default=0)  # descuento al sueldo por vales, ya restado en total_comision
    total_comision = Column(Numeric(12,2), nullable=False, default=0)  # NETO: comision bruta - total_descuento_vales
    comision_pagada = Column(Boolean, nullable=False, default=False) # True = se descuenta del efectivo, False = retenida
    efectivo_a_rendir = Column(Numeric(12,2), nullable=False, default=0)
    observaciones = Column(String(500), nullable=True)
    empresa_id = Column(Integer, ForeignKey("empresas.id"), nullable=False, index=True)  # tenant


class RendicionVenta(Base):
    __tablename__ = "rendiciones_ventas"

    id = Column(Integer, primary_key=True, index=True)
    rendicion_id = Column(Integer, ForeignKey("rendiciones.id"), nullable=False)
    producto_id = Column(Integer, ForeignKey("productos.id"), nullable=False)
    cantidad = Column(Integer, nullable=False)
    precio_unitario = Column(Numeric(10,2), nullable=False)
    subtotal = Column(Numeric(12,2), nullable=False)
    kg = Column(Integer, nullable=False) # kg_por_unidad * cantidad
    comision = Column(Numeric(12,2), nullable=False) # comision_unitaria * cantidad


class RendicionVale(Base):
    __tablename__ = "rendiciones_vales"

    id = Column(Integer, primary_key=True, index=True)
    rendicion_id = Column(Integer, ForeignKey("rendiciones.id"), nullable=False)
    producto_id = Column(Integer, ForeignKey("productos.id"), nullable=False)
    cantidad = Column(Integer, nullable=False)
    precio_unitario = Column(Numeric(10,2), nullable=False)   # snapshot de producto.precio_venta al registrar
    monto = Column(Numeric(12,2), nullable=False)             # precio_unitario * cantidad (se resta del efectivo)
    descuento_unitario = Column(Numeric(10,2), nullable=False) # snapshot de producto.descuento_vale al registrar
    descuento_total = Column(Numeric(12,2), nullable=False)   # descuento_unitario * cantidad (baja la comision)


class RendicionAjuste(Base):
    __tablename__ = "rendiciones_ajustes"

    id = Column(Integer, primary_key=True, index=True)
    rendicion_id = Column(Integer, ForeignKey("rendiciones.id"), nullable=False)
    tipo = Column(String(20), nullable=False) # TARJETA o DESCUENTO
    monto = Column(Numeric(12,2), nullable=False)
    descripcion = Column(String(200), nullable=True)
