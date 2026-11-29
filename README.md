# Data Warehouse AdventureWorks com ETL incremental no Apache Airflow

Trabalho individual da disciplina de OLAP (UniSales).

## Em poucas palavras

A AdventureWorks é uma empresa fictícia (da Microsoft) que vende bicicletas e
acessórios. O banco de dados do dia a dia dela (**OLTP**) é ótimo para registrar
vendas, mas ruim para responder perguntas como "quanto vendemos por categoria
em cada mês?". Este projeto:

1. copia esses dados para um **Data Warehouse (DW)** no PostgreSQL, organizado
   no formato **Star Schema** (uma tabela de vendas no centro e tabelas de
   descrição em volta), que é o formato ideal para análise;
2. faz essa cópia com uma **pipeline ETL** no **Apache Airflow**, de forma
   **incremental**: a cada execução, só o que é novo ou foi alterado é copiado;
3. guarda o **histórico de preço e categoria dos produtos** (SCD Tipo 2);
4. confere a qualidade dos dados com **12 verificações automáticas** a cada execução;
5. calcula **10 indicadores (KPIs)** com SQL.

Tudo roda no seu computador com Docker, com um único comando.

## Glossário rápido

| Termo | O que significa aqui |
|---|---|
| OLTP | Banco "operacional" da empresa, onde as vendas são registradas (origem dos dados). |
| Data Warehouse (DW) | Banco organizado para análise, alimentado a partir do OLTP. |
| Star Schema | Modelo em estrela: uma **tabela fato** (as vendas, com números) ligada a várias **dimensões** (produto, cliente, data, ...), que descrevem cada venda. |
| Grão | O que uma linha da fato representa. Aqui: **um item de um pedido de venda**. |
| ETL | *Extract, Transform, Load*: extrair da origem, transformar e carregar no DW. |
| Carga incremental | Em vez de copiar tudo toda vez, copia só o que mudou desde a última execução. |
| Watermark | "Marca d'água": a data/hora da última alteração já copiada de cada tabela. Na próxima execução, só entra o que tem `ModifiedDate` maior que ela. |
| SCD Tipo 1 | Quando um dado muda, o DW sobrescreve o valor antigo (não guarda histórico). |
| SCD Tipo 2 | Quando um dado muda, o DW cria uma **nova versão** da linha e guarda a antiga, cada uma com sua data de validade. |
| DAG | O "fluxograma" de tarefas do Airflow: quais tarefas rodam e em que ordem. |
| KPI | Indicador de desempenho (ex.: receita por mês, ticket médio). |

## Arquitetura

```
 PostgreSQL "aw-source"            Apache Airflow                 PostgreSQL "dw-postgres"
 banco adventureworks (OLTP)  -->  DAG adventureworks_dw_  -->   banco adworks_dw
 schemas sales, production,        incremental                   schemas staging, dw, kpi
 person                            (LocalExecutor)
```

| Serviço | O que é | Endereço no seu computador |
|---|---|---|
| `aw-source` | OLTP AdventureWorks em PostgreSQL 16 (origem) | `localhost:5433` |
| `dw-postgres` | Data Warehouse (`adworks_dw`) + metadados do Airflow | `localhost:5439` |
| `airflow-webserver` | Interface do Airflow | http://localhost:8080 (usuário `admin`, senha `admin`) |
| `airflow-scheduler` | Executa as tarefas | — |

## Passo a passo para rodar

