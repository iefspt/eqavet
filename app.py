"""app.py - Interface (Streamlit) da aplicação de Indicadores EQAVET.

Para correr: streamlit run app.py
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

import core
import graficos

NOME_ESCOLA = "Escola Profissional Salvaterra de Magos"
LOGO_PATH = Path(__file__).with_name("assets") / "logo_epsm.png"
VERDE_CLARO = "#80B048"
VERDE_ESCURO = "#5C8A32"

st.set_page_config(page_title="Indicadores EQAVET", layout="wide", page_icon=str(LOGO_PATH) if LOGO_PATH.exists() else "📊")

st.markdown(
    f"""
    <style>
    section[data-testid="stSidebar"] {{ background-color: #f3f8ee; border-right: 3px solid {VERDE_CLARO}; }}
    h1, h2, h3 {{ color: {VERDE_ESCURO}; }}
    div[data-testid="stMetric"] {{ background-color: #f3f8ee; border-radius: 8px; padding: .6rem; border: 1px solid {VERDE_CLARO}44; }}
    .stButton > button[kind="primary"], .stDownloadButton > button {{
        background-color: {VERDE_CLARO}; border-color: {VERDE_CLARO}; color: white;
    }}
    .stButton > button[kind="primary"]:hover, .stDownloadButton > button:hover {{
        background-color: {VERDE_ESCURO}; border-color: {VERDE_ESCURO};
    }}
    div[role="radiogroup"] label[data-baseweb="radio"] > div:first-child {{ border-color: {VERDE_ESCURO} !important; }}
    </style>
    """,
    unsafe_allow_html=True,
)

# Paleta usada nos gráficos, para coincidir com a identidade visual da escola.
PALETA_GRAFICOS = [VERDE_ESCURO, "#C98A2E", VERDE_CLARO, "#4A6FA5", "#A6433A", "#8A6BB0", "#3E8E8A", "#B0954A"]

def _matriz_atual():
    return core.obter_matriz(conn)


# ---------------------------------------------------------------------
# Barra lateral
# ---------------------------------------------------------------------
if LOGO_PATH.exists():
    st.sidebar.image(str(LOGO_PATH), width="stretch")
st.sidebar.title("Indicadores")
st.sidebar.caption(NOME_ESCOLA)
admin = st.session_state.get("admin", False)

# --- Base de dados ----------------------------------------------------------
bases = core.listar_bases()
if "_base_pendente" in st.session_state:  # acabou de ser criada na página de Administração
    st.session_state["base_escolhida"] = st.session_state.pop("_base_pendente")
if len(bases) > 1:
    base_nome = st.sidebar.selectbox("Base de dados", list(bases), key="base_escolhida")
else:
    base_nome = next(iter(bases))
DB_ATUAL = bases[base_nome]
conn = core.ligar(DB_ATUAL)

resumo = core.resumo_bd(conn)
if resumo["n_indicadores"] == 0:
    st.sidebar.info("Base de dados vazia." + (" Comece por importar um Excel." if admin else ""))
else:
    st.sidebar.success(f"{resumo['n_indicadores']} indicadores · {len(resumo['ciclos'])} períodos")
    st.sidebar.caption(f"{resumo['ciclos'][0]} → {resumo['ciclos'][-1]}")

# --- Modo de acesso -------------------------------------------------------
if admin:
    st.sidebar.markdown("**Modo administrador** 🔓")
    if st.sidebar.button("Terminar sessão de administrador"):
        st.session_state["admin"] = False
        st.rerun()
else:
    st.sidebar.markdown("**Modo consulta**")
    with st.sidebar.expander("🔒 Acesso de administrador"):
        if not core.admin_configurado():
            st.caption("Ainda não há palavra-passe de administrador. Defina uma (mínimo 6 caracteres).")
            nova = st.text_input("Nova palavra-passe", type="password", key="pw_nova")
            nova2 = st.text_input("Repetir palavra-passe", type="password", key="pw_nova2")
            if st.button("Definir e entrar"):
                if len(nova) < 6:
                    st.error("A palavra-passe tem de ter pelo menos 6 caracteres.")
                elif nova != nova2:
                    st.error("As palavras-passe não coincidem.")
                else:
                    core.definir_password(nova)
                    st.session_state["admin"] = True
                    st.rerun()
        else:
            pw = st.text_input("Palavra-passe", type="password", key="pw_login")
            if st.button("Entrar"):
                if core.verificar_password(pw):
                    st.session_state["admin"] = True
                    st.rerun()
                else:
                    st.error("Palavra-passe incorreta.")

PAGINAS_CONSULTA = ["📈 Evolução", "🔗 Relações entre indicadores", "📤 Exportar / Partilhar"]
PAGINAS_ADMIN = ["📥 Importar Excel", "✏️ Editar dados", "🗂️ Histórico", "⚙️ Administração"]
paginas = (["📥 Importar Excel"] + PAGINAS_CONSULTA + PAGINAS_ADMIN[1:]) if admin else PAGINAS_CONSULTA

pagina = st.sidebar.radio("Navegação", paginas)

# Segurança: as páginas de administração nunca correm fora do modo administrador.
if pagina in PAGINAS_ADMIN and not admin:
    st.warning("Esta página só está disponível em modo administrador.")
    st.stop()

MSG_SEM_DADOS = "Ainda não há dados. Importe um Excel primeiro." if admin else "Ainda não há dados disponíveis para consulta."

# ---------------------------------------------------------------------
# Importar Excel
# ---------------------------------------------------------------------
if pagina == "📥 Importar Excel":
    st.header("Importar Excel")
    st.write(
        "Carregue o ficheiro anual de indicadores. A aplicação mostra o que vai mudar na base de dados "
        "antes de gravar — nada é gravado sem confirmação sua."
    )
    zeros_sem_dados = st.checkbox(
        "Tratar valores 0 em indicadores de satisfação de empregadores como 'sem dados'",
        value=True,
        help="Evita que uma ausência de avaliação seja lida como um zero real, o que distorceria as análises.",
    )
    ficheiro = st.file_uploader("Ficheiro Excel (.xlsx)", type=["xlsx"])

    if ficheiro is not None:
        try:
            leitura = core.ler_excel(ficheiro, zeros_como_sem_dados=zeros_sem_dados)
        except Exception as e:
            st.error(f"Não consegui ler este ficheiro: {e}")
            st.stop()

        plano = core.planear_importacao(conn, leitura)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Valores novos", plano["n_novos"])
        c2.metric("Valores alterados", plano["n_alterados"])
        c3.metric("Sem alteração", plano["n_iguais"])
        c4.metric("Períodos novos", len(plano["ciclos_novos"]))

        if plano["ciclos_novos"]:
            st.write("**Períodos novos:** " + ", ".join(plano["ciclos_novos"]))
        if plano["indicadores_novos"]:
            with st.expander(f"{len(plano['indicadores_novos'])} indicador(es) novo(s) neste ficheiro"):
                for n in plano["indicadores_novos"]:
                    st.write("• " + n)
        if leitura.escala_convertida:
            st.caption("Valores em fração (ex.: 0,07) convertidos para percentagem (7%).")
        if leitura.zeros_convertidos:
            st.caption(f"{leitura.zeros_convertidos} valor(es) 0 foram tratados como 'sem dados'.")

        atualizar = True
        if plano["n_alterados"] > 0:
            st.warning(f"{plano['n_alterados']} valor(es) já existentes têm um valor diferente no ficheiro.")
            with st.expander("Ver o que muda"):
                st.dataframe(
                    plano["comparacao"].query("estado == 'alterado'")[["nome", "ciclo", "valor_bd", "valor"]]
                    .rename(columns={"nome": "Indicador", "ciclo": "Ciclo", "valor_bd": "Valor atual", "valor": "Valor no ficheiro"}),
                    hide_index=True,
                    width="stretch",
                )
            atualizar = st.checkbox("Atualizar estes valores alterados", value=False)

        if plano["n_novos"] == 0 and plano["n_alterados"] == 0:
            st.info("Não há nada de novo para importar deste ficheiro.")
        elif st.button("Confirmar importação", type="primary"):
            resultado = core.aplicar_importacao(conn, leitura, plano, atualizar, nome_ficheiro=ficheiro.name)
            st.success(f"Importação concluída: {resultado['novos']} valores novos, {resultado['atualizados']} atualizados.")
            st.rerun()

# ---------------------------------------------------------------------
# Evolução
# ---------------------------------------------------------------------
elif pagina == "📈 Evolução":
    st.header("Evolução dos indicadores")
    ind, m = _matriz_atual()
    if m.empty:
        st.info(MSG_SEM_DADOS)
    else:
        principais = ind[ind["nivel"] == 0]["nome"].tolist()
        escolhidos = st.multiselect(
            "Indicadores a mostrar", ind["nome"].tolist(),
            default=principais[:4] if len(principais) >= 4 else principais,
        )
        if escolhidos:
            for fig in graficos.graficos_evolucao(m, escolhidos, ind, cores=PALETA_GRAFICOS):
                st.plotly_chart(fig, width="stretch")
            with st.expander("Ver tabela de valores"):
                st.dataframe(m.loc[escolhidos].round(1), width="stretch")

            resumo_tab = core.resumo_indicadores(m.loc[escolhidos], ind)
            st.subheader("Resumo (último ciclo)")
            st.dataframe(
                resumo_tab.rename(columns={
                    "indicador": "Indicador", "ultimo_ciclo": "Último ciclo", "ultimo_valor": "Valor",
                    "variacao": "Variação vs. ciclo anterior", "media": "Média histórica", "n_ciclos": "Nº ciclos com dados",
                }).round(1),
                hide_index=True, width="stretch",
            )
        else:
            st.info("Escolha pelo menos um indicador.")

# ---------------------------------------------------------------------
# Relações entre indicadores
# ---------------------------------------------------------------------
elif pagina == "🔗 Relações entre indicadores":
    st.header("Relações entre indicadores")
    ind, m = _matriz_atual()
    if m.empty or m.shape[1] < 3:
        st.info("São precisos pelo menos 3 ciclos com dados para calcular relações.")
    else:
        st.info(
            "⚠️ Com poucos ciclos, as correlações são frágeis: uma relação forte pode ser coincidência. "
            "Use como pista para investigar, nunca como prova.",
            icon="⚠️",
        )
        c1, c2, c3 = st.columns(3)
        metodo = c1.selectbox("Método", ["pearson", "spearman"], format_func=lambda x: "Pearson (linear)" if x == "pearson" else "Spearman (ordinal, resiste a outliers)")
        desfasamento = c2.selectbox("Comparar", [0, 1], format_func=lambda x: "no mesmo ciclo" if x == 0 else "com o ciclo seguinte (A → B, t+1)")
        esconder_triviais = c3.checkbox("Esconder relações triviais (parte-todo)", value=True)

        pares = core.calcular_pares(m, ind, metodo=metodo, min_pares=max(3, m.shape[1] - 3), desfasamento=desfasamento)
        if esconder_triviais and not pares.empty:
            pares = pares[~pares["esperada"]]

        if pares.empty:
            st.warning("Não há pares suficientes com dados sobrepostos para calcular relações.")
        else:
            st.subheader("Mapa de correlações")
            corr = core.matriz_correlacao(m, metodo=metodo, min_pares=max(3, m.shape[1] - 3))
            st.plotly_chart(graficos.grafico_heatmap(corr), width="stretch")
            with st.expander("Legenda dos números do mapa"):
                st.write(pd.DataFrame({"Indicador": corr.index}, index=range(1, len(corr) + 1)))

            st.subheader("Relações mais fortes")
            tabela = pares.head(20).copy()
            tabela["Força"] = tabela["r"].abs().map(lambda v: "forte" if v >= 0.7 else ("moderada" if v >= 0.4 else "fraca"))
            st.dataframe(
                tabela[["A", "B", "r", "p", "n", "Força"]].rename(
                    columns={"A": "Indicador A", "B": "Indicador B", "r": "Correlação (r)", "p": "p-valor", "n": "Nº ciclos usados"}
                ).round({"Correlação (r)": 2, "p-valor": 3}),
                hide_index=True, width="stretch",
            )

            st.subheader("Explorar um par em detalhe")
            nomes = list(m.index)
            cc1, cc2 = st.columns(2)
            a = cc1.selectbox("Indicador A", nomes, index=0)
            b = cc2.selectbox("Indicador B", nomes, index=min(1, len(nomes) - 1))
            st.plotly_chart(graficos.grafico_dispersao(m, a, b, desfasamento), width="stretch")

# ---------------------------------------------------------------------
# Editar dados
# ---------------------------------------------------------------------
elif pagina == "✏️ Editar dados":
    st.header("Editar dados")
    ind, m = _matriz_atual()
    if m.empty:
        st.info(MSG_SEM_DADOS)
    else:
        st.caption("Pode corrigir valores diretamente na tabela. Deixe a célula vazia para marcar como 'sem dados'.")
        editada = st.data_editor(m, width="stretch", num_rows="fixed", key="editor_valores")
        if st.button("Guardar alterações", type="primary"):
            n = core.guardar_matriz(conn, m, editada)
            if n:
                st.success(f"{n} valor(es) atualizado(s).")
                st.rerun()
            else:
                st.info("Não há alterações para guardar.")

        st.divider()
        st.subheader("Remover um ciclo")
        ciclo_remover = st.selectbox("Ciclo", list(m.columns))
        if st.checkbox(f"Confirmo que quero apagar todos os valores do ciclo {ciclo_remover}"):
            if st.button("Apagar ciclo", type="secondary"):
                n = core.eliminar_ciclo(conn, ciclo_remover)
                st.success(f"{n} valor(es) removido(s).")
                st.rerun()

# ---------------------------------------------------------------------
# Exportar / Partilhar
# ---------------------------------------------------------------------
elif pagina == "📤 Exportar / Partilhar":
    st.header("Exportar e partilhar")
    ind, m = _matriz_atual()
    if m.empty:
        st.info(MSG_SEM_DADOS)
    else:
        st.subheader("Relatório para partilhar (HTML)")
        st.caption("Um único ficheiro que qualquer pessoa pode abrir num browser. Pode também ser impresso em PDF.")
        principais = ind[ind["nivel"] == 0]["nome"].tolist()
        nomes_rel = st.multiselect("Indicadores a incluir no relatório", ind["nome"].tolist(), default=principais)
        incluir_relacoes = st.checkbox("Incluir mapa de relações entre indicadores", value=True)
        notas = st.text_area("Notas a incluir no relatório (opcional)", "")
        offline = st.checkbox("Relatório totalmente offline (ficheiro maior, funciona sem internet)", value=False)

        corr = pares = None
        parametros = ""
        if incluir_relacoes and m.shape[1] >= 3:
            corr = core.matriz_correlacao(m, min_pares=max(3, m.shape[1] - 3))
            pares = core.calcular_pares(m, ind, min_pares=max(3, m.shape[1] - 3))
            pares = pares[~pares["esperada"]].head(15)
            parametros = "Correlação de Pearson, mesmo ciclo, relações parte-todo ocultadas."

        if st.button("Gerar relatório", type="primary"):
            conteudo = graficos.relatorio_html(
                m, ind, nomes_rel, titulo=f"Indicadores — {base_nome}", notas=notas,
                corr=corr, pares=pares, parametros_analise=parametros, offline=offline,
                logo_path=LOGO_PATH, nome_escola=NOME_ESCOLA,
            )
            st.download_button(
                "⬇️ Descarregar relatório HTML", data=conteudo,
                file_name=f"relatorio_{core.slug(base_nome)}_{dt.date.today():%Y%m%d}.html", mime="text/html",
            )

        st.divider()
        st.subheader("Dados em Excel")
        st.caption("Todos os indicadores e ciclos guardados na base de dados, num único ficheiro.")
        st.download_button(
            "⬇️ Descarregar Excel", data=core.matriz_para_excel(m, ind),
            file_name=f"indicadores_{core.slug(base_nome)}_{dt.date.today():%Y%m%d}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

# ---------------------------------------------------------------------
# Histórico
# ---------------------------------------------------------------------
elif pagina == "🗂️ Histórico":
    st.header("Histórico de importações")
    hist = core.historico_importacoes(conn)
    if hist.empty:
        st.info("Ainda não foi feita nenhuma importação.")
    else:
        st.dataframe(
            hist.rename(columns={"data": "Data", "ficheiro": "Ficheiro", "resumo": "Resumo"}),
            hide_index=True, width="stretch",
        )

# ---------------------------------------------------------------------
# Administração
# ---------------------------------------------------------------------
elif pagina == "⚙️ Administração":
    st.header("Administração")

    st.subheader("Cópia de segurança")
    st.caption("Descarregue o ficheiro com todos os dados e guarde-o num local seguro (pen, cloud da escola).")
    try:
        conn.commit()
        with open(DB_ATUAL, "rb") as f:
            st.download_button(
                f"⬇️ Descarregar cópia da base «{base_nome}»", data=f.read(),
                file_name=f"backup_{core.slug(base_nome)}_{dt.date.today():%Y%m%d}.db", mime="application/octet-stream",
            )
    except OSError as e:
        st.error(f"Não foi possível ler a base de dados: {e}")

    st.divider()
    st.subheader("Bases de dados")
    st.caption(
        "Cada base tem os seus próprios indicadores, histórico e análises, e é independente das outras. "
        "Depois de criar uma base, importe o Excel correspondente na página «Importar Excel»."
    )
    st.write("Bases existentes: " + ", ".join(f"**{n}**" for n in core.listar_bases()))
    nova_base = st.text_input("Nome da nova base de dados", key="nome_nova_base")
    if st.button("Criar base de dados"):
        try:
            criada = core.criar_base(nova_base)
            st.session_state["_base_pendente"] = criada
            st.rerun()
        except ValueError as e:
            st.error(str(e))

    st.divider()
    st.subheader("Alterar palavra-passe de administrador")
    atual = st.text_input("Palavra-passe atual", type="password", key="pw_atual")
    nova = st.text_input("Nova palavra-passe", type="password", key="pw_alt1")
    nova2 = st.text_input("Repetir nova palavra-passe", type="password", key="pw_alt2")
    if st.button("Alterar palavra-passe"):
        if not core.verificar_password(atual):
            st.error("A palavra-passe atual está incorreta.")
        elif len(nova) < 6:
            st.error("A nova palavra-passe tem de ter pelo menos 6 caracteres.")
        elif nova != nova2:
            st.error("As palavras-passe novas não coincidem.")
        else:
            core.definir_password(nova)
            st.success("Palavra-passe alterada.")
