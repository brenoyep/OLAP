"""Baixa o AdventureWorks OLTP (Microsoft) e o install.sql do projeto
AdventureWorks-for-Postgres, extrai os CSVs e os prepara para o PostgreSQL.
Uso: python fetch_adventureworks.py <pasta_destino>"""
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

from prepare_csvs import main as prepare_csvs

ZIP_URL = ("https://github.com/Microsoft/sql-server-samples/releases/download/"
           "adventureworks/AdventureWorks-oltp-install-script.zip")
INSTALL_URL = ("https://raw.githubusercontent.com/lorint/AdventureWorks-for-Postgres/"
               "master/install.sql")


def download(url: str) -> bytes:
    print(f"Baixando {url}")
    with urllib.request.urlopen(url, timeout=300) as resp:
        return resp.read()


def main(dest: str) -> None:
    out = Path(dest)
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(download(ZIP_URL))) as zf:
        for member in zf.namelist():
            if member.lower().endswith(".csv"):
                (out / Path(member).name).write_bytes(zf.read(member))
    (out / "install.sql").write_bytes(download(INSTALL_URL))
    prepare_csvs(str(out))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/aw")
