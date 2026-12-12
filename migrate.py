"""
Idempotent migration script: upgrades the database schema for multi-boutique support,
coupons, customer accounts, and boutique customization while preserving existing records.
"""
from seed import run_seed_and_migration

if __name__ == "__main__":
    run_seed_and_migration()
    print("Migration complete.")
