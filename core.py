"""core.py - lógica de dados da aplicação EQAVET.

Contém: leitura do Excel, base de dados SQLite, importação anual e análise
de correlações. Não depende do Streamlit nem do Plotly, por isso pode ser
testado à parte.
"""
from __future__ import annotations

import datetime as dt
import re
import sqlite3
import warnings
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl import load_workbook
from scipy import stats

DB_PATH = Path(__file__).with_name("eqavet.db")

CICLO_RE = re.compile(r"^\s*(\d{4})\s*/\s*(\d{4})\s*$")
CODIGO_RE = re.compile(r"^\s*(\d+\s*[a-z]\d*\))", re.IGNORECASE)

# Indicadores em que um 0 costuma significar "sem dados" (ex.: nenhum
# empregador avaliou diplomados nesse grupo) e não um zero verdadeiro.
PADRAO_ZEROS_SEM_DADOS = "satisfação dos empregadores"


def normalizar(texto) -> str:
    """Remove espaços a mais (o Excel tem espaços no fim dos nomes)."""
    return " ".join(str(texto).split())


# --------------------------------------------------------------------------
# Leitura do Excel
# --------------------------------------------------------------------------
@dataclass
class Leitura:
    indicadores: pd.DataFrame  # nome, codigo, nivel, pai, ordem, unidade
    valores: pd.DataFrame  # nome, ciclo, valor
    ciclos: list = field(default_factory=list)
    zeros_convertidos: int = 0
    escala_convertida: bool = False  # valores em fração (0,07) passaram a % (7)


def _para_numero(v):
    if v is None or isinstance(v, bool):
        return np.nan
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        t = v.strip().replace("%", "").replace(",", ".")
        if t in ("", "-", "–", "n.d.", "nd", "n/d"):
            return np.nan
        try:
            return float(t)
        except ValueError:
            return np.nan
    return np.nan


def _encontrar_cabecalho(ws):
    """Procura a linha onde estão os ciclos (ex.: 2011/2014)."""
    for linha in ws.iter_rows(min_row=1, max_row=80):
        colunas = {c.column: normalizar(c.value) for c in linha if c.value is not None and CICLO_RE.match(str(c.value))}
        if colunas:
            return linha[0].row, colunas
    return None, {}


