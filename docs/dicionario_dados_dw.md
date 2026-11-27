# Dicionário de Dados — Data Warehouse AdventureWorks (Star Schema)

Scripts relacionados: `sql/01_ddl_data_warehouse.sql` (estrutura), `sql/03_comentarios_dw.sql` (descrições no catálogo do PostgreSQL e view `dw.vw_dicionario_dados`), `diagrama/star_schema.puml` (diagrama).

## Visão geral

| Item | Definição |
|---|---|
| Processo de negócio | Vendas (pedidos de venda do AdventureWorks) |
| Granularidade da fato | **Uma linha por item de pedido de venda** (uma linha de `sales.salesorderdetail`, identificada por `sales_order_id` + `sales_order_detail_id`) |
| Padrão | Star Schema: 1 fato e 6 dimensões, sem tabelas de dimensão normalizadas (sem snowflake) |
| Histórico das dimensões | SCD Tipo 1 (sobrescrita) em todas |
| Banco | PostgreSQL; origem OLTP também em PostgreSQL |
| Schemas | `staging` (cópia incremental do OLTP e controle), `dw` (modelo estrela), `kpi` (views dos indicadores) |
| Tipo de fato | Transacional; as métricas `order_qty` e `line_total` são aditivas em todas as dimensões |

### Por que esse grão

O item de pedido é o nível mais detalhado disponível no OLTP. Com ele, o mesmo modelo responde a perguntas por produto, categoria, promoção e desconto (que só existem no item) e também por pedido, porque o número do pedido fica na fato como dimensão degenerada (`COUNT(DISTINCT sales_order_id)`). Um grão por pedido perderia produto e promoção; um grão agregado (dia × produto) perderia o ticket médio e a análise de novos clientes.

## Diagrama

```
                 dim_date
                    │
   dim_product ──┐  │  ┌── dim_sales_territory
                 ▼  ▼  ▼
                 fact_sales
                 ▲  ▲  ▲
  dim_customer ──┘  │  └── dim_sales_person
                    │
               dim_promotion
```

Versão completa em `diagrama/star_schema.puml` (PlantUML) e `diagrama/star_schema.png` / `.svg` (imagem para o artigo).

---

## 1. Fato `dw.fact_sales`

| Coluna | Tipo | Papel | Origem (OLTP) | Descrição |
|---|---|---|---|---|
| `sales_key` | BIGSERIAL | PK | — | Chave substituta da fato |
| `date_key` | INT | FK → `dim_date` | `salesorderheader.orderdate` | Data do pedido em `YYYYMMDD` |
| `product_key` | INT | FK → `dim_product` | `salesorderdetail.productid` | Produto vendido |
| `customer_key` | INT | FK → `dim_customer` | `salesorderheader.customerid` | Cliente do pedido |
| `territory_key` | INT | FK → `dim_sales_territory` | `salesorderheader.territoryid` | Território do pedido |
| `sales_person_key` | INT | FK → `dim_sales_person` | `salesorderheader.salespersonid` | Vendedor; `-1` quando não há vendedor (venda online) |
| `promotion_key` | INT | FK → `dim_promotion` | `salesorderdetail.specialofferid` | Oferta aplicada ao item |
| `sales_order_id` | INT | Dimensão degenerada | `salesorderdetail.salesorderid` | Número do pedido |
| `sales_order_detail_id` | INT | Dimensão degenerada | `salesorderdetail.salesorderdetailid` | Número da linha do pedido |
| `order_qty` | SMALLINT | Métrica aditiva | `salesorderdetail.orderqty` | Quantidade vendida |
| `unit_price` | NUMERIC(19,4) | Métrica não aditiva | `salesorderdetail.unitprice` | Preço unitário praticado |
| `unit_price_discount` | NUMERIC(10,4) | Métrica não aditiva | `salesorderdetail.unitpricediscount` | Desconto unitário em fração (0,10 = 10%) |
| `line_total` | NUMERIC(19,4) | Métrica aditiva | `salesorderdetail.linetotal` | Receita da linha = preço × (1 − desconto) × quantidade |
| `standard_cost` | NUMERIC(19,4) | Métrica (unitária) | `production.product.standardcost` | Custo padrão unitário na data da carga; custo da linha = `standard_cost × order_qty` |
| `online_order_flag` | BOOLEAN | Atributo de canal | `salesorderheader.onlineorderflag` | TRUE = online, FALSE = revenda |
| `source_modified_date` | TIMESTAMP | Controle ETL | `GREATEST(detail.modifieddate, header.modifieddate)` | Decide se a linha do DW precisa ser atualizada |
| `dw_load_date` | TIMESTAMP | Controle ETL | — | Última gravação no DW |

A restrição `uq_fact_sales_natural_key (sales_order_id, sales_order_detail_id)` garante uma linha por item e é a chave do upsert incremental (`INSERT ... ON CONFLICT DO UPDATE`). Há índices em todas as FKs para acelerar as junções da estrela.

