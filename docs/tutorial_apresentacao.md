# Tutorial: como subir e demonstrar o projeto

Guia passo a passo para rodar o Data Warehouse AdventureWorks no seu computador
(Windows + Docker Desktop) e mostrar tudo funcionando na apresentação, sem
precisar de ajuda.

**Dados de acesso (guarde esta tabela):**

| O quê | Endereço | Usuário | Senha | Banco |
|---|---|---|---|---|
| Airflow (navegador) | http://localhost:8080 | `admin` | `admin` | — |
| Data Warehouse (DBeaver) | host `localhost`, porta `5439` | `postgres` | `postgres` | `adworks_dw` |
| Banco de origem OLTP (DBeaver) | host `localhost`, porta `5433` | `postgres` | `postgres` | `adventureworks` |

**Pasta do projeto:** `C:\Users\breno\OneDrive\Documentos\OLAP-v2`

**As 3 DAGs:** `adventureworks_01_extracao` → `adventureworks_02_carga_dw` → `adventureworks_03_qualidade_kpis`

---

## Resumo em 1 minuto (cola rápida)

```powershell
cd C:\Users\breno\OneDrive\Documentos\OLAP-v2
docker compose down -v        # zera tudo (bancos vazios)
docker compose up -d          # sobe tudo de novo
docker compose ps             # repita até aw-source e dw-postgres ficarem "healthy"
```

1. Abra http://localhost:8080 → `admin` / `admin`.
2. Confira *Admin > Pools*: `aw_source_pool` com 4 vagas.
3. Ligue as 3 DAGs (botão à esquerda do nome). A 01 começa a rodar sozinha.
4. Espere as 3 ficarem verdes (01, depois 02, depois 03). **Ciclo 1 = carga completa.**
5. Clique ▶ na DAG 01. **Ciclo 2 = nada mudou, 0 linhas extraídas.**
6. Rode o script 04 na origem (passo 10), clique ▶ na DAG 01. **Ciclo 3 = só o que mudou.**
7. No DBeaver (porta 5439): `sql/05_consultas_evidencias.sql`, `sql/02_kpis.sql` (views `kpi.*`) e `sql/06_analises_olap.sql`.

O resto deste tutorial explica cada passo com calma.

---

## Antes do dia: ensaio completo (faça hoje, com internet)

Na **primeira** vez que o projeto sobe, o Docker baixa da internet as imagens
(PostgreSQL, Airflow) e os dados do AdventureWorks. Depois disso fica tudo
guardado no seu computador. Por isso:

1. Faça o ensaio inteiro (passos 1 a 12) **hoje**, com internet boa.
2. Abra o DBeaver e conecte no DW pelo menos uma vez (ele baixa o "driver" do
   PostgreSQL na primeira conexão, e isso também precisa de internet).
3. No dia, use `docker compose up -d` **sem** `--build`: assim o Docker usa o
   que já está guardado e não depende da internet.

> O comando `docker compose down -v` apaga **só os dados** dos bancos, não as
> imagens baixadas. Pode usar à vontade para recomeçar a demonstração.

---

## Passo 1. Abrir o Docker Desktop

1. Abra o **Docker Desktop** pelo menu Iniciar.
2. Espere aparecer **"Engine running"** (canto inferior esquerdo, ícone verde).
   Isso pode levar 1 minuto.
3. Deixe o Docker Desktop aberto durante toda a apresentação.

> Se você rodar qualquer comando `docker` com o Docker fechado, aparece um erro
> parecido com `error during connect` ou `cannot find the file specified`.
> Solução: abra o Docker Desktop e espere o "Engine running".

## Passo 2. Abrir o terminal na pasta do projeto

**Opção A: VS Code (recomendado)**

1. Abra o VS Code.
2. *File > Open Folder…* (Arquivo > Abrir Pasta) e escolha
   `C:\Users\breno\OneDrive\Documentos\OLAP-v2`.
3. Abra o terminal: menu *Terminal > New Terminal* (ou `Ctrl + '`).
   O terminal já abre dentro da pasta do projeto.

**Opção B: PowerShell**

1. Menu Iniciar → digite *PowerShell* → abra.
2. Entre na pasta:

