"""
DAG: adventureworks_dw_incremental

Pipeline ETL incremental que popula o Data Warehouse (Star Schema) de vendas
a partir do OLTP AdventureWorks, ambos em PostgreSQL.

Fluxo:
    start
      -> ensure_dw_schema                (DDL idempotente: staging, dw, kpi)
      -> extract.*  (15 tasks paralelas, uma por tabela de origem,
                     incremental por watermark de ModifiedDate)
      -> load_dimensions.*  (cada dimensão espera só as extrações de que depende;
                             dim_date é gerada e não depende do OLTP)
      -> load_fact_sales                 (insere itens novos / atualiza alterados)
      -> data_quality_checks             (12 verificações gravadas em staging.dq_check_results;
                                          falha a DAG se o DW ficar inconsistente)
      -> publish_kpi_views               (recria as views dos 10 KPIs)
      -> end

Conexões do Airflow usadas:
    aw_source -> banco OLTP AdventureWorks
    aw_dw     -> banco do Data Warehouse
"""
import os
from datetime import datetime, timedelta

from airflow.decorators import dag, task
from airflow.operators.empty import EmptyOperator
from airflow.providers.postgres.hooks.postgres import PostgresHook
from airflow.utils.task_group import TaskGroup

from etl.extract import extract_table
from etl.load import (load_dim_date, load_dimension, load_fact_sales,
                      run_quality_checks)
from etl.tables import DIMENSION_SOURCES, EXTRACTIONS, FACT_SOURCES

SOURCE_CONN_ID = "aw_source"
DW_CONN_ID = "aw_dw"
SQL_DIR = os.environ.get("DW_SQL_DIR", "/opt/airflow/sql")


def _conn(conn_id: str):
    return PostgresHook(postgres_conn_id=conn_id).get_conn()


def _task_id(source_table: str) -> str:
    return source_table.replace(".", "_")


def _run_sql_file(filename: str) -> None:
    with open(os.path.join(SQL_DIR, filename), encoding="utf-8") as f:
        sql = f.read()
    conn = _conn(DW_CONN_ID)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql)
    finally:
        conn.close()


default_args = {
    "owner": "breno",
    "retries": 2,
    "retry_delay": timedelta(minutes=1),
}


@dag(
    dag_id="adventureworks_dw_incremental",
    description="ETL incremental OLTP AdventureWorks -> DW Star Schema (PostgreSQL)",
    schedule="@daily",
    start_date=datetime(2026, 11, 1),
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    tags=["adventureworks", "dw", "etl-incremental", "star-schema"],
    doc_md=__doc__,
)
def adventureworks_dw_incremental():
    start = EmptyOperator(task_id="start")
    end = EmptyOperator(task_id="end")

    @task
    def ensure_dw_schema():
        """Cria (se não existirem) os schemas e tabelas do staging e do DW
        e grava o dicionário de dados no catálogo (COMMENT ON)."""
        _run_sql_file("01_ddl_data_warehouse.sql")
        _run_sql_file("03_comentarios_dw.sql")

    @task
    def extract(source_table: str, **context):
        """Extração incremental de uma tabela de origem para o staging."""
        src, dw = _conn(SOURCE_CONN_ID), _conn(DW_CONN_ID)
        try:
            result = extract_table(src, dw, source_table, context["run_id"])
        finally:
            src.close()
            dw.close()
        print(result)
        return result

    @task
    def load_dim(name: str, **context):
        """Carga de uma dimensão a partir do staging
        (SCD Tipo 2 em dim_product, SCD Tipo 1 nas demais)."""
        dw = _conn(DW_CONN_ID)
        try:
            result = load_dimension(dw, name, context["run_id"])
        finally:
            dw.close()
        print(result)
        return result

    @task
    def load_date_dimension(**context):
        """Gera o calendário (dim_date) para o intervalo de datas dos pedidos."""
        dw = _conn(DW_CONN_ID)
        try:
            result = load_dim_date(dw, context["run_id"])
        finally:
            dw.close()
        print(result)
        return result

    @task
    def load_fact(**context):
        """Carga incremental da fato: só itens novos ou modificados."""
        dw = _conn(DW_CONN_ID)
        try:
            result = load_fact_sales(dw, context["run_id"])
        finally:
            dw.close()
        print(result)
        return result

    @task
    def data_quality_checks(**context):
        """Roda 12 verificações de qualidade (completude, reconciliação,
        unicidade, validade, regras de negócio, SCD 2 e watermark), grava o
        resultado em staging.dq_check_results e falha se alguma não passar."""
        dw = _conn(DW_CONN_ID)
        try:
            result = run_quality_checks(dw, context["run_id"])
        finally:
            dw.close()
        print(result)
        return result

    @task
    def publish_kpi_views():
        """Recria as views com o cálculo SQL dos 10 indicadores."""
        _run_sql_file("02_kpis.sql")

    schema = ensure_dw_schema()

    with TaskGroup(group_id="extract") as extract_group:
        extract_tasks = {
            table: extract.override(task_id=_task_id(table))(table)
            for table in EXTRACTIONS
        }

    with TaskGroup(group_id="load_dimensions") as dims_group:
        dim_date = load_date_dimension.override(task_id="dim_date")()
        dim_tasks = {"dim_date": dim_date}
        for dim_name, sources in DIMENSION_SOURCES.items():
            t = load_dim.override(task_id=dim_name)(dim_name)
            for source_table in sources:
                extract_tasks[source_table] >> t
            dim_tasks[dim_name] = t

    fact = load_fact.override(task_id="load_fact_sales")()
    for source_table in FACT_SOURCES:
        extract_tasks[source_table] >> fact
    extract_tasks["sales.salesorderheader"] >> dim_date

    start >> schema >> extract_group
    dims_group >> fact >> data_quality_checks() >> publish_kpi_views() >> end


adventureworks_dw_incremental()
