-- ATENÇÃO: apaga todo o Data Warehouse (staging, dw e kpi).
-- Use apenas para recomeçar do zero; a próxima execução da DAG 01
-- recria as estruturas e faz a carga inicial completa.
DROP SCHEMA IF EXISTS kpi CASCADE;
DROP SCHEMA IF EXISTS dw CASCADE;
DROP SCHEMA IF EXISTS staging CASCADE;
