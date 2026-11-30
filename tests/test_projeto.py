"""
Testes automáticos do projeto, sem Docker, sem Airflow e sem banco de dados.

Eles leem os arquivos do repositório e conferem se as partes "conversam"
entre si, pegando erros comuns antes de subir o ambiente:

  * cada tabela extraída da origem tem tabela de staging com as mesmas colunas,
    a consulta de extração devolve o mesmo número de colunas e existe a linha
    de watermark em staging.etl_control;
  * cada dimensão depende só de tabelas que são extraídas;
  * existem exatamente 10 KPIs (views kpi01 a kpi10), todos citados no README;
  * as 3 DAGs têm os ids esperados e só a DAG 01 tem agendamento;
  * os arquivos SQL chamados pelas DAGs existem;
  * as extrações usam o pool que o docker-compose.yml cria;
  * os scripts de consulta (05, 06 e 07) só leem dados.

Como rodar (na pasta do projeto):
    python -m unittest discover -s tests -v
"""
import ast
import importlib.util
import os
import re
import unittest

PROJETO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SQL = os.path.join(PROJETO, "sql")
DAGS = os.path.join(PROJETO, "dags")
RESTRICOES = {"PRIMARY", "CONSTRAINT", "UNIQUE", "FOREIGN", "CHECK"}


def ler(*partes: str) -> str:
    with open(os.path.join(PROJETO, *partes), encoding="utf-8") as arquivo:
        return arquivo.read()


def carregar_tables():
    """Importa dags/etl/tables.py direto do arquivo (ele não depende do Airflow)."""
    spec = importlib.util.spec_from_file_location("tables", os.path.join(DAGS, "etl", "tables.py"))
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def sem_comentarios(sql: str) -> str:
    return re.sub(r"--.*", "", sql)


def contar_expressoes(lista_sql: str) -> int:
    """Conta as expressões de uma lista do SELECT. Primeiro apaga o que está
    entre parênteses (ex.: ROUND(a * b, 4)), de dentro para fora, para que as
    vírgulas dos argumentos de funções não sejam contadas."""
    anterior = None
    while anterior != lista_sql:
        anterior, lista_sql = lista_sql, re.sub(r"\([^()]*\)", "", lista_sql)
    return len([e for e in lista_sql.split(",") if e.strip()])


def tabelas_do_ddl() -> dict:
    """{'staging.stg_x': ['col1', 'col2', ...]} a partir do 01_ddl_data_warehouse.sql.
    Lê linha a linha: no DDL do projeto cada coluna fica na sua própria linha,
    entre a linha do CREATE TABLE e a linha que fecha com ');'."""
    tabelas, atual = {}, None
    for linha in sem_comentarios(ler("sql", "01_ddl_data_warehouse.sql")).splitlines():
        inicio = re.match(r"\s*CREATE TABLE IF NOT EXISTS ([\w.]+)", linha)
        if inicio:
            atual = tabelas.setdefault(inicio.group(1).lower(), [])
        elif atual is not None and linha.strip().startswith(");"):
            atual = None
        elif atual is not None and linha.strip():
            palavra = linha.split()[0]
            if palavra.upper() not in RESTRICOES:
                atual.append(palavra.lower())
    return tabelas


def nome_dag(caminho: str) -> str:
    return os.path.splitext(os.path.basename(caminho))[0]


def constantes_de(arquivo: str) -> dict:
    """Valores de atribuições simples (NOME = "texto" ou número) de um arquivo Python."""
    valores = {}
    for no in ast.parse(ler(arquivo)).body:
        if isinstance(no, ast.Assign) and isinstance(no.value, ast.Constant):
            for alvo in no.targets:
                if isinstance(alvo, ast.Name):
                    valores[alvo.id] = no.value.value
    return valores


def argumentos_do_decorator_dag(arquivo: str) -> dict:
    """Argumentos passados para @dag(...) em um arquivo de DAG (como texto do código)."""
    for no in ast.walk(ast.parse(ler(arquivo))):
        if isinstance(no, ast.FunctionDef):
            for dec in no.decorator_list:
                if isinstance(dec, ast.Call) and getattr(dec.func, "id", "") == "dag":
                    return {kw.arg: ast.unparse(kw.value) for kw in dec.keywords}
    return {}


