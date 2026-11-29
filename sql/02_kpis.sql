-- =====================================================================
-- Indicadores (KPIs) do Data Warehouse AdventureWorks
-- ---------------------------------------------------------------------
-- Cada KPI é uma view no schema `kpi`, recriada pela task
-- `publish_kpi_views` da DAG adventureworks_03_qualidade_kpis, ao fim de cada ciclo.
-- Para consultar:  SELECT * FROM kpi.vw_kpi01_receita_mensal;
-- =====================================================================

CREATE SCHEMA IF NOT EXISTS kpi;

-- KPI 1 — Receita total de vendas por período (ano/mês)
CREATE OR REPLACE VIEW kpi.vw_kpi01_receita_mensal AS
SELECT dd.year       AS ano,
       dd.month      AS mes,
       dd.month_name AS nome_mes,
       ROUND(SUM(fs.line_total), 2) AS receita_total
FROM dw.fact_sales fs
JOIN dw.dim_date dd ON fs.date_key = dd.date_key
GROUP BY dd.year, dd.month, dd.month_name
ORDER BY dd.year, dd.month;

-- KPI 2 — Ticket médio por pedido
CREATE OR REPLACE VIEW kpi.vw_kpi02_ticket_medio AS
SELECT COUNT(*)                   AS qtd_pedidos,
       ROUND(SUM(total_pedido), 2) AS receita_total,
       ROUND(AVG(total_pedido), 2) AS ticket_medio
FROM (
    SELECT sales_order_id, SUM(line_total) AS total_pedido
    FROM dw.fact_sales
    GROUP BY sales_order_id
) pedidos;

-- KPI 3 — Quantidade vendida (e receita) por categoria de produto
CREATE OR REPLACE VIEW kpi.vw_kpi03_qtd_por_categoria AS
SELECT dp.category_name               AS categoria,
       SUM(fs.order_qty)              AS quantidade_vendida,
       ROUND(SUM(fs.line_total), 2)   AS receita_total
FROM dw.fact_sales fs
JOIN dw.dim_product dp ON fs.product_key = dp.product_key
GROUP BY dp.category_name
ORDER BY quantidade_vendida DESC;

-- KPI 4 — Top 10 produtos por receita
CREATE OR REPLACE VIEW kpi.vw_kpi04_top10_produtos AS
SELECT dp.product_name                AS produto,
       dp.category_name               AS categoria,
       SUM(fs.order_qty)              AS quantidade_vendida,
       ROUND(SUM(fs.line_total), 2)   AS receita_total
FROM dw.fact_sales fs
JOIN dw.dim_product dp ON fs.product_key = dp.product_key
GROUP BY dp.product_name, dp.category_name
ORDER BY receita_total DESC
LIMIT 10;

-- KPI 5 — Receita por território de vendas
CREATE OR REPLACE VIEW kpi.vw_kpi05_receita_territorio AS
SELECT dt.territory_name              AS territorio,
       dt.territory_group             AS grupo,
       COUNT(DISTINCT fs.sales_order_id) AS qtd_pedidos,
       ROUND(SUM(fs.line_total), 2)   AS receita_total
FROM dw.fact_sales fs
JOIN dw.dim_sales_territory dt ON fs.territory_key = dt.territory_key
GROUP BY dt.territory_name, dt.territory_group
ORDER BY receita_total DESC;

-- KPI 6 — Desempenho de vendas por vendedor
CREATE OR REPLACE VIEW kpi.vw_kpi06_desempenho_vendedor AS
SELECT dsp.full_name                  AS vendedor,
       dsp.is_unknown_member          AS venda_sem_vendedor,
       COUNT(DISTINCT fs.sales_order_id) AS qtd_pedidos,
       ROUND(SUM(fs.line_total), 2)   AS receita_total,
       ROUND(SUM(fs.line_total) / COUNT(DISTINCT fs.sales_order_id), 2) AS ticket_medio
FROM dw.fact_sales fs
JOIN dw.dim_sales_person dsp ON fs.sales_person_key = dsp.sales_person_key
GROUP BY dsp.full_name, dsp.is_unknown_member
ORDER BY receita_total DESC;

-- KPI 7 — Receita por canal de venda (Online x Revenda)
CREATE OR REPLACE VIEW kpi.vw_kpi07_receita_canal AS
SELECT CASE WHEN fs.online_order_flag THEN 'Online' ELSE 'Revenda' END AS canal_venda,
       COUNT(DISTINCT fs.sales_order_id) AS qtd_pedidos,
       ROUND(SUM(fs.line_total), 2)      AS receita_total,
       ROUND(100.0 * SUM(fs.line_total) / SUM(SUM(fs.line_total)) OVER (), 2) AS pct_receita
FROM dw.fact_sales fs
GROUP BY fs.online_order_flag
ORDER BY receita_total DESC;

-- KPI 8 — Impacto de descontos/promoções na receita
CREATE OR REPLACE VIEW kpi.vw_kpi08_impacto_promocoes AS
SELECT dpr.promotion_type             AS tipo_promocao,
       dpr.description                AS promocao,
       COUNT(*)                       AS qtd_itens_vendidos,
       ROUND(SUM(fs.order_qty * fs.unit_price), 2) AS receita_bruta,
       ROUND(SUM(fs.line_total), 2)                AS receita_liquida,
       ROUND(SUM(fs.order_qty * fs.unit_price) - SUM(fs.line_total), 2) AS valor_descontado
FROM dw.fact_sales fs
JOIN dw.dim_promotion dpr ON fs.promotion_key = dpr.promotion_key
GROUP BY dpr.promotion_type, dpr.description
ORDER BY valor_descontado DESC;

-- KPI 9 — Margem bruta estimada por categoria (receita - custo padrão)
CREATE OR REPLACE VIEW kpi.vw_kpi09_margem_categoria AS
SELECT dp.category_name               AS categoria,
       ROUND(SUM(fs.line_total), 2)                           AS receita_total,
       ROUND(SUM(fs.standard_cost * fs.order_qty), 2)         AS custo_total,
       ROUND(SUM(fs.line_total - fs.standard_cost * fs.order_qty), 2) AS margem_bruta,
       ROUND(100.0 * SUM(fs.line_total - fs.standard_cost * fs.order_qty)
             / NULLIF(SUM(fs.line_total), 0), 2)              AS margem_bruta_pct
FROM dw.fact_sales fs
JOIN dw.dim_product dp ON fs.product_key = dp.product_key
GROUP BY dp.category_name
ORDER BY margem_bruta DESC;

-- KPI 10 — Novos clientes por período (mês da primeira compra)
CREATE OR REPLACE VIEW kpi.vw_kpi10_novos_clientes AS
WITH primeira_compra AS (
    SELECT customer_key, MIN(date_key) AS primeira_data_key
    FROM dw.fact_sales
    GROUP BY customer_key
)
SELECT dd.year       AS ano,
       dd.month      AS mes,
       dd.month_name AS nome_mes,
       COUNT(*)      AS qtd_novos_clientes
FROM primeira_compra pc
JOIN dw.dim_date dd ON pc.primeira_data_key = dd.date_key
GROUP BY dd.year, dd.month, dd.month_name
ORDER BY dd.year, dd.month;
