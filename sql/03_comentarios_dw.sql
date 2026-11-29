-- =====================================================================
-- Dicionário de dados no catálogo do PostgreSQL (COMMENT ON)
-- ---------------------------------------------------------------------
-- Rodar depois do 01_ddl_data_warehouse.sql. É idempotente.
-- Consulta: \d+ dw.fact_sales   ou   SELECT * FROM dw.vw_dicionario_dados;
-- =====================================================================

-- ------------------------------ FATO --------------------------------
COMMENT ON TABLE dw.fact_sales IS
  'Fato de vendas. Grão: uma linha de item de pedido (Sales.SalesOrderDetail). Carga incremental por source_modified_date.';
COMMENT ON COLUMN dw.fact_sales.sales_key             IS 'Chave substituta da fato';
COMMENT ON COLUMN dw.fact_sales.date_key              IS 'FK dim_date: data do pedido (SalesOrderHeader.OrderDate) no formato YYYYMMDD';
COMMENT ON COLUMN dw.fact_sales.product_key           IS 'FK dim_product: versão do produto (SalesOrderDetail.ProductID) vigente na data do pedido (SCD Tipo 2)';
COMMENT ON COLUMN dw.fact_sales.customer_key          IS 'FK dim_customer: cliente do pedido (SalesOrderHeader.CustomerID)';
COMMENT ON COLUMN dw.fact_sales.territory_key         IS 'FK dim_sales_territory: território do pedido (SalesOrderHeader.TerritoryID)';
COMMENT ON COLUMN dw.fact_sales.sales_person_key      IS 'FK dim_sales_person: vendedor (SalesOrderHeader.SalesPersonID); -1 quando venda online sem vendedor';
COMMENT ON COLUMN dw.fact_sales.promotion_key         IS 'FK dim_promotion: oferta aplicada ao item (SalesOrderDetail.SpecialOfferID)';
COMMENT ON COLUMN dw.fact_sales.sales_order_id        IS 'Dimensão degenerada: número do pedido (permite contar pedidos e ticket médio)';
COMMENT ON COLUMN dw.fact_sales.sales_order_detail_id IS 'Dimensão degenerada: número da linha do pedido';
COMMENT ON COLUMN dw.fact_sales.order_qty             IS 'Métrica aditiva: quantidade vendida';
COMMENT ON COLUMN dw.fact_sales.unit_price            IS 'Métrica não aditiva: preço unitário praticado';
COMMENT ON COLUMN dw.fact_sales.unit_price_discount   IS 'Métrica não aditiva: desconto unitário em fração (0.10 = 10%)';
COMMENT ON COLUMN dw.fact_sales.line_total            IS 'Métrica aditiva: receita da linha = unit_price * (1 - unit_price_discount) * order_qty';
COMMENT ON COLUMN dw.fact_sales.standard_cost         IS 'Custo padrão unitário do produto no momento da carga (Production.Product.StandardCost)';
COMMENT ON COLUMN dw.fact_sales.online_order_flag     IS 'Canal: TRUE = venda online, FALSE = revenda (vendedor)';
COMMENT ON COLUMN dw.fact_sales.source_modified_date  IS 'Controle ETL: maior ModifiedDate entre item e cabeçalho do pedido';
COMMENT ON COLUMN dw.fact_sales.dw_load_date          IS 'Controle ETL: data/hora da última gravação no DW';

-- ---------------------------- DIMENSÕES -----------------------------
COMMENT ON TABLE dw.dim_date IS 'Dimensão calendário gerada pela ETL (não vem do OLTP). Uma linha por dia.';
COMMENT ON COLUMN dw.dim_date.date_key    IS 'Chave inteligente no formato YYYYMMDD';
COMMENT ON COLUMN dw.dim_date.full_date   IS 'Data completa';
COMMENT ON COLUMN dw.dim_date.day         IS 'Dia do mês (1-31)';
COMMENT ON COLUMN dw.dim_date.day_name    IS 'Nome do dia da semana em português';
COMMENT ON COLUMN dw.dim_date.day_of_week IS 'Dia da semana ISO: 1 = segunda ... 7 = domingo';
COMMENT ON COLUMN dw.dim_date.month       IS 'Mês (1-12)';
COMMENT ON COLUMN dw.dim_date.month_name  IS 'Nome do mês em português';
COMMENT ON COLUMN dw.dim_date.quarter     IS 'Trimestre (1-4)';
COMMENT ON COLUMN dw.dim_date.year        IS 'Ano';
COMMENT ON COLUMN dw.dim_date.is_weekend  IS 'TRUE para sábado e domingo';

