# Data Warehouse AdventureWorks com ETL incremental no Apache Airflow

Trabalho individual da disciplina de OLAP (UniSales). O projeto constrói um
Data Warehouse de vendas em **Star Schema** no **PostgreSQL**, a partir do
banco transacional (OLTP) **AdventureWorks**, populado por uma pipeline
**ETL incremental** orquestrada pelo **Apache Airflow**. Os 10 indicadores
(KPIs) são calculados em SQL.

## Arquitetura

```
 PostgreSQL "aw-source"            Apache Airflow                 PostgreSQL "dw-postgres"
 banco adventureworks (OLTP)  -->  DAG adventureworks_dw_  -->   banco adworks_dw
 schemas sales, production,        incremental                   schemas staging, dw, kpi
 person                            (LocalExecutor)
```

| Serviço | O que é | Porta no seu computador |
|---|---|---|
| `aw-source` | OLTP AdventureWorks em PostgreSQL 16 (origem) | 5433 |
| `dw-postgres` | Data Warehouse (`adworks_dw`) + metadados do Airflow | 5439 |
| `airflow-webserver` | Interface do Airflow | http://localhost:8080 (admin / admin) |
| `airflow-scheduler` | Executa as tasks | — |

## Como executar

Pré-requisito: Docker Desktop (Windows/Mac) ou Docker Engine + Compose (Linux).

```bash
docker compose up -d --build
```

O primeiro `up` baixa os dados oficiais do AdventureWorks e carrega o banco
de origem (alguns minutos). Depois:

1. Abra http://localhost:8080 e entre com `admin` / `admin`.
2. Ative a DAG `adventureworks_dw_incremental` (botão à esquerda do nome).
   A primeira execução faz a **carga inicial completa**.
3. Para ver o comportamento incremental:
   * dispare a DAG de novo (botão ▶): nada é reprocessado;
   * rode `docker compose exec -T aw-source psql -U postgres -d adventureworks < sql/04_simular_alteracoes_origem.sql`
     e dispare a DAG: só as linhas alteradas/novas são processadas.
4. Consulte os resultados no DW (DBeaver/pgAdmin em `localhost:5439`, banco `adworks_dw`,
   usuário/senha `postgres`/`postgres`) ou pelo terminal:

```bash
docker compose exec dw-postgres psql -U postgres -d adworks_dw
SELECT * FROM kpi.vw_kpi01_receita_mensal;
SELECT * FROM staging.etl_audit ORDER BY audit_id;   -- linhas processadas por execução
```

No Linux, crie um `.env` com `AIRFLOW_UID=$(id -u)` antes do `up` (veja `.env.example`).
Para recomeçar do zero: `docker compose down -v`.

## Estrutura do repositório

```
dags/
  adventureworks_dw_incremental.py   DAG do Airflow
  etl/tables.py                      mapeamento origem -> staging e dependências
  etl/extract.py                     extração incremental (watermark)
  etl/load.py                        carga das dimensões, da fato e checagens de qualidade
sql/
  00_reset_dw.sql                    apaga o DW (recomeçar do zero)
  01_ddl_data_warehouse.sql          criação do staging, do DW (Star Schema) e controle da ETL
  02_kpis.sql                        10 KPIs como views no schema kpi
  03_comentarios_dw.sql              dicionário de dados no catálogo (COMMENT ON)
  04_simular_alteracoes_origem.sql   altera o OLTP para demonstrar a carga incremental
diagrama/                            diagrama do Star Schema (PlantUML/PNG e draw.io)
docs/analise_oltp.md                 análise do modelo OLTP de origem
docs/dicionario_dados_dw.md          dicionário de dados completo
docs/indicadores.md                  definição dos 10 KPIs, resultados e padrões observados
docs/prints/                         prints da DAG no Airflow
docs/resultados/                     resultados dos KPIs e evidências da carga incremental
source_db/                           imagem do banco de origem (AdventureWorks para PostgreSQL)
dw_db/                               inicialização do servidor do DW
docker-compose.yml                   ambiente completo
```

## Modelo dimensional

* **Grão da fato `dw.fact_sales`:** um item de pedido de venda (uma linha de `sales.salesorderdetail`).
* **Dimensões:** `dim_date`, `dim_product`, `dim_customer`, `dim_sales_territory`,
  `dim_sales_person` (com membro desconhecido `-1` para vendas online) e `dim_promotion`.
