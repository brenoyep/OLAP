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
import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
SQL = RAIZ / "sql"
DAGS = RAIZ / "dags"


def carregar_tables():
    """Importa dags/etl/tables.py direto do arquivo (ele não depende do Airflow)."""
    spec = importlib.util.spec_from_file_location("tables", DAGS / "etl" / "tables.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def sem_comentarios(sql: str) -> str:
    return re.sub(r"--[^\n]*", "", sql)


def separar_no_topo(texto: str) -> list:
    """Divide por vírgulas que estão fora de parênteses."""
    partes, nivel, atual = [], 0, ""
    for ch in texto:
        nivel += (ch == "(") - (ch == ")")
        if ch == "," and nivel == 0:
            partes.append(atual)
            atual = ""
        else:
            atual += ch
    partes.append(atual)
    return [p.strip() for p in partes if p.strip()]


def tabelas_do_ddl() -> dict:
    """{'staging.stg_x': ['col1', 'col2', ...]} a partir do 01_ddl_data_warehouse.sql."""
    ddl = sem_comentarios((SQL / "01_ddl_data_warehouse.sql").read_text(encoding="utf-8"))
    tabelas = {}
    for nome, corpo in re.findall(r"CREATE TABLE IF NOT EXISTS ([\w.]+) \((.*?)\n\);", ddl, re.S):
        colunas = []
        for item in separar_no_topo(corpo):
            primeira = item.split()[0].upper()
            if primeira not in ("PRIMARY", "CONSTRAINT", "UNIQUE", "FOREIGN", "CHECK"):
                colunas.append(item.split()[0].lower())
        tabelas[nome.lower()] = colunas
    return tabelas


def constantes_de(arquivo: Path) -> dict:
    """Valores de atribuições simples (NOME = "texto" ou número) de um arquivo Python."""
    valores = {}
    for no in ast.parse(arquivo.read_text(encoding="utf-8")).body:
        if isinstance(no, ast.Assign) and isinstance(no.value, ast.Constant):
            for alvo in no.targets:
                if isinstance(alvo, ast.Name):
                    valores[alvo.id] = no.value.value
    return valores


def argumentos_do_decorator_dag(arquivo: Path) -> dict:
    """Argumentos passados para @dag(...) em um arquivo de DAG (como texto do código)."""
    for no in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8"))):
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
        cls.ddl_texto = (SQL / "01_ddl_data_warehouse.sql").read_text(encoding="utf-8")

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
                self.assertEqual(len(separar_no_topo(select)), len(cfg["columns"]))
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
        kpis = (SQL / "02_kpis.sql").read_text(encoding="utf-8")
        views = re.findall(r"CREATE OR REPLACE VIEW (kpi\.vw_kpi(\d\d)_\w+)", kpis)
        self.assertEqual([n for _, n in views], [f"{i:02d}" for i in range(1, 11)])
        readme = (RAIZ / "README.md").read_text(encoding="utf-8")
        for view, _ in views:
            with self.subTest(view=view):
                self.assertIn(view, readme)


class TestDags(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.comum = constantes_de(DAGS / "etl" / "common.py")
        cls.arquivos = sorted(DAGS.glob("adventureworks_0*.py"))

    def test_tres_dags_com_ids_esperados(self):
        ids = [self.comum[n] for n in ("DAG_EXTRACAO", "DAG_CARGA", "DAG_QUALIDADE")]
        self.assertEqual([a.stem for a in self.arquivos], ids)

    def test_so_a_dag_01_tem_agendamento(self):
        for arquivo in self.arquivos:
            with self.subTest(dag=arquivo.stem):
                schedule = argumentos_do_decorator_dag(arquivo).get("schedule")
                if arquivo.stem.endswith("01_extracao"):
                    self.assertNotIn(schedule, (None, "None"))
                else:
                    self.assertEqual(schedule, "None")

    def test_arquivos_sql_chamados_pelas_dags_existem(self):
        for arquivo in self.arquivos:
            for nome in re.findall(r'run_sql_file\("([^"]+)"\)', arquivo.read_text(encoding="utf-8")):
                with self.subTest(arquivo=nome):
                    self.assertTrue((SQL / nome).is_file())

    def test_extracao_usa_o_pool_criado_no_compose(self):
        dag01 = (DAGS / "adventureworks_01_extracao.py").read_text(encoding="utf-8")
        self.assertIn("@task(pool=SOURCE_POOL)", dag01)
        compose = (RAIZ / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn(f"airflow pools set {self.comum['SOURCE_POOL']} "
                      f"{self.comum['SOURCE_POOL_SLOTS']} ", compose)


class TestScriptsDeConsulta(unittest.TestCase):
    PROIBIDO = re.compile(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT)\b", re.I)

    def test_scripts_de_consulta_so_leem_dados(self):
        for nome in ("05_consultas_evidencias.sql", "06_analises_olap.sql", "07_perfil_origem.sql"):
            with self.subTest(arquivo=nome):
                sql = sem_comentarios((SQL / nome).read_text(encoding="utf-8"))
                self.assertIsNone(self.PROIBIDO.search(sql))


if __name__ == "__main__":
    unittest.main()
