"""
Prepara os CSVs do "AdventureWorks OLTP install script" (Microsoft) para
importação no PostgreSQL.

Porta em Python do script update_csvs.rb do projeto AdventureWorks-for-Postgres
(Lorin Thwaits, licença MIT), para evitar a dependência de Ruby.

Uso: python prepare_csvs.py <pasta_com_csvs>
"""
import sys
from pathlib import Path

WS = " \t\n\v\f\r"


def rb_strip(s: str) -> str:
    # String#strip do Ruby: remove espaços no início e espaços/NUL no fim
    return s.lstrip(WS).rstrip(WS + "\0")


def fix_part(part_index: int, part: str) -> str:
    if part_index == 0 and part == "\0":
        part = "00"
    else:
        part = part.replace("\0", "")
    if part[:1] == "<" and part[-1:] == ">":
        return '"' + part + '"'
    if part[1:2] == "<" and part[-1:] == ">":
        return '"' + part[1:] + '"'
    if "\t" in part:
        return '"' + part + '"'
    return part


def process(content: str):
    lines = content.splitlines(keepends=True)
    if not lines:
        return None
    first = lines[0]
    is_needed = is_pipes = is_cleaning = False
    if "+|" in first:
        is_pipes = is_needed = is_cleaning = True
    if first.startswith("\ufeff"):
        lines[0] = first[1:]
        is_needed = True
    if "&|" in first or "\tE6100000010C" in first:
        is_needed = is_cleaning = True
    if not is_needed:
        return None

    out = []
    text = ""
    for line in lines:
        if is_pipes:
            line = line.replace("|474946383961", "|\\x474946383961").replace('"', '""')
            while "&|" in line:
                end = line.index("&|")
                text += rb_strip(line[:end])
                out.append("\t".join(fix_part(i, p) for i, p in enumerate(text.split("+|"))))
                out.append("\n")
                text = ""
                line = line[end + 2:]
            if rb_strip(line):
                text += line.replace("\r\n", "\\n").replace("\n", "\\n")
        elif is_cleaning:
            out.append(
                line.replace('"', '""')
                .replace("&|\n", "\n")
                .replace("&|\r\n", "\n")
                .replace("\tE6100000010C", "\t\\xE6100000010C")
                .replace("\r\n", "\n")
            )
        else:
            out.append(line)
    return "".join(out)


def main(folder: str):
    for csv in sorted(Path(folder).glob("*.csv")):
        raw = csv.read_bytes()
        try:
            content = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        result = process(content)
        if result is not None:
            print(f"Processando {csv.name}")
            csv.write_text(result, encoding="utf-8", newline="")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ".")
