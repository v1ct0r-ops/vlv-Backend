-- Migración 002 — Enlace rendición ↔ cuenta de chofer
-- Feature: crud-choferes
--
-- Qué hace:
--   - agrega rendiciones.chofer_id (FK -> usuarios.id), NULLABLE
--   - conserva rendiciones.chofer (nombre libre) para display/back-compat
--
-- NOTA: normalmente NO hace falta correr esto a mano. La app la aplica sola al
-- arrancar vía core/migrate.py::migrate_add_chofer_id (idempotente). Este archivo
-- queda como registro y para aplicar manualmente en Neon si se prefiere.
--
-- Cómo correr en Neon: SQL Editor -> pegar el bloque -> ejecutar.
-- Correr PRIMERO en la rama QA. Verificar. Recién ahí en producción.


-- ============================================================
-- PASO 0 — Estado ANTES (NO debe aparecer chofer_id)
-- ============================================================
SELECT column_name
FROM information_schema.columns
WHERE table_name = 'rendiciones';


-- ============================================================
-- PASO 1 — Migración (idempotente)
-- ============================================================
BEGIN;

ALTER TABLE rendiciones
    ADD COLUMN IF NOT EXISTS chofer_id INTEGER;

-- FK solo si no existe aún (evita error al reejecutar)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.table_constraints
        WHERE constraint_name = 'fk_rendiciones_chofer'
    ) THEN
        ALTER TABLE rendiciones
            ADD CONSTRAINT fk_rendiciones_chofer
            FOREIGN KEY (chofer_id) REFERENCES usuarios(id);
    END IF;
END $$;

COMMIT;


-- ============================================================
-- PASO 2 — Verificación
-- ============================================================

-- Chequeo 1: aparece chofer_id.
SELECT column_name
FROM information_schema.columns
WHERE table_name = 'rendiciones';

-- Chequeo 2: rendiciones viejas quedan con chofer_id NULL (esperado), el nombre
-- se conserva en la columna chofer.
SELECT id, chofer, chofer_id
FROM rendiciones
ORDER BY id;
