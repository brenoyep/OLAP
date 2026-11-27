"""
Transformação e carga do Data Warehouse (staging -> dw).

Dimensões: SCD Tipo 1 (sobrescrita). O upsert só atualiza uma linha quando
algum atributo realmente mudou (cláusula WHERE ... IS DISTINCT FROM), então
o número de linhas afetadas mostra exatamente o que foi inserido/alterado.

Fato: só entram itens novos ou cujo ModifiedDate (do item ou do cabeçalho do
pedido) é maior que o já gravado no DW.
"""

DIMENSION_SQL = {
    "dim_product": """
        INSERT INTO dw.dim_product AS d (
            product_id, product_name, product_number, color, size,
            category_name, subcategory_name, list_price, source_modified_date
        )
        SELECT p.product_id, p.product_name, p.product_number, p.color, p.size,
               pc.name, psc.name, p.list_price,
               GREATEST(p.modified_date, psc.modified_date, pc.modified_date)
        FROM staging.stg_product p
        LEFT JOIN staging.stg_product_subcategory psc
               ON p.product_subcategory_id = psc.product_subcategory_id
        LEFT JOIN staging.stg_product_category pc
               ON psc.product_category_id = pc.product_category_id
        ON CONFLICT (product_id) DO UPDATE SET
            product_name = EXCLUDED.product_name,
            product_number = EXCLUDED.product_number,
            color = EXCLUDED.color,
            size = EXCLUDED.size,
            category_name = EXCLUDED.category_name,
            subcategory_name = EXCLUDED.subcategory_name,
            list_price = EXCLUDED.list_price,
            source_modified_date = EXCLUDED.source_modified_date,
            dw_load_date = now()
        WHERE (d.product_name, d.product_number, d.color, d.size,
               d.category_name, d.subcategory_name, d.list_price)
              IS DISTINCT FROM
              (EXCLUDED.product_name, EXCLUDED.product_number, EXCLUDED.color,
               EXCLUDED.size, EXCLUDED.category_name, EXCLUDED.subcategory_name,
               EXCLUDED.list_price)
    """,
    "dim_customer": """
        WITH primary_address AS (
            SELECT DISTINCT ON (business_entity_id) business_entity_id, address_id
            FROM staging.stg_business_entity_address
            ORDER BY business_entity_id, address_id
        )
        INSERT INTO dw.dim_customer AS d (
            customer_id, person_name, store_name, account_number,
            city, state_province, country_region, source_modified_date
        )
        SELECT c.customer_id,
               -- pessoa física (online) ou loja (revenda): campos exclusivos
               CASE WHEN c.store_id IS NULL
                    THEN NULLIF(TRIM(CONCAT(per.first_name, ' ', per.last_name)), '') END,
               st.name,
               c.account_number,
               addr.city, sp.name, cr.name,
               c.modified_date
        FROM staging.stg_customer c
        LEFT JOIN staging.stg_person per ON c.person_id = per.business_entity_id
        LEFT JOIN staging.stg_store st   ON c.store_id  = st.business_entity_id
        LEFT JOIN primary_address pa
               ON pa.business_entity_id = COALESCE(c.store_id, c.person_id)
        LEFT JOIN staging.stg_address addr      ON pa.address_id = addr.address_id
        LEFT JOIN staging.stg_state_province sp ON addr.state_province_id = sp.state_province_id
        LEFT JOIN staging.stg_country_region cr ON sp.country_region_code = cr.country_region_code
        ON CONFLICT (customer_id) DO UPDATE SET
            person_name = EXCLUDED.person_name,
            store_name = EXCLUDED.store_name,
            account_number = EXCLUDED.account_number,
            city = EXCLUDED.city,
            state_province = EXCLUDED.state_province,
            country_region = EXCLUDED.country_region,
            source_modified_date = EXCLUDED.source_modified_date,
            dw_load_date = now()
        WHERE (d.person_name, d.store_name, d.account_number,
               d.city, d.state_province, d.country_region)
              IS DISTINCT FROM
              (EXCLUDED.person_name, EXCLUDED.store_name, EXCLUDED.account_number,
               EXCLUDED.city, EXCLUDED.state_province, EXCLUDED.country_region)
    """,
    "dim_sales_territory": """
        INSERT INTO dw.dim_sales_territory AS d (
            territory_id, territory_name, country_region_code, territory_group
        )
        SELECT territory_id, name, country_region_code, territory_group
        FROM staging.stg_sales_territory
        ON CONFLICT (territory_id) DO UPDATE SET
            territory_name = EXCLUDED.territory_name,
            country_region_code = EXCLUDED.country_region_code,
            territory_group = EXCLUDED.territory_group
        WHERE (d.territory_name, d.country_region_code, d.territory_group)
              IS DISTINCT FROM
              (EXCLUDED.territory_name, EXCLUDED.country_region_code, EXCLUDED.territory_group)
    """,
    "dim_sales_person": """
        INSERT INTO dw.dim_sales_person AS d (
            sales_person_id, full_name, sales_quota, is_unknown_member
        )
        SELECT sp.business_entity_id,
               TRIM(CONCAT(per.first_name, ' ', per.last_name)),
               sp.sales_quota,
               FALSE
        FROM staging.stg_sales_person sp
        LEFT JOIN staging.stg_person per ON sp.business_entity_id = per.business_entity_id
        ON CONFLICT (sales_person_id) DO UPDATE SET
            full_name = EXCLUDED.full_name,
            sales_quota = EXCLUDED.sales_quota
        WHERE (d.full_name, d.sales_quota)
              IS DISTINCT FROM (EXCLUDED.full_name, EXCLUDED.sales_quota)
    """,
    "dim_promotion": """
        INSERT INTO dw.dim_promotion AS d (
            special_offer_id, description, discount_pct,
            promotion_type, promotion_category
        )
        SELECT special_offer_id, description, discount_pct, type, category
        FROM staging.stg_special_offer
        ON CONFLICT (special_offer_id) DO UPDATE SET
            description = EXCLUDED.description,
            discount_pct = EXCLUDED.discount_pct,
            promotion_type = EXCLUDED.promotion_type,
            promotion_category = EXCLUDED.promotion_category
        WHERE (d.description, d.discount_pct, d.promotion_type, d.promotion_category)
              IS DISTINCT FROM
              (EXCLUDED.description, EXCLUDED.discount_pct,
               EXCLUDED.promotion_type, EXCLUDED.promotion_category)
    """,
}