```powershell
cd C:\Users\breno\OneDrive\Documentos\OLAP-v2
```

Para conferir que está na pasta certa, rode `ls`: devem aparecer
`docker-compose.yml`, `dags`, `sql`, `README.md` etc.

> **Se você baixou o projeto como ZIP do GitHub** (em vez de usar o `git`):
> ao extrair, o Windows costuma criar uma pasta dentro da outra, por exemplo
> `OLAP-main\OLAP-main`. Os comandos `docker compose` só funcionam na pasta
> **de dentro**, a que tem o `docker-compose.yml`. Entre nela antes de continuar:
>
> ```powershell
> cd OLAP-main\OLAP-main
> ls      # tem que aparecer docker-compose.yml
> ```
>
> Se o `ls` não mostrar o `docker-compose.yml`, você ainda está na pasta errada.
> Nesse caso o passo 3 (`git pull`) não se aplica: baixe o ZIP novo se o código mudou.

## Passo 3. Baixar a versão mais recente do código

```powershell
git checkout main
git pull
```

Deve aparecer `Already up to date.` ou a lista de arquivos atualizados.

> Se aparecer erro dizendo que você tem alterações locais, rode
> `git stash` e depois `git pull` de novo.

## Passo 4. Zerar e subir o ambiente

Para a demonstração começar do zero (bancos vazios, Airflow sem histórico):

```powershell
docker compose down -v
docker compose up -d
```

* `down -v` desliga os containers e **apaga os dados** dos bancos.
* `up -d` liga tudo em segundo plano (`-d` = o terminal fica livre).

> **Só no ensaio de hoje** (ou se o `git pull` trouxe mudanças na pasta
> `source_db`), use `docker compose up -d --build`.

Se você só quer desligar sem apagar nada (por exemplo, no fim do dia),
use `docker compose down` (sem o `-v`). Na próxima vez, `docker compose up -d`
volta exatamente de onde parou.

## Passo 5. Esperar tudo ficar pronto (2 a 4 minutos)

O banco de origem carrega o AdventureWorks inteiro ao subir do zero. Acompanhe:

```powershell
docker compose ps
```

Repita o comando a cada 30 segundos. Está pronto quando aparecerem **4 serviços**:

| Serviço | Status esperado |
|---|---|
| `aw-source` | `Up ... (healthy)` |
| `dw-postgres` | `Up ... (healthy)` |
| `airflow-webserver` | `Up ...` |
| `airflow-scheduler` | `Up ...` |

> Enquanto o `aw-source` estiver `(health: starting)`, o Airflow ainda não sobe.
> É normal. O `airflow-init` não aparece na lista porque ele roda uma vez
> (cria o usuário admin e o pool) e termina.

## Passo 6. Abrir o Airflow

1. No navegador, abra **http://localhost:8080**.
2. Usuário **`admin`**, senha **`admin`**.
3. Na página inicial (*DAGs*) aparecem as 3 DAGs:
   * `adventureworks_01_extracao` (agendada `@daily`), **pausada** (botão cinza)
   * `adventureworks_02_carga_dw`, já **ligada** (botão azul)
   * `adventureworks_03_qualidade_kpis`, já **ligada** (botão azul)

> Se a página não abrir ainda, espere mais 1 minuto e aperte F5.
> Se as DAGs não aparecerem, espere 30 segundos e recarregue (o Airflow lê a
> pasta `dags` periodicamente).

## Passo 7. Conferir o pool `aw_source_pool`

1. No menu de cima: **Admin > Pools**.
2. Deve existir a linha **`aw_source_pool`** com **Slots = 4**.

O que falar: "este pool limita a 4 as extrações que leem o banco de origem ao
mesmo tempo, para não sobrecarregar o sistema operacional (OLTP)."

> Se o pool não existir: clique no **+**, preencha *Pool* = `aw_source_pool`,
> *Slots* = `4`, *Description* = `Extracoes simultaneas na origem (OLTP)` e
> salve. Sem ele, as extrações ficam paradas em *scheduled* para sempre.

## Passo 8. Ciclo 1: carga completa

