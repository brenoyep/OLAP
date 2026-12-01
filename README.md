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
2. faz essa cópia com uma **pipeline ETL** no **Apache Airflow**, dividida em
   **3 DAGs encadeadas** (extração → carga do DW → qualidade e KPIs), de forma
   **incremental**: a cada execução, só o que é novo ou foi alterado é copiado;
3. guarda o **histórico de preço e categoria dos produtos** (SCD Tipo 2);
4. confere a qualidade dos dados com **12 verificações automáticas** a cada execução;
5. calcula **10 indicadores (KPIs)** com SQL e traz consultas prontas com as
   **operações OLAP** (roll-up, drill-down, slice, dice, pivot);
6. tem **testes automáticos** que conferem a estrutura do projeto sem precisar de Docker.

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
| DAG | O "fluxograma" de tarefas do Airflow: quais tarefas rodam e em que ordem. Aqui são 3 DAGs, uma para cada etapa. |
| Ciclo | Uma passada completa pela pipeline: DAG 01 → DAG 02 → DAG 03. As 3 execuções de um ciclo têm o mesmo `run_id`. |
| KPI | Indicador de desempenho (ex.: receita por mês, ticket médio). |
| Pool | "Fila" do Airflow com um número fixo de vagas. Aqui limita a 4 as extrações que leem a origem ao mesmo tempo. |
| Snapshot | "Foto" do banco tirada no início de uma leitura: a extração não enxerga gravações feitas durante ela. |
| Operações OLAP | Formas de navegar no cubo de dados: roll-up (resumir), drill-down (detalhar), slice e dice (filtrar), pivot (girar). |

## Arquitetura

```
 PostgreSQL "aw-source"                 Apache Airflow (LocalExecutor)               PostgreSQL "dw-postgres"
 banco adventureworks (OLTP)                                                         banco adworks_dw
 schemas sales, production,   -->  01_extracao  -->  02_carga_dw  -->  03_qualidade  schemas staging, dw, kpi
 person                            OLTP->staging     staging->dw       _kpis
```

| Serviço | O que é | Endereço no seu computador |
|---|---|---|
| `aw-source` | OLTP AdventureWorks em PostgreSQL 16 (origem) | `localhost:5433` |
| `dw-postgres` | Data Warehouse (`adworks_dw`) + metadados do Airflow | `localhost:5439` |
| `airflow-webserver` | Interface do Airflow | http://localhost:8080 (usuário `admin`, senha `admin`) |
| `airflow-scheduler` | Executa as tarefas | — |

## Passo a passo para rodar

> Versão bem detalhada, para Windows, com o roteiro da apresentação e a solução
> de problemas comuns: [docs/tutorial_apresentacao.md](docs/tutorial_apresentacao.md).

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

### 2. Primeiro ciclo: carga completa

1. Abra http://localhost:8080 e entre com `admin` / `admin`. Aparecem 3 DAGs:
   `adventureworks_01_extracao`, `adventureworks_02_carga_dw` e
   `adventureworks_03_qualidade_kpis`. A 02 e a 03 já vêm ativadas; elas só
   rodam quando a anterior as dispara.
2. Ative a DAG `adventureworks_01_extracao` (botão à esquerda do nome).
   O Airflow dispara sozinho o primeiro ciclo, que faz a **carga inicial
   completa** (todas as linhas, porque o watermark ainda está em 1900-01-01).
   Quando a 01 termina, ela dispara a 02; quando a 02 termina, ela dispara a 03.
3. Acompanhe na lista de DAGs (ou na aba **Grid** de cada uma) até as 3
   ficarem verdes. O ciclo leva cerca de 1 minuto.

### 3. Segundo ciclo: nada mudou, nada é copiado

Dispare **só a DAG 01** de novo pelo botão ▶ (*Trigger DAG*); a 02 e a 03 rodam
sozinhas em seguida. Como a origem não mudou, todas as extrações processam
**0 linhas**. Isso mostra que a carga é incremental.

### 4. Terceiro ciclo: só o que mudou é copiado

Simule alterações no banco de origem (um produto muda de preço, um item de
pedido é corrigido e um pedido novo é criado):

```bash
docker compose exec -T aw-source psql -U postgres -d adventureworks < sql/04_simular_alteracoes_origem.sql
```

> No PowerShell o `<` não funciona; use:
> `Get-Content sql/04_simular_alteracoes_origem.sql | docker compose exec -T aw-source psql -U postgres -d adventureworks`

Dispare a DAG 01 mais uma vez e espere as 3 ficarem verdes. Agora só as tabelas alteradas têm linhas
processadas, o produto 776 ganha uma **segunda versão** na `dim_product`
(SCD Tipo 2) e o pedido novo entra na fato ligado a essa versão nova.

### 5. Conferir os resultados

