"""
DAG 2 de 3: adventureworks_02_carga_dw  (staging -> Star Schema)

Disparada pela DAG 01 (sem agendamento próprio), com o mesmo run_id.

Fluxo:
    start
      -> load_dimensions.*   (6 tasks em paralelo: dim_product com SCD Tipo 2,
                              demais com SCD Tipo 1; dim_date é gerada)
      -> load_fact_sales     (insere itens novos / atualiza alterados e liga
                              cada item à versão do produto vigente na data)
      -> disparar_adventureworks_03_qualidade_kpis
      -> end
"""
from airflow.decorators import dag, task
from airflow.operators.empty import EmptyOperator
from airflow.utils.task_group import TaskGroup

from etl.common import (DAG_CARGA, DAG_QUALIDADE, DEFAULT_ARGS, DW_CONN_ID,
                        START_DATE, TAGS, get_conn, trigger_next)
from etl.load import load_dim_date, load_dimension, load_fact_sales
from etl.tables import DIMENSION_SOURCES


@dag(
    dag_id=DAG_CARGA,
    description="2/3 Carga das dimensões (SCD 1 e 2) e da fato de vendas",
    schedule=None,                  # só roda quando a DAG 01 dispara
    start_date=START_DATE,
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=TAGS + ["2-carga"],
    doc_md=__doc__,
    is_paused_upon_creation=False,  # pronta para ser disparada pela DAG 01
)
def adventureworks_02_carga_dw():
    start = EmptyOperator(task_id="start")
    end = EmptyOperator(task_id="end")

    @task
    def load_dim(name: str, **context):
        """Carga de uma dimensão a partir do staging
        (SCD Tipo 2 em dim_product, SCD Tipo 1 nas demais)."""
        dw = get_conn(DW_CONN_ID)
        try:
            result = load_dimension(dw, name, context["run_id"])
        finally:
            dw.close()
        print(result)
        return result

    @task
    def load_date_dimension(**context):
        """Gera o calendário (dim_date) para o intervalo de datas dos pedidos."""
        dw = get_conn(DW_CONN_ID)
        try:
            result = load_dim_date(dw, context["run_id"])
        finally:
            dw.close()
        print(result)
        return result

    @task
    def load_fact(**context):
        """Carga incremental da fato: só itens novos ou modificados."""
        dw = get_conn(DW_CONN_ID)
        try:
            result = load_fact_sales(dw, context["run_id"])
        finally:
            dw.close()
        print(result)
        return result

    with TaskGroup(group_id="load_dimensions") as dims_group:
        load_date_dimension.override(task_id="dim_date")()
        for dim_name in DIMENSION_SOURCES:
            load_dim.override(task_id=dim_name)(dim_name)

    fact = load_fact.override(task_id="load_fact_sales")()
    start >> dims_group >> fact >> trigger_next(DAG_QUALIDADE) >> end


adventureworks_02_carga_dw()