1. Volte para a página *DAGs* (clique em **DAGs** no menu).
2. Confira que a 02 e a 03 estão ligadas (botão azul). Se não estiverem, ligue.
3. **Ligue a DAG `adventureworks_01_extracao`** (clique no botão à esquerda do nome).
4. Como ela é agendada `@daily`, o Airflow **dispara sozinho** a primeira
   execução assim que você liga. (Se em 30 segundos nada começar, clique no
   botão ▶ *Trigger DAG* à direita da linha da DAG 01.)
5. Clique no nome da DAG 01 e abra a aba **Graph** para mostrar as tarefas:
   `start → ensure_dw_schema → extract (15 tarefas) → disparar_adventureworks_02_carga_dw → end`.
   Repare que no máximo 4 extrações ficam verdes-claras (*running*) ao mesmo tempo:
   é o pool.
6. Quando a 01 termina, a tarefa `disparar_adventureworks_02_carga_dw` dispara a
   **DAG 02**. Quando a 02 termina, ela dispara a **DAG 03**.
7. Volte para *DAGs* e espere as 3 ficarem com um círculo **verde escuro**
   (*success*) na coluna *Runs*. O ciclo todo leva cerca de **1 a 2 minutos**.

O que falar: "este primeiro ciclo é a **carga inicial completa**: o watermark
ainda está em 1900-01-01, então todas as linhas são copiadas
(121.317 itens de venda na fato)."

> Dica: na aba **Grid** de cada DAG dá para ver o histórico de execuções.
> As 3 DAGs de um mesmo ciclo têm o **mesmo Run ID**.

## Passo 9. Ciclo 2: nada mudou, nada é copiado

1. Na página *DAGs*, clique no ▶ (*Trigger DAG*) da **DAG 01** apenas.
   (Em algumas versões aparece um menu; escolha *Trigger DAG*.)
2. A 02 e a 03 rodam sozinhas em seguida. Espere as 3 ficarem verdes.

O que falar: "como a origem não mudou, todas as extrações processaram
**0 linhas**. Isso mostra que a carga é **incremental**."

**Onde ver os 0 linhas (dois jeitos):**

* **No Airflow:** clique no nome da DAG 01 → aba **Grid** → na coluna da
  execução mais recente, clique no quadradinho verde de uma tarefa de extração
  (por exemplo `extract.sales_salesorderdetail`) → aba **Logs**. Perto do fim
  aparece uma linha como
  `{'source_table': 'sales.salesorderdetail', 'rows': 0, ...}`.
  O `'rows': 0` é a prova. Na carga inicial (ciclo 1), a mesma tarefa mostra
  `'rows': 121317`.
* **No DBeaver (mais completo):** a consulta do passo 12.1, *Ciclo a ciclo*,
  mostra os 3 ciclos lado a lado.

## Passo 10. Ciclo 3: simular alterações na origem e rodar de novo

O script `sql/04_simular_alteracoes_origem.sql` faz 3 mudanças no banco de origem:

* o produto **776** fica 10% mais caro;
* um item do pedido **43659** tem a quantidade corrigida;
* um **pedido novo** é criado com a data de hoje.

**Rode o script no terminal (PowerShell ou VS Code), dentro da pasta do projeto:**

```powershell
Get-Content sql/04_simular_alteracoes_origem.sql | docker compose exec -T aw-source psql -U postgres -d adventureworks
```

A saída esperada termina com algo como:

```
BEGIN
UPDATE 1
UPDATE 1
UPDATE 1
INSERT 0 1
COMMIT
```

> **Plano B (pelo DBeaver):** crie uma conexão com o banco de **origem**
> (porta `5433`, banco `adventureworks`, veja o passo 11), abra um *Novo script*
> nela, cole o conteúdo de `sql/04_simular_alteracoes_origem.sql` (como no
> passo 11, "Como rodar um arquivo .sql") e execute com **Alt + X**.
>
> Rode o script **uma vez só** por demonstração. Se rodar de novo, o produto
> 776 sobe de preço outra vez e ganha uma versão 3 (não é erro, só fica
> diferente do esperado).

**Depois:** clique no ▶ da **DAG 01** e espere as 3 DAGs ficarem verdes.