**Pré-requisito:** [Docker Desktop](https://www.docker.com/products/docker-desktop/)
instalado e aberto (Windows ou Mac). No Linux, Docker Engine + Compose.

Abra um terminal (no Windows: PowerShell) **dentro da pasta do projeto** e siga os passos.

### 1. Subir o ambiente

```bash
docker compose up -d --build
```

Na primeira vez o Docker baixa os dados oficiais do AdventureWorks e carrega o
banco de origem. Leva alguns minutos. Para saber se terminou, rode
`docker compose ps`: todos os serviços devem aparecer como `running` (ou `healthy`).

> No Linux, antes do primeiro `up`, crie um arquivo `.env` com `AIRFLOW_UID=$(id -u)` (veja `.env.example`).

### 2. Primeira execução: carga completa

1. Abra http://localhost:8080 e entre com `admin` / `admin`.
2. Ative a DAG `adventureworks_dw_incremental` (botão à esquerda do nome).
   O Airflow dispara sozinho a primeira execução, que faz a **carga inicial
   completa** (todas as linhas, porque o watermark ainda está em 1900-01-01).
3. Clique no nome da DAG e acompanhe na aba **Grid** até todas as tarefas ficarem verdes.

### 3. Segunda execução: nada mudou, nada é copiado

Dispare a DAG de novo pelo botão ▶ (*Trigger DAG*). Como a origem não mudou,
todas as extrações processam **0 linhas**. Isso mostra que a carga é incremental.

### 4. Terceira execução: só o que mudou é copiado

Simule alterações no banco de origem (um produto muda de preço, um item de
pedido é corrigido e um pedido novo é criado):

```bash
docker compose exec -T aw-source psql -U postgres -d adventureworks < sql/04_simular_alteracoes_origem.sql
```

> No PowerShell o `<` não funciona; use:
> `Get-Content sql/04_simular_alteracoes_origem.sql | docker compose exec -T aw-source psql -U postgres -d adventureworks`

Dispare a DAG mais uma vez. Agora só as tabelas alteradas têm linhas
processadas, o produto 776 ganha uma **segunda versão** na `dim_product`
(SCD Tipo 2) e o pedido novo entra na fato ligado a essa versão nova.

### 5. Conferir os resultados

Conecte no DW com o DBeaver (ou pgAdmin): host `localhost`, porta `5439`,
banco `adworks_dw`, usuário `postgres`, senha `postgres`. Abra o arquivo
[`sql/05_consultas_evidencias.sql`](sql/05_consultas_evidencias.sql) e rode as
consultas uma de cada vez. Elas mostram:

* quantas linhas cada tarefa processou em cada execução (prova da carga incremental);
* o histórico de versões do produto 776 (prova do SCD Tipo 2);
* o resultado das 12 verificações de qualidade;
* o tamanho de cada tabela e exemplos de KPIs.

Pelo terminal também funciona:

```bash
docker compose exec dw-postgres psql -U postgres -d adworks_dw
SELECT * FROM kpi.vw_kpi01_receita_mensal;
SELECT * FROM staging.etl_audit ORDER BY audit_id;
SELECT * FROM staging.dq_check_results ORDER BY check_id;
```

### Recomeçar do zero

```bash
docker compose down -v
```

O `-v` apaga os dados dos dois bancos. Depois é só voltar ao passo 1.

## O que tem em cada pasta

```
dags/
  adventureworks_dw_incremental.py   a DAG do Airflow (ordem das tarefas)
  etl/tables.py                      quais tabelas são lidas da origem e de quais cada dimensão depende
  etl/extract.py                     extração incremental (watermark)
  etl/load.py                        carga das dimensões (SCD 1 e SCD 2), da fato e verificações de qualidade
sql/
  00_reset_dw.sql                    apaga o DW (recomeçar do zero sem apagar a origem)
  01_ddl_data_warehouse.sql          cria o staging, o DW (Star Schema) e as tabelas de controle
  02_kpis.sql                        os 10 KPIs, como views no schema kpi
  03_comentarios_dw.sql              dicionário de dados gravado no próprio banco (COMMENT ON)
  04_simular_alteracoes_origem.sql   altera a origem para demonstrar a carga incremental e o SCD 2
  05_consultas_evidencias.sql        consultas para conferir o DW e tirar prints
diagrama/                            diagrama do Star Schema (PNG/SVG, PlantUML e draw.io)
docs/analise_oltp.md                 análise do banco de origem (OLTP)
docs/dicionario_dados_dw.md          dicionário de dados completo e justificativas do modelo
docs/indicadores.md                  definição dos 10 KPIs, resultados e padrões observados
docs/prints/                         prints do Airflow
docs/resultados/                     resultados dos KPIs e evidências (carga incremental, qualidade, SCD 2)
source_db/                           imagem do banco de origem (AdventureWorks para PostgreSQL)
dw_db/                               inicialização do servidor do DW
docker-compose.yml                   todo o ambiente
```

## Modelo dimensional

![Star Schema](diagrama/star_schema.png)

* **Grão da fato `dw.fact_sales`:** um item de pedido de venda (uma linha de `sales.salesorderdetail`).
* **Dimensões:** `dim_date`, `dim_product`, `dim_customer`, `dim_sales_territory`,
  `dim_sales_person` (com membro desconhecido `-1` para vendas online) e `dim_promotion`.
* **Dimensões degeneradas:** `sales_order_id` e `sales_order_detail_id`.
* **Histórico:** `dim_product` é **SCD Tipo 2** para preço de tabela, categoria e
  subcategoria (nome, código, cor e tamanho são Tipo 1). As demais dimensões são **SCD Tipo 1**.

### Como funciona o SCD Tipo 2 na `dim_product`

Cada produto pode ter várias linhas (versões), cada uma com sua `product_key`
e seu período de validade `[valid_from, valid_to)`:

| product_key | product_id | list_price | valid_from | valid_to | is_current | version |
|---|---|---|---|---|---|---|
| 27 | 776 | 3374.99 | 1900-01-01 | data da alteração | false | 1 |
| 505 | 776 | 3712.49 | data da alteração | 9999-12-31 | true | 2 |

Quando o preço, a categoria ou a subcategoria mudam na origem, a carga
(1) fecha a versão atual, preenchendo `valid_to` e `is_current = false`, e
(2) insere a versão nova. Na fato, cada venda é ligada à versão que valia na
data do pedido. Por isso as vendas antigas continuam com o preço e a categoria
da época, e os KPIs por categoria não "reescrevem o passado".

Detalhes em [docs/dicionario_dados_dw.md](docs/dicionario_dados_dw.md).

## Pipeline no Airflow

```
start -> ensure_dw_schema -> extract (15 tarefas em paralelo)
      -> load_dimensions (6 tarefas) -> load_fact_sales
      -> data_quality_checks -> publish_kpi_views -> end
```

| Tarefa | O que faz |
|---|---|
| `ensure_dw_schema` | Executa o DDL idempotente (cria o que não existe, sem apagar dados) e os comentários do dicionário. |
| `extract.<tabela>` | Uma tarefa por tabela de origem. Lê o watermark em `staging.etl_control`, busca só `modifieddate > watermark`, faz upsert no staging e avança o watermark na mesma transação. |
| `load_dimensions.dim_product` | SCD Tipo 2: encerra a versão vigente e cria uma nova quando preço/categoria/subcategoria mudam; corrige nome, código, cor e tamanho em todas as versões (Tipo 1). |
| `load_dimensions.dim_*` (demais) | Upsert SCD Tipo 1. Só atualiza linhas cujos atributos mudaram. |
| `load_dimensions.dim_date` | Gera o calendário do 1º ano com pedidos até o fim do ano seguinte ao atual. |
| `load_fact_sales` | Insere itens novos e atualiza itens cujo `ModifiedDate` (do item ou do cabeçalho) é maior que o gravado. Liga cada item à versão do produto vigente na data do pedido. |
| `data_quality_checks` | Roda 12 verificações, grava o resultado em `staging.dq_check_results` e falha a DAG se alguma não passar. |
| `publish_kpi_views` | Recria as views dos 10 KPIs. |

Cada dimensão espera **apenas** as extrações de que depende (ex.: `dim_product`
espera product, productsubcategory e productcategory). Cada tarefa registra em
`staging.etl_audit` quantas linhas processou, o que serve de evidência da carga incremental.

### Estratégia incremental

* **Extração:** watermark por tabela (`staging.etl_control.last_extracted_timestamp`) sobre a coluna `ModifiedDate` do OLTP.
* **Staging persistente:** guarda a última versão de cada linha de origem; upsert por chave primária.
* **Dimensões:** só mudanças reais contam (`IS DISTINCT FROM`); em `dim_product` uma mudança vira uma nova versão (SCD 2).
* **Fato:** upsert pela chave natural `(sales_order_id, sales_order_detail_id)`, filtrando itens novos ou com `source_modified_date` maior.
* **Retentativas seguras:** cada tarefa é idempotente; se falhar, o Airflow tenta de novo (2 retries) sem duplicar dados.
* **Limitação:** exclusões na origem não são propagadas (o `ModifiedDate` não registra linhas apagadas).

### Verificações de qualidade

| Grupo | O que é conferido |
|---|---|
| Completude | Todo item e todo pedido do staging chegou à fato |
| Reconciliação | Receita total e quantidade total iguais no staging e na fato |
| Unicidade | Nenhum item duplicado na fato |
| Validade | Sem quantidades ≤ 0, valores negativos ou desconto fora de 0–100% |
| Consistência | `line_total` = quantidade × preço × (1 − desconto) |
| Regra de negócio | Venda online sempre sem vendedor (membro `-1`) |
| SCD Tipo 2 | Uma versão vigente por produto, vigências sem sobreposição e cada venda na versão certa |
| Atualidade | Watermark acompanha os dados já copiados |

A lista completa está em [docs/dicionario_dados_dw.md](docs/dicionario_dados_dw.md#stagingdq_check_results-verificações-de-qualidade).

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

## Problemas comuns

| Sintoma | O que fazer |
|---|---|
| A página do Airflow não abre | Espere 1 ou 2 minutos depois do `up` e recarregue. Confira com `docker compose ps`. |
| A DAG não aparece | Confira se não há erro em *Browse > DAG Import Errors* e se a pasta `dags/` está no projeto. |
| Porta já em uso (5433, 5439 ou 8080) | Feche o programa que usa a porta ou mude a porta no `.env` (veja `.env.example`). |
| Quero repetir a demonstração do zero | `docker compose down -v` e volte ao passo 1. |

## Fonte dos dados

AdventureWorks OLTP (Microsoft, `sql-server-samples`), convertido para PostgreSQL
com o script `install.sql` do projeto
[AdventureWorks-for-Postgres](https://github.com/lorint/AdventureWorks-for-Postgres)
(Lorin Thwaits, licença MIT). `source_db/prepare_csvs.py` é uma versão em Python
do `update_csvs.rb` desse projeto. Nessa versão os pedidos vão de maio/2022 a junho/2025.

As senhas do `docker-compose.yml` são apenas para uso local.