COMMENT ON TABLE dw.dim_product IS 'Dimensão produto, com a hierarquia categoria > subcategoria desnormalizada. SCD Tipo 2 para preço de tabela, categoria e subcategoria (uma linha por versão); Tipo 1 para nome, código, cor e tamanho.';
COMMENT ON COLUMN dw.dim_product.product_key          IS 'Chave substituta (uma por versão do produto)';
COMMENT ON COLUMN dw.dim_product.product_id           IS 'Chave natural: Production.Product.ProductID (repete entre as versões)';
COMMENT ON COLUMN dw.dim_product.product_name         IS 'Production.Product.Name';
COMMENT ON COLUMN dw.dim_product.product_number       IS 'Production.Product.ProductNumber';
COMMENT ON COLUMN dw.dim_product.color                IS 'Production.Product.Color (pode ser nulo)';
COMMENT ON COLUMN dw.dim_product.size                 IS 'Production.Product.Size (pode ser nulo)';
COMMENT ON COLUMN dw.dim_product.category_name        IS 'Production.ProductCategory.Name (nulo para produtos sem subcategoria)';
COMMENT ON COLUMN dw.dim_product.subcategory_name     IS 'Production.ProductSubcategory.Name';
COMMENT ON COLUMN dw.dim_product.list_price           IS 'Preço de tabela da versão (Production.Product.ListPrice). Atributo SCD Tipo 2';
COMMENT ON COLUMN dw.dim_product.valid_from           IS 'SCD 2: início da vigência da versão (1900-01-01 na 1ª versão; ModifiedDate da alteração nas seguintes)';
COMMENT ON COLUMN dw.dim_product.valid_to             IS 'SCD 2: fim da vigência, exclusivo (9999-12-31 na versão vigente)';
COMMENT ON COLUMN dw.dim_product.is_current           IS 'SCD 2: TRUE na versão vigente (no máximo uma por produto)';
COMMENT ON COLUMN dw.dim_product.version              IS 'SCD 2: número da versão do produto (1, 2, ...)';
COMMENT ON COLUMN dw.dim_product.source_modified_date IS 'Controle ETL: maior ModifiedDate entre produto, subcategoria e categoria';
COMMENT ON COLUMN dw.dim_product.dw_load_date         IS 'Controle ETL: data/hora da última gravação no DW';

COMMENT ON TABLE dw.dim_customer IS 'Dimensão cliente (pessoa física ou loja revendedora) com localização desnormalizada. SCD Tipo 1.';
COMMENT ON COLUMN dw.dim_customer.customer_key         IS 'Chave substituta';
COMMENT ON COLUMN dw.dim_customer.customer_id          IS 'Chave natural: Sales.Customer.CustomerID';
COMMENT ON COLUMN dw.dim_customer.person_name          IS 'Nome da pessoa física (Person.Person); nulo quando o cliente é loja';
COMMENT ON COLUMN dw.dim_customer.store_name           IS 'Nome da loja (Sales.Store.Name); nulo quando o cliente é pessoa física';
COMMENT ON COLUMN dw.dim_customer.account_number       IS 'Sales.Customer.AccountNumber';
COMMENT ON COLUMN dw.dim_customer.city                 IS 'Person.Address.City do primeiro endereço do cliente';
COMMENT ON COLUMN dw.dim_customer.state_province       IS 'Person.StateProvince.Name';
COMMENT ON COLUMN dw.dim_customer.country_region       IS 'Person.CountryRegion.Name';
COMMENT ON COLUMN dw.dim_customer.source_modified_date IS 'Controle ETL: Sales.Customer.ModifiedDate';
COMMENT ON COLUMN dw.dim_customer.dw_load_date         IS 'Controle ETL: data/hora da última gravação no DW';

COMMENT ON TABLE dw.dim_sales_territory IS 'Dimensão território de vendas. SCD Tipo 1.';
COMMENT ON COLUMN dw.dim_sales_territory.territory_key       IS 'Chave substituta';
COMMENT ON COLUMN dw.dim_sales_territory.territory_id        IS 'Chave natural: Sales.SalesTerritory.TerritoryID';
COMMENT ON COLUMN dw.dim_sales_territory.territory_name      IS 'Sales.SalesTerritory.Name';
COMMENT ON COLUMN dw.dim_sales_territory.country_region_code IS 'Código do país (Sales.SalesTerritory.CountryRegionCode)';
COMMENT ON COLUMN dw.dim_sales_territory.territory_group     IS 'Grupo/continente (Sales.SalesTerritory.Group)';

COMMENT ON TABLE dw.dim_sales_person IS 'Dimensão vendedor, com membro desconhecido -1 para vendas online. SCD Tipo 1.';
COMMENT ON COLUMN dw.dim_sales_person.sales_person_key  IS 'Chave substituta (-1 = membro desconhecido)';
COMMENT ON COLUMN dw.dim_sales_person.sales_person_id   IS 'Chave natural: Sales.SalesPerson.BusinessEntityID (nulo no membro -1)';
COMMENT ON COLUMN dw.dim_sales_person.full_name         IS 'Nome do vendedor (Person.Person)';
COMMENT ON COLUMN dw.dim_sales_person.sales_quota       IS 'Meta de vendas atual (Sales.SalesPerson.SalesQuota)';
COMMENT ON COLUMN dw.dim_sales_person.is_unknown_member IS 'TRUE apenas no registro -1 (venda online / sem vendedor)';