# dim_date é gerada (não vem do OLTP): do 1º ano com pedidos até o fim do
# ano seguinte ao atual, para aceitar pedidos novos inseridos na origem.
DIM_DATE_SQL = """
    INSERT INTO dw.dim_date (
        date_key, full_date, day, day_name, day_of_week,
        month, month_name, quarter, year, is_weekend
    )
    SELECT TO_CHAR(d, 'YYYYMMDD')::INT,
           d::DATE,
           EXTRACT(DAY FROM d),
           (ARRAY['Segunda-feira','Terça-feira','Quarta-feira','Quinta-feira',
                  'Sexta-feira','Sábado','Domingo'])[EXTRACT(ISODOW FROM d)],
           EXTRACT(ISODOW FROM d),
           EXTRACT(MONTH FROM d),
           (ARRAY['Janeiro','Fevereiro','Março','Abril','Maio','Junho','Julho',
                  'Agosto','Setembro','Outubro','Novembro','Dezembro'])[EXTRACT(MONTH FROM d)],
           EXTRACT(QUARTER FROM d),
           EXTRACT(YEAR FROM d),
           EXTRACT(ISODOW FROM d) IN (6, 7)
    FROM generate_series(
        COALESCE((SELECT DATE_TRUNC('year', MIN(order_date)) FROM staging.stg_sales_order_header),
                 DATE '2020-01-01'),
        MAKE_DATE(EXTRACT(YEAR FROM GREATEST(
            now(), (SELECT MAX(order_date) FROM staging.stg_sales_order_header)))::INT + 1, 12, 31),
        INTERVAL '1 day'
    ) AS d
    ON CONFLICT (date_key) DO NOTHING
"""

