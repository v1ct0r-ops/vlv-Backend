from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy.orm import Session

from models.producto import Producto
from models.movimiento import MovimientoInventario, TipoMovimiento
from models.revendedor import Revendedor
from models.venta_revendedor import VentaRevendedor, VentaRevendedorDetalle
from schemas.paginacion import paginar
from schemas.venta_revendedor import VentaRevendedorCreate

# los precios del sistema incluyen IVA: el desglose tributario sale del bruto
TASA_IVA = Decimal("1.19")
_PESO = Decimal("1")  # montos finales en pesos enteros (moneda chilena)


class VentaRevendedorService:
    def __init__(self, db: Session):
        self.db = db

    def registrar_venta(self, datos: VentaRevendedorCreate, empresa_id: int):
        """
        Registra la venta mayorista completa y descuenta stock.
        Todo en una sola transacción: si una línea no tiene stock o algo falla,
        rollback total y no queda nada a medias.
        empresa_id lo impone el usuario autenticado (multi-tenant).
        """
        try:
            # revendedor del mismo tenant y vigente
            revendedor = self.db.query(Revendedor).filter(
                Revendedor.id == datos.revendedor_id,
                Revendedor.empresa_id == empresa_id,
            ).first()
            if not revendedor:
                raise ValueError(f"Revendedor {datos.revendedor_id} no encontrado")
            if not revendedor.activo:
                raise ValueError(f"El revendedor {revendedor.nombre} está inactivo")

            venta = VentaRevendedor(
                revendedor_id=revendedor.id,
                descuento_por_kilo=Decimal(datos.descuento_por_kilo),
                observaciones=datos.observaciones,
                empresa_id=empresa_id,
            )
            self.db.add(venta)
            self.db.flush()

            subtotal_bruto = Decimal(0)
            total_kg = 0

            for linea in datos.lineas:
                # producto del mismo tenant: no se vende stock de otra empresa
                producto = self.db.query(Producto).filter(
                    Producto.id == linea.producto_id,
                    Producto.empresa_id == empresa_id,
                ).first()
                if not producto:
                    raise ValueError(f"Producto {linea.producto_id} no encontrado")

                # el stock nunca puede quedar negativo: se rechaza toda la venta
                if producto.stock_actual < linea.cantidad:
                    raise ValueError(
                        f"Stock insuficiente para {producto.formato}: "
                        f"pedidos {linea.cantidad}, disponibles {producto.stock_actual}. "
                        f"No se puede registrar la venta."
                    )

                producto.stock_actual -= linea.cantidad

                subtotal = Decimal(linea.precio_unitario) * linea.cantidad
                kg = producto.kg_por_unidad * linea.cantidad

                self.db.add(VentaRevendedorDetalle(
                    venta_id=venta.id,
                    producto_id=producto.id,
                    cantidad=linea.cantidad,
                    precio_unitario=linea.precio_unitario,
                    kg=kg,
                    subtotal=subtotal,
                ))

                # movimiento de inventario para trazabilidad
                self.db.add(MovimientoInventario(
                    producto_id=producto.id,
                    cantidad=linea.cantidad,
                    precio_unitario=linea.precio_unitario,
                    total=subtotal,
                    tipo=TipoMovimiento.VENTA.value,
                    empresa_id=empresa_id,
                ))

                subtotal_bruto += subtotal
                total_kg += kg

            # descuento comercial por volumen: se aplica ANTES del desglose de IVA
            descuento_total = Decimal(datos.descuento_por_kilo) * total_kg
            if descuento_total >= subtotal_bruto:
                raise ValueError(
                    f"El descuento total (${descuento_total}) no puede igualar o superar "
                    f"el subtotal de la venta (${subtotal_bruto})."
                )

            total_bruto = subtotal_bruto - descuento_total
            neto = (total_bruto / TASA_IVA).quantize(_PESO, rounding=ROUND_HALF_UP)
            iva = total_bruto - neto

            venta.total_kg = total_kg
            venta.subtotal_bruto = subtotal_bruto
            venta.descuento_total = descuento_total
            venta.total_bruto = total_bruto
            venta.neto = neto
            venta.iva = iva

            self.db.commit()
            self.db.refresh(venta)
            return venta
        except Exception:
            self.db.rollback()
            raise

    def eliminar_venta(self, venta_id: int, empresa_id: int):
        """
        Borra la venta y repone el stock descontado (borrado físico, decisión
        de negocio). La reposición queda trazada como movimiento DEVOLUCION.
        Todo atómico: si algo falla, rollback y la venta sigue intacta.
        """
        try:
            venta = self._venta_del_tenant(venta_id, empresa_id)
            detalles = self.db.query(VentaRevendedorDetalle).filter(
                VentaRevendedorDetalle.venta_id == venta.id
            ).all()

            for detalle in detalles:
                producto = self.db.query(Producto).filter(
                    Producto.id == detalle.producto_id,
                    Producto.empresa_id == empresa_id,
                ).first()
                # el producto pudo haber sido eliminado después de la venta;
                # en ese caso no hay stock que reponer para esa línea
                if producto:
                    producto.stock_actual += detalle.cantidad
                    self.db.add(MovimientoInventario(
                        producto_id=producto.id,
                        cantidad=detalle.cantidad,
                        precio_unitario=detalle.precio_unitario,
                        total=detalle.subtotal,
                        tipo=TipoMovimiento.DEVOLUCION.value,
                        empresa_id=empresa_id,
                    ))
                self.db.delete(detalle)

            # flush intermedio: los detalles deben borrarse ANTES que la
            # cabecera o postgres rechaza el DELETE por la FK (sin relationship,
            # SQLAlchemy no garantiza el orden dentro del mismo flush; sqlite
            # no exige FKs y por eso los tests no lo atrapan)
            self.db.flush()
            self.db.delete(venta)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

    def obtener_venta(self, venta_id: int, empresa_id: int):
        return self._venta_del_tenant(venta_id, empresa_id)

    def listar_paginado(self, empresa_id: int, page: int):
        """Listado paginado de 10, más recientes primero, con nombre del revendedor"""
        query = (
            self.db.query(VentaRevendedor)
            .filter(VentaRevendedor.empresa_id == empresa_id)
            .order_by(VentaRevendedor.fecha.desc())
        )
        pagina = paginar(query, page)
        pagina["items"] = [self._resumen(v) for v in pagina["items"]]
        return pagina

    def formatear_venta(self, venta: VentaRevendedor):
        """Arma el detalle completo (mismo formato que expone la API)"""
        detalles = self.db.query(VentaRevendedorDetalle).filter(
            VentaRevendedorDetalle.venta_id == venta.id
        ).all()

        lineas = []
        for detalle in detalles:
            producto = self.db.query(Producto).filter(
                Producto.id == detalle.producto_id,
                Producto.empresa_id == venta.empresa_id,
            ).first()
            lineas.append({
                "producto": f"{producto.nombre} {producto.formato}" if producto else "-",
                "formato": producto.formato if producto else "-",
                "cantidad": detalle.cantidad,
                "precio_unitario": int(detalle.precio_unitario),
                "kg": detalle.kg,
                "subtotal": int(detalle.subtotal),
            })

        revendedor = self._revendedor_de(venta)
        return {
            "id": venta.id,
            "revendedor_id": venta.revendedor_id,
            "revendedor": revendedor.nombre if revendedor else "-",
            "revendedor_rut": revendedor.rut if revendedor else None,  # extra para el PDF
            "fecha": venta.fecha,
            "lineas": lineas,
            "total_kg": venta.total_kg,
            "descuento_por_kilo": int(venta.descuento_por_kilo),
            "subtotal_bruto": int(venta.subtotal_bruto),
            "descuento_total": int(venta.descuento_total),
            "total_bruto": int(venta.total_bruto),
            "neto": int(venta.neto),
            "iva": int(venta.iva),
            "observaciones": venta.observaciones,
        }

    def _resumen(self, venta: VentaRevendedor):
        return {
            "id": venta.id,
            "revendedor_id": venta.revendedor_id,
            "revendedor": self._nombre_revendedor(venta),
            "fecha": venta.fecha,
            "total_kg": venta.total_kg,
            "descuento_total": int(venta.descuento_total),
            "total_bruto": int(venta.total_bruto),
        }

    def _nombre_revendedor(self, venta: VentaRevendedor) -> str:
        revendedor = self._revendedor_de(venta)
        return revendedor.nombre if revendedor else "-"

    def _revendedor_de(self, venta: VentaRevendedor):
        return self.db.query(Revendedor).filter(
            Revendedor.id == venta.revendedor_id
        ).first()

    def _venta_del_tenant(self, venta_id: int, empresa_id: int) -> VentaRevendedor:
        # scoping por tenant: una empresa no puede tocar ventas de otra
        venta = self.db.query(VentaRevendedor).filter(
            VentaRevendedor.id == venta_id,
            VentaRevendedor.empresa_id == empresa_id,
        ).first()
        if not venta:
            raise ValueError(f"Venta {venta_id} no encontrada")
        return venta
