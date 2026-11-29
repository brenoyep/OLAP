# Indicadores (KPIs): definição, cálculo e padrões observados

Os 10 indicadores são views SQL no schema `kpi` ([sql/02_kpis.sql](../sql/02_kpis.sql)),
recriadas pela task `publish_kpi_views` (DAG `adventureworks_03_qualidade_kpis`) ao fim de cada ciclo.
Os números abaixo vêm da carga inicial completa (121.317 itens, 31.465 pedidos),
e o resultado integral de cada view está em
[resultados/resultados_kpis.md](resultados/resultados_kpis.md).

Valores monetários na moeda da base (dólar americano).

## Definições

| Nº | Indicador | Pergunta de negócio | Cálculo | Dimensões |
|---|---|---|---|---|
| 1 | Receita por período | Como a receita evolui mês a mês? | `SUM(line_total)` | Data (ano, mês) |
| 2 | Ticket médio | Quanto vale, em média, um pedido? | `AVG(total do pedido)`, com o total somado por `sales_order_id` | (pedido = dimensão degenerada) |
| 3 | Quantidade por categoria | Quais categorias mais giram? | `SUM(order_qty)` e `SUM(line_total)` | Produto (categoria) |
| 4 | Top 10 produtos | Quais produtos mais faturam? | `SUM(line_total)`, ordenado, 10 primeiros | Produto |
| 5 | Receita por território | Onde estão as vendas? | `SUM(line_total)`, `COUNT(DISTINCT pedido)` | Território (região, grupo) |
| 6 | Desempenho por vendedor | Quem vende mais e com que ticket? | `SUM(line_total)`, pedidos, receita/pedido | Vendedor |
| 7 | Receita por canal | Qual o peso do online frente à revenda? | `SUM(line_total)` e % do total (`SUM() OVER ()`) | Canal (`online_order_flag`) |
| 8 | Impacto das promoções | Quanto se deixou de faturar com descontos? | `SUM(qtd × preço) − SUM(line_total)` | Promoção |
| 9 | Margem bruta estimada | Quais categorias dão mais lucro? | `SUM(line_total − standard_cost × qtd)` e % sobre a receita | Produto (categoria) |
| 10 | Novos clientes | Quantos clientes compram pela 1ª vez por mês? | `MIN(date_key)` por cliente, contado por mês | Cliente, Data |

## Resultados principais

| Nº | Resultado |
|---|---|
| 1 | Receita total de 109.846.381,43. Por ano: 2022 (jun–dez) 14,56 mi; 2023 31,60 mi; 2024 43,67 mi; 2025 (jan–jun) 20,01 mi. Melhor mês: abril/2025 (5,22 mi). |
| 2 | Ticket médio de 3.491,07 por pedido (31.465 pedidos). |
| 3 | Bikes: 90.271 unidades e 94,66 mi (86% da receita). Clothing 73.670 un. (2,12 mi), Accessories 61.932 un. (1,27 mi), Components 49.044 un. (11,80 mi). |
| 4 | Os 10 produtos são todos bicicletas; a família Mountain-200 ocupa os 6 primeiros lugares (Mountain-200 Black, 38: 4,40 mi). |
| 5 | Southwest lidera (24,18 mi), seguido de Canada (16,36 mi) e Northwest (16,08 mi). América do Norte soma 79,4 mi (72%). |
| 6 | Linda Mitchell (10,37 mi), Jillian Carson (10,07 mi) e Michael Blythe (9,29 mi) lideram. O ticket de revenda vai de 10,8 mil a 35,0 mil por pedido, contra 1,06 mil no online. |
| 7 | Revenda: 3.806 pedidos e 80,49 mi (73,3%). Online: 27.659 pedidos e 29,36 mi (26,7%). |
| 8 | 95,5% dos itens estão na oferta "No Discount". O total descontado é de 0,53 mi (0,5% da receita bruta); a maior perda vem da "Touring-1000 Promotion" (145 mil). |
| 9 | Margem total de 9,37 mi (8,5%). Accessories tem a maior margem percentual (50,0%), mas Bikes gera a maior margem absoluta (7,94 mi, só 8,4%). Components fica em 4,2%. |
| 10 | 19.119 clientes compraram ao menos uma vez: 1.412 novos em 2022, 2.955 em 2023, 8.767 em 2024 e 5.985 no 1º semestre de 2025. |

## Padrões reconhecidos nos dados

1. **Concentração em poucos produtos e categorias (Pareto).** Bicicletas somam 86%
   da receita e os 10 maiores produtos são todos bicicletas, embora acessórios e
   roupas vendam quase o mesmo volume em unidades. Volume e receita contam
   histórias diferentes.
2. **Dois canais com comportamentos opostos.** A revenda tem poucos pedidos de alto
   valor (ticket ~21 mil) e concentra 73% da receita; o online tem muitos pedidos
   pequenos (ticket ~1 mil). O ticket médio geral (3,5 mil) não representa nenhum
   dos dois, o que mostra a importância de analisar por canal.
3. **Sazonalidade da revenda em ciclos.** Em 2024 os pedidos de revenda alternam
   meses fracos (~95–105 pedidos) com meses fortes (~175–186 pedidos: mar, jun, jul,
   set, out, dez), padrão típico de reposição periódica de estoque das lojas.
4. **Crescimento acelerado do online.** A receita online mensal passa de ~0,5 mi
   (jan/2024) para ~1,9 mi (mai/2025), quase 4 vezes. No mesmo período os novos
   clientes saltam de 2.955 (2023) para 8.767 (2024), o que indica que o
   crescimento de 2024 veio da aquisição de clientes no canal online.
5. **Fim da série incompleto.** A revenda não tem pedidos depois de abril/2025 e
   junho/2025 tem só 47 mil de receita. A queda no fim da série é recorte da base,
   não perda de desempenho, e não deve ser lida como tendência.
6. **Margem e volume não andam juntos.** Acessórios têm margem de 50% mas pouca
   receita; bicicletas têm margem de 8% mas sustentam 85% da margem absoluta.
   Componentes vendem 11,8 mi com margem de apenas 4%.
7. **Recompra.** 7.470 dos 19.119 clientes (39%) fizeram mais de um pedido.
