-- =====================================================================
-- Análise do banco de origem (OLTP AdventureWorks em PostgreSQL)
-- ---------------------------------------------------------------------
-- Consultas que reproduzem os números de docs/analise_oltp.md.
-- Rode no banco de ORIGEM (adventureworks, porta 5433), de preferência
-- antes do script 04 (que altera a origem). Nenhuma consulta altera dados.
--   docker compose exec aw-source psql -U postgres -d adventureworks
-- =====================================================================

-- 1) Tamanho do modelo: tabelas por schema e quantas têm a coluna modifieddate
--    (é ela que permite a carga incremental por watermark).
SELECT t.table_schema                                           AS schema,
       COUNT(*)                                                 AS tabelas,
       COUNT(*) FILTER (WHERE EXISTS (
           SELECT 1 FROM information_schema.columns c
           WHERE c.table_schema = t.table_schema
             AND c.table_name = t.table_name
             AND c.column_name = 'modifieddate'))               AS com_modifieddate
FROM information_schema.tables t
WHERE t.table_type = 'BASE TABLE'
  AND t.table_schema IN ('sales', 'production', 'person', 'purchasing', 'humanresources')
GROUP BY ROLLUP (t.table_schema)
ORDER BY t.table_schema NULLS LAST;

-- 2) Volumetria das tabelas usadas pelo DW
SELECT 'sales.salesorderdetail' AS tabela, COUNT(*) AS linhas FROM sales.salesorderdetail
UNION ALL SELECT 'sales.salesorderheader',         COUNT(*) FROM sales.salesorderheader
UNION ALL SELECT 'person.person',                  COUNT(*) FROM person.person
UNION ALL SELECT 'sales.customer',                 COUNT(*) FROM sales.customer
UNION ALL SELECT 'person.businessentityaddress',   COUNT(*) FROM person.businessentityaddress
UNION ALL SELECT 'sales.store',                    COUNT(*) FROM sales.store
UNION ALL SELECT 'production.product',             COUNT(*) FROM production.product
UNION ALL SELECT 'person.countryregion',           COUNT(*) FROM person.countryregion
UNION ALL SELECT 'person.stateprovince',           COUNT(*) FROM person.stateprovince
UNION ALL SELECT 'production.productsubcategory',  COUNT(*) FROM production.productsubcategory
UNION ALL SELECT 'sales.salesperson',              COUNT(*) FROM sales.salesperson
UNION ALL SELECT 'sales.specialoffer',             COUNT(*) FROM sales.specialoffer
UNION ALL SELECT 'sales.salesterritory',           COUNT(*) FROM sales.salesterritory
UNION ALL SELECT 'production.productcategory',     COUNT(*) FROM production.productcategory
ORDER BY linhas DESC;

-- 3) Período coberto pelos pedidos
SELECT MIN(orderdate)::date AS primeiro_pedido, MAX(orderdate)::date AS ultimo_pedido
FROM sales.salesorderheader;

-- 4) Achado 1: pedidos sem vendedor são exatamente os pedidos online
SELECT onlineorderflag                                  AS online,
       COUNT(*)                                         AS pedidos,
       COUNT(*) FILTER (WHERE salespersonid IS NULL)    AS sem_vendedor
FROM sales.salesorderheader
GROUP BY onlineorderflag;

-- 5) Achado 2: pedidos sem território (esperado: 0)
SELECT COUNT(*) AS pedidos_sem_territorio
FROM sales.salesorderheader
WHERE territoryid IS NULL;

-- 6) Achado 3: cliente pessoa, loja ou loja com contato
SELECT CASE WHEN personid IS NOT NULL AND storeid IS NOT NULL THEN 'loja com contato'
            WHEN storeid IS NOT NULL THEN 'loja'
            ELSE 'pessoa' END AS tipo_cliente,
       COUNT(*)               AS clientes
FROM sales.customer
GROUP BY 1
ORDER BY clientes DESC;

-- 7) Achado 4: entidades com mais de um endereço
SELECT COUNT(*) AS entidades_com_mais_de_um_endereco
FROM (SELECT businessentityid
      FROM person.businessentityaddress
      GROUP BY businessentityid
      HAVING COUNT(*) > 1) x;

-- 8) Achado 6: produtos sem subcategoria e produtos que aparecem em vendas
SELECT (SELECT COUNT(*) FROM production.product)                                  AS produtos,
       (SELECT COUNT(*) FROM production.product WHERE productsubcategoryid IS NULL) AS sem_subcategoria,
       (SELECT COUNT(DISTINCT productid) FROM sales.salesorderdetail)              AS vendidos;

-- 9) Achado 7: itens com desconto
SELECT COUNT(*) FILTER (WHERE unitpricediscount > 0)                         AS itens_com_desconto,
       ROUND(100.0 * COUNT(*) FILTER (WHERE unitpricediscount > 0) / COUNT(*), 1) AS pct
FROM sales.salesorderdetail;

-- 10) Quais tabelas apontam para quais (FKs), considerando as tabelas centrais do DW
SELECT tc.table_schema || '.' || tc.table_name   AS tabela_filha,
       ccu.table_schema || '.' || ccu.table_name AS tabela_pai,
       tc.constraint_name                        AS chave_estrangeira
FROM information_schema.table_constraints tc
JOIN information_schema.constraint_column_usage ccu
  ON ccu.constraint_name = tc.constraint_name AND ccu.constraint_schema = tc.constraint_schema
WHERE tc.constraint_type = 'FOREIGN KEY'
  AND tc.table_schema || '.' || tc.table_name IN
      ('sales.salesorderheader', 'sales.salesorderdetail', 'sales.customer',
       'production.product', 'production.productsubcategory')
GROUP BY 1, 2, 3
ORDER BY 1, 2;
