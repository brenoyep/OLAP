"""
Transformação e carga do Data Warehouse (staging -> dw).

Dimensões:
  * dim_product: SCD Tipo 2 (híbrida). Mudança de preço de tabela, categoria
    ou subcategoria fecha a versão vigente (valid_to, is_current = FALSE) e
    cria uma versão nova. Correções de nome, código, cor e tamanho são
    Tipo 1: sobrescrevem todas as versões do produto.
  * demais dimensões: SCD Tipo 1 (sobrescrita).
  Em todos os casos só conta como alteração o que realmente mudou (cláusula
  IS DISTINCT FROM), então o número de linhas afetadas mostra exatamente o
  que foi inserido/alterado.

Fato: só entram itens novos ou cujo ModifiedDate (do item ou do cabeçalho do
pedido) é maior que o já gravado no DW. Cada venda é ligada à versão do
produto vigente na data do pedido.
"""

DIMENSION_SQL = {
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

# ---------------------------------------------------------------------
# dim_product - SCD Tipo 2 (executado em 4 passos na mesma transação)
# ---------------------------------------------------------------------
# Atributos com histórico (Tipo 2): list_price, category_name, subcategory_name
# Atributos sobrescritos (Tipo 1): product_name, product_number, color, size
DIM_PRODUCT_SCD2_SQL = {
    # 1) Estado atual de cada produto no staging (produto + hierarquia)
    "source": """
        CREATE TEMP TABLE tmp_product_src ON COMMIT DROP AS
        SELECT p.product_id, p.product_name, p.product_number, p.color, p.size,
               pc.name  AS category_name,
               psc.name AS subcategory_name,
               p.list_price,
               GREATEST(p.modified_date, psc.modified_date, pc.modified_date)
                   AS source_modified_date
        FROM staging.stg_product p
        LEFT JOIN staging.stg_product_subcategory psc
               ON p.product_subcategory_id = psc.product_subcategory_id
        LEFT JOIN staging.stg_product_category pc
               ON psc.product_category_id = pc.product_category_id
    """,
    # 2) Tipo 1: corrige atributos descritivos em todas as versões
    "scd1_update": """
        UPDATE dw.dim_product d SET
            product_name = s.product_name,
            product_number = s.product_number,
            color = s.color,
            size = s.size,
            dw_load_date = now()
        FROM tmp_product_src s
        WHERE d.product_id = s.product_id
          AND (d.product_name, d.product_number, d.color, d.size)
              IS DISTINCT FROM (s.product_name, s.product_number, s.color, s.size)
    """,
    # 3) Tipo 2: fecha a versão vigente quando um atributo histórico mudou
    "scd2_expire": """
        UPDATE dw.dim_product d SET
            valid_to = s.source_modified_date,
            is_current = FALSE,
            dw_load_date = now()
        FROM tmp_product_src s
        WHERE d.product_id = s.product_id
          AND d.is_current
          AND (d.list_price, d.category_name, d.subcategory_name)
              IS DISTINCT FROM (s.list_price, s.category_name, s.subcategory_name)
    """,
    # 4) Insere a versão nova (produto alterado) ou a primeira versão (produto
    #    novo). A primeira versão vale desde 1900-01-01 para cobrir todas as
    #    vendas antigas; as seguintes valem a partir da data da alteração.
    "scd2_insert": """
        INSERT INTO dw.dim_product (
            product_id, product_name, product_number, color, size,
            category_name, subcategory_name, list_price,
            valid_from, valid_to, is_current, version, source_modified_date
        )
        SELECT s.product_id, s.product_name, s.product_number, s.color, s.size,
               s.category_name, s.subcategory_name, s.list_price,
               CASE WHEN prev.product_id IS NULL THEN TIMESTAMP '1900-01-01'
                    ELSE s.source_modified_date END,
               TIMESTAMP '9999-12-31',
               TRUE,
               COALESCE(prev.last_version, 0) + 1,
               s.source_modified_date
        FROM tmp_product_src s
        LEFT JOIN (
            SELECT product_id, MAX(version) AS last_version
            FROM dw.dim_product GROUP BY product_id
        ) prev ON prev.product_id = s.product_id
        WHERE NOT EXISTS (
            SELECT 1 FROM dw.dim_product cur
            WHERE cur.product_id = s.product_id AND cur.is_current
        )
        RETURNING (version = 1) AS is_new_product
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
    JOIN dw.dim_product dp            ON s.product_id = dp.product_id   -- versão vigente
                                     AND s.order_date >= dp.valid_from  -- na data do pedido
                                     AND s.order_date <  dp.valid_to    -- (SCD Tipo 2)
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

# Verificações de qualidade: (nome curto, descrição, SQL).
# Cada SQL deve retornar 0 para o DW ser considerado consistente; o resultado
# de todas é gravado em staging.dq_check_results a cada execução da DAG.
QUALITY_CHECKS = [
    # --- Completude: tudo o que veio da origem chegou ao DW ---------------
    ("completude_itens",
     "Itens de pedido do staging que não chegaram à fato",
     """
        SELECT COUNT(*) FROM staging.stg_sales_order_detail d
        LEFT JOIN dw.fact_sales f
               ON f.sales_order_id = d.sales_order_id
              AND f.sales_order_detail_id = d.sales_order_detail_id
        WHERE f.sales_key IS NULL
     """),
    ("completude_pedidos",
     "Diferença entre o nº de pedidos com itens no staging e na fato",
     """
        SELECT ABS(
            (SELECT COUNT(DISTINCT sales_order_id) FROM staging.stg_sales_order_detail) -
            (SELECT COUNT(DISTINCT sales_order_id) FROM dw.fact_sales))
     """),
    # --- Reconciliação: os totais batem com a origem ----------------------
    ("reconciliacao_receita",
     "Diferença de valor entre a receita da fato e a do staging",
     """
        SELECT ROUND(ABS(
            (SELECT COALESCE(SUM(line_total), 0) FROM dw.fact_sales) -
            (SELECT COALESCE(SUM(line_total), 0) FROM staging.stg_sales_order_detail)
        ), 2)
     """),
    ("reconciliacao_quantidade",
     "Diferença entre a quantidade vendida na fato e no staging",
     """
        SELECT ABS(
            (SELECT COALESCE(SUM(order_qty), 0) FROM dw.fact_sales) -
            (SELECT COALESCE(SUM(order_qty), 0) FROM staging.stg_sales_order_detail))
     """),
    # --- Unicidade --------------------------------------------------------
    ("unicidade_fato",
     "Itens duplicados na fato pela chave natural (pedido, item)",
     """
        SELECT COUNT(*) FROM (
            SELECT sales_order_id, sales_order_detail_id FROM dw.fact_sales
            GROUP BY 1, 2 HAVING COUNT(*) > 1
        ) x
     """),
    # --- Validade e consistência das métricas -----------------------------
    ("validade_metricas",
     "Itens com quantidade <= 0, valor negativo ou desconto fora de 0 a 100%",
     """
        SELECT COUNT(*) FROM dw.fact_sales
        WHERE order_qty <= 0 OR unit_price < 0 OR line_total < 0
           OR standard_cost < 0 OR unit_price_discount NOT BETWEEN 0 AND 1
     """),
    ("consistencia_line_total",
     "Itens em que line_total difere de qtd x preço x (1 - desconto)",
     """
        SELECT COUNT(*) FROM dw.fact_sales
        WHERE ABS(line_total - order_qty * unit_price * (1 - unit_price_discount)) > 0.01
     """),
    # --- Regras de negócio ------------------------------------------------
    ("regra_canal_vendedor",
     "Vendas online ligadas a um vendedor (online deve usar o membro -1)",
     """
        SELECT COUNT(*) FROM dw.fact_sales
        WHERE online_order_flag AND sales_person_key <> -1
     """),
    # --- SCD Tipo 2 da dim_product ----------------------------------------
    ("scd2_uma_versao_vigente",
     "Produtos do staging sem exatamente uma versão vigente na dim_product",
     """
        SELECT COUNT(*) FROM staging.stg_product p
        LEFT JOIN (
            SELECT product_id, COUNT(*) AS n FROM dw.dim_product
            WHERE is_current GROUP BY product_id
        ) c ON c.product_id = p.product_id
        WHERE COALESCE(c.n, 0) <> 1
     """),
    ("scd2_vigencias_continuas",
     "Versões de produto com vigência sobreposta ou com buraco entre versões",
     """
        SELECT COUNT(*) FROM (
            SELECT valid_to,
                   LEAD(valid_from) OVER (PARTITION BY product_id ORDER BY version) AS next_from
            FROM dw.dim_product
        ) v
        WHERE next_from IS NOT NULL AND next_from <> valid_to
     """),
    ("scd2_venda_na_vigencia",
     "Vendas ligadas a uma versão de produto que não vigorava na data do pedido",
     """
        SELECT COUNT(*) FROM dw.fact_sales f
        JOIN staging.stg_sales_order_header h ON h.sales_order_id = f.sales_order_id
        JOIN dw.dim_product dp ON dp.product_key = f.product_key
        WHERE NOT (h.order_date >= dp.valid_from AND h.order_date < dp.valid_to)
     """),
    # --- Atualidade da carga incremental ----------------------------------
    ("watermark_atualizado",
     "Tabelas cujo watermark é menor que o maior ModifiedDate do staging",
     """
        SELECT COUNT(*) FROM (VALUES
            ('sales.salesorderheader', (SELECT MAX(modified_date) FROM staging.stg_sales_order_header)),
            ('sales.salesorderdetail', (SELECT MAX(modified_date) FROM staging.stg_sales_order_detail)),
            ('production.product',     (SELECT MAX(modified_date) FROM staging.stg_product)),
            ('sales.customer',         (SELECT MAX(modified_date) FROM staging.stg_customer))
        ) AS t(source_table, max_staging)
        JOIN staging.etl_control c USING (source_table)
        WHERE c.last_extracted_timestamp < t.max_staging
     """),
]


def _audit(cur, run_id: str, step: str, obj: str, rows: int) -> None:
    cur.execute(
        "INSERT INTO staging.etl_audit (dag_run_id, step, object_name, rows_affected) "
        "VALUES (%s, %s, %s, %s)",
        (run_id, step, obj, rows),
    )


def load_dimension(dw_conn, name: str, run_id: str = "manual") -> dict:
    if name == "dim_product":
        return load_dim_product(dw_conn, run_id)
    with dw_conn:
        with dw_conn.cursor() as cur:
            cur.execute(DIMENSION_SQL[name])
            rows = cur.rowcount
            _audit(cur, run_id, "load_dimension", f"dw.{name}", rows)
    return {"dimension": name, "rows_inserted_or_updated": rows}


def load_dim_product(dw_conn, run_id: str = "manual") -> dict:
    """SCD Tipo 2 da dim_product: os 4 passos rodam numa única transação."""
    with dw_conn:
        with dw_conn.cursor() as cur:
            cur.execute(DIM_PRODUCT_SCD2_SQL["source"])
            cur.execute(DIM_PRODUCT_SCD2_SQL["scd1_update"])
            scd1_updated = cur.rowcount
            cur.execute(DIM_PRODUCT_SCD2_SQL["scd2_expire"])
            expired = cur.rowcount
            cur.execute(DIM_PRODUCT_SCD2_SQL["scd2_insert"])
            flags = [r[0] for r in cur.fetchall()]
            new_products = sum(1 for f in flags if f)
            new_versions = len(flags) - new_products
            _audit(cur, run_id, "load_dimension", "dw.dim_product",
                   scd1_updated + len(flags))
            _audit(cur, run_id, "load_dimension",
                   "dw.dim_product (SCD2: versões encerradas)", expired)
    return {"dimension": "dim_product",
            "new_products": new_products,
            "new_versions_scd2": new_versions,
            "expired_versions_scd2": expired,
            "updated_scd1": scd1_updated}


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


def run_quality_checks(dw_conn, run_id: str = "manual") -> dict:
    """Roda todas as verificações, grava o resultado em
    staging.dq_check_results e falha a task se alguma não passar."""
    results = {}
    with dw_conn:
        with dw_conn.cursor() as cur:
            for name, description, sql in QUALITY_CHECKS:
                cur.execute(sql)
                value = cur.fetchone()[0] or 0
                passed = value == 0
                results[name] = {"valor": float(value), "ok": passed}
                cur.execute(
                    "INSERT INTO staging.dq_check_results "
                    "(dag_run_id, check_name, description, found_value, passed) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (run_id, name, description, value, passed),
                )
    # o resultado já foi gravado (commit) antes de a task falhar
    failed = {k: v["valor"] for k, v in results.items() if not v["ok"]}
    if failed:
        raise ValueError(f"Falha na verificação de qualidade: {failed}")
    return results
