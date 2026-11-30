"""
DAG 1 de 3: adventureworks_01_extracao  (OLTP -> staging)

Fluxo:
    start
      -> ensure_dw_schema      (DDL idempotente: staging, dw, kpi)
      -> extract.*             (15 tasks, uma por tabela de origem, incremental
                                por watermark de ModifiedDate; no máximo 4 ao
                                mesmo tempo, pelo pool aw_source_pool)
      -> disparar_adventureworks_02_carga_dw
      -> end

É a única DAG com agendamento (@daily). Ao terminar, dispara a DAG 02
com o mesmo run_id.

Conexões do Airflow usadas:
    aw_source -> banco OLTP AdventureWorks
    aw_dw     -> banco do Data Warehouse
"""
from airflow.decorators import dag, task
from airflow.operators.empty import EmptyOperator
from airflow.utils.task_group import TaskGroup

from etl.common import (DAG_CARGA, DAG_EXTRACAO, DEFAULT_ARGS, DW_CONN_ID,
                        SOURCE_CONN_ID, SOURCE_POOL, START_DATE, TAGS,
                        get_conn, run_sql_file, trigger_next)
from etl.extract import extract_table
from etl.tables import EXTRACTIONS


@dag(
    dag_id=DAG_EXTRACAO,
    description="1/3 Extração incremental OLTP AdventureWorks -> staging",
    schedule="@daily",
    start_date=START_DATE,
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=TAGS + ["1-extracao"],
    doc_md=__doc__,
)
def adventureworks_01_extracao():
    start = EmptyOperator(task_id="start")
    end = EmptyOperator(task_id="end")

    @task
    def ensure_dw_schema():
        """Cria (se não existirem) os schemas e tabelas do staging e do DW
        e grava o dicionário de dados no catálogo (COMMENT ON)."""
        run_sql_file("01_ddl_data_warehouse.sql")
        run_sql_file("03_comentarios_dw.sql")

    @task(pool=SOURCE_POOL)
    def extract(source_table: str, **context):
        """Extração incremental de uma tabela de origem para o staging."""
        src, dw = get_conn(SOURCE_CONN_ID), get_conn(DW_CONN_ID)
        try:
            result = extract_table(src, dw, source_table, context["run_id"])
        finally:
            src.close()
            dw.close()
        print(result)
        return result

    with TaskGroup(group_id="extract") as extract_group:
        for table in EXTRACTIONS:
            extract.override(task_id=table.replace(".", "_"))(table)

    start >> ensure_dw_schema() >> extract_group >> trigger_next(DAG_CARGA) >> end


adventureworks_01_extracao()
