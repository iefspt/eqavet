# Indicadores EQAVET — aplicação de gestão

Aplicação para carregar, ano após ano, os indicadores EQAVET num ficheiro de
base de dados local, e ver a sua evolução e possíveis relações entre eles.

## 1. Instalar (só uma vez)

Precisa de ter o **Python** instalado (versão 3.10 ou superior).
Se não tiver: vá a https://www.python.org/downloads/ , descarregue e instale
(no Windows, marque a opção "Add Python to PATH" durante a instalação).

Depois, abra um terminal (Windows: "Terminal" ou "PowerShell"; Mac: "Terminal")
dentro da pasta desta aplicação, e execute:

```
pip install -r requirements.txt
```

Isto instala as bibliotecas necessárias (demora 1–2 minutos).

## 2. Abrir a aplicação

No mesmo terminal, dentro da pasta da aplicação, execute:

```
streamlit run app.py
```

Vai abrir automaticamente no seu browser (normalmente em
http://localhost:8501). Para fechar, feche a janela do browser e no
terminal prima Ctrl+C.

Nas próximas vezes, só precisa de repetir este segundo passo — não é preciso
instalar novamente.

## 3. Modos de acesso

A aplicação tem dois modos:

- **Modo consulta** (aberto, sem palavra-passe): é o modo com que a aplicação
  abre. Permite navegar pelos gráficos de evolução, pelas relações entre
  indicadores e exportar relatórios. **Não permite** importar Excel, editar
  valores, apagar ciclos nem ver o histórico de importações.
- **Modo administrador** (com palavra-passe): no menu lateral, abra
  "🔒 Acesso de administrador". Na primeira vez, a aplicação pede para definir
  uma palavra-passe; nas seguintes, basta introduzi-la. Dá acesso a importar,
  editar, histórico e à página "⚙️ Administração" (cópia de segurança da base
  de dados e alteração da palavra-passe).

A palavra-passe fica guardada de forma cifrada no ficheiro `admin.json`
(nunca em texto simples). Se a esquecer, feche a aplicação, apague o
ficheiro `admin.json` e volte a abrir: a aplicação pede para definir uma nova.
Os dados (`eqavet.db`) não são afetados.

**Importante, se alguma vez publicar a aplicação online para consulta:**
defina a palavra-passe de administrador *antes* de a publicar, para que o
ficheiro `admin.json` já exista. Caso contrário, o primeiro visitante poderia
definir uma palavra-passe e ficar com acesso de administrador.

### Várias bases de dados

A aplicação pode ter várias bases de dados independentes (por exemplo,
**EQAVET** e **Indicadores de alerta**), cada uma com os seus indicadores,
histórico e análises. Quando existe mais do que uma, aparece um seletor
"Base de dados" no topo do menu lateral, disponível também em modo consulta.

Para criar uma nova base (administrador): **⚙️ Administração → Bases de dados**,
escreva o nome e crie. Depois escolha-a no seletor e importe o Excel
correspondente em **📥 Importar Excel**.

Regras para o Excel de cada base:
- Os períodos estão no cabeçalho, no formato `2016/2017` (ano letivo) ou
  `2011/2014` (ciclo de formação).
- Cada indicador numa linha, com o **nome sempre escrito da mesma forma** de
  ano para ano. Se mudar o nome, a aplicação trata-o como um indicador novo.
- Taxas em fração (0,07) ou em percentagem (7) são aceites: se o ficheiro
  tiver as taxas em fração, a aplicação converte-as para percentagem e avisa.
- Células "Por apurar" ou vazias ficam como "sem dados".

## 4. Utilizar

1. **📥 Importar Excel** (administrador) — carregue o ficheiro do ano. A aplicação mostra o
   que vai mudar (valores novos, alterados, ciclos novos) antes de gravar.
   Nada é gravado sem confirmar.
2. **📈 Evolução** — escolha indicadores e veja a evolução ao longo dos ciclos.
3. **🔗 Relações entre indicadores** — mapa de correlações e comparação entre
   pares de indicadores. Há sempre um aviso: com poucos ciclos, as relações
   são frágeis e devem ser vistas como pistas, não como conclusões.
4. **✏️ Editar dados** (administrador) — corrigir valores diretamente, ou remover um ciclo
   inteiro.
5. **📤 Exportar / Partilhar** — gera um ficheiro HTML único (com gráficos
   interativos) para enviar a quem precisar, ou um Excel com todos os dados.
   O HTML também pode ser aberto e impresso como PDF a partir do browser.
6. **🗂️ Histórico** (administrador) — regista cada importação feita.

## 5. Onde ficam os dados

Os dados ficam guardados em ficheiros de base de dados: `eqavet.db` (base
EQAVET) e, para as outras bases, ficheiros dentro da pasta `dados\`, registados
no ficheiro `bases.json`. **Convém fazer cópias de segurança destes ficheiros
de vez em quando** (a página "⚙️ Administração" descarrega a base escolhida,
ou pode copiar a pasta toda para uma pen ou pasta na cloud) — se os perder,
perde o histórico todo.

Ao atualizar a aplicação com uma versão nova, **não apague** `eqavet.db`,
`admin.json`, `bases.json` nem a pasta `dados\`.

## Notas técnicas

- Os valores 0 nos indicadores de satisfação de empregadores são tratados,
  por omissão, como "sem dados" (pode desligar esta opção na importação).
- As correlações distinguem relações "esperadas" (parte-todo, ex.: taxa total
  vs. as suas componentes) das restantes, para não confundir uma soma
  matemática com uma relação real entre fenómenos.
- Só há 10 ciclos de dados; qualquer correlação, mesmo forte, deve ser
  tratada com cautela.
