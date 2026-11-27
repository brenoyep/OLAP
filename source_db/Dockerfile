# Banco OLTP de origem: AdventureWorks (Microsoft) convertido para PostgreSQL.
# Os dados oficiais da Microsoft e o script de instalação do projeto
# AdventureWorks-for-Postgres (Lorin Thwaits, licença MIT) são baixados no build.
FROM postgres:16

RUN apt-get update \
 && apt-get install -y --no-install-recommends curl unzip python3 ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /aw
RUN curl -fsSL -o aw.zip https://github.com/Microsoft/sql-server-samples/releases/download/adventureworks/AdventureWorks-oltp-install-script.zip \
 && unzip -q aw.zip && rm aw.zip \
 && curl -fsSL -o install.sql https://raw.githubusercontent.com/lorint/AdventureWorks-for-Postgres/master/install.sql

COPY prepare_csvs.py /usr/local/bin/prepare_csvs.py
RUN python3 /usr/local/bin/prepare_csvs.py /aw && chown -R postgres:postgres /aw

COPY init/ /docker-entrypoint-initdb.d/