O que falar: "agora só as tabelas alteradas foram extraídas: 1 produto,
2 cabeçalhos de pedido e 2 itens. O produto 776 ganhou uma **segunda versão**
na `dim_product` (SCD Tipo 2) e o pedido novo foi ligado à versão nova, enquanto
as vendas antigas continuam com o preço antigo."

## Passo 11. Conectar o DBeaver ao Data Warehouse

1. Abra o **DBeaver**.
2. Clique no ícone de **tomada com +** (*New Database Connection*), no canto
   superior esquerdo, ou menu *Database > New Database Connection*.
3. Escolha **PostgreSQL** → *Next*.
4. Preencha:

| Campo | Valor |
|---|---|
| Host | `localhost` |
| Port | `5439` |
| Database | `adworks_dw` |
| Username | `postgres` |
| Password | `postgres` (marque *Save password*) |

5. Clique em **Test Connection**. Se pedir para baixar o driver, clique em
   *Download*. Deve aparecer **Connected**.
6. *Finish*. A conexão aparece à esquerda; expanda para ver os schemas
   `staging`, `dw` e `kpi`.

> **Dica:** clique com o botão direito na conexão → *Edit Connection* →
> *General* → *Connection name* = `DW AdventureWorks`. Faça o mesmo para a
> origem (porta `5433`, banco `adventureworks`) e chame de `Origem OLTP`, para
> não confundir.
>
> Se você já tinha essa conexão criada antes de um `down -v`, ela continua
> funcionando: só os dados foram recriados.

**Como rodar um arquivo .sql no DBeaver** (o jeito que funciona no DBeaver
em português, versão 26):

1. No painel da esquerda, **clique uma vez na conexão do DW** (porta 5439)
   para selecioná-la.
2. Menu **Editor SQL > Novo script** (ou **Ctrl + ]**). Abre uma aba em branco
   já ligada a essa conexão (o nome dela aparece no topo do editor).
3. No **VS Code**, abra o arquivo: **Ctrl + P**, digite o nome (por exemplo
   `05_consultas`) e aperte Enter.
4. No VS Code: **Ctrl + A** (seleciona tudo) e **Ctrl + C** (copia).
5. Volte ao DBeaver, clique dentro do script em branco e **Ctrl + V** (cola).
6. Para rodar **uma consulta**: clique dentro dela e aperte **Ctrl + Enter**.
   O resultado aparece embaixo.
7. Para rodar **o script inteiro**: **Alt + X** (cada resultado abre numa aba).

> Dica: deixe um script aberto para cada arquivo (05, 06 e os KPIs) antes da
> apresentação. Se o topo do editor mostrar outra conexão, clique no nome dela
> e troque para a do DW.

## Passo 12. Mostrar os resultados

### 12.1 Evidências da carga incremental, do SCD 2 e da qualidade

Arquivo **`sql/05_consultas_evidencias.sql`**, uma consulta de cada vez (Ctrl + Enter):

**Ciclo a ciclo (a melhor prova da carga incremental).** É a consulta **1b**
do arquivo 05. Se preferir, cole só ela num script do DW e rode com Ctrl + Enter:

```sql
SELECT dag_run_id,
       MIN(logged_at)::timestamp(0) AS inicio,
       SUM(rows_affected) FILTER (WHERE step = 'extract')
           AS linhas_extraidas,
       SUM(rows_affected) FILTER (WHERE object_name = 'dw.fact_sales')
           AS linhas_fato
FROM staging.etl_audit
GROUP BY dag_run_id
ORDER BY inicio;
```

Aparece **uma linha por ciclo**, em ordem: 1ª linha ≈ 233 mil extraídas e
121.317 na fato; **2ª linha = 0 e 0** (o ciclo sem alterações); 3ª linha = 5 e 13.

> A consulta **1** do arquivo 05 mostra só tarefas com linhas
> (`rows_affected > 0`), por isso o ciclo 2 **não aparece nela**. Isso é
> esperado: para ver os zeros, use a consulta acima (ou a 1b).

