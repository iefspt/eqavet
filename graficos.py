"""graficos.py - gráficos (Plotly) e relatório HTML partilhável."""
from __future__ import annotations

import base64
import datetime as dt
import html
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go


def logo_para_data_uri(caminho) -> str | None:
    """Lê um ficheiro de imagem e devolve-o como data URI, para embutir no
    HTML sem depender de um ficheiro externo."""
    p = Path(caminho)
    if not p.exists():
        return None
    tipo = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
    dados = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:{tipo};base64,{dados}"


def curto(texto: str, n: int = 60) -> str:
    texto = " ".join(str(texto).split())
    return texto if len(texto) <= n else texto[: n - 1] + "…"


PALETA_OMISSAO = ["#5C8A32", "#C98A2E", "#80B048", "#4A6FA5", "#A6433A", "#8A6BB0", "#3E8E8A", "#B0954A"]
ESCALA_CORRELACAO = [[0, "#A6433A"], [0.5, "#f2f2ee"], [1, "#5C8A32"]]


def graficos_evolucao(matriz: pd.DataFrame, nomes: list, indicadores: pd.DataFrame, cores: list | None = None) -> list:
    """Um gráfico de linhas por unidade (% e médias 1-4 não se misturam)."""
    unidades = dict(zip(indicadores["nome"], indicadores["unidade"]))
    paleta = cores or PALETA_OMISSAO
    figs = []
    for unidade in dict.fromkeys(unidades.get(n, "%") for n in nomes):
        fig = go.Figure()
        i = 0
        for n in nomes:
            if unidades.get(n, "%") != unidade:
                continue
            fig.add_trace(
                go.Scatter(
                    x=list(matriz.columns),
                    y=matriz.loc[n].to_numpy(dtype=float),
                    mode="lines+markers",
                    name=curto(n, 55),
                    line=dict(color=paleta[i % len(paleta)]),
                    marker=dict(color=paleta[i % len(paleta)]),
                    hovertemplate=html.escape(curto(n, 80)) + "<br>%{x}: %{y}<extra></extra>",
                    connectgaps=False,
                )
            )
            i += 1
        fig.update_layout(
            title="Evolução por período" + (" (%)" if unidade == "%" else f" ({unidade})"),
            yaxis_title=unidade,
            height=460,
            legend=dict(orientation="h", y=-0.3),
            margin=dict(l=40, r=20, t=60, b=40),
        )
        fig.update_xaxes(type="category")
        figs.append(fig)
    return figs


def grafico_heatmap(corr: pd.DataFrame) -> go.Figure:
    """Mapa de calor das correlações. Os eixos usam números; a legenda
    completa é mostrada à parte na aplicação."""
    rotulos = [f"{i + 1}" for i in range(len(corr))]
    nomes = [curto(n, 90) for n in corr.index]
    fig = go.Figure(
        go.Heatmap(
            z=corr.to_numpy(dtype=float),
            x=rotulos,
            y=rotulos,
            zmin=-1,
            zmax=1,
            colorscale=ESCALA_CORRELACAO,
            customdata=np.array([[(a, b) for b in nomes] for a in nomes], dtype=object),
            hovertemplate="%{customdata[0]}<br>%{customdata[1]}<br>r = %{z:.2f}<extra></extra>",
            colorbar=dict(title="r"),
        )
    )
    fig.update_yaxes(autorange="reversed", type="category")
    fig.update_xaxes(type="category")
    fig.update_layout(height=620, margin=dict(l=40, r=20, t=40, b=40), title="Correlações entre indicadores")
    return fig


def grafico_dispersao(matriz: pd.DataFrame, a: str, b: str, desfasamento: int = 0) -> go.Figure:
    x = matriz.loc[a].to_numpy(dtype=float)
    y = matriz.loc[b].to_numpy(dtype=float)
    ciclos = np.array(list(matriz.columns))
    if desfasamento > 0:
        x, y, ciclos = x[:-desfasamento], y[desfasamento:], ciclos[:-desfasamento]
    ok = ~np.isnan(x) & ~np.isnan(y)
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=x[ok],
            y=y[ok],
            mode="markers+text",
            text=ciclos[ok],
            textposition="top center",
            marker=dict(size=10, color="#5C8A32"),
            name="ciclos",
            showlegend=False,
        )
    )
    if ok.sum() >= 3 and np.ptp(x[ok]) > 0:
        declive, ordenada = np.polyfit(x[ok], y[ok], 1)
        xs = np.linspace(x[ok].min(), x[ok].max(), 50)
        fig.add_trace(go.Scatter(x=xs, y=declive * xs + ordenada, mode="lines", line=dict(color="#C98A2E", dash="dot"), name="tendência", showlegend=False))
    sufixo_b = f" (ciclo seguinte, t+{desfasamento})" if desfasamento else ""
    fig.update_layout(
        xaxis_title=curto(a, 80),
        yaxis_title=curto(b, 80) + sufixo_b,
        height=500,
        margin=dict(l=40, r=20, t=30, b=40),
    )
    return fig


