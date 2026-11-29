# Dicionário de Dados — Data Warehouse AdventureWorks (Star Schema)

Scripts relacionados: `sql/01_ddl_data_warehouse.sql` (estrutura), `sql/03_comentarios_dw.sql` (descrições no catálogo do PostgreSQL e view `dw.vw_dicionario_dados`), `diagrama/star_schema.puml` (diagrama).

## Visão geral

| Item | Definição |
|---|---|
| Processo de negócio | Vendas (pedidos de venda do AdventureWorks) |
| Granularidade da fato | **Uma linha por item de pedido de venda** (uma linha de `sales.salesorderdetail`, identificada por `sales_order_id` + `sales_order_detail_id`) |
| Padrão | Star Schema: 1 fato e 6 dimensões, sem tabelas de dimensão normalizadas (sem snowflake) |
| Histórico das dimensões | **SCD Tipo 2** em `dim_product` (preço de tabela, categoria e subcategoria); SCD Tipo 1 (sobrescrita) nas demais |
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
| `product_key` | INT | FK → `dim_product` | `salesorderdetail.productid` + `orderdate` | Versão do produto vigente na data do pedido (SCD Tipo 2) |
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
| `product_key` | SERIAL | PK | — | Chave substituta, **uma por versão** do produto |
| `product_id` | INT | Natural | `production.product.productid` | Chave natural (repete entre versões; única entre as vigentes) |
| `product_name` | VARCHAR(100) | — | `product.name` | Nome |
| `product_number` | VARCHAR(25) | — | `product.productnumber` | Código |
| `color` | VARCHAR(15) | — | `product.color` | Cor (pode ser nula) |
| `size` | VARCHAR(10) | — | `product.size` | Tamanho (pode ser nulo) |
| `category_name` | VARCHAR(50) | — | `productcategory.name` | Categoria |
| `subcategory_name` | VARCHAR(50) | — | `productsubcategory.name` | Subcategoria |
| `list_price` | NUMERIC(19,4) | — | `product.listprice` | Preço de tabela da versão |
| `valid_from` | TIMESTAMP | SCD 2 | — | Início da vigência (1900-01-01 na 1ª versão; `modifieddate` da alteração nas seguintes) |
| `valid_to` | TIMESTAMP | SCD 2 | — | Fim da vigência, exclusivo (9999-12-31 na versão vigente) |
| `is_current` | BOOLEAN | SCD 2 | — | `TRUE` na versão vigente (no máximo uma por produto) |
| `version` | SMALLINT | SCD 2 | — | Número da versão (1, 2, ...) |
| `source_modified_date` | TIMESTAMP | Controle ETL | maior `modifieddate` de produto, subcategoria e categoria | — |
| `dw_load_date` | TIMESTAMP | Controle ETL | — | Última gravação |

Hierarquia: categoria > subcategoria > produto. As três tabelas do OLTP foram achatadas em uma só dimensão para manter a estrela.

**SCD Tipo 2 (híbrida).** A `dim_product` guarda o histórico:

| Atributo | Tratamento | O que acontece quando muda na origem |
|---|---|---|
| `list_price`, `category_name`, `subcategory_name` | Tipo 2 | A versão vigente é encerrada (`valid_to` = data da alteração, `is_current` = FALSE) e uma nova versão é inserida com nova `product_key` |
| `product_name`, `product_number`, `color`, `size` | Tipo 1 | O valor é corrigido em todas as versões (é tratado como correção de cadastro, não como fato histórico) |

A fato liga cada venda à versão vigente na data do pedido: `order_date >= valid_from AND order_date < valid_to`. Assim, vendas antigas continuam com o preço e a categoria da época, e só as vendas novas usam a versão nova. Exemplo real (gerado pelo `sql/04_simular_alteracoes_origem.sql`): o produto 776 tem a versão 1 (preço 3.374,99, 228 itens vendidos entre 2022 e 2023) e a versão 2 (preço 3.712,49, usada só pelo pedido novo).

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
| `dag_run_id` | VARCHAR(250) | `run_id` do Airflow (igual nas 3 DAGs do mesmo ciclo) |
| `step` | VARCHAR(30) | `extract`, `load_dimension` ou `load_fact` |
| `object_name` | VARCHAR(100) | Tabela processada |
| `rows_affected` | INT | Linhas inseridas/atualizadas |
| `watermark_from` / `watermark_to` | TIMESTAMP | Watermark antes/depois |
| `logged_at` | TIMESTAMP | Momento do registro |

### `staging.dq_check_results` (verificações de qualidade)

| Coluna | Tipo | Descrição |
|---|---|---|
| `check_id` | BIGSERIAL | PK |
| `dag_run_id` | VARCHAR(250) | Ciclo da pipeline (run_id, igual nas 3 DAGs) |
| `check_name` | VARCHAR(100) | Nome curto da verificação |
| `description` | VARCHAR(300) | O que a verificação procura |
| `found_value` | NUMERIC | Valor encontrado (0 = nenhum problema) |
| `passed` | BOOLEAN | `TRUE` se passou |
| `checked_at` | TIMESTAMP | Momento da verificação |