COMMENT ON TABLE dw.dim_promotion IS 'Dimensão promoção/oferta especial. SCD Tipo 1.';
COMMENT ON COLUMN dw.dim_promotion.promotion_key      IS 'Chave substituta';
COMMENT ON COLUMN dw.dim_promotion.special_offer_id   IS 'Chave natural: Sales.SpecialOffer.SpecialOfferID';
COMMENT ON COLUMN dw.dim_promotion.description        IS 'Sales.SpecialOffer.Description';
COMMENT ON COLUMN dw.dim_promotion.discount_pct       IS 'Percentual de desconto em fração (Sales.SpecialOffer.DiscountPct)';
COMMENT ON COLUMN dw.dim_promotion.promotion_type     IS 'Sales.SpecialOffer.Type';
COMMENT ON COLUMN dw.dim_promotion.promotion_category IS 'Sales.SpecialOffer.Category';

-- ------------------------- CONTROLE DA ETL --------------------------
COMMENT ON TABLE staging.etl_control IS 'Watermark da carga incremental: maior ModifiedDate já extraído por tabela de origem';
COMMENT ON COLUMN staging.etl_control.source_table             IS 'Tabela de origem no OLTP (schema.tabela)';
COMMENT ON COLUMN staging.etl_control.last_extracted_timestamp IS 'Maior ModifiedDate extraído com sucesso';
COMMENT ON COLUMN staging.etl_control.last_run_datetime        IS 'Data/hora da última extração';
COMMENT ON COLUMN staging.etl_control.rows_processed           IS 'Linhas extraídas na última execução';

COMMENT ON TABLE staging.etl_audit IS 'Auditoria: linhas processadas por task em cada ciclo da pipeline (as 3 DAGs compartilham o run_id)';
COMMENT ON COLUMN staging.etl_audit.dag_run_id     IS 'run_id da execução do Airflow';
COMMENT ON COLUMN staging.etl_audit.step           IS 'Etapa: extract, load_dimension ou load_fact';
COMMENT ON COLUMN staging.etl_audit.object_name    IS 'Tabela de origem ou de destino processada';
COMMENT ON COLUMN staging.etl_audit.rows_affected  IS 'Linhas inseridas/atualizadas';
COMMENT ON COLUMN staging.etl_audit.watermark_from IS 'Watermark antes da extração';
COMMENT ON COLUMN staging.etl_audit.watermark_to   IS 'Watermark depois da extração';
COMMENT ON COLUMN staging.etl_audit.logged_at      IS 'Data/hora do registro';

COMMENT ON TABLE staging.dq_check_results IS 'Resultado das verificações de qualidade (task data_quality_checks), uma linha por verificação e execução';
COMMENT ON COLUMN staging.dq_check_results.dag_run_id  IS 'Ciclo da pipeline (run_id do Airflow, igual nas 3 DAGs)';
COMMENT ON COLUMN staging.dq_check_results.check_name  IS 'Nome curto da verificação';
COMMENT ON COLUMN staging.dq_check_results.description IS 'O que a verificação procura';
COMMENT ON COLUMN staging.dq_check_results.found_value IS 'Valor encontrado (0 = nenhum problema)';
COMMENT ON COLUMN staging.dq_check_results.passed      IS 'TRUE se a verificação passou';
COMMENT ON COLUMN staging.dq_check_results.checked_at  IS 'Data/hora da verificação';

-- ------------- View para exibir o dicionário (ex.: no artigo) ----------
CREATE OR REPLACE VIEW dw.vw_dicionario_dados AS
SELECT c.table_schema || '.' || c.table_name          AS tabela,
       c.ordinal_position                              AS ordem,
       c.column_name                                   AS coluna,
       CASE WHEN c.character_maximum_length IS NOT NULL
            THEN c.data_type || '(' || c.character_maximum_length || ')'
            WHEN c.data_type = 'numeric'
            THEN 'numeric(' || c.numeric_precision || ',' || c.numeric_scale || ')'
            ELSE c.data_type END                       AS tipo,
       c.is_nullable                                   AS aceita_nulo,
       col_description(format('%I.%I', c.table_schema, c.table_name)::regclass,
                       c.ordinal_position)             AS descricao
FROM information_schema.columns c
WHERE c.table_schema = 'dw'
  AND c.table_name IN ('fact_sales', 'dim_date', 'dim_product', 'dim_customer',
                       'dim_sales_territory', 'dim_sales_person', 'dim_promotion')
ORDER BY c.table_name = 'fact_sales' DESC, c.table_name, c.ordinal_position;

COMMENT ON VIEW dw.vw_dicionario_dados IS 'Dicionário de dados do Star Schema gerado a partir do catálogo';
