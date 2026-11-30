"""
Configurações e funções compartilhadas pelas 3 DAGs da pipeline.

A pipeline é dividida em 3 DAGs encadeadas:

    adventureworks_01_extracao        OLTP -> staging (incremental por watermark)
        └─ dispara ─> adventureworks_02_carga_dw     staging -> dimensões e fato
                          └─ dispara ─> adventureworks_03_qualidade_kpis
                                          verificações de qualidade + views dos KPIs

As 3 execuções de um mesmo ciclo recebem o MESMO run_id (o da DAG 01), então
staging.etl_audit e staging.dq_check_results agrupam o ciclo inteiro.
"""
import os
from datetime import datetime, timedelta

from airflow.operators.trigger_dagrun import TriggerDagRunOperator
from airflow.providers.postgres.hooks.postgres import PostgresHook

SOURCE_CONN_ID = "aw_source"
DW_CONN_ID = "aw_dw"
SQL_DIR = os.environ.get("DW_SQL_DIR", "/opt/airflow/sql")

# Pool do Airflow que limita quantas extrações leem a origem ao mesmo tempo,
# para não sobrecarregar o banco operacional (OLTP). É criado pelo serviço
# airflow-init do docker-compose.yml (Admin > Pools na interface).
SOURCE_POOL = "aw_source_pool"
SOURCE_POOL_SLOTS = 4

DAG_EXTRACAO = "adventureworks_01_extracao"
DAG_CARGA = "adventureworks_02_carga_dw"
DAG_QUALIDADE = "adventureworks_03_qualidade_kpis"

TAGS = ["adventureworks", "dw", "etl-incremental", "star-schema"]
START_DATE = datetime(2026, 11, 1)

DEFAULT_ARGS = {
    "owner": "breno",
    "retries": 2,
    "retry_delay": timedelta(minutes=1),
}


def get_conn(conn_id: str):
    return PostgresHook(postgres_conn_id=conn_id).get_conn()


def run_sql_file(filename: str) -> None:
    """Executa um arquivo da pasta sql/ no banco do DW."""
    with open(os.path.join(SQL_DIR, filename), encoding="utf-8") as f:
        sql = f.read()
    conn = get_conn(DW_CONN_ID)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql)
    finally:
        conn.close()


def trigger_next(next_dag_id: str) -> TriggerDagRunOperator:
    """Task que dispara a próxima DAG da pipeline, repassando o run_id
    atual para que o ciclo inteiro tenha o mesmo identificador."""
    return TriggerDagRunOperator(
        task_id=f"disparar_{next_dag_id}",
        trigger_dag_id=next_dag_id,
        trigger_run_id="{{ run_id }}",
        reset_dag_run=True,          # permite reprocessar o mesmo ciclo
        wait_for_completion=False,
    )
