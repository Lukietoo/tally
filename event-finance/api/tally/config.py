import os

# SQLite by default so the project runs with zero setup; point at Supabase Postgres in prod.
DATABASE_URL = os.environ.get("TALLY_DATABASE_URL", "sqlite:///./tally.db")
SEED = int(os.environ.get("TALLY_SEED", "2026"))