A task `data_quality_checks` (DAG `adventureworks_03_qualidade_kpis`) roda 12 verificações a cada ciclo, grava todas aqui e só depois falha a DAG se alguma não passou:

| Grupo | Verificação (`check_name`) | O que confere |
|---|---|---|
| Completude | `completude_itens` | Todo item de pedido do staging chegou à fato |
| Completude | `completude_pedidos` | Mesmo número de pedidos no staging e na fato |
| Reconciliação | `reconciliacao_receita` | Soma de `line_total` igual no staging e na fato |
| Reconciliação | `reconciliacao_quantidade` | Soma de `order_qty` igual no staging e na fato |
| Unicidade | `unicidade_fato` | Nenhum item duplicado pela chave natural |
| Validade | `validade_metricas` | Sem quantidade ≤ 0, valores negativos ou desconto fora de 0–100% |
| Consistência | `consistencia_line_total` | `line_total` = quantidade × preço × (1 − desconto) |
| Regra de negócio | `regra_canal_vendedor` | Venda online sempre ligada ao membro desconhecido `-1` |
| SCD Tipo 2 | `scd2_uma_versao_vigente` | Cada produto tem exatamente uma versão vigente |
| SCD Tipo 2 | `scd2_vigencias_continuas` | As vigências das versões não se sobrepõem nem deixam buracos |
| SCD Tipo 2 | `scd2_venda_na_vigencia` | Cada venda aponta para a versão vigente na data do pedido |
| Atualidade | `watermark_atualizado` | O watermark acompanha o maior `modifieddate` já copiado |

As tabelas `staging.stg_*` espelham apenas as colunas usadas do OLTP, com a mesma chave primária da origem, e recebem upsert a cada extração.

---

## Justificativas de modelagem

1. **Star Schema e não snowflake.** Produto (3 tabelas no OLTP) e cliente (7 tabelas) foram desnormalizados em uma dimensão cada. As consultas dos KPIs fazem no máximo uma junção por dimensão, e o volume das dimensões é pequeno (cerca de 500 produtos e 20 mil clientes), então a redundância não pesa.
2. **Chaves substitutas.** Isolam o DW das chaves do OLTP, permitem o membro desconhecido `-1` e são o que torna o SCD Tipo 2 possível (o mesmo produto tem uma chave por versão). Nas dimensões Tipo 1 a chave natural fica em coluna única para o upsert.
3. **`date_key` inteligente (`YYYYMMDD`).** É legível, ordena corretamente e pode ser calculada direto da data do pedido, sem consultar a dimensão.
4. **SCD Tipo 2 em `dim_product`, Tipo 1 nas demais.** Preço e categoria do produto mudam com o tempo e afetam diretamente os KPIs de categoria (3 e 9) e de produtos (4). Com Tipo 1, uma troca de categoria moveria as vendas antigas para a categoria nova e reescreveria o passado; com Tipo 2, cada venda fica com a categoria e o preço que valiam no dia do pedido. Nome, código, cor e tamanho são tratados como Tipo 1 porque mudanças nesses campos costumam ser correções de cadastro. Nas outras dimensões o Tipo 1 foi mantido: os KPIs olham o estado atual de cliente, território, vendedor e promoção, e o histórico ali aumentaria a complexidade sem mudar os indicadores (limitação: se um cliente mudar de cidade, as vendas antigas passam a aparecer na cidade nova).
5. **`standard_cost` na fato.** É copiado no momento da carga para permitir a margem bruta sem depender de `dim_product`. Limitação: o AdventureWorks guarda o histórico de custo em `productcosthistory`, que não foi usado.
6. **Dimensões degeneradas.** O número do pedido não tem atributos próprios além dos que já estão nas dimensões, então fica na fato e serve para contar pedidos e calcular o ticket médio.
7. **Carga incremental.** Cada tabela de origem tem um watermark por `modifieddate`. A fato usa o maior `modifieddate` entre cabeçalho e item, para captar alterações feitas só no cabeçalho do pedido.

## Regras confirmadas na análise da origem

Verificadas nos dados (detalhes em [analise_oltp.md](analise_oltp.md)):

- **Território:** 0 dos 31.465 pedidos têm `territoryid` nulo, então a junção interna com `dim_sales_territory` não perde fatos. A task `data_quality_checks` falha a DAG se algum item do staging não chegar à fato, o que cobriria um pedido futuro sem território (a solução seria um membro `-1` também em `dim_sales_territory`).
- **Endereço do cliente:** só 35 entidades têm mais de um endereço. Usa-se o de menor `addressid` (o primeiro cadastrado), sem distinguir o tipo (cobrança/entrega), regra determinística e estável entre execuções.
- **Exclusões:** não são propagadas. O watermark por `modifieddate` só capta inserções e alterações, e vendas já registradas permanecem no histórico do DW. Fica registrado como limitação.
