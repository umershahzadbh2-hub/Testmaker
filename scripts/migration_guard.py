"""Pending migration table/column hatati ho to ruk jao. Chalayein: python manage.py shell < scripts/migration_guard.py"""
import os
import sys
from django.db import connection
from django.db.migrations.loader import MigrationLoader

loader = MigrationLoader(connection)
applied = loader.applied_migrations
bad = [f"{k[0]}.{k[1]}" for k, m in loader.graph.nodes.items() if applied and k not in applied
       and any(type(o).__name__ in ("DeleteModel", "RemoveField") for o in m.operations)]
if bad and os.environ.get("ALLOW_DESTRUCTIVE_MIGRATIONS") != "true":
    print("BLOCKED, data hat sakta hai:", ", ".join(bad))
    sys.exit(2)
print("Migration guard OK")