| Consulta | O que mostra |
|---|---|
| **1b** Resumo por ciclo | Ciclo 1: ~233 mil linhas extraídas e 121.317 na fato. Ciclo 2: **0**. Ciclo 3: **5** extraídas, **13** na fato (1 nova + 12 atualizadas). |
| **1** Linhas por tarefa | Quais tabelas tiveram linhas em cada ciclo (o ciclo 2 não aparece, porque teve 0). |
| **2** Watermark | A "marca d'água" de cada tabela (até onde já foi copiado). |
| **3** Produto 776 | Versão 1 (preço 3374,99, `is_current = false`) e versão 2 (3712,49, `is_current = true`). |
| **3b** Vendas do 776 | Vendas antigas ligadas à versão 1; o pedido novo ligado à versão 2. |
| **4** Qualidade | As 12 verificações, todas com `passed = true`. |
| **5** Tamanho | Linhas da fato e de cada dimensão. |

### 12.2 Os 10 KPIs

Os KPIs são **views** no schema `kpi`. Rode, por exemplo:

```sql
SELECT * FROM kpi.vw_kpi01_receita_mensal;
SELECT * FROM kpi.vw_kpi02_ticket_medio;
SELECT * FROM kpi.vw_kpi03_qtd_por_categoria;
SELECT * FROM kpi.vw_kpi04_top10_produtos;
SELECT * FROM kpi.vw_kpi05_receita_territorio;
SELECT * FROM kpi.vw_kpi06_desempenho_vendedor;
SELECT * FROM kpi.vw_kpi07_receita_canal;
SELECT * FROM kpi.vw_kpi08_impacto_promocoes;
SELECT * FROM kpi.vw_kpi09_margem_categoria;
SELECT * FROM kpi.vw_kpi10_novos_clientes;
```

O arquivo `sql/02_kpis.sql` **só cria as views** (`CREATE OR REPLACE VIEW`),
não mostra resultados. A DAG 03 já o executa sozinha. Se quiser mostrar o código
e rodá-lo mesmo assim: cole num script do DW, rode com **Alt + X** (aparece
algo como "CREATE VIEW", sem tabela de resultado) e **depois** rode os
`SELECT * FROM kpi.vw_...` acima para ver os números.

### 12.3 Análises OLAP

Arquivo **`sql/06_analises_olap.sql`**, uma consulta de cada vez:

| Nº | Operação | O que falar |
|---|---|---|
| 1 | Roll-up | Receita resumida de mês → trimestre → ano → total (`GROUP BY ROLLUP`). |
| 2 | Drill-down | Detalha categoria → subcategoria → produto. |
| 3 | Slice | Fixa uma dimensão: só o ano de 2024. |
| 4 | Dice | Fixa várias: 2023–2024 × Bikes/Accessories × North America. |
| 5 | Pivot | Anos nas linhas, categorias nas colunas. |
| 6 | Cube | Canal × território com todos os subtotais (`GROUP BY CUBE`). |
| 7 | Ranking | Top 3 produtos de cada categoria (`RANK() OVER`). |
| 8 | Ano anterior | Cada trimestre comparado com o mesmo trimestre do ano anterior (`LAG`). |

> Os dados de vendas vão de **maio/2022 a junho/2025**. Depois do script 04
> aparece também uma venda pequena com a data de hoje (o pedido novo).

---

## Problemas comuns e soluções

