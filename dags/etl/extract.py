"""
Extração incremental: OLTP AdventureWorks (PostgreSQL) -> staging do DW.

Estratégia (watermark):
  1. lê em staging.etl_control o maior ModifiedDate já extraído da tabela;
  2. busca na origem só as linhas com ModifiedDate > watermark;
  3. grava no staging com upsert (INSERT ... ON CONFLICT DO UPDATE),
     o que trata tanto linhas novas quanto modificadas;
  4. avança o watermark para o maior ModifiedDate lido, na mesma transação
     do upsert (se algo falhar, nada é gravado e o watermark não anda).

Leitura consistente: a origem é lida numa transação REPEATABLE READ e
READ ONLY. No PostgreSQL isso equivale a um snapshot: a consulta enxerga
uma "foto" do banco tirada no início da leitura, não é afetada por gravações
feitas durante a extração, não bloqueia quem está gravando e não consegue
alterar nada na origem.
"""
from datetime import datetime

from psycopg2.extras import execute_values

from etl.tables import EXTRACTIONS

DEFAULT_WATERMARK = datetime(1900, 1, 1)
FETCH_SIZE = 10_000


def get_watermark(dw_cur, source_table: str) -> datetime:
    dw_cur.execute(
        "SELECT last_extracted_timestamp FROM staging.etl_control WHERE source_table = %s",
        (source_table,),
    )
    row = dw_cur.fetchone()
    return row[0] if row else DEFAULT_WATERMARK


def build_query(cfg: dict) -> str:
    order_by = cfg.get("order_by", "modifieddate")
    return f"{cfg['select']} WHERE modifieddate > %s ORDER BY {order_by}"


def upsert_rows(dw_cur, cfg: dict, rows: list) -> None:
    cols = cfg["columns"]
    pks = cfg["pk_columns"]
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c not in pks)
    sql = (
        f"INSERT INTO {cfg['staging_table']} ({', '.join(cols)}) VALUES %s "
        f"ON CONFLICT ({', '.join(pks)}) DO UPDATE SET {updates}"
    )
    execute_values(dw_cur, sql, rows, page_size=1000)


def extract_table(src_conn, dw_conn, source_table: str, run_id: str = "manual") -> dict:
    """Extrai de forma incremental uma tabela de origem. Retorna um resumo."""
    cfg = EXTRACTIONS[source_table]
    mod_idx = cfg["columns"].index("modified_date")

    # snapshot somente leitura na origem (ver docstring do módulo)
    src_conn.set_session(isolation_level="REPEATABLE READ", readonly=True)

    with dw_conn:  # transação única: upsert + watermark + auditoria
        with dw_conn.cursor() as dw_cur:
            watermark = get_watermark(dw_cur, source_table)

            total = 0
            new_watermark = watermark
            # cursor nomeado = server-side cursor, lê a origem em lotes
            with src_conn.cursor(name=f"extract_{source_table.replace('.', '_')}") as src_cur:
                src_cur.itersize = FETCH_SIZE
                src_cur.execute(build_query(cfg), (watermark,))
                while True:
                    batch = src_cur.fetchmany(FETCH_SIZE)
                    if not batch:
                        break
                    upsert_rows(dw_cur, cfg, batch)
                    total += len(batch)
                    new_watermark = max(new_watermark, max(r[mod_idx] for r in batch))

            dw_cur.execute(
                """
                UPDATE staging.etl_control
                   SET last_extracted_timestamp = %s,
                       last_run_datetime = now(),
                       rows_processed = %s
                 WHERE source_table = %s
                """,
                (new_watermark, total, source_table),
            )
            dw_cur.execute(
                """
                INSERT INTO staging.etl_audit
                    (dag_run_id, step, object_name, rows_affected, watermark_from, watermark_to)
                VALUES (%s, 'extract', %s, %s, %s, %s)
                """,
                (run_id, source_table, total, watermark, new_watermark),
            )
    src_conn.rollback()  # encerra a transação de leitura na origem

    return {
        "source_table": source_table,
        "rows": total,
        "watermark_from": str(watermark),
        "watermark_to": str(new_watermark),
    }