Conecte no DW com o DBeaver (ou pgAdmin): host `localhost`, porta `5439`,
banco `adworks_dw`, usuário `postgres`, senha `postgres`. Abra o arquivo
[`sql/05_consultas_evidencias.sql`](sql/05_consultas_evidencias.sql) e rode as
consultas uma de cada vez. Elas mostram:

* quantas linhas cada tarefa processou em cada ciclo (prova da carga incremental);
* o histórico de versões do produto 776 (prova do SCD Tipo 2);
* o resultado das 12 verificações de qualidade;
* o tamanho de cada tabela e exemplos de KPIs.

Para explorar os dados como num cubo OLAP, rode as consultas de
[`sql/06_analises_olap.sql`](sql/06_analises_olap.sql) (veja a seção
[Análises OLAP](#análises-olap) abaixo).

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
  adventureworks_01_extracao.py      DAG 1: extração incremental OLTP -> staging (agendada @daily)
  adventureworks_02_carga_dw.py      DAG 2: carga das dimensões e da fato (disparada pela DAG 1)
  adventureworks_03_qualidade_kpis.py DAG 3: verificações de qualidade e KPIs (disparada pela DAG 2)
  etl/common.py                      configurações comuns e a task que dispara a próxima DAG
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
  06_analises_olap.sql               operações OLAP: roll-up, drill-down, slice, dice, pivot, cube, ranking
  07_analise_origem.sql               consultas de análise do OLTP (números de docs/analise_oltp.md)
tests/test_projeto.py                testes automáticos (sem Docker nem banco)
.github/workflows/testes.yml         roda os testes no GitHub a cada push
diagrama/                            diagrama do Star Schema (PNG/SVG, PlantUML e draw.io)
docs/analise_oltp.md                 análise do banco de origem (OLTP)
docs/dicionario_dados_dw.md          dicionário de dados completo e justificativas do modelo
docs/indicadores.md                  definição dos 10 KPIs, resultados e padrões observados
docs/tutorial_apresentacao.md        tutorial passo a passo para subir e demonstrar o projeto (Windows)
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

## Pipeline no Airflow (3 DAGs encadeadas)

A pipeline é dividida em 3 DAGs, uma por etapa do ETL. Cada uma termina
disparando a próxima com um `TriggerDagRunOperator`, repassando o mesmo
`run_id`. Assim, as 3 execuções de um ciclo aparecem com o mesmo identificador
no Airflow e nas tabelas de evidência (`staging.etl_audit` e `staging.dq_check_results`).

```
adventureworks_01_extracao   (agendada @daily)
  start -> ensure_dw_schema -> extract (15 tarefas em paralelo)
        -> disparar_adventureworks_02_carga_dw -> end
                    │
                    ▼
adventureworks_02_carga_dw   (sem agendamento: disparada pela 01)
  start -> load_dimensions (6 tarefas em paralelo) -> load_fact_sales
        -> disparar_adventureworks_03_qualidade_kpis -> end
                    │
                    ▼
adventureworks_03_qualidade_kpis   (sem agendamento: disparada pela 02)
  start -> data_quality_checks -> publish_kpi_views -> end
```

| DAG | Tarefa | O que faz |
|---|---|---|
| 01 | `ensure_dw_schema` | Executa o DDL idempotente (cria o que não existe, sem apagar dados) e os comentários do dicionário. |
| 01 | `extract.<tabela>` | Uma tarefa por tabela de origem. Lê o watermark em `staging.etl_control`, busca só `modifieddate > watermark` (em snapshot somente leitura), faz upsert no staging e avança o watermark na mesma transação. No máximo 4 rodam ao mesmo tempo (pool `aw_source_pool`). |
| 01 | `disparar_adventureworks_02_carga_dw` | Dispara a DAG 02 com o mesmo `run_id`. Só roda se todas as extrações deram certo. |
| 02 | `load_dimensions.dim_product` | SCD Tipo 2: encerra a versão vigente e cria uma nova quando preço/categoria/subcategoria mudam; corrige nome, código, cor e tamanho em todas as versões (Tipo 1). |
| 02 | `load_dimensions.dim_*` (demais) | Upsert SCD Tipo 1. Só atualiza linhas cujos atributos mudaram. |
| 02 | `load_dimensions.dim_date` | Gera o calendário do 1º ano com pedidos até o fim do ano seguinte ao atual. |
| 02 | `load_fact_sales` | Espera as 6 dimensões. Insere itens novos e atualiza itens cujo `ModifiedDate` (do item ou do cabeçalho) é maior que o gravado. Liga cada item à versão do produto vigente na data do pedido. |
| 02 | `disparar_adventureworks_03_qualidade_kpis` | Dispara a DAG 03 com o mesmo `run_id`. |
| 03 | `data_quality_checks` | Roda 12 verificações, grava o resultado em `staging.dq_check_results` e falha se alguma não passar. |
| 03 | `publish_kpi_views` | Recria as views dos 10 KPIs. Só roda se a qualidade passou, então KPIs nunca são publicados sobre dados inconsistentes. |

**Por que dividir em 3 DAGs?** Cada DAG tem uma responsabilidade só (extrair,
carregar, validar/publicar). Isso deixa cada etapa mais fácil de entender, de
acompanhar no Airflow e de reexecutar sozinha: se a qualidade falhar, por
exemplo, dá para corrigir e disparar só a DAG 03, sem extrair tudo de novo.
Se uma DAG falhar, a seguinte não é disparada, então o DW nunca recebe uma
carga pela metade. As DAGs 02 e 03 não têm agendamento próprio: quem define
quando o ciclo roda é a DAG 01.

Cada tarefa de extração e carga registra em `staging.etl_audit` quantas linhas
processou, o que serve de evidência da carga incremental.

![DAGs no Airflow](docs/prints/01_airflow_lista_dags.png)

### Estratégia incremental

* **Extração:** watermark por tabela (`staging.etl_control.last_extracted_timestamp`) sobre a coluna `ModifiedDate` do OLTP.
* **Proteção da origem:** cada extração lê o OLTP numa transação `REPEATABLE READ READ ONLY`
  (um *snapshot*: leitura consistente, sem bloquear quem grava e sem poder alterar nada), e o
  pool `aw_source_pool` (4 vagas, criado pelo `airflow-init`, visível em *Admin > Pools*)
  limita quantas extrações consultam a origem ao mesmo tempo.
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

## Análises OLAP

Os KPIs respondem perguntas fixas. O arquivo
[`sql/06_analises_olap.sql`](sql/06_analises_olap.sql) mostra como navegar no
mesmo cubo (fato de vendas + dimensões) com as operações clássicas de OLAP:

| Operação | Exemplo no arquivo | Recurso de SQL |
|---|---|---|
| Roll-up | receita mês → trimestre → ano → total geral | `GROUP BY ROLLUP` |
| Drill-down | categoria → subcategoria (Bikes) → produto (Road Bikes) | filtros sucessivos |
| Slice | só o ano de 2024, por grupo de território | `WHERE` em uma dimensão |
| Dice | 2023–2024 × Bikes/Accessories × North America | `WHERE` em várias dimensões |
| Pivot | anos nas linhas, categorias nas colunas | `SUM(...) FILTER (WHERE ...)` |
| Cube | canal × grupo de território com todos os subtotais | `GROUP BY CUBE` |
| Ranking | 3 produtos de maior receita em cada categoria | `RANK() OVER (PARTITION BY ...)` |
| Comparação | trimestre contra o mesmo trimestre do ano anterior | `LAG() OVER (...)` |

## Testes automáticos

```bash
python -m unittest discover -s tests -v
```

Rodam em menos de 1 segundo, sem Docker, sem Airflow e sem banco. Conferem se
as partes do projeto estão coerentes: colunas extraídas iguais às do staging,
watermark cadastrado para toda tabela, 10 KPIs, 3 DAGs (só a 01 agendada),
arquivos SQL usados pelas DAGs, pool da extração e scripts de consulta que só
leem dados. O GitHub roda os mesmos testes a cada push (aba *Actions*).
Eles não substituem a execução real no Airflow (passo a passo acima).

## Problemas comuns

| Sintoma | O que fazer |
|---|---|
| A página do Airflow não abre | Espere 1 ou 2 minutos depois do `up` e recarregue. Confira com `docker compose ps`. |
| Alguma DAG não aparece | Confira se não há erro em *Browse > DAG Import Errors* e se a pasta `dags/` está no projeto. |
| A DAG 01 terminou mas a 02 (ou a 03) não rodou | Confira se a DAG 02/03 está ativada (botão à esquerda do nome). Elas vêm ativadas, mas se alguém pausou, o disparo fica na fila até ativar. |
| Ainda aparece a DAG antiga `adventureworks_dw_incremental` | É do histórico do Airflow. Rode `docker compose down -v` e suba de novo. |
| Porta já em uso (5433, 5439 ou 8080) | Feche o programa que usa a porta ou mude a porta no `.env` (veja `.env.example`). |
| Quero repetir a demonstração do zero | `docker compose down -v` e volte ao passo 1. |
| Extrações ficam paradas em *scheduled* e não começam | O pool `aw_source_pool` não existe. Rode `docker compose up -d` de novo (o `airflow-init` cria o pool) ou crie em *Admin > Pools* com 4 vagas. |

## Fonte dos dados

AdventureWorks OLTP (Microsoft, `sql-server-samples`), convertido para PostgreSQL
com o script `install.sql` do projeto
[AdventureWorks-for-Postgres](https://github.com/lorint/AdventureWorks-for-Postgres)
(Lorin Thwaits, licença MIT). `source_db/prepare_csvs.py` é uma versão em Python
do `update_csvs.rb` desse projeto. Nessa versão os pedidos vão de maio/2022 a junho/2025.

As senhas do `docker-compose.yml` são apenas para uso local.
