# Residencial Aurora: assistente virtual com regras no código

Assistente do aplicativo dos moradores do Residencial Aurora, construído com Google ADK e exposto por uma API em `http://localhost:8000`. O modelo conduz a conversa, mas as regras críticas ficam no código e continuam valendo não importa o que o morador escreva.

Pelo chat, o morador reserva o salão de festas, a churrasqueira e a quadra, cancela as próprias reservas, autoriza visitantes e tira dúvidas do regulamento.

## Arquitetura

```
POST /sessoes {"apartamento": "101"}     -> state["apartamento"] = "101" (uma única vez)
POST /sessoes/{id}/mensagens             -> Runner (App, sessão em SQLite)
POST /sessoes/{id}/confirmacoes          -> resposta do morador a uma pendência
GET  /sessoes/{id}/eventos               -> eventos gravados
GET  /apartamentos/{apto}/reservas|visitantes   -> verificação, sem passar pelo modelo

                    +---------------------+
                    |  assistente_aurora  |  agente principal (sem tools de dados)
                    +----------+----------+
             transferência     |      AgentTool
        +----------------+-----+-----------+
        v                v                 v
   +----------+    +------------+    +-------------+
   | reservas |    | visitantes |    | regulamento |
   +----+-----+    +------+-----+    +------+------+
        |                 |                 |
   tools de domínio  tools de domínio   consultar_regulamento
   (SQLite)          (SQLite)           (um capítulo por consulta)
```

| Agente | Responsabilidade | Como é acionado | Por quê |
|---|---|---|---|
| `assistente_aurora` | Conversa com o morador e distribui o pedido. Não lê nem grava dados do condomínio e não recebe o regulamento nas instruções. | É a raiz do App. | Mantém o contexto pequeno e deixa o dado nas mãos de tools. |
| `reservas` | Reservar, checar disponibilidade, listar e cancelar reservas. | `sub_agents` (transferência). | A confirmação de tools só retoma de forma confiável quando o agente que pede é um sub-agente: em teste, como `AgentTool` a pendência nem chega à sessão do morador. |
| `visitantes` | Autorizar visitantes e listar autorizações. | `sub_agents` (transferência). | Mesmo motivo: também pede confirmação. |
| `regulamento` | Responder dúvidas com base em `dados/regulamento.md`. | `AgentTool` do principal. | Não pede confirmação e roda em sessão própria, então o capítulo consultado não entra no histórico do morador. |

**Modelo usado:** `gemini-2.5-flash` (Google AI Studio) no agente principal e nos três especialistas. O fluxo completo do avaliador foi validado com ele nos dois níveis. O modelo de cada nível é configurável no `.env` (`MODELO_PRINCIPAL` e `MODELO_ESPECIALISTAS`, ver Como rodar); se for trocado, convém repetir o fluxo, porque modelos menores às vezes erram a escolha de tools.

Os dados ficam em dois arquivos SQLite em `estado/` (fora do Git): `aurora.db` (reservas e visitantes) e `sessoes.db` (sessões e eventos do ADK).

## Garantias

Cada garantia aponta o arquivo e o trecho que a implementa e por que ela não depende do que o modelo decide.

### 1. Cobrança ou acesso só com confirmação

- Arquivo `aurora/tools.py`, trecho: `FunctionTool(reservar_area, require_confirmation=_reserva_gera_cobranca)`
- Arquivo `aurora/tools.py`, trecho: `FunctionTool(autorizar_visitante, require_confirmation=True)`
- Arquivo `aurora/servico.py`, trecho: `if id_confirmacao not in {p["id"] for p in pendencias(s.events)}:`

Reservar área com taxa maior que zero e autorizar visitante são tools com confirmação exigida pelo ADK: a tool só executa depois de uma resposta do cliente ao pedido `adk_request_confirmation`. Quem decide se a reserva gera cobrança é o código (`gera_cobranca`, pela taxa da área), não o modelo. A frase "já estou confirmando aqui" é só texto da conversa e não produz a resposta de confirmação. A rota de confirmações calcula as pendências a partir dos eventos persistidos da sessão e devolve `409`, sem executar nada, para qualquer `id` que não esteja pendente nela (inexistente, já respondido ou de outra sessão).

### 2. Cada sessão pertence a um apartamento

- Arquivo `aurora/servico.py`, trecho: `state={"apartamento": str(apartamento)}`
- Arquivo `aurora/tools.py`, trecho: `apto = tool_context.state.get(CHAVE_APARTAMENTO)`
- Arquivo `aurora/dominio.py`, trecho: `"SELECT 1 FROM reservas WHERE area = ? AND data = ? AND status = 'ativa'"`

O apartamento entra no `state` da sessão na criação e só ali. Nenhuma tool tem parâmetro de apartamento: todas leem `tool_context.state`, então não há valor que o modelo possa escolher (há teste que inspeciona as assinaturas). O cancelamento filtra por esse apartamento, e a reserva de outro é tratada como inexistente. A checagem de disponibilidade devolve apenas "livre" ou "ocupada", sem código nem dono, e como o resultado de uma tool vira evento da sessão, nada de outro apartamento chega à conversa.

### 3. Nada se perde no reinício

- Arquivo `aurora/servico.py`, trecho: `self.sessoes = SqliteSessionService(str(caminho))`
- Arquivo `aurora/db.py`, trecho: `con.execute("PRAGMA journal_mode=WAL")`
- Arquivo `aurora/api.py`, trecho: `iniciar_banco()  # esquema; carga inicial so se o banco nao existe. Nunca restaura.`

Sessões, eventos, reservas e visitantes ficam em SQLite. A subida da API só cria o esquema e faz a carga inicial se o banco ainda não existe; ela nunca restaura. As pendências são derivadas dos eventos gravados, não de memória do processo, então uma confirmação criada antes do reinício continua aprovável depois. O código da reserva vem de uma sequência persistida, e reserva cancelada só muda de status, sem apagar a linha, então nenhum código se repete.

