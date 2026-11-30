-- =====================================================================
-- Operações OLAP sobre o Star Schema (consultas de análise)
-- ---------------------------------------------------------------------
-- Os 10 KPIs (sql/02_kpis.sql) respondem perguntas fixas. Este arquivo
-- mostra como o mesmo cubo (fato de vendas + dimensões) é "navegado" com
-- as operações clássicas de OLAP:
--
--   1. Roll-up     subir de nível na hierarquia (mês -> trimestre -> ano -> total)
--   2. Drill-down  descer de nível (categoria -> subcategoria -> produto)
--   3. Slice       fixar UM valor de uma dimensão (só o ano de 2024)
--   4. Dice        fixar valores em VÁRIAS dimensões (sub-cubo)
--   5. Pivot       girar o cubo: valores de uma dimensão viram colunas
--   6. Cube        todos os subtotais de duas dimensões de uma vez
--   7. Ranking     posição de cada item dentro do seu grupo (funções de janela)
--   8. Comparação  mesmo período do ano anterior (crescimento ano a ano)
--
-- Rode no banco do DW (adworks_dw, porta 5439), uma consulta de cada vez,
-- depois de pelo menos um ciclo completo da pipeline. Nenhuma consulta altera dados.
-- Receita = SUM(line_total). Os dados vão de maio/2022 a junho/2025.
-- Se o script 04 já foi rodado, aparece também uma venda pequena no ano
-- atual (o pedido novo criado pela simulação); isso é esperado.
-- =====================================================================


-- 1) ROLL-UP na hierarquia de tempo: ano > trimestre > mês.
--    ROLLUP gera, além das linhas por mês, o subtotal de cada trimestre,
--    de cada ano e o total geral. GROUPING() = 1 indica a linha de subtotal.
SELECT CASE WHEN GROUPING(dd.year) = 1    THEN 'TOTAL GERAL'
            WHEN GROUPING(dd.quarter) = 1 THEN 'Total do ano'
            WHEN GROUPING(dd.month) = 1   THEN 'Total do trimestre'
            ELSE 'Mês' END              AS nivel,
       dd.year                          AS ano,
       dd.quarter                       AS trimestre,
       dd.month                         AS mes,
       ROUND(SUM(fs.line_total), 2)     AS receita
FROM dw.fact_sales fs
JOIN dw.dim_date dd ON dd.date_key = fs.date_key
GROUP BY ROLLUP (dd.year, dd.quarter, dd.month)
ORDER BY dd.year NULLS LAST, dd.quarter NULLS LAST, dd.month NULLS LAST;


-- 2) DRILL-DOWN na hierarquia de produto: categoria > subcategoria > produto.
--    2a) nível mais alto: receita por categoria
SELECT COALESCE(dp.category_name, 'Sem categoria') AS categoria,
       ROUND(SUM(fs.line_total), 2)                AS receita
FROM dw.fact_sales fs
JOIN dw.dim_product dp ON dp.product_key = fs.product_key
GROUP BY 1
ORDER BY receita DESC;

--    2b) descendo um nível dentro de 'Bikes': receita por subcategoria
SELECT dp.subcategory_name           AS subcategoria,
       ROUND(SUM(fs.line_total), 2)  AS receita
FROM dw.fact_sales fs
JOIN dw.dim_product dp ON dp.product_key = fs.product_key
WHERE dp.category_name = 'Bikes'
GROUP BY dp.subcategory_name
ORDER BY receita DESC;

--    2c) descendo mais um nível dentro de 'Road Bikes': os 10 produtos de maior receita
SELECT dp.product_name               AS produto,
       SUM(fs.order_qty)             AS quantidade,
       ROUND(SUM(fs.line_total), 2)  AS receita
FROM dw.fact_sales fs
JOIN dw.dim_product dp ON dp.product_key = fs.product_key
WHERE dp.category_name = 'Bikes' AND dp.subcategory_name = 'Road Bikes'
GROUP BY dp.product_name
ORDER BY receita DESC
LIMIT 10;


-- 3) SLICE: uma "fatia" do cubo fixando só a dimensão tempo (ano de 2024).
--    Receita de 2024 por grupo de território.
SELECT dt.territory_group                    AS grupo_territorio,
       COUNT(DISTINCT fs.sales_order_id)     AS pedidos,
       ROUND(SUM(fs.line_total), 2)          AS receita
FROM dw.fact_sales fs
JOIN dw.dim_date dd            ON dd.date_key = fs.date_key
JOIN dw.dim_sales_territory dt ON dt.territory_key = fs.territory_key
WHERE dd.year = 2024
GROUP BY dt.territory_group
ORDER BY receita DESC;


