-- =====================================================================
-- DDL do Data Warehouse AdventureWorks (Star Schema) - PostgreSQL
-- ---------------------------------------------------------------------
-- Script idempotente: pode ser executado várias vezes sem apagar dados.
-- É executado automaticamente pela task `ensure_dw_schema` da DAG adventureworks_01_extracao.
-- Para recriar tudo do zero, rode antes o 00_reset_dw.sql.
-- =====================================================================

CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS dw;
CREATE SCHEMA IF NOT EXISTS kpi;

COMMENT ON SCHEMA staging IS 'Área intermediária: cópia incremental das tabelas do OLTP e controle da ETL';
COMMENT ON SCHEMA dw      IS 'Data Warehouse dimensional - Star Schema de vendas AdventureWorks';
COMMENT ON SCHEMA kpi     IS 'Views com o cálculo dos 10 indicadores (KPIs)';

-- ---------------------------------------------------------------------
-- STAGING (espelho das colunas usadas do OLTP)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS staging.stg_sales_order_header (
    sales_order_id     INT PRIMARY KEY,
    order_date         TIMESTAMP NOT NULL,
    customer_id        INT NOT NULL,
    sales_person_id    INT NULL,
    territory_id       INT NULL,
    online_order_flag  BOOLEAN NOT NULL,
    modified_date      TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS staging.stg_sales_order_detail (
    sales_order_id        INT NOT NULL,
    sales_order_detail_id INT NOT NULL,
    product_id            INT NOT NULL,
    special_offer_id      INT NOT NULL,
    order_qty             SMALLINT NOT NULL,
    unit_price            NUMERIC(19,4) NOT NULL,
    unit_price_discount   NUMERIC(10,4) NOT NULL DEFAULT 0,
    line_total            NUMERIC(19,4) NOT NULL,
    modified_date         TIMESTAMP NOT NULL,
    PRIMARY KEY (sales_order_id, sales_order_detail_id)
);

CREATE TABLE IF NOT EXISTS staging.stg_product (
    product_id             INT PRIMARY KEY,
    product_name           VARCHAR(100) NOT NULL,
    product_number         VARCHAR(25) NOT NULL,
    color                  VARCHAR(15),
    size                   VARCHAR(10),
    standard_cost          NUMERIC(19,4) NOT NULL,
    list_price             NUMERIC(19,4) NOT NULL,
    product_subcategory_id INT NULL,
    modified_date          TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS staging.stg_product_subcategory (
    product_subcategory_id INT PRIMARY KEY,
    product_category_id    INT NOT NULL,
    name                   VARCHAR(50) NOT NULL,
    modified_date          TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS staging.stg_product_category (
    product_category_id INT PRIMARY KEY,
    name                VARCHAR(50) NOT NULL,
    modified_date       TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS staging.stg_customer (
    customer_id    INT PRIMARY KEY,
    person_id      INT NULL,
    store_id       INT NULL,
    account_number VARCHAR(15) NOT NULL,
    modified_date  TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS staging.stg_person (
    business_entity_id INT PRIMARY KEY,
    first_name         VARCHAR(50) NOT NULL,
    last_name          VARCHAR(50) NOT NULL,
    modified_date      TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS staging.stg_store (
    business_entity_id INT PRIMARY KEY,
    name               VARCHAR(150) NOT NULL,
    modified_date      TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS staging.stg_address (
    address_id        INT PRIMARY KEY,
    city              VARCHAR(30) NOT NULL,
    state_province_id INT NOT NULL,
    modified_date     TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS staging.stg_business_entity_address (
    business_entity_id INT NOT NULL,
    address_id         INT NOT NULL,
    modified_date      TIMESTAMP NOT NULL,
    PRIMARY KEY (business_entity_id, address_id)
);

CREATE TABLE IF NOT EXISTS staging.stg_state_province (
    state_province_id   INT PRIMARY KEY,
    name                VARCHAR(50) NOT NULL,
    country_region_code VARCHAR(3) NOT NULL,
    modified_date       TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS staging.stg_country_region (
    country_region_code VARCHAR(3) PRIMARY KEY,
    name                VARCHAR(50) NOT NULL,
    modified_date       TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS staging.stg_sales_territory (
    territory_id        INT PRIMARY KEY,
    name                VARCHAR(50) NOT NULL,
    country_region_code VARCHAR(3) NOT NULL,
    territory_group     VARCHAR(50) NOT NULL,
    modified_date       TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS staging.stg_sales_person (
    business_entity_id INT PRIMARY KEY,
    sales_quota        NUMERIC(19,4),
    modified_date      TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS staging.stg_special_offer (
    special_offer_id INT PRIMARY KEY,
    description      VARCHAR(255) NOT NULL,
    discount_pct     NUMERIC(10,4) NOT NULL,
    type             VARCHAR(50),
    category         VARCHAR(50),
    modified_date    TIMESTAMP NOT NULL
);

-- ---------------------------------------------------------------------
-- CONTROLE DA ETL INCREMENTAL
-- ---------------------------------------------------------------------
-- Watermark por tabela de origem: maior ModifiedDate já extraído.
CREATE TABLE IF NOT EXISTS staging.etl_control (
    source_table             VARCHAR(100) PRIMARY KEY,
    last_extracted_timestamp TIMESTAMP NOT NULL DEFAULT '1900-01-01',
    last_run_datetime        TIMESTAMP,
    rows_processed           INT DEFAULT 0
);

-- Auditoria: quantas linhas cada task processou em cada ciclo (as 3 DAGs usam o mesmo run_id).
CREATE TABLE IF NOT EXISTS staging.etl_audit (
    audit_id       BIGSERIAL PRIMARY KEY,
    dag_run_id     VARCHAR(250) NOT NULL,
    step           VARCHAR(30)  NOT NULL,   -- extract | load_dimension | load_fact
    object_name    VARCHAR(100) NOT NULL,
    rows_affected  INT NOT NULL,
    watermark_from TIMESTAMP,
    watermark_to   TIMESTAMP,
    logged_at      TIMESTAMP NOT NULL DEFAULT now()
);

-- Resultado de cada verificação de qualidade, por ciclo (DAG 03).
CREATE TABLE IF NOT EXISTS staging.dq_check_results (
    check_id     BIGSERIAL PRIMARY KEY,
    dag_run_id   VARCHAR(250) NOT NULL,
    check_name   VARCHAR(100) NOT NULL,
    description  VARCHAR(300) NOT NULL,
    found_value  NUMERIC NOT NULL,          -- valor encontrado (0 = sem problema)
    passed       BOOLEAN NOT NULL,
    checked_at   TIMESTAMP NOT NULL DEFAULT now()
);

INSERT INTO staging.etl_control (source_table) VALUES
    ('sales.salesorderheader'),
    ('sales.salesorderdetail'),
    ('production.product'),
    ('production.productsubcategory'),
    ('production.productcategory'),
    ('sales.customer'),
    ('person.person'),
    ('sales.store'),
    ('person.address'),
    ('person.businessentityaddress'),
    ('person.stateprovince'),
    ('person.countryregion'),
    ('sales.salesterritory'),
    ('sales.salesperson'),
    ('sales.specialoffer')
ON CONFLICT (source_table) DO NOTHING;

-- ---------------------------------------------------------------------
-- DIMENSÕES
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dw.dim_date (
    date_key    INT PRIMARY KEY,           -- YYYYMMDD
    full_date   DATE NOT NULL UNIQUE,
    day         SMALLINT NOT NULL,
    day_name    VARCHAR(15) NOT NULL,
    day_of_week SMALLINT NOT NULL,         -- ISO: 1 = segunda ... 7 = domingo
    month       SMALLINT NOT NULL,
    month_name  VARCHAR(15) NOT NULL,
    quarter     SMALLINT NOT NULL,
    year        SMALLINT NOT NULL,
    is_weekend  BOOLEAN NOT NULL
);

-- dim_product é SCD Tipo 2 (híbrida): mudanças de preço de tabela, categoria
-- ou subcategoria criam uma nova versão (nova linha, nova product_key);
-- correções de nome, código, cor e tamanho sobrescrevem todas as versões (Tipo 1).
-- Vigência no intervalo [valid_from, valid_to).
CREATE TABLE IF NOT EXISTS dw.dim_product (
    product_key          SERIAL PRIMARY KEY,
    product_id           INT NOT NULL,             -- chave natural (repete entre versões)
    product_name         VARCHAR(100) NOT NULL,
    product_number       VARCHAR(25) NOT NULL,
    color                VARCHAR(15),
    size                 VARCHAR(10),
    category_name        VARCHAR(50),
    subcategory_name     VARCHAR(50),
    list_price           NUMERIC(19,4),
    valid_from           TIMESTAMP NOT NULL DEFAULT '1900-01-01',
    valid_to             TIMESTAMP NOT NULL DEFAULT '9999-12-31',
    is_current           BOOLEAN   NOT NULL DEFAULT TRUE,
    version              SMALLINT  NOT NULL DEFAULT 1,
    source_modified_date TIMESTAMP NOT NULL,
    dw_load_date         TIMESTAMP NOT NULL DEFAULT now()
);

-- Migração de um DW criado antes do SCD Tipo 2 (dim_product era SCD Tipo 1)
ALTER TABLE dw.dim_product DROP CONSTRAINT IF EXISTS dim_product_product_id_key;
ALTER TABLE dw.dim_product ADD COLUMN IF NOT EXISTS valid_from TIMESTAMP NOT NULL DEFAULT '1900-01-01';
ALTER TABLE dw.dim_product ADD COLUMN IF NOT EXISTS valid_to   TIMESTAMP NOT NULL DEFAULT '9999-12-31';
ALTER TABLE dw.dim_product ADD COLUMN IF NOT EXISTS is_current BOOLEAN   NOT NULL DEFAULT TRUE;
ALTER TABLE dw.dim_product ADD COLUMN IF NOT EXISTS version    SMALLINT  NOT NULL DEFAULT 1;

-- No máximo uma versão vigente por produto; busca da versão pela data da venda
CREATE UNIQUE INDEX IF NOT EXISTS uq_dim_product_current
    ON dw.dim_product(product_id) WHERE is_current;
CREATE UNIQUE INDEX IF NOT EXISTS uq_dim_product_version
    ON dw.dim_product(product_id, version);
CREATE INDEX IF NOT EXISTS idx_dim_product_validity
    ON dw.dim_product(product_id, valid_from, valid_to);

CREATE TABLE IF NOT EXISTS dw.dim_customer (
    customer_key         SERIAL PRIMARY KEY,
    customer_id          INT NOT NULL UNIQUE,      -- chave natural
    person_name          VARCHAR(150),
    store_name           VARCHAR(150),
    account_number       VARCHAR(15),
    city                 VARCHAR(30),
    state_province       VARCHAR(50),
    country_region       VARCHAR(50),
    source_modified_date TIMESTAMP NOT NULL,
    dw_load_date         TIMESTAMP NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS dw.dim_sales_territory (
    territory_key       SERIAL PRIMARY KEY,
    territory_id        INT NOT NULL UNIQUE,       -- chave natural
    territory_name      VARCHAR(50) NOT NULL,
    country_region_code VARCHAR(3),
    territory_group     VARCHAR(50)
);

CREATE TABLE IF NOT EXISTS dw.dim_sales_person (
    sales_person_key  SERIAL PRIMARY KEY,
    sales_person_id   INT UNIQUE,                  -- chave natural (NULL no membro desconhecido)
    full_name         VARCHAR(150),
    sales_quota       NUMERIC(19,4),
    is_unknown_member BOOLEAN NOT NULL DEFAULT FALSE
);

-- Membro desconhecido: pedidos online não têm vendedor.
INSERT INTO dw.dim_sales_person (sales_person_key, sales_person_id, full_name, sales_quota, is_unknown_member)
VALUES (-1, NULL, 'N/A - Venda Online', NULL, TRUE)
ON CONFLICT (sales_person_key) DO NOTHING;

CREATE TABLE IF NOT EXISTS dw.dim_promotion (
    promotion_key      SERIAL PRIMARY KEY,
    special_offer_id   INT NOT NULL UNIQUE,        -- chave natural
    description        VARCHAR(255),
    discount_pct       NUMERIC(10,4),
    promotion_type     VARCHAR(50),
    promotion_category VARCHAR(50)
);

-- ---------------------------------------------------------------------
-- FATO  (grão: uma linha de item de pedido de venda)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dw.fact_sales (
    sales_key             BIGSERIAL PRIMARY KEY,

    date_key              INT NOT NULL REFERENCES dw.dim_date(date_key),
    product_key           INT NOT NULL REFERENCES dw.dim_product(product_key),
    customer_key          INT NOT NULL REFERENCES dw.dim_customer(customer_key),
    territory_key         INT NOT NULL REFERENCES dw.dim_sales_territory(territory_key),
    sales_person_key      INT NOT NULL REFERENCES dw.dim_sales_person(sales_person_key),
    promotion_key         INT NOT NULL REFERENCES dw.dim_promotion(promotion_key),

    sales_order_id        INT NOT NULL,            -- dimensão degenerada
    sales_order_detail_id INT NOT NULL,            -- dimensão degenerada

    order_qty             SMALLINT NOT NULL,
    unit_price            NUMERIC(19,4) NOT NULL,
    unit_price_discount   NUMERIC(10,4) NOT NULL DEFAULT 0,
    line_total            NUMERIC(19,4) NOT NULL,
    standard_cost         NUMERIC(19,4) NOT NULL,
    online_order_flag     BOOLEAN NOT NULL,

    source_modified_date  TIMESTAMP NOT NULL,      -- maior ModifiedDate entre cabeçalho e item
    dw_load_date          TIMESTAMP NOT NULL DEFAULT now(),

    CONSTRAINT uq_fact_sales_natural_key UNIQUE (sales_order_id, sales_order_detail_id)
);

CREATE INDEX IF NOT EXISTS idx_fact_sales_date        ON dw.fact_sales(date_key);
CREATE INDEX IF NOT EXISTS idx_fact_sales_product     ON dw.fact_sales(product_key);
CREATE INDEX IF NOT EXISTS idx_fact_sales_customer    ON dw.fact_sales(customer_key);
CREATE INDEX IF NOT EXISTS idx_fact_sales_territory   ON dw.fact_sales(territory_key);
CREATE INDEX IF NOT EXISTS idx_fact_sales_salesperson ON dw.fact_sales(sales_person_key);
CREATE INDEX IF NOT EXISTS idx_fact_sales_promotion   ON dw.fact_sales(promotion_key);
