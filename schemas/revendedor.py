from pydantic import BaseModel, Field
from typing import Optional


class RevendedorCreate(BaseModel):
    nombre: str = Field(min_length=3, max_length=100)
    rut: Optional[str] = Field(default=None, max_length=20)
    telefono: Optional[str] = Field(default=None, max_length=30)


class RevendedorUpdate(BaseModel):
    nombre: Optional[str] = Field(default=None, min_length=3, max_length=100)
    rut: Optional[str] = Field(default=None, max_length=20)
    telefono: Optional[str] = Field(default=None, max_length=30)
    activo: Optional[bool] = None  # baja/alta lógica: un revendedor inactivo no admite ventas nuevas


class RevendedorRead(BaseModel):
    id: int
    nombre: str
    rut: Optional[str]
    telefono: Optional[str]
    activo: bool
    empresa_id: int

    class Config:
        from_attributes = True