## 2. Dimensão `dw.dim_date`

Gerada pela ETL com `generate_series`, do primeiro ano com pedidos até o fim do ano seguinte ao atual. Não vem do OLTP.

| Coluna | Tipo | Chave | Descrição |
|---|---|---|---|
| `date_key` | INT | PK | Chave inteligente `YYYYMMDD` (ex.: 20130715) |
| `full_date` | DATE | Única | Data completa |
| `day` | SMALLINT | — | Dia do mês |
| `day_name` | VARCHAR(15) | — | Nome do dia em português |
| `day_of_week` | SMALLINT | — | Padrão ISO: 1 = segunda … 7 = domingo |
| `month` | SMALLINT | — | Mês (1–12) |
| `month_name` | VARCHAR(15) | — | Nome do mês em português |
| `quarter` | SMALLINT | — | Trimestre (1–4) |
| `year` | SMALLINT | — | Ano |
| `is_weekend` | BOOLEAN | — | TRUE para sábado e domingo |

Hierarquia: ano > trimestre > mês > dia.

## 3. Dimensão `dw.dim_product`

| Coluna | Tipo | Chave | Origem (OLTP) | Descrição |
|---|---|---|---|---|
| `product_key` | SERIAL | PK | — | Chave substituta |
| `product_id` | INT | Natural (única) | `production.product.productid` | Chave natural |
| `product_name` | VARCHAR(100) | — | `product.name` | Nome |
| `product_number` | VARCHAR(25) | — | `product.productnumber` | Código |
| `color` | VARCHAR(15) | — | `product.color` | Cor (pode ser nula) |
| `size` | VARCHAR(10) | — | `product.size` | Tamanho (pode ser nulo) |
| `category_name` | VARCHAR(50) | — | `productcategory.name` | Categoria |
| `subcategory_name` | VARCHAR(50) | — | `productsubcategory.name` | Subcategoria |
| `list_price` | NUMERIC(19,4) | — | `product.listprice` | Preço de tabela atual |
| `source_modified_date` | TIMESTAMP | Controle ETL | maior `modifieddate` de produto, subcategoria e categoria | — |
| `dw_load_date` | TIMESTAMP | Controle ETL | — | Última gravação |

Hierarquia: categoria > subcategoria > produto. As três tabelas do OLTP foram achatadas em uma só dimensão para manter a estrela.

## 4. Dimensão `dw.dim_customer`

| Coluna | Tipo | Chave | Origem (OLTP) | Descrição |
|---|---|---|---|---|
| `customer_key` | SERIAL | PK | — | Chave substituta |
| `customer_id` | INT | Natural (única) | `sales.customer.customerid` | Chave natural |
| `person_name` | VARCHAR(150) | — | `person.person` (first + last name) | Nome da pessoa física; nulo se o cliente for loja |
| `store_name` | VARCHAR(150) | — | `sales.store.name` | Nome da loja; nulo se pessoa física |
| `account_number` | VARCHAR(15) | — | `customer.accountnumber` | Número da conta |
| `city` | VARCHAR(30) | — | `person.address.city` | Cidade do primeiro endereço |
| `state_province` | VARCHAR(50) | — | `person.stateprovince.name` | Estado/província |
| `country_region` | VARCHAR(50) | — | `person.countryregion.name` | País |
| `source_modified_date` | TIMESTAMP | Controle ETL | `customer.modifieddate` | — |
| `dw_load_date` | TIMESTAMP | Controle ETL | — | Última gravação |

Hierarquia geográfica: país > estado > cidade. Junta 7 tabelas do OLTP (customer, person, store, businessentityaddress, address, stateprovince, countryregion).

## 5. Dimensão `dw.dim_sales_territory`

| Coluna | Tipo | Chave | Origem (OLTP) | Descrição |
|---|---|---|---|---|
| `territory_key` | SERIAL | PK | — | Chave substituta |
| `territory_id` | INT | Natural (única) | `sales.salesterritory.territoryid` | Chave natural |
| `territory_name` | VARCHAR(50) | — | `salesterritory.name` | Nome do território |
| `country_region_code` | VARCHAR(3) | — | `salesterritory.countryregioncode` | Código do país |
| `territory_group` | VARCHAR(50) | — | `salesterritory."group"` | Grupo (North America, Europe, Pacific) |

Hierarquia: grupo > país > território.

## 6. Dimensão `dw.dim_sales_person`

| Coluna | Tipo | Chave | Origem (OLTP) | Descrição |
|---|---|---|---|---|
| `sales_person_key` | SERIAL | PK | — | Chave substituta; `-1` é o membro desconhecido |
| `sales_person_id` | INT | Natural (única, nula no −1) | `sales.salesperson.businessentityid` | Chave natural |
| `full_name` | VARCHAR(150) | — | `person.person` | Nome do vendedor |
| `sales_quota` | NUMERIC(19,4) | — | `salesperson.salesquota` | Meta de vendas atual |
| `is_unknown_member` | BOOLEAN | — | — | TRUE só no registro `-1` ("N/A - Venda Online") |

