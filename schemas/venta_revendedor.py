from pydantic import BaseModel, Field, field_serializer
from datetime import datetime
from typing import List, Optional

from core.timezone import a_chile_naive


class LineaVentaRevendedorCreate(BaseModel):
    producto_id: int
    cantidad: int = Field(gt=0)
    precio_unitario: int = Field(gt=0)  # precio negociado por unidad, IVA incluido (snapshot)


class VentaRevendedorCreate(BaseModel):
    revendedor_id: int
    lineas: List[LineaVentaRevendedorCreate] = Field(min_length=1)
    descuento_por_kilo: int = Field(ge=0, default=0)  # $/kg sobre el total de kilos de la venta
    observaciones: Optional[str] = Field(default=None, max_length=500)


class LineaVentaRevendedorRead(BaseModel):
    producto: str
    formato: str
    cantidad: int
    precio_unitario: int
    kg: int
    subtotal: int


class VentaRevendedorRead(BaseModel):
    id: int
    revendedor_id: int
    revendedor: str
    fecha: datetime
    lineas: List[LineaVentaRevendedorRead]
    total_kg: int
    descuento_por_kilo: int
    subtotal_bruto: int
    descuento_total: int
    total_bruto: int   # subtotal_bruto - descuento_total (lo que paga el revendedor)
    neto: int          # desglose tributario: total_bruto / 1.19
    iva: int           # total_bruto - neto
    observaciones: Optional[str]

    @field_serializer("fecha")
    def _fecha_chile(self, v: datetime) -> datetime | None:
        return a_chile_naive(v)

    class Config:
        from_attributes = True


class VentaRevendedorResumen(BaseModel):
    """Versión liviana para el listado paginado"""
    id: int
    revendedor_id: int
    revendedor: str
    fecha: datetime
    total_kg: int
    descuento_total: int
    total_bruto: int

    @field_serializer("fecha")
    def _fecha_chile(self, v: datetime) -> datetime | None:
        return a_chile_naive(v)

    class Config:
        from_attributes = True