def ler_excel(ficheiro, zeros_como_sem_dados: bool = True) -> Leitura:
    """Lê o Excel no formato do relatório EQAVET (indicadores em linhas,
    ciclos em colunas) e devolve os dados em formato 'longo'."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # aviso dos gráficos sparkline
        wb = load_workbook(ficheiro, data_only=True)

    ws = linha_cab = ciclos_por_coluna = None
    for folha in wb.worksheets:
        linha_cab, ciclos_por_coluna = _encontrar_cabecalho(folha)
        if ciclos_por_coluna:
            ws = folha
            break
    if ws is None:
        raise ValueError("Não encontrei colunas de ciclos (ex.: 2011/2014) no ficheiro.")

    col_min_ciclo = min(ciclos_por_coluna)
    registos = []  # (coluna_do_nome, nome, {ciclo: valor})
    for linha in ws.iter_rows(min_row=linha_cab + 1):
        rotulo = None
        col_rotulo = None
        for c in linha:
            if c.column >= col_min_ciclo:
                break
            if isinstance(c.value, str) and c.value.strip():
                if normalizar(c.value).casefold() in ("resultado", "resultados"):
                    continue  # coluna de etiqueta, não é um indicador
                rotulo, col_rotulo = normalizar(c.value), c.column
                break
        if rotulo is None:
            continue
        valores = {}
        tem_valor = False
        for c in linha:
            if c.column in ciclos_por_coluna:
                v = _para_numero(c.value)
                valores[ciclos_por_coluna[c.column]] = (v, isinstance(c.value, str))
                if not np.isnan(v):
                    tem_valor = True
        if not tem_valor:
            continue  # títulos, notas, linhas vazias
        registos.append((col_rotulo, rotulo, valores))

    if not registos:
        raise ValueError("Encontrei os ciclos, mas nenhuma linha com valores.")

    col_base = min(r[0] for r in registos)
    ind_linhas, val_linhas = [], []
    pilha = []  # [(nivel, nome)]
    vistos = set()
    for ordem, (col, nome, valores) in enumerate(registos):
        nivel = col - col_base
        while pilha and pilha[-1][0] >= nivel:
            pilha.pop()
        pai = pilha[-1][1] if pilha else None
        if nome in vistos:  # nomes repetidos: distinguir pelo pai
            nome = f"{nome} [{pai}]"
        vistos.add(nome)
        pilha.append((nivel, nome))
        m = CODIGO_RE.match(nome)
        ind_linhas.append(
            dict(
                nome=nome,
                codigo=normalizar(m.group(1)) if m else None,
                nivel=nivel,
                pai=pai,
                ordem=float(ordem),
                unidade="média (1-4)" if nome.casefold().startswith("média") else "%",
            )
        )
        for ciclo, (v, era_texto) in valores.items():
            val_linhas.append(dict(nome=nome, ciclo=ciclo, valor=v, era_texto=era_texto))

    indicadores = pd.DataFrame(ind_linhas)
    valores = pd.DataFrame(val_linhas)

    # Ficheiros com taxas em fração (0,07 = 7%): converter para percentagem.
    # Valores escritos como texto ("8,14%") já vêm em percentagem. A decisão é
    # tomada para o ficheiro todo, para não mexer em ficheiros já em %.
    e_taxa = valores["nome"].str.casefold().str.startswith("taxa")
    maximo = valores.loc[e_taxa & ~valores["era_texto"], "valor"].max()
    escala_convertida = bool(e_taxa.any() and pd.notna(maximo) and maximo <= 1.5)
    if escala_convertida:
        mult = e_taxa & ~valores["era_texto"]
        valores.loc[mult, "valor"] = (valores.loc[mult, "valor"] * 100).round(6)
    valores = valores.drop(columns="era_texto")

    convertidos = 0
    if zeros_como_sem_dados:
        mask = valores["nome"].str.casefold().str.contains(PADRAO_ZEROS_SEM_DADOS) & (valores["valor"] == 0)
        convertidos = int(mask.sum())
        valores.loc[mask, "valor"] = np.nan

    ciclos = sorted(set(ciclos_por_coluna.values()))
    return Leitura(indicadores, valores, ciclos, convertidos, escala_convertida)


# --------------------------------------------------------------------------
# Base de dados
# --------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS indicadores (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    nome    TEXT UNIQUE NOT NULL,
    codigo  TEXT,
    nivel   INTEGER DEFAULT 0,
    pai     TEXT,
    ordem   REAL,
    unidade TEXT DEFAULT '%'
);
CREATE TABLE IF NOT EXISTS valores (
    indicador_id INTEGER NOT NULL REFERENCES indicadores(id) ON DELETE CASCADE,
    ciclo        TEXT NOT NULL,
    valor        REAL,               -- NULL = sem dados
    PRIMARY KEY (indicador_id, ciclo)
);
CREATE TABLE IF NOT EXISTS importacoes (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    data    TEXT,
    ficheiro TEXT,
    resumo  TEXT
);
"""