O membro desconhecido evita FK nula na fato, já que os pedidos online não têm vendedor no OLTP.

## 7. Dimensão `dw.dim_promotion`

| Coluna | Tipo | Chave | Origem (OLTP) | Descrição |
|---|---|---|---|---|
| `promotion_key` | SERIAL | PK | — | Chave substituta |
| `special_offer_id` | INT | Natural (única) | `sales.specialoffer.specialofferid` | Chave natural |
| `description` | VARCHAR(255) | — | `specialoffer.description` | Descrição |
| `discount_pct` | NUMERIC(10,4) | — | `specialoffer.discountpct` | Desconto em fração |
| `promotion_type` | VARCHAR(50) | — | `specialoffer.type` | Tipo |
| `promotion_category` | VARCHAR(50) | — | `specialoffer.category` | Categoria (Reseller, Customer, No Discount) |

## 8. Controle da ETL (schema `staging`)

### `staging.etl_control` (watermark)

| Coluna | Tipo | Descrição |
|---|---|---|
| `source_table` | VARCHAR(100) PK | Tabela de origem (ex.: `sales.salesorderdetail`) |
| `last_extracted_timestamp` | TIMESTAMP | Maior `modifieddate` extraído com sucesso (valor inicial `1900-01-01` = carga completa) |
| `last_run_datetime` | TIMESTAMP | Última extração |
| `rows_processed` | INT | Linhas extraídas na última execução |

### `staging.etl_audit` (auditoria por execução)

| Coluna | Tipo | Descrição |
|---|---|---|
| `audit_id` | BIGSERIAL PK | Identificador |
| `dag_run_id` | VARCHAR(250) | `run_id` do Airflow |
| `step` | VARCHAR(30) | `extract`, `load_dimension` ou `load_fact` |
| `object_name` | VARCHAR(100) | Tabela processada |
| `rows_affected` | INT | Linhas inseridas/atualizadas |
| `watermark_from` / `watermark_to` | TIMESTAMP | Watermark antes/depois |
| `logged_at` | TIMESTAMP | Momento do registro |

As tabelas `staging.stg_*` espelham apenas as colunas usadas do OLTP, com a mesma chave primária da origem, e recebem upsert a cada extração.

---

## Justificativas de modelagem

1. **Star Schema e não snowflake.** Produto (3 tabelas no OLTP) e cliente (7 tabelas) foram desnormalizados em uma dimensão cada. As consultas dos KPIs fazem no máximo uma junção por dimensão, e o volume das dimensões é pequeno (cerca de 500 produtos e 20 mil clientes), então a redundância não pesa.
2. **Chaves substitutas.** Isolam o DW das chaves do OLTP e permitem o membro desconhecido `-1`. A chave natural fica em coluna única para o upsert.
3. **`date_key` inteligente (`YYYYMMDD`).** É legível, ordena corretamente e pode ser calculada direto da data do pedido, sem consultar a dimensão.
4. **SCD Tipo 1.** Os KPIs olham o estado atual de produto, cliente e vendedor. Manter histórico (Tipo 2) aumentaria a complexidade da carga incremental sem mudar os indicadores. Limitação assumida: se um produto mudar de categoria, as vendas antigas passam a aparecer na categoria nova.
5. **`standard_cost` na fato.** É copiado no momento da carga para permitir a margem bruta sem depender de `dim_product`. Limitação: o AdventureWorks guarda o histórico de custo em `productcosthistory`, que não foi usado.
6. **Dimensões degeneradas.** O número do pedido não tem atributos próprios além dos que já estão nas dimensões, então fica na fato e serve para contar pedidos e calcular o ticket médio.
7. **Carga incremental.** Cada tabela de origem tem um watermark por `modifieddate`. A fato usa o maior `modifieddate` entre cabeçalho e item, para captar alterações feitas só no cabeçalho do pedido.

## Regras confirmadas na análise da origem

Verificadas nos dados (detalhes em [analise_oltp.md](analise_oltp.md)):

- **Território:** 0 dos 31.465 pedidos têm `territoryid` nulo, então a junção interna com `dim_sales_territory` não perde fatos. A task `data_quality_checks` falha a DAG se algum item do staging não chegar à fato, o que cobriria um pedido futuro sem território (a solução seria um membro `-1` também em `dim_sales_territory`).
- **Endereço do cliente:** só 35 entidades têm mais de um endereço. Usa-se o de menor `addressid` (o primeiro cadastrado), sem distinguir o tipo (cobrança/entrega), regra determinística e estável entre execuções.
- **Exclusões:** não são propagadas. O watermark por `modifieddate` só capta inserções e alterações, e vendas já registradas permanecem no histórico do DW. Fica registrado como limitação.