FACT_SQL = """
    WITH source_rows AS (
        SELECT d.*,
               h.order_date, h.customer_id, h.territory_id, h.sales_person_id,
               h.online_order_flag,
               GREATEST(d.modified_date, h.modified_date) AS row_modified_date
        FROM staging.stg_sales_order_detail d
        JOIN staging.stg_sales_order_header h ON d.sales_order_id = h.sales_order_id
    )
    INSERT INTO dw.fact_sales AS f (
        date_key, product_key, customer_key, territory_key,
        sales_person_key, promotion_key,
        sales_order_id, sales_order_detail_id,
        order_qty, unit_price, unit_price_discount, line_total,
        standard_cost, online_order_flag, source_modified_date
    )
    SELECT TO_CHAR(s.order_date, 'YYYYMMDD')::INT,
           dp.product_key,
           dc.customer_key,
           dt.territory_key,
           COALESCE(dsp.sales_person_key, -1),     -- membro desconhecido
           dpr.promotion_key,
           s.sales_order_id,
           s.sales_order_detail_id,
           s.order_qty, s.unit_price, s.unit_price_discount, s.line_total,
           p.standard_cost,
           s.online_order_flag,
           s.row_modified_date
    FROM source_rows s
    JOIN staging.stg_product p        ON s.product_id = p.product_id
    JOIN dw.dim_product dp            ON s.product_id = dp.product_id
    JOIN dw.dim_customer dc           ON s.customer_id = dc.customer_id
    JOIN dw.dim_sales_territory dt    ON s.territory_id = dt.territory_id
    JOIN dw.dim_promotion dpr         ON s.special_offer_id = dpr.special_offer_id
    LEFT JOIN dw.dim_sales_person dsp ON s.sales_person_id = dsp.sales_person_id
    LEFT JOIN dw.fact_sales existing
           ON existing.sales_order_id = s.sales_order_id
          AND existing.sales_order_detail_id = s.sales_order_detail_id
    WHERE existing.sales_key IS NULL                              -- item novo
       OR s.row_modified_date > existing.source_modified_date     -- item alterado
    ON CONFLICT (sales_order_id, sales_order_detail_id) DO UPDATE SET
        date_key = EXCLUDED.date_key,
        product_key = EXCLUDED.product_key,
        customer_key = EXCLUDED.customer_key,
        territory_key = EXCLUDED.territory_key,
        sales_person_key = EXCLUDED.sales_person_key,
        promotion_key = EXCLUDED.promotion_key,
        order_qty = EXCLUDED.order_qty,
        unit_price = EXCLUDED.unit_price,
        unit_price_discount = EXCLUDED.unit_price_discount,
        line_total = EXCLUDED.line_total,
        standard_cost = EXCLUDED.standard_cost,
        online_order_flag = EXCLUDED.online_order_flag,
        source_modified_date = EXCLUDED.source_modified_date,
        dw_load_date = now()
    RETURNING (xmax = 0) AS inserted
"""

# Cada verificação deve retornar 0 para o DW ser considerado consistente.
QUALITY_CHECKS = {
    "itens do staging que não chegaram na fato": """
        SELECT COUNT(*) FROM staging.stg_sales_order_detail d
        LEFT JOIN dw.fact_sales f
               ON f.sales_order_id = d.sales_order_id
              AND f.sales_order_detail_id = d.sales_order_detail_id
        WHERE f.sales_key IS NULL
    """,
    "receita da fato diferente da receita do staging": """
        SELECT CASE WHEN ABS(
            (SELECT COALESCE(SUM(line_total), 0) FROM dw.fact_sales) -
            (SELECT COALESCE(SUM(line_total), 0) FROM staging.stg_sales_order_detail)
        ) < 0.01 THEN 0 ELSE 1 END
    """,
    "linhas duplicadas na fato pela chave natural": """
        SELECT COUNT(*) FROM (
            SELECT sales_order_id, sales_order_detail_id FROM dw.fact_sales
            GROUP BY 1, 2 HAVING COUNT(*) > 1
        ) x
    """,
    "valores negativos em métricas": """
        SELECT COUNT(*) FROM dw.fact_sales
        WHERE order_qty <= 0 OR line_total < 0 OR standard_cost < 0
    """,
}


def _audit(cur, run_id: str, step: str, obj: str, rows: int) -> None:
    cur.execute(
        "INSERT INTO staging.etl_audit (dag_run_id, step, object_name, rows_affected) "
        "VALUES (%s, %s, %s, %s)",
        (run_id, step, obj, rows),
    )


def load_dimension(dw_conn, name: str, run_id: str = "manual") -> dict:
    with dw_conn:
        with dw_conn.cursor() as cur:
            cur.execute(DIMENSION_SQL[name])
            rows = cur.rowcount
            _audit(cur, run_id, "load_dimension", f"dw.{name}", rows)
    return {"dimension": name, "rows_inserted_or_updated": rows}


def load_dim_date(dw_conn, run_id: str = "manual") -> dict:
    with dw_conn:
        with dw_conn.cursor() as cur:
            cur.execute(DIM_DATE_SQL)
            rows = cur.rowcount
            _audit(cur, run_id, "load_dimension", "dw.dim_date", rows)
    return {"dimension": "dim_date", "rows_inserted": rows}


def load_fact_sales(dw_conn, run_id: str = "manual") -> dict:
    with dw_conn:
        with dw_conn.cursor() as cur:
            cur.execute(FACT_SQL)
            flags = [r[0] for r in cur.fetchall()]
            inserted = sum(1 for f in flags if f)
            updated = len(flags) - inserted
            _audit(cur, run_id, "load_fact", "dw.fact_sales", len(flags))
    return {"fact": "fact_sales", "inserted": inserted, "updated": updated}


def run_quality_checks(dw_conn) -> dict:
    results = {}
    with dw_conn.cursor() as cur:
        for name, sql in QUALITY_CHECKS.items():
            cur.execute(sql)
            results[name] = cur.fetchone()[0]
    dw_conn.rollback()
    failed = {k: v for k, v in results.items() if v}
    if failed:
        raise ValueError(f"Falha na verificação de qualidade: {failed}")
    return results