def ligar(caminho=DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(caminho)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def obter_indicadores(conn) -> pd.DataFrame:
    return pd.read_sql("SELECT nome, codigo, nivel, pai, ordem, unidade FROM indicadores ORDER BY ordem", conn)


def obter_valores_longos(conn) -> pd.DataFrame:
    return pd.read_sql(
        "SELECT i.nome AS nome, v.ciclo AS ciclo, v.valor AS valor "
        "FROM valores v JOIN indicadores i ON i.id = v.indicador_id",
        conn,
    )


def obter_matriz(conn):
    """Devolve (indicadores, matriz) - matriz: linhas = indicadores, colunas = ciclos."""
    ind = obter_indicadores(conn)
    if ind.empty:
        return ind, pd.DataFrame()
    val = obter_valores_longos(conn)
    if val.empty:
        return ind, pd.DataFrame(index=ind["nome"])
    m = val.pivot(index="nome", columns="ciclo", values="valor")
    m = m.reindex(ind["nome"]).reindex(sorted(m.columns), axis=1).astype(float)
    m.index.name = "nome"
    return ind, m


def resumo_bd(conn) -> dict:
    ind, m = obter_matriz(conn)
    ciclos = list(m.columns) if not m.empty else []
    return dict(n_indicadores=len(ind), ciclos=ciclos)


# --------------------------------------------------------------------------
# Importação anual
# --------------------------------------------------------------------------
def planear_importacao(conn, leitura: Leitura) -> dict:
    """Compara o ficheiro com a base de dados, sem gravar nada."""
    ind_bd = obter_indicadores(conn)
    atual = obter_valores_longos(conn).rename(columns={"valor": "valor_bd"})
    cmp = leitura.valores.merge(atual, on=["nome", "ciclo"], how="left", indicator=True)
    novo = (cmp["_merge"] == "left_only").to_numpy()
    v = cmp["valor"].astype(float).to_numpy()
    vbd = cmp["valor_bd"].astype(float).to_numpy()
    igual = (~novo) & np.isclose(v, vbd, equal_nan=True)
    cmp["estado"] = np.where(novo, "novo", np.where(igual, "igual", "alterado"))
    cmp = cmp.drop(columns="_merge")

    ciclos_bd = set(resumo_bd(conn)["ciclos"])
    return dict(
        comparacao=cmp,
        indicadores_novos=[n for n in leitura.indicadores["nome"] if n not in set(ind_bd["nome"])],
        ciclos_novos=[c for c in leitura.ciclos if c not in ciclos_bd],
        n_novos=int(novo.sum()),
        n_alterados=int((cmp["estado"] == "alterado").sum()),
        n_iguais=int((cmp["estado"] == "igual").sum()),
    )


def aplicar_importacao(conn, leitura: Leitura, plano: dict, atualizar_alterados: bool, nome_ficheiro: str = "") -> dict:
    """Grava na base de dados. Devolve contagens do que foi feito."""
    cmp = plano["comparacao"]
    with conn:
        ids = dict(conn.execute("SELECT nome, id FROM indicadores").fetchall())
        max_ordem = conn.execute("SELECT COALESCE(MAX(ordem), 0) FROM indicadores").fetchone()[0]
        for i, r in enumerate(leitura.indicadores.itertuples(index=False)):
            if r.nome not in ids:
                cur = conn.execute(
                    "INSERT INTO indicadores (nome, codigo, nivel, pai, ordem, unidade) VALUES (?,?,?,?,?,?)",
                    (
                        r.nome,
                        None if pd.isna(r.codigo) else r.codigo,
                        int(r.nivel),
                        None if pd.isna(r.pai) else r.pai,
                        max_ordem + 1 + i,
                        r.unidade,
                    ),
                )
                ids[r.nome] = cur.lastrowid

        gravar = cmp[(cmp["estado"] == "novo") | ((cmp["estado"] == "alterado") & atualizar_alterados)]
        for r in gravar.itertuples(index=False):
            conn.execute(
                "INSERT OR REPLACE INTO valores (indicador_id, ciclo, valor) VALUES (?,?,?)",
                (ids[r.nome], r.ciclo, None if pd.isna(r.valor) else float(r.valor)),
            )
        n_nov = int((gravar["estado"] == "novo").sum())
        n_alt = int((gravar["estado"] == "alterado").sum())
        conn.execute(
            "INSERT INTO importacoes (data, ficheiro, resumo) VALUES (?,?,?)",
            (
                dt.datetime.now().isoformat(timespec="seconds"),
                nome_ficheiro,
                f"{n_nov} valores novos, {n_alt} atualizados; ciclos novos: {', '.join(plano['ciclos_novos']) or '-'}",
            ),
        )
    return dict(novos=n_nov, atualizados=n_alt)


def historico_importacoes(conn) -> pd.DataFrame:
    return pd.read_sql("SELECT data, ficheiro, resumo FROM importacoes ORDER BY id DESC", conn)


def guardar_matriz(conn, original: pd.DataFrame, editada: pd.DataFrame) -> int:
    """Grava as células que mudaram na edição manual. Célula vazia = sem dados."""
    ids = dict(conn.execute("SELECT nome, id FROM indicadores").fetchall())
    n = 0
    with conn:
        for nome in editada.index:
            for ciclo in editada.columns:
                novo = editada.at[nome, ciclo]
                velho = original.at[nome, ciclo] if (nome in original.index and ciclo in original.columns) else np.nan
                novo = np.nan if novo is None else float(novo)
                if np.isclose(novo, velho, equal_nan=True):
                    continue
                conn.execute(
                    "INSERT OR REPLACE INTO valores (indicador_id, ciclo, valor) VALUES (?,?,?)",
                    (ids[nome], ciclo, None if np.isnan(novo) else novo),
                )
                n += 1
    return n


def eliminar_ciclo(conn, ciclo: str) -> int:
    with conn:
        return conn.execute("DELETE FROM valores WHERE ciclo = ?", (ciclo,)).rowcount


# --------------------------------------------------------------------------
# Análise
# --------------------------------------------------------------------------
def resumo_indicadores(matriz: pd.DataFrame, indicadores: pd.DataFrame) -> pd.DataFrame:
    """Último valor, variação face ao ciclo anterior e média por indicador."""
    linhas = []
    for nome in matriz.index:
        s = matriz.loc[nome].dropna()
        ultimo = s.iloc[-1] if len(s) else np.nan
        anterior = s.iloc[-2] if len(s) > 1 else np.nan
        linhas.append(
            dict(
                indicador=nome,
                ultimo_ciclo=s.index[-1] if len(s) else None,
                ultimo_valor=ultimo,
                variacao=ultimo - anterior if len(s) > 1 else np.nan,
                media=s.mean() if len(s) else np.nan,
                n_ciclos=len(s),
            )
        )
    return pd.DataFrame(linhas)


def _ancestrais(nome, pai_de):
    out = set()
    while pai_de.get(nome):
        nome = pai_de[nome]
        out.add(nome)
    return out


def relacao_esperada(a, b, pai_de) -> bool:
    """Indicadores da mesma família (pai/filho ou irmãos) estão ligados por
    construção (as partes somam o total), por isso a correlação é trivial."""
    if b in _ancestrais(a, pai_de) or a in _ancestrais(b, pai_de):
        return True
    return pai_de.get(a) is not None and pai_de.get(a) == pai_de.get(b)


def calcular_pares(matriz, indicadores, metodo="pearson", min_pares=6, desfasamento=0) -> pd.DataFrame:
    """Correlação entre todos os pares de indicadores.

    desfasamento = 0: mesmo ciclo. desfasamento = k: o indicador A no ciclo t
    com o indicador B no ciclo t+k (assume ciclos consecutivos).
    """
    nomes_ind = set(indicadores["nome"])
    pai_de = {n: (p if p in nomes_ind else None) for n, p in zip(indicadores["nome"], indicadores["pai"])}
    nomes = list(matriz.index)
    linhas = []
    for i, a in enumerate(nomes):
        for j, b in enumerate(nomes):
            if desfasamento == 0 and j <= i:
                continue
            if desfasamento > 0 and i == j:
                continue
            xa = matriz.loc[a].to_numpy(dtype=float)
            xb = matriz.loc[b].to_numpy(dtype=float)
            if desfasamento > 0:
                xa, xb = xa[:-desfasamento], xb[desfasamento:]
            ok = ~np.isnan(xa) & ~np.isnan(xb)
            n = int(ok.sum())
            if n < min_pares or np.ptp(xa[ok]) == 0 or np.ptp(xb[ok]) == 0:
                continue
            if metodo == "spearman":
                res = stats.spearmanr(xa[ok], xb[ok])
            else:
                res = stats.pearsonr(xa[ok], xb[ok])
            linhas.append(
                dict(
                    A=a,
                    B=b,
                    r=float(res.statistic),
                    p=float(res.pvalue),
                    n=n,
                    esperada=relacao_esperada(a, b, pai_de),
                )
            )
    df = pd.DataFrame(linhas, columns=["A", "B", "r", "p", "n", "esperada"])
    if not df.empty:
        df = df.reindex(df["r"].abs().sort_values(ascending=False).index).reset_index(drop=True)
    return df


def matriz_correlacao(matriz, metodo="pearson", min_pares=6) -> pd.DataFrame:
    return matriz.T.corr(method=metodo, min_periods=min_pares)


# --------------------------------------------------------------------------
# Exportação
# --------------------------------------------------------------------------
def matriz_para_excel(matriz: pd.DataFrame, indicadores: pd.DataFrame) -> bytes:
    unidades = dict(zip(indicadores["nome"], indicadores["unidade"]))
    df = matriz.copy()
    df.insert(0, "Unidade", [unidades.get(n, "%") for n in df.index])
    df.index.name = "Indicador"
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        df.to_excel(w, sheet_name="Indicadores")
        ws = w.sheets["Indicadores"]
        ws.column_dimensions["A"].width = 90
    return buf.getvalue()


# --------------------------------------------------------------------------
# Acesso de administrador
# --------------------------------------------------------------------------
import hashlib
import hmac
import json
import os

ADMIN_PATH = Path(__file__).with_name("admin.json")
_ITERACOES = 200_000


def admin_configurado() -> bool:
    return ADMIN_PATH.exists()


def _hash(password: str, sal: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), sal, _ITERACOES)