| Problema | Causa provável | Solução |
|---|---|---|
| `error during connect`, `cannot find the file specified` ou `docker daemon is not running` | Docker Desktop fechado | Abra o Docker Desktop, espere "Engine running" e rode o comando de novo. |
| `no configuration file provided: not found` | Terminal fora da pasta do projeto | `cd C:\Users\breno\OneDrive\Documentos\OLAP-v2` |
| `Bind for 0.0.0.0:8080 failed: port is already allocated` (ou 5433 / 5439) | Outro programa ou outro projeto usando a porta (por exemplo, o projeto OLAP antigo ainda ligado) | Veja o que está rodando com `docker ps`. Pare o outro projeto (no Docker Desktop, aba *Containers*, botão ■ Stop) ou feche o programa. Depois `docker compose up -d` de novo. |
| http://localhost:8080 não abre | Airflow ainda subindo | Espere 1 a 2 minutos e aperte F5. Confira `docker compose ps`. |
| As DAGs não aparecem no Airflow | Airflow ainda lendo a pasta `dags` | Espere 30 s e recarregue. Veja se há aviso vermelho de *DAG Import Errors* no topo. |
| A DAG 01 terminou mas a 02 (ou a 03) não rodou | DAG 02/03 **pausada** | Ligue o botão da DAG 02/03. O disparo que estava esperando começa sozinho. |
| Nada acontece ao ligar a DAG 01 | Ela já rodou hoje ou o agendador ainda não passou | Clique no ▶ *Trigger DAG*. |
| Extrações paradas em *scheduled* (cinza-claro) e não começam | Pool `aw_source_pool` não existe | *Admin > Pools* → **+** → `aw_source_pool`, 4 slots. Ou rode `docker compose up -d` de novo (o `airflow-init` cria o pool). |
| Uma tarefa ficou **vermelha** (*failed*) | Erro na tarefa | Clique no quadrado vermelho → *Logs* para ler o erro. Depois clique em *Clear* para rodar de novo. Se não resolver, recomece do zero (`down -v` / `up -d`). |
| A DAG 03 falhou em `data_quality_checks` | Alguma verificação de qualidade não passou | Rode a consulta 4 do `05_consultas_evidencias.sql` para ver qual. Recomeçar do zero resolve. |
| Aparece uma DAG antiga `adventureworks_dw_incremental` | Histórico antigo do Airflow | `docker compose down -v` e `docker compose up -d`. |
| DBeaver: `Connection refused` | Containers desligados ou porta errada | Confira `docker compose ps`. DW = porta **5439**; origem = **5433**. |
| DBeaver: no menu Arquivo não existe "Abrir arquivo" | Versão do DBeaver em português | Use *Editor SQL > Novo script* (Ctrl + ]) e cole o conteúdo do arquivo copiado do VS Code (passo 11). |
| `no configuration file provided` mesmo estando na pasta que baixou | Projeto baixado como ZIP criou `OLAP-main\OLAP-main` | Entre na pasta de dentro: `cd OLAP-main\OLAP-main` (passo 2). |
| A consulta 1 do arquivo 05 não mostra o ciclo 2 | Ela filtra só linhas > 0 | Normal. Use a consulta *Ciclo a ciclo* do passo 12.1. |
| DBeaver: `relation "kpi.vw_kpi01..." does not exist` | Pipeline ainda não completou o ciclo 1, ou conectado no banco errado | Espere as 3 DAGs ficarem verdes. Confira se o banco é `adworks_dw` (porta 5439). |
| O script 04 dá erro no PowerShell | Comando digitado errado ou fora da pasta | Use o **Plano B** do passo 10 (rodar pelo DBeaver na origem, porta 5433). |
| Docker Desktop muito lento ou travado | Pouca memória | Feche programas pesados. Em último caso: botão direito no ícone da baleia → *Restart*. |

**Recomeçar do zero sempre resolve** (e leva só uns 4 minutos):

```powershell
docker compose down -v
docker compose up -d
```

Depois volte ao **passo 5**.

---

## Checklist do dia da apresentação

- [ ] Docker Desktop aberto, "Engine running"
- [ ] Terminal na pasta `OLAP-v2`
- [ ] `docker compose down -v` e `docker compose up -d` (de preferência uns 10 minutos antes)
- [ ] `docker compose ps`: `aw-source` e `dw-postgres` *healthy*
- [ ] http://localhost:8080 aberto e logado (`admin` / `admin`)
- [ ] Pool `aw_source_pool` com 4 slots
- [ ] DBeaver aberto com a conexão do DW (porta 5439) testada
- [ ] Arquivos `05_consultas_evidencias.sql` e `06_analises_olap.sql` já abertos no DBeaver
- [ ] Este tutorial aberto ao lado

**Ordem sugerida da demonstração:** Airflow (3 DAGs e pool) → ligar DAG 01 e
mostrar o encadeamento 01 → 02 → 03 → ciclo 2 (0 linhas) → script 04 → ciclo 3 →
DBeaver: evidências (1b, 3, 3b, 4) → KPIs → análises OLAP.
