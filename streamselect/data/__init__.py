"""The data layer: the one way the app reads and writes stored data.

docs/DB_LAYER_EVALUATION.md (owner, 2026-12-10): the app asks questions here and
gets plain data back; only this package knows tables, columns and SQL. It is
being built area by area; ``conditions`` holds the shared conditions every
query is composed from, each written in the form its index (or SQLite itself)
needs.
"""