class TestExtracao(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tables = carregar_tables()
        cls.ddl = tabelas_do_ddl()
        cls.ddl_texto = ler("sql", "01_ddl_data_warehouse.sql")

    def test_15_tabelas_de_origem(self):
        self.assertEqual(len(self.tables.EXTRACTIONS), 15)

    def test_staging_tem_as_mesmas_colunas(self):
        for origem, cfg in self.tables.EXTRACTIONS.items():
            with self.subTest(origem=origem):
                destino = cfg["staging_table"]
                self.assertIn(destino, self.ddl, f"{destino} não existe no DDL")
                self.assertEqual(sorted(cfg["columns"]), sorted(self.ddl[destino]))
                self.assertIn("modified_date", cfg["columns"])
                for pk in cfg["pk_columns"]:
                    self.assertIn(pk, cfg["columns"])

    def test_select_devolve_o_mesmo_numero_de_colunas(self):
        for origem, cfg in self.tables.EXTRACTIONS.items():
            with self.subTest(origem=origem):
                select = re.search(r"SELECT(.*?)\bFROM\b", cfg["select"], re.S | re.I).group(1)
                self.assertEqual(contar_expressoes(select), len(cfg["columns"]))
                self.assertRegex(cfg["select"], rf"FROM\s+{re.escape(origem)}\b")

    def test_toda_tabela_tem_linha_de_watermark(self):
        inicio = self.ddl_texto.index("INSERT INTO staging.etl_control")
        bloco = self.ddl_texto[inicio:self.ddl_texto.index(";", inicio)]
        controladas = set(re.findall(r"\('([\w.]+)'\)", bloco))
        self.assertEqual(controladas, set(self.tables.EXTRACTIONS))

    def test_dimensoes_e_fato_dependem_so_de_tabelas_extraidas(self):
        usadas = [t for fontes in self.tables.DIMENSION_SOURCES.values() for t in fontes]
        usadas += list(self.tables.FACT_SOURCES)
        for tabela in usadas:
            with self.subTest(tabela=tabela):
                self.assertIn(tabela, self.tables.EXTRACTIONS)


class TestKpis(unittest.TestCase):
    def test_dez_kpis_em_ordem_e_no_readme(self):
        kpis = ler("sql", "02_kpis.sql")
        views = [linha.split()[4] for linha in kpis.splitlines()
                 if linha.startswith("CREATE OR REPLACE VIEW")]
        numeros = [int(v[len("kpi.vw_kpi"):len("kpi.vw_kpi") + 2]) for v in views]
        self.assertEqual(numeros, list(range(1, 11)))
        readme = ler("README.md")
        for view in views:
            with self.subTest(view=view):
                self.assertIn(view, readme)


class TestDags(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.comum = constantes_de(os.path.join("dags", "etl", "common.py"))
        cls.arquivos = sorted(os.path.join("dags", nome) for nome in os.listdir(DAGS)
                              if re.fullmatch(r"adventureworks_0\d_\w+\.py", nome))

    def test_tres_dags_com_ids_esperados(self):
        ids = [self.comum[n] for n in ("DAG_EXTRACAO", "DAG_CARGA", "DAG_QUALIDADE")]
        self.assertEqual([nome_dag(a) for a in self.arquivos], ids)

    def test_so_a_dag_01_tem_agendamento(self):
        for arquivo in self.arquivos:
            with self.subTest(dag=nome_dag(arquivo)):
                schedule = argumentos_do_decorator_dag(arquivo).get("schedule")
                if nome_dag(arquivo).endswith("01_extracao"):
                    self.assertNotIn(schedule, (None, "None"))
                else:
                    self.assertEqual(schedule, "None")

    def test_arquivos_sql_chamados_pelas_dags_existem(self):
        for arquivo in self.arquivos:
            for nome in re.findall(r'run_sql_file\("([^"]+)"\)', ler(arquivo)):
                with self.subTest(arquivo=nome):
                    self.assertTrue(os.path.isfile(os.path.join(SQL, nome)))

    def test_extracao_usa_o_pool_criado_no_compose(self):
        dag01 = ler("dags", "adventureworks_01_extracao.py")
        self.assertIn("@task(pool=SOURCE_POOL)", dag01)
        compose = ler("docker-compose.yml")
        self.assertIn(f"airflow pools set {self.comum['SOURCE_POOL']} "
                      f"{self.comum['SOURCE_POOL_SLOTS']} ", compose)


class TestScriptsDeConsulta(unittest.TestCase):
    PROIBIDO = re.compile(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT)\b", re.I)

    def test_scripts_de_consulta_so_leem_dados(self):
        for nome in ("05_consultas_evidencias.sql", "06_analises_olap.sql", "07_analise_origem.sql"):
            with self.subTest(arquivo=nome):
                sql = sem_comentarios(ler("sql", nome))
                self.assertIsNone(self.PROIBIDO.search(sql))


if __name__ == "__main__":   # também dá para rodar: python tests/test_projeto.py
    unittest.main(verbosity=2)