def definir_password(password: str) -> None:
    """Guarda a palavra-passe de administrador (apenas o hash, nunca o texto)."""
    sal = os.urandom(16)
    ADMIN_PATH.write_text(
        json.dumps({"sal": sal.hex(), "hash": _hash(password, sal).hex()}), encoding="utf-8"
    )


def verificar_password(password: str) -> bool:
    if not ADMIN_PATH.exists():
        return False
    try:
        dados = json.loads(ADMIN_PATH.read_text(encoding="utf-8"))
        esperado = bytes.fromhex(dados["hash"])
        sal = bytes.fromhex(dados["sal"])
    except (ValueError, KeyError, OSError):
        return False
    return hmac.compare_digest(_hash(password, sal), esperado)


# --------------------------------------------------------------------------
# Várias bases de dados
# --------------------------------------------------------------------------
import unicodedata

BASES_PATH = Path(__file__).with_name("bases.json")
BASE_OMISSAO = "EQAVET"


def slug(texto: str) -> str:
    s = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "base"


def listar_bases() -> dict:
    """{nome: caminho}. A base EQAVET original (eqavet.db) existe sempre."""
    bases = {BASE_OMISSAO: DB_PATH}
    if BASES_PATH.exists():
        try:
            for nome, ficheiro in json.loads(BASES_PATH.read_text(encoding="utf-8")).items():
                bases[nome] = DB_PATH.parent / ficheiro
        except (ValueError, OSError, AttributeError):
            pass
    return bases


def criar_base(nome: str) -> str:
    """Regista uma nova base de dados vazia. Devolve o nome limpo."""
    nome = normalizar(nome)
    if not nome:
        raise ValueError("Indique um nome para a base de dados.")
    if any(nome.casefold() == n.casefold() for n in listar_bases()):
        raise ValueError(f"Já existe uma base com o nome '{nome}'.")
    pasta = DB_PATH.parent / "dados"
    pasta.mkdir(exist_ok=True)
    ficheiro, i = f"dados/{slug(nome)}.db", 2
    while (DB_PATH.parent / ficheiro).exists():
        ficheiro, i = f"dados/{slug(nome)}-{i}.db", i + 1
    registo = {}
    if BASES_PATH.exists():
        try:
            registo = json.loads(BASES_PATH.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            registo = {}
    registo[nome] = ficheiro
    BASES_PATH.write_text(json.dumps(registo, ensure_ascii=False, indent=2), encoding="utf-8")
    ligar(DB_PATH.parent / ficheiro).close()  # cria o ficheiro e as tabelas
    return nome
