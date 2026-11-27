#!/bin/bash
# Executado só na primeira inicialização do container (volume vazio).
set -e
echo ">> Carregando AdventureWorks no banco ${POSTGRES_DB} (leva cerca de 1 minuto)..."
cd /aw
psql -q -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f install.sql > /tmp/install.log 2>&1 || true
psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc \
  "SELECT '>> Pedidos carregados: ' || COUNT(*) FROM sales.salesorderheader"