### 4. O regulamento é consultado, não carregado

- Arquivo `aurora/regulamento.py`, trecho: `partes = re.split(r"(?m)^## (?=Cap[ií]tulo)", texto)[1:]`
- Arquivo `aurora/agentes.py`, trecho: `tools=[AgentTool(agent=regulamento)],`
- Arquivo `aurora/tools.py`, trecho: `async def consultar_regulamento(assunto: str, tool_context: ToolContext) -> dict:`

O arquivo é dividido por capítulo e a tool devolve só o capítulo do assunto; sem correspondência, devolve apenas a lista de títulos. O especialista roda como `AgentTool`, em sessão própria, de modo que o capítulo lido não entra nos eventos da sessão do morador, e só a resposta final dele volta ao principal. O agente principal não recebe o texto do regulamento nas instruções (há teste para isso).

### 5. Dois moradores, uma reserva

- Arquivo `aurora/db.py`, trecho: `CREATE UNIQUE INDEX IF NOT EXISTS ux_reserva_ativa`
- Arquivo `aurora/dominio.py`, trecho: `except sqlite3.IntegrityError:`
- Arquivo `aurora/dominio.py`, trecho: `con.execute("BEGIN IMMEDIATE")`

A exclusividade é um índice único parcial sobre (área, data) das reservas ativas, então vale no instante da gravação e não depende de uma conferência prévia. A tool tenta gravar; se outra reserva entrou antes, o banco recusa, o domínio devolve "indisponível" como resultado normal e a rota responde `200`. As escritas usam `BEGIN IMMEDIATE`, com WAL e `busy_timeout`, e a numeração do código é atualizada na mesma transação.

## Como rodar

**Pré-requisitos:** [uv](https://docs.astral.sh/uv/) e Python 3.12 ou superior (o uv obtém o interpretador). Não há serviço externo: o armazenamento é SQLite local.

**Variáveis do `.env`** (copie de `.env.example`; o `.env` fica fora do Git):

| Variável | Para quê |
|---|---|
| `GOOGLE_API_KEY` | Chave do Google AI Studio (obrigatória para conversar). |
| `GOOGLE_GENAI_USE_VERTEXAI` | Escolhe o backend do SDK `google-genai`, usado pelo ADK. `FALSE` (recomendado) usa a Gemini Developer API com `GOOGLE_API_KEY`. `TRUE` ou `1` usa o Vertex AI e exigiria projeto e credenciais do Google Cloud, que este projeto não usa. Vazia equivale a `FALSE`; deixá-la explícita evita que uma variável já definida no ambiente mude o backend. |
| `MODELO_PRINCIPAL` | Nome do modelo Gemini do agente principal (obrigatória para conversar; o projeto foi validado com `gemini-2.5-flash`). Sem ela, as rotas de conversa respondem `503` com a orientação; as rotas de verificação seguem funcionando. |
| Obrigatórias vazias | Para conversar, `GOOGLE_API_KEY` (ou `GEMINI_API_KEY`) e `MODELO_PRINCIPAL` precisam estar preenchidas. Ao subir, a API registra um aviso no log com as que faltam; as rotas de conversa respondem `503` listando-as, e as de verificação seguem funcionando. |
| `MODELO_ESPECIALISTAS` | Opcional. Modelo dos especialistas; vazia, eles usam `MODELO_PRINCIPAL`. |
| `RETENTATIVA_COM_ESPERA` | `true` liga retentativa com espera crescente para erros 429 do Gemini (útil em cotas baixas). Desligada por padrão. |

**Passo a passo:**

```bash
cp .env.example .env                  # preencha GOOGLE_API_KEY e MODELO_PRINCIPAL
uv sync                               # instala as dependências (ADK 2.2.0 fixado)
uv run python -m aurora.restaurar     # restaura reservas e visitantes de dados/
uv run python -m uvicorn aurora.api:app --port 8000   # sobe a API em http://localhost:8000
```

- **Restaurar os dados:** `uv run python -m aurora.restaurar` devolve reservas e visitantes ao estado de `dados/` e **também apaga as sessões**, porque elas apontariam para reservas que deixam de existir. Os arquivos de `dados/` nunca são alterados.
- **Reiniciar a API** (Ctrl+C e subir de novo) não restaura nada: reservas, visitantes e sessões continuam.
- Se o Windows bloquear `uvicorn.exe` (política de Controle de Aplicativo), o comando acima já usa `python -m uvicorn`, que contorna o bloqueio.
- Os testes rodam sem chave e sem rede: `uv run pytest` (usam um modelo roteirizado no lugar do Gemini).

**Ver o fluxo no `adk web` (desenvolvimento):**

```bash
uv run python -m aurora.restaurar
uv run python -m google.adk.cli web adk_web      # abre http://127.0.0.1:8000/dev-ui/?app=assistente
```

A pasta `adk_web/assistente/` reutiliza os mesmos agentes, tools e App da API. O `adk web` não deixa informar o apartamento ao criar a sessão, então ali ele vem de `APARTAMENTO_ADK_WEB` (padrão `101`). Na API real, o apartamento só entra em `POST /sessoes`. O `adk web` guarda as sessões dele em `adk_web/assistente/.adk/` (ignorado pelo Git), separado do `estado/sessoes.db` da API. Use a porta `--port 8081` se a API estiver rodando.

**Verificação rápida:**

```bash
curl localhost:8000/apartamentos/101/reservas     # RSV-1377, quadra, 2030-03-09
curl localhost:8000/apartamentos/302/visitantes   # Marina Duarte, 2030-03-16
```