-- 4) DICE: um sub-cubo fixando valores em três dimensões ao mesmo tempo:
--    tempo (2023 e 2024), produto (Bikes e Accessories) e território (North America).
SELECT dd.year                        AS ano,
       dp.category_name               AS categoria,
       dt.territory_name              AS territorio,
       ROUND(SUM(fs.line_total), 2)   AS receita
FROM dw.fact_sales fs
JOIN dw.dim_date dd            ON dd.date_key = fs.date_key
JOIN dw.dim_product dp         ON dp.product_key = fs.product_key
JOIN dw.dim_sales_territory dt ON dt.territory_key = fs.territory_key
WHERE dd.year IN (2023, 2024)
  AND dp.category_name IN ('Bikes', 'Accessories')
  AND dt.territory_group = 'North America'
GROUP BY dd.year, dp.category_name, dt.territory_name
ORDER BY dd.year, dp.category_name, receita DESC;


-- 5) PIVOT: as categorias viram colunas e os anos ficam nas linhas
--    (formato de tabela dinâmica do Excel). FILTER escolhe o que entra em cada coluna.
SELECT dd.year AS ano,
       ROUND(SUM(fs.line_total) FILTER (WHERE dp.category_name = 'Bikes'), 2)       AS bikes,
       ROUND(SUM(fs.line_total) FILTER (WHERE dp.category_name = 'Components'), 2)  AS components,
       ROUND(SUM(fs.line_total) FILTER (WHERE dp.category_name = 'Clothing'), 2)    AS clothing,
       ROUND(SUM(fs.line_total) FILTER (WHERE dp.category_name = 'Accessories'), 2) AS accessories,
       ROUND(SUM(fs.line_total), 2)                                                  AS total_ano
FROM dw.fact_sales fs
JOIN dw.dim_date dd    ON dd.date_key = fs.date_key
JOIN dw.dim_product dp ON dp.product_key = fs.product_key
GROUP BY dd.year
ORDER BY dd.year;


-- 6) CUBE: todos os subtotais de canal x grupo de território numa consulta só
--    (canal sozinho, território sozinho, os dois combinados e o total geral).
SELECT CASE WHEN GROUPING(fs.online_order_flag) = 1 THEN '(todos)'
            WHEN fs.online_order_flag THEN 'Online' ELSE 'Revenda' END AS canal,
       COALESCE(dt.territory_group, '(todos)')                          AS grupo_territorio,
       ROUND(SUM(fs.line_total), 2)                                     AS receita
FROM dw.fact_sales fs
JOIN dw.dim_sales_territory dt ON dt.territory_key = fs.territory_key
GROUP BY CUBE (fs.online_order_flag, dt.territory_group)
ORDER BY GROUPING(fs.online_order_flag), canal,
         GROUPING(dt.territory_group), receita DESC;


-- 7) RANKING: os 3 produtos de maior receita dentro de cada categoria
--    e a participação de cada um na receita da sua categoria.
SELECT categoria, posicao, produto, receita, pct_da_categoria
FROM (
    SELECT dp.category_name                                       AS categoria,
           dp.product_name                                        AS produto,
           ROUND(SUM(fs.line_total), 2)                           AS receita,
           RANK() OVER (PARTITION BY dp.category_name
                        ORDER BY SUM(fs.line_total) DESC)         AS posicao,
           ROUND(100 * SUM(fs.line_total)
                 / SUM(SUM(fs.line_total)) OVER (PARTITION BY dp.category_name), 1)
                                                                  AS pct_da_categoria
    FROM dw.fact_sales fs
    JOIN dw.dim_product dp ON dp.product_key = fs.product_key
    WHERE dp.category_name IS NOT NULL
    GROUP BY dp.category_name, dp.product_name
) r
WHERE posicao <= 3
ORDER BY categoria, posicao;


-- 8) COMPARAÇÃO COM O ANO ANTERIOR: receita de cada trimestre contra o mesmo
--    trimestre do ano anterior (LAG sobre a série ordenada por ano).
SELECT ano, trimestre, receita,
       LAG(receita) OVER (PARTITION BY trimestre ORDER BY ano)       AS receita_ano_anterior,
       ROUND(100 * (receita / NULLIF(LAG(receita) OVER (PARTITION BY trimestre ORDER BY ano), 0) - 1), 1)
                                                                     AS crescimento_pct
FROM (
    SELECT dd.year AS ano, dd.quarter AS trimestre, ROUND(SUM(fs.line_total), 2) AS receita
    FROM dw.fact_sales fs
    JOIN dw.dim_date dd ON dd.date_key = fs.date_key
    GROUP BY dd.year, dd.quarter
) t
ORDER BY ano, trimestre;
