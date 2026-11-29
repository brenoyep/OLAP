"""
Mapeamento das tabelas de origem (OLTP AdventureWorks no PostgreSQL) para
as tabelas de staging do Data Warehouse.

Cada extração lê apenas as linhas com ModifiedDate maior que o watermark
salvo em staging.etl_control (carga incremental).
"""

EXTRACTIONS = {
    "sales.salesorderheader": {
        "staging_table": "staging.stg_sales_order_header",
        "pk_columns": ["sales_order_id"],
        "select": """
            SELECT salesorderid, orderdate, customerid, salespersonid,
                   territoryid, onlineorderflag, modifieddate
            FROM sales.salesorderheader
        """,
        "columns": ["sales_order_id", "order_date", "customer_id",
                    "sales_person_id", "territory_id", "online_order_flag",
                    "modified_date"],
    },
    "sales.salesorderdetail": {
        "staging_table": "staging.stg_sales_order_detail",
        "pk_columns": ["sales_order_id", "sales_order_detail_id"],
        # Na versão PostgreSQL do AdventureWorks não existe a coluna calculada
        # LineTotal; ela é derivada aqui (transformação na extração).
        "select": """
            SELECT salesorderid, salesorderdetailid, productid, specialofferid,
                   orderqty, unitprice, unitpricediscount,
                   ROUND(orderqty * unitprice * (1 - unitpricediscount), 4) AS linetotal,
                   modifieddate
            FROM sales.salesorderdetail
        """,
        "columns": ["sales_order_id", "sales_order_detail_id", "product_id",
                    "special_offer_id", "order_qty", "unit_price",
                    "unit_price_discount", "line_total", "modified_date"],
    },
    "production.product": {
        "staging_table": "staging.stg_product",
        "pk_columns": ["product_id"],
        "select": """
            SELECT productid, name, productnumber, color, size,
                   standardcost, listprice, productsubcategoryid, modifieddate
            FROM production.product
        """,
        "columns": ["product_id", "product_name", "product_number", "color",
                    "size", "standard_cost", "list_price",
                    "product_subcategory_id", "modified_date"],
    },
    "production.productsubcategory": {
        "staging_table": "staging.stg_product_subcategory",
        "pk_columns": ["product_subcategory_id"],
        "select": """
            SELECT productsubcategoryid, productcategoryid, name, modifieddate
            FROM production.productsubcategory
        """,
        "columns": ["product_subcategory_id", "product_category_id", "name",
                    "modified_date"],
    },
    "production.productcategory": {
        "staging_table": "staging.stg_product_category",
        "pk_columns": ["product_category_id"],
        "select": """
            SELECT productcategoryid, name, modifieddate
            FROM production.productcategory
        """,
        "columns": ["product_category_id", "name", "modified_date"],
    },
    "sales.customer": {
        "staging_table": "staging.stg_customer",
        "pk_columns": ["customer_id"],
        "select": """
            -- AccountNumber é coluna calculada no SQL Server; recriada aqui
            SELECT customerid, personid, storeid,
                   'AW' || LPAD(customerid::TEXT, 8, '0') AS accountnumber,
                   modifieddate
            FROM sales.customer
        """,
        "columns": ["customer_id", "person_id", "store_id", "account_number",
                    "modified_date"],
    },
    "person.person": {
        "staging_table": "staging.stg_person",
        "pk_columns": ["business_entity_id"],
        "select": """
            SELECT businessentityid, firstname, lastname, modifieddate
            FROM person.person
        """,
        "columns": ["business_entity_id", "first_name", "last_name",
                    "modified_date"],
    },
    "sales.store": {
        "staging_table": "staging.stg_store",
        "pk_columns": ["business_entity_id"],
        "select": """
            SELECT businessentityid, name, modifieddate
            FROM sales.store
        """,
        "columns": ["business_entity_id", "name", "modified_date"],
    },
    "person.address": {
        "staging_table": "staging.stg_address",
        "pk_columns": ["address_id"],
        "select": """
            SELECT addressid, city, stateprovinceid, modifieddate
            FROM person.address
        """,
        "columns": ["address_id", "city", "state_province_id", "modified_date"],
    },
    "person.businessentityaddress": {
        "staging_table": "staging.stg_business_entity_address",
        "pk_columns": ["business_entity_id", "address_id"],
        "select": """
            SELECT DISTINCT ON (businessentityid, addressid)
                   businessentityid, addressid, modifieddate
            FROM person.businessentityaddress
        """,
        "order_by": "businessentityid, addressid, modifieddate DESC",
        "columns": ["business_entity_id", "address_id", "modified_date"],
    },
    "person.stateprovince": {
        "staging_table": "staging.stg_state_province",
        "pk_columns": ["state_province_id"],
        "select": """
            SELECT stateprovinceid, name, countryregioncode, modifieddate
            FROM person.stateprovince
        """,
        "columns": ["state_province_id", "name", "country_region_code",
                    "modified_date"],
    },
    "person.countryregion": {
        "staging_table": "staging.stg_country_region",
        "pk_columns": ["country_region_code"],
        "select": """
            SELECT countryregioncode, name, modifieddate
            FROM person.countryregion
        """,
        "columns": ["country_region_code", "name", "modified_date"],
    },
    "sales.salesterritory": {
        "staging_table": "staging.stg_sales_territory",
        "pk_columns": ["territory_id"],
        "select": """
            SELECT territoryid, name, countryregioncode, "group", modifieddate
            FROM sales.salesterritory
        """,
        "columns": ["territory_id", "name", "country_region_code",
                    "territory_group", "modified_date"],
    },
    "sales.salesperson": {
        "staging_table": "staging.stg_sales_person",
        "pk_columns": ["business_entity_id"],
        "select": """
            SELECT businessentityid, salesquota, modifieddate
            FROM sales.salesperson
        """,
        "columns": ["business_entity_id", "sales_quota", "modified_date"],
    },
    "sales.specialoffer": {
        "staging_table": "staging.stg_special_offer",
        "pk_columns": ["special_offer_id"],
        "select": """
            SELECT specialofferid, description, discountpct, type, category,
                   modifieddate
            FROM sales.specialoffer
        """,
        "columns": ["special_offer_id", "description", "discount_pct",
                    "type", "category", "modified_date"],
    },
}

# Quais extrações alimentam cada dimensão (documentação da linhagem; as
# extrações rodam todas na DAG 01, antes de a DAG 02 carregar as dimensões).
DIMENSION_SOURCES = {
    "dim_product": ["production.product", "production.productsubcategory",
                    "production.productcategory"],
    "dim_customer": ["sales.customer", "person.person", "sales.store",
                     "person.address", "person.businessentityaddress",
                     "person.stateprovince", "person.countryregion"],
    "dim_sales_territory": ["sales.salesterritory"],
    "dim_sales_person": ["sales.salesperson", "person.person"],
    "dim_promotion": ["sales.specialoffer"],
}

FACT_SOURCES = ["sales.salesorderheader", "sales.salesorderdetail",
                "production.product"]
