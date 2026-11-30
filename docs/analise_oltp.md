# Análise do modelo OLTP de origem (AdventureWorks em PostgreSQL)

Levantamento feito diretamente no banco `adventureworks` (serviço `aw-source`),
antes de qualquer alteração simulada. Serve de base para a modelagem do Star Schema.
As consultas que geram os números abaixo estão em
[`sql/07_analise_origem.sql`](../sql/07_analise_origem.sql).

## Visão geral

* 68 tabelas em 5 schemas: `sales`, `production`, `person`, `purchasing` e `humanresources`.
* Modelo altamente normalizado (3FN): o nome de um cliente, por exemplo, exige
  `sales.customer -> person.person` ou `sales.customer -> sales.store`, e o país exige
  `businessentityaddress -> address -> stateprovince -> countryregion` (5 junções).
* **Todas as 68 tabelas têm a coluna `modifieddate`**, atualizada quando a linha muda.
  É ela que viabiliza a carga incremental por watermark.
* O assunto escolhido para o DW é **Vendas**, concentrado nos schemas `sales`,
  `production` e `person`. Compras, produção e RH ficam fora do escopo.

## Volumetria das tabelas usadas

| Tabela de origem | Linhas | Papel no DW |
|---|---:|---|
| `sales.salesorderdetail` | 121.317 | Fato (grão: item de pedido) |
| `sales.salesorderheader` | 31.465 | Fato (data, cliente, território, vendedor, canal) |
| `person.person` | 19.972 | `dim_customer`, `dim_sales_person` |
| `sales.customer` | 19.820 | `dim_customer` |
| `person.address` / `person.businessentityaddress` | 19.614 | `dim_customer` (cidade/estado/país) |
| `sales.store` | 701 | `dim_customer` (lojas revendedoras) |
| `production.product` | 504 | `dim_product`, custo padrão da fato |
| `person.countryregion` | 238 | `dim_customer` |
| `person.stateprovince` | 181 | `dim_customer` |
| `production.productsubcategory` | 37 | `dim_product` |
| `sales.salesperson` | 17 | `dim_sales_person` |
| `sales.specialoffer` | 16 | `dim_promotion` |
| `sales.salesterritory` | 10 | `dim_sales_territory` |
| `production.productcategory` | 4 | `dim_product` |

Período coberto pelos pedidos: **30/05/2022 a 29/06/2025** (esta versão do
AdventureWorks publicada pela Microsoft desloca as datas originais de 2011–2014).

## Achados que influenciaram a modelagem

1. **Pedidos sem vendedor são as vendas online.** 27.659 dos 31.465 pedidos (87,9%)
   têm `salespersonid` nulo, e são exatamente os 27.659 pedidos com
   `onlineorderflag = true`. Os 3.806 restantes são revenda e todos têm vendedor.
   Não é erro de dados, é regra de negócio. Tratamento: membro desconhecido
   `-1 "N/A - Venda Online"` em `dim_sales_person`, para não perder fatos em junções.
2. **Todo pedido tem território** (0 pedidos com `territoryid` nulo). A fato usa
   junção interna com `dim_sales_territory`, e a checagem de qualidade da DAG
   acusaria qualquer item que ficasse de fora.
3. **Cliente pode ser pessoa ou loja.** 18.484 clientes são pessoas físicas,
   701 são lojas e 635 são lojas com um contato (pessoa) associado. Tratamento:
   uma única `dim_customer` com `person_name` (só para pessoas) e `store_name`
   (só para lojas), preenchidos de forma exclusiva.
4. **Clientes com mais de um endereço.** 35 entidades têm mais de um endereço em
   `businessentityaddress`. Regra adotada: usar o endereço de menor `addressid`
   (o primeiro cadastrado), o que é determinístico e estável entre execuções.
5. **Colunas calculadas do SQL Server não existem no PostgreSQL.** `LineTotal`
   (item) e `AccountNumber` (cliente) foram recriadas na extração:
   `orderqty * unitprice * (1 - unitpricediscount)` e `'AW' + 8 dígitos do customerid`.
6. **Produtos sem categoria.** 209 dos 504 produtos não têm subcategoria
   (matérias-primas e componentes internos). Só 266 produtos aparecem em vendas,
   e todos têm categoria; os demais ficam com categoria nula na dimensão.
7. **Descontos são raros.** Só 3.282 itens (2,7%) têm `unitpricediscount > 0`,
   o que já indica que o impacto das promoções na receita será pequeno (KPI 8).
8. **Exclusões não são detectáveis pelo `modifieddate`.** Uma linha apagada na
   origem simplesmente some, sem deixar data. Decisão: o DW não propaga exclusões
   (vendas registradas permanecem no histórico). Isso é coerente com um DW de
   vendas, em que pedidos cancelados seriam tratados por status, e fica registrado
   como limitação.
