"""Journal des consultations : ses liens vers les fiches et les comptes deviennent « ON DELETE SET NULL » en base
(Django ne le fait qu'en Python). Une version antérieure remise en service, qui ne connaît pas cette table, peut ainsi
toujours supprimer une fiche (durée de conservation) ou un compte.

Séparée de 0030 : Django crée les clés étrangères d'une nouvelle table à la fin de la migration qui la crée.
"""

from django.db import migrations

# Contraintes de clé étrangère de core_consultation : ON DELETE SET NULL en base (comme dans le modèle).
SET_NULL_EN_BASE = """
DO $$
DECLARE r record;
BEGIN
  FOR r IN SELECT con.conname, att.attname, cible.relname AS cible
    FROM pg_constraint con
    JOIN pg_class tab ON tab.oid = con.conrelid
    JOIN pg_class cible ON cible.oid = con.confrelid
    JOIN pg_attribute att ON att.attrelid = con.conrelid AND att.attnum = con.conkey[1]
    WHERE tab.relname = 'core_consultation' AND con.contype = 'f' AND att.attname IN ('agent_id', 'participant_id')
  LOOP
    EXECUTE format('ALTER TABLE core_consultation DROP CONSTRAINT %I', r.conname);
    EXECUTE format('ALTER TABLE core_consultation ADD CONSTRAINT %I FOREIGN KEY (%I) REFERENCES %I (id) '
                   'ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED', r.conname, r.attname, r.cible);
  END LOOP;
END $$;
"""


class Migration(migrations.Migration):
    dependencies = [("core", "0030_conservation_dpo_et_consultations")]
    operations = [migrations.RunSQL(SET_NULL_EN_BASE, migrations.RunSQL.noop)]
