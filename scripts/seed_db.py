"""Script idempotente para recriar o banco DuckDB local a partir de data/seed.sql."""

from __future__ import annotations

from pathlib import Path

import duckdb

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SEED_PATH = PROJECT_ROOT / "data" / "seed.sql"
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "analytics.duckdb"


def seed_database(
    seed_path: Path = DEFAULT_SEED_PATH,
    db_path: Path = DEFAULT_DB_PATH,
) -> dict[str, int]:
    """Recria o banco DuckDB executando o SQL de seed e retorna contagem por tabela."""
    if not seed_path.exists():
        raise FileNotFoundError(f"Arquivo de seed nao encontrado: {seed_path}")

    db_path.parent.mkdir(parents=True, exist_ok=True)
    wal_path = db_path.with_suffix(f"{db_path.suffix}.wal")
    for artifact in (db_path, wal_path):
        if artifact.exists():
            artifact.unlink()

    sql_script = seed_path.read_text(encoding="utf-8")

    with duckdb.connect(str(db_path)) as conn:
        conn.execute(sql_script)
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'main' ORDER BY table_name"
            ).fetchall()
        ]
        counts: dict[str, int] = {}
        for table in tables:
            row = conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()
            counts[table] = int(row[0]) if row is not None else 0

    return counts


def main() -> None:
    counts = seed_database()
    print(f"Banco recriado com sucesso em: {DEFAULT_DB_PATH}")
    for table, count in counts.items():
        print(f"  - {table}: {count} linhas")


if __name__ == "__main__":
    main()