* **Dimensões degeneradas:** `sales_order_id` e `sales_order_detail_id`.
* **SCD Tipo 1** em todas as dimensões.

Detalhes em [docs/dicionario_dados_dw.md](docs/dicionario_dados_dw.md).

## Pipeline no Airflow

```
start -> ensure_dw_schema -> extract (15 tasks em paralelo)
      -> load_dimensions (6 tasks) -> load_fact_sales
      -> data_quality_checks -> publish_kpi_views -> end
```

| Task | O que faz |
|---|---|
| `ensure_dw_schema` | Executa o DDL idempotente (cria o que não existe, sem apagar dados) e os comentários do dicionário. |
| `extract.<tabela>` | Uma task por tabela de origem. Lê o watermark em `staging.etl_control`, busca só `modifieddate > watermark`, faz upsert no staging e avança o watermark na mesma transação. |
| `load_dimensions.dim_*` | Upsert SCD 1 de cada dimensão. Cada uma espera **apenas** as extrações de que depende (ex.: `dim_product` espera product, productsubcategory e productcategory). Só atualiza linhas cujos atributos mudaram. |
| `load_dimensions.dim_date` | Gera o calendário do 1º ano com pedidos até o fim do ano seguinte ao atual. |
| `load_fact_sales` | Insere itens novos e atualiza itens cujo `ModifiedDate` (do item ou do cabeçalho) é maior que o gravado. Resolve as chaves substitutas. |
| `data_quality_checks` | Falha a DAG se algum item do staging não chegou à fato, se a receita diverge, se há duplicatas ou métricas negativas. |
| `publish_kpi_views` | Recria as views dos 10 KPIs. |

Cada task registra em `staging.etl_audit` quantas linhas processou, o que serve
de evidência da carga incremental.

### Estratégia incremental

* **Extração:** watermark por tabela (`staging.etl_control.last_extracted_timestamp`) sobre a coluna `ModifiedDate` do OLTP.
* **Staging persistente:** guarda a última versão de cada linha de origem; upsert por chave primária.
* **Dimensões:** upsert com `ON CONFLICT ... DO UPDATE ... WHERE (atributos) IS DISTINCT FROM (novos)`, então só mudanças reais contam.
* **Fato:** upsert pela chave natural `(sales_order_id, sales_order_detail_id)`, filtrando itens novos ou com `source_modified_date` maior.
* **Retentativas seguras:** cada task é idempotente; se falhar, o Airflow tenta de novo (2 retries) sem duplicar dados.

## KPIs

Definições, resultados e padrões encontrados em [docs/indicadores.md](docs/indicadores.md).

| Nº | Indicador | View |
|---|---|---|
| 1 | Receita total por período (ano/mês) | `kpi.vw_kpi01_receita_mensal` |
| 2 | Ticket médio por pedido | `kpi.vw_kpi02_ticket_medio` |
| 3 | Quantidade vendida por categoria | `kpi.vw_kpi03_qtd_por_categoria` |
| 4 | Top 10 produtos por receita | `kpi.vw_kpi04_top10_produtos` |
| 5 | Receita por território | `kpi.vw_kpi05_receita_territorio` |
| 6 | Desempenho por vendedor | `kpi.vw_kpi06_desempenho_vendedor` |
| 7 | Receita por canal (online x revenda) | `kpi.vw_kpi07_receita_canal` |
| 8 | Impacto de descontos/promoções | `kpi.vw_kpi08_impacto_promocoes` |
| 9 | Margem bruta estimada por categoria | `kpi.vw_kpi09_margem_categoria` |
| 10 | Novos clientes por período | `kpi.vw_kpi10_novos_clientes` |

## Fonte dos dados

AdventureWorks OLTP (Microsoft, `sql-server-samples`), convertido para PostgreSQL
com o script `install.sql` do projeto
[AdventureWorks-for-Postgres](https://github.com/lorint/AdventureWorks-for-Postgres)
(Lorin Thwaits, licença MIT). `source_db/prepare_csvs.py` é uma versão em Python
do `update_csvs.rb` desse projeto. Nessa versão os pedidos vão de maio/2022 a junho/2025.

As senhas do `docker-compose.yml` são apenas para uso local.