def relatorio_html(
    matriz: pd.DataFrame,
    indicadores: pd.DataFrame,
    nomes_evolucao: list,
    titulo: str = "Indicadores EQAVET",
    notas: str = "",
    corr: pd.DataFrame | None = None,
    pares: pd.DataFrame | None = None,
    parametros_analise: str = "",
    offline: bool = False,
    logo_path=None,
    nome_escola: str = "",
) -> bytes:
    """Gera um ficheiro HTML único, com gráficos interativos, para partilhar.
    Pode ser aberto em qualquer browser (e impresso para PDF)."""
    logo_uri = logo_para_data_uri(logo_path) if logo_path else None
    partes = []
    primeiro = True

    def fig_html(fig):
        nonlocal primeiro
        modo = True if (offline and primeiro) else ("cdn" if primeiro and not offline else False)
        primeiro = False
        return fig.to_html(full_html=False, include_plotlyjs=modo)

    if notas.strip():
        partes.append("<h2>Notas</h2>" + "".join(f"<p>{html.escape(p)}</p>" for p in notas.strip().split("\n") if p.strip()))

    if nomes_evolucao:
        partes.append("<h2>Evolução dos indicadores</h2>")
        for fig in graficos_evolucao(matriz, nomes_evolucao, indicadores, cores=PALETA_OMISSAO):
            partes.append(fig_html(fig))
        tabela = matriz.loc[nomes_evolucao].round(1)
        tabela.index = [html.escape(str(n)) for n in tabela.index]
        partes.append(tabela.to_html(na_rep="—", classes="tabela", escape=False))

    if corr is not None and not corr.empty:
        partes.append("<h2>Relações entre indicadores</h2>")
        if parametros_analise:
            partes.append(f"<p class='peq'>{html.escape(parametros_analise)}</p>")
        partes.append(fig_html(grafico_heatmap(corr)))
        legenda = "".join(f"<li>{i + 1}. {html.escape(str(n))}</li>" for i, n in enumerate(corr.index))
        partes.append(f"<details><summary>Legenda dos números do mapa</summary><ol class='peq'>{legenda}</ol></details>")
    if pares is not None and not pares.empty:
        t = pares.copy()
        t["r"] = t["r"].round(2)
        t["p"] = t["p"].round(3)
        t = t.drop(columns=[c for c in ("esperada",) if c in t.columns])
        t["A"] = t["A"].map(lambda s: html.escape(curto(s, 90)))
        t["B"] = t["B"].map(lambda s: html.escape(curto(s, 90)))
        partes.append("<h3>Relações mais fortes</h3>" + t.to_html(index=False, classes="tabela", escape=False))

    partes.append(
        "<p class='aviso'>Aviso: com poucos ciclos de formação, as correlações são pouco estáveis e "
        "uma relação forte pode dever-se ao acaso. Correlação não implica causalidade; "
        "usar como pista para análise, não como conclusão.</p>"
    )

    corpo = "\n".join(partes)
    documento = f"""<!DOCTYPE html>
<html lang="pt"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(titulo)}</title>
<style>
 body {{ font-family: system-ui, Segoe UI, Arial, sans-serif; max-width: 1100px; margin: 2rem auto; padding: 0 1rem; color:#222; }}
 h1 {{ margin-bottom:.2rem; color:#5C8A32 }} .sub {{ color:#666; margin-top:0 }}
 h2, h3 {{ border-bottom:2px solid #80B048; padding-bottom:.3rem; margin-top:2.2rem; color:#5C8A32 }}
 .tabela {{ border-collapse:collapse; font-size:.85rem; width:100%; margin:1rem 0 }}
 .tabela th {{ background:#5C8A32; color:#fff; border:1px solid #5C8A32; padding:.3rem .5rem; text-align:right }}
 .tabela td {{ border:1px solid #ddd; padding:.3rem .5rem; text-align:right }}
 .tabela th:first-child, .tabela td:first-child {{ text-align:left }}
 .peq {{ font-size:.85rem; color:#555 }} .aviso {{ background:#fff7e0; border:1px solid #f0d78c; padding:.7rem 1rem; border-radius:6px; margin-top:2rem }}
 .cabecalho {{ display:flex; align-items:center; gap:1.2rem; margin-bottom:.5rem }}
 .cabecalho img {{ height:70px; width:auto }}
 @media print {{ body {{ max-width:none }} }}
</style></head><body>
<div class="cabecalho">
{f'<img src="{logo_uri}" alt="Logótipo">' if logo_uri else ''}
<div><h1>{html.escape(titulo)}</h1>
<p class="sub">{html.escape(nome_escola) + " · " if nome_escola else ""}Períodos {html.escape(str(matriz.columns[0]))} a {html.escape(str(matriz.columns[-1]))} · gerado em {dt.date.today().strftime('%d/%m/%Y')}</p></div>
</div>
{corpo}
</body></html>"""
    return documento.encode("utf-8")
