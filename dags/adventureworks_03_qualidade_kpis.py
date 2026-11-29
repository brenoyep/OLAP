"""
DAG 3 de 3: adventureworks_03_qualidade_kpis  (validação e indicadores)

Disparada pela DAG 02 (sem agendamento próprio), com o mesmo run_id.

Fluxo:
    start
      -> data_quality_checks   (12 verificações gravadas em
                                staging.dq_check_results; falha se alguma
                                não passar, e aí os KPIs não são publicados)
      -> publish_kpi_views     (recria as views dos 10 KPIs)
      -> end
"""
from airflow.decorators import dag, task
from airflow.operators.empty import EmptyOperator

from etl.common import (DAG_QUALIDADE, DEFAULT_ARGS, DW_CONN_ID, START_DATE,
                        TAGS, get_conn, run_sql_file)
from etl.load import run_quality_checks


@dag(
    dag_id=DAG_QUALIDADE,
    description="3/3 Verificações de qualidade e publicação dos 10 KPIs",
    schedule=None,                  # só roda quando a DAG 02 dispara
    start_date=START_DATE,
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=TAGS + ["3-qualidade-kpis"],
    doc_md=__doc__,
    is_paused_upon_creation=False,  # pronta para ser disparada pela DAG 02
)
def adventureworks_03_qualidade_kpis():
    start = EmptyOperator(task_id="start")
    end = EmptyOperator(task_id="end")

    @task
    def data_quality_checks(**context):
        """Roda 12 verificações de qualidade (completude, reconciliação,
        unicidade, validade, regras de negócio, SCD 2 e watermark), grava o
        resultado em staging.dq_check_results e falha se alguma não passar."""
        dw = get_conn(DW_CONN_ID)
        try:
            result = run_quality_checks(dw, context["run_id"])
        finally:
            dw.close()
        print(result)
        return result

    @task
    def publish_kpi_views():
        """Recria as views com o cálculo SQL dos 10 indicadores."""
        run_sql_file("02_kpis.sql")

    start >> data_quality_checks() >> publish_kpi_views() >> end


adventureworks_03_qualidade_kpis()
