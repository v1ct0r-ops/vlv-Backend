-- 003: módulo Venta a Revendedor (tablas nuevas, sin ALTER sobre existentes).
-- NOTA: Base.metadata.create_all() ya crea estas tablas al arrancar la app,
-- por lo que normalmente NO hace falta correr este script. Queda como respaldo
-- documentado del esquema por si se necesita crearlas a mano en algún ambiente.

CREATE TABLE IF NOT EXISTS revendedores (
    id SERIAL PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL,
    rut VARCHAR(20),
    telefono VARCHAR(30),
    activo BOOLEAN NOT NULL DEFAULT TRUE,
    empresa_id INTEGER NOT NULL REFERENCES empresas(id),
    CONSTRAINT uq_revendedor_empresa_nombre UNIQUE (empresa_id, nombre)
);
CREATE INDEX IF NOT EXISTS ix_revendedores_empresa_id ON revendedores (empresa_id);

CREATE TABLE IF NOT EXISTS ventas_revendedor (
    id SERIAL PRIMARY KEY,
    revendedor_id INTEGER NOT NULL REFERENCES revendedores(id),
    fecha TIMESTAMPTZ,
    descuento_por_kilo NUMERIC(10,2) NOT NULL DEFAULT 0,
    total_kg INTEGER NOT NULL DEFAULT 0,
    subtotal_bruto NUMERIC(12,2) NOT NULL DEFAULT 0,
    descuento_total NUMERIC(12,2) NOT NULL DEFAULT 0,
    neto NUMERIC(12,2) NOT NULL DEFAULT 0,
    iva NUMERIC(12,2) NOT NULL DEFAULT 0,
    total_bruto NUMERIC(12,2) NOT NULL DEFAULT 0,
    observaciones VARCHAR(500),
    empresa_id INTEGER NOT NULL REFERENCES empresas(id)
);
CREATE INDEX IF NOT EXISTS ix_ventas_revendedor_empresa_id ON ventas_revendedor (empresa_id);
CREATE INDEX IF NOT EXISTS ix_ventas_revendedor_revendedor_id ON ventas_revendedor (revendedor_id);

CREATE TABLE IF NOT EXISTS ventas_revendedor_detalles (
    id SERIAL PRIMARY KEY,
    venta_id INTEGER NOT NULL REFERENCES ventas_revendedor(id),
    producto_id INTEGER NOT NULL REFERENCES productos(id),
    cantidad INTEGER NOT NULL,
    precio_unitario NUMERIC(10,2) NOT NULL,
    kg INTEGER NOT NULL,
    subtotal NUMERIC(12,2) NOT NULL
);
