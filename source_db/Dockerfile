# Banco OLTP de origem: AdventureWorks (Microsoft) convertido para PostgreSQL.
# Etapa 1: um container Python baixa os dados oficiais da Microsoft e o
# install.sql do projeto AdventureWorks-for-Postgres (Lorin Thwaits, MIT)
# e prepara os CSVs. Etapa 2: a imagem do PostgreSQL recebe os arquivos
# prontos e os carrega na primeira inicialização.
FROM python:3.12-slim AS dados
WORKDIR /build
COPY prepare_csvs.py fetch_adventureworks.py ./
RUN python fetch_adventureworks.py /aw

FROM postgres:16
COPY --from=dados --chown=postgres:postgres /aw /aw
COPY init/ /docker-entrypoint-initdb.d/
