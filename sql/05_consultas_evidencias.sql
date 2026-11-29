-- =====================================================================
-- Consultas de evidência (para conferir o DW e tirar os prints do artigo)
-- Rode no banco do DW (adworks_dw, porta 5439), por exemplo no DBeaver,
-- uma consulta de cada vez. Melhor depois do 3º ciclo da pipeline
-- (carga inicial -> reexecução sem alterações -> execução após o script 04).
-- =====================================================================

-- 1) Carga incremental: linhas processadas por task em cada execução.
--    Na reexecução sem alterações tudo é 0; depois do script 04 só as
--    tabelas alteradas aparecem com linhas.
SELECT dag_run_id, step, object_name, rows_affected,
       watermark_from, watermark_to, logged_at
FROM staging.etl_audit
WHERE rows_affected > 0
ORDER BY audit_id;

-- 1b) Resumo por ciclo (as 3 DAGs de um ciclo compartilham o mesmo dag_run_id)
SELECT dag_run_id,
       MIN(logged_at)::timestamp(0)                       AS inicio,
       SUM(rows_affected) FILTER (WHERE step = 'extract')  AS linhas_extraidas,
       SUM(rows_affected) FILTER (WHERE object_name = 'dw.fact_sales') AS linhas_fato
FROM staging.etl_audit
GROUP BY dag_run_id
ORDER BY inicio;

-- 2) Watermark atual de cada tabela de origem
SELECT source_table, last_extracted_timestamp, last_run_datetime, rows_processed
FROM staging.etl_control
ORDER BY source_table;

-- 3) SCD Tipo 2: histórico do produto 776 (o script 04 aumenta o preço em 10%)
SELECT product_key, product_id, product_name, list_price,
       valid_from, valid_to, is_current, version
FROM dw.dim_product
WHERE product_id = 776
ORDER BY version;

-- 3b) Cada venda do produto 776 aponta para a versão vigente na data do pedido:
--     vendas antigas -> versão 1 (preço antigo); pedido novo -> versão 2
SELECT dp.version, dp.list_price AS preco_tabela_da_versao,
       COUNT(*) AS itens_vendidos,
       MIN(dd.full_date) AS primeira_venda, MAX(dd.full_date) AS ultima_venda
FROM dw.fact_sales f
JOIN dw.dim_product dp ON dp.product_key = f.product_key
JOIN dw.dim_date dd    ON dd.date_key = f.date_key
WHERE dp.product_id = 776
GROUP BY dp.version, dp.list_price
ORDER BY dp.version;

-- 4) Verificações de qualidade do último ciclo (DAG 03)
SELECT check_name, description, found_value, passed, checked_at
FROM staging.dq_check_results
WHERE dag_run_id = (SELECT dag_run_id FROM staging.dq_check_results
                    ORDER BY check_id DESC LIMIT 1)
ORDER BY check_id;

-- 4b) Histórico: quantas verificações passaram em cada execução
SELECT dag_run_id, COUNT(*) FILTER (WHERE passed) AS aprovadas, COUNT(*) AS total
FROM staging.dq_check_results
GROUP BY dag_run_id
ORDER BY MIN(check_id);

-- 5) Tamanho do Star Schema
SELECT 'fact_sales' AS tabela, COUNT(*) AS linhas FROM dw.fact_sales
UNION ALL SELECT 'dim_date',            COUNT(*) FROM dw.dim_date
UNION ALL SELECT 'dim_product',         COUNT(*) FROM dw.dim_product
UNION ALL SELECT 'dim_customer',        COUNT(*) FROM dw.dim_customer
UNION ALL SELECT 'dim_sales_territory', COUNT(*) FROM dw.dim_sales_territory
UNION ALL SELECT 'dim_sales_person',    COUNT(*) FROM dw.dim_sales_person
UNION ALL SELECT 'dim_promotion',       COUNT(*) FROM dw.dim_promotion;

-- 6) Exemplos de KPIs (todos estão no schema kpi; veja sql/02_kpis.sql)
SELECT * FROM kpi.vw_kpi01_receita_mensal;
SELECT * FROM kpi.vw_kpi07_receita_canal;
SELECT * FROM kpi.vw_kpi09_margem_categoria;
