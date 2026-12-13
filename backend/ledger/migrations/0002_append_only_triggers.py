"""Database-level guarantee that ledger rows are never updated or deleted (PostgreSQL only).

The model layer already refuses update/delete; this also blocks raw SQL and admin mistakes.
TRUNCATE (used by the test runner to reset tables) does not fire row triggers.
"""

from django.db import migrations

TABLES = ["ledger_ledgerentry", "ledger_ledgertransaction"]

FORWARD = """
CREATE OR REPLACE FUNCTION ledger_forbid_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'ledger is append-only: % on % is not allowed', TG_OP, TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;
""" + "".join(
    f"CREATE TRIGGER {t}_append_only BEFORE UPDATE OR DELETE ON {t} "
    f"FOR EACH ROW EXECUTE FUNCTION ledger_forbid_mutation();\n"
    for t in TABLES
)

BACKWARD = "".join(f"DROP TRIGGER IF EXISTS {t}_append_only ON {t};\n" for t in TABLES) + (
    "DROP FUNCTION IF EXISTS ledger_forbid_mutation();"
)


# params=None: run the SQL verbatim (the '%' in RAISE EXCEPTION is plpgsql, not a query placeholder).
def forward(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(FORWARD, params=None)


def backward(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(BACKWARD, params=None)


class Migration(migrations.Migration):
    dependencies = [("ledger", "0001_initial")]

    operations = [migrations.RunPython(forward, backward)]
