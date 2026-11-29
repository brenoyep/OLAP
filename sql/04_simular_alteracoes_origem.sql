-- =====================================================================
-- Simulação de alterações no OLTP (banco adventureworks) para demonstrar
-- a carga incremental. Rode no banco de ORIGEM e depois dispare a DAG
-- adventureworks_01_extracao (ela dispara a 02 e a 03):
--   docker compose exec -T aw-source psql -U postgres -d adventureworks < sql/04_simular_alteracoes_origem.sql
--
-- Resultado esperado no ciclo seguinte da pipeline:
--   * extract.production_product       -> 1 linha  (produto alterado)
--   * extract.sales_salesorderheader   -> 2 linhas (pedido novo + pedido alterado)
--   * extract.sales_salesorderdetail   -> 2 linhas (item novo + item alterado)
--   * demais extrações                 -> 0 linhas
--   * load_dimensions.dim_product      -> 1 linha atualizada
--   * load_fact_sales                  -> 1 inserida + 12 atualizadas
--     (todos os itens do pedido 43659 são reprocessados, porque o cabeçalho
--      do pedido mudou e ele também alimenta a fato: cliente, território, canal)
-- =====================================================================
BEGIN;

-- 1) Alteração cadastral: novo preço de tabela de um produto
UPDATE production.product
   SET listprice = listprice * 1.10,
       modifieddate = now()
 WHERE productid = 776;

-- 2) Alteração transacional: quantidade corrigida em um item já vendido
--    (o cabeçalho também é marcado como modificado, como faria o sistema)
UPDATE sales.salesorderdetail
   SET orderqty = orderqty + 1,
       modifieddate = now()
 WHERE salesorderid = 43659 AND salesorderdetailid = 1;

UPDATE sales.salesorderheader
   SET modifieddate = now()
 WHERE salesorderid = 43659;

-- 3) Pedido novo, com data de hoje, copiando cliente/endereços de um pedido existente
WITH novo AS (
    INSERT INTO sales.salesorderheader (
        orderdate, duedate, status, onlineorderflag, customerid, salespersonid,
        territoryid, billtoaddressid, shiptoaddressid, shipmethodid,
        subtotal, taxamt, freight, modifieddate
    )
    SELECT now(), now()::date + 7, 1, onlineorderflag, customerid, salespersonid,
           territoryid, billtoaddressid, shiptoaddressid, shipmethodid,
           0, 0, 0, now()
    FROM sales.salesorderheader
    WHERE salesorderid = 43659
    RETURNING salesorderid
)
INSERT INTO sales.salesorderdetail (
    salesorderid, orderqty, productid, specialofferid,
    unitprice, unitpricediscount, modifieddate
)
SELECT novo.salesorderid, 2, 776, 1, 2024.994, 0, now()
FROM novo;

COMMIT;
