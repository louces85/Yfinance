# Carteira — Botão ± de compra/venda gravando na planilha de custódia

**Data:** 2026-10-20
**Objetivo:** na aba Carteira, registrar compra ou venda de um ativo que já está em
custódia por um botão **±** antes do ticker. A operação é gravada na própria planilha
de custódia (`data/B3/Custodia*.xls`) e o preço médio é recalculado.

Decisões do usuário (brainstorm de 2026-10-20):
- botão único **±**; no modal o usuário escolhe **Compra** ou **Venda** antes de preencher;
- venda registra o **preço de venda** (lucro realizado);
- **uma linha nova por operação** na planilha (nunca alterar linhas existentes);
- gravação feita pelo **LibreOffice headless**, para preservar as fórmulas da planilha.

O usuário marcou esta parte como **muito importante**: a segurança da escrita é
requisito, não extra.

## Contexto

- A Carteira lê `data/B3/Custodia1775687144$.xls` (BIFF8, salvo pelo LibreOffice Calc),
  aba única `template_operation`, colunas
  `Data | Corretora | Ativo | Qtd | Preço médio | Total investido | Retorno`.
  As primeiras linhas de dados vieram da exportação da B3 de 08/04/2026 (algumas
  editadas depois); as demais foram anexadas à mão pelo usuário.
- Fluxo manual de hoje:
  - **compra** = linha nova (Qtd e preço; Total com a fórmula `=D*E`);
  - **venda total** = apagar as linhas (assim saíram TASA4 e FLRY3);
  - **venda parcial** = não há como registrar.
- A coluna F tem fórmula `=Dn*En` em 17 células (F24, F29, F32–F46). Por isso a
  gravação **não** pode usar xlrd → xlwt (`xlutils`): o xlrd só enxerga o valor em
  cache e as fórmulas virariam números fixos.
- `portfolio_service` consolida o mesmo ativo em várias linhas como Σ Total ÷ Σ Qtd,
  mas descarta linhas com Qtd ≤ 0. A consolidação está repetida em três lugares
  (`load()` para ações, `load()` para FIIs, `load_avg_prices()`), com critérios de
  "linha válida" ligeiramente diferentes entre eles.
- `_find_b3_file()` devolve o primeiro `.xls/.xlsx` encontrado — ambíguo se houver
  dois arquivos na pasta.
- Ambiente: `python3-uno` (LibreOffice 6.4.7) disponível no mesmo Python 3.8 do
  backend. Spike numa **cópia** da planilha (2026-10-20): anexar uma venda via UNO e
  salvar como "MS Excel 97" levou ~1 s; 0 células antigas alteradas (valor e tipo,
  lidos com xlrd); fórmulas 17 → 18; linha nova com data `dd/mm/yy`; o xlrd leu o
  Total calculado. Larguras de coluna 3822 → 3820 (arredondamento normal do
  LibreOffice ao salvar — o mesmo que acontece quando o usuário salva no Calc).

## Fora de escopo

- Adicionar ativo novo à carteira ou remover ativo (etapa futura citada pelo usuário).
  O ± só opera tickers que já estão em custódia.
- Taxas e emolumentos (o usuário lança o preço já com a taxa, se quiser).
- Usar o lucro realizado no card de DARF do Swing — o diário (seção 4.2) deixa os
  dados prontos para isso.
- `data/History/B3.xlsx` (aba `Compra_Acoes`) não é tocado.
- Custódia em `.xlsx`: o leitor atual (xlrd 2.x) já não lê `.xlsx`; a gravação só
  aceita `.xls`.

## 1. Formato das linhas gravadas

Toda operação **anexa uma linha** logo após a última linha usada. Linhas existentes
nunca são alteradas.

| Coluna | Compra | Venda |
|---|---|---|
| A Data | data da operação (data Excel, formato `dd/mm/yy`) | idem |
| B Corretora | escolhida no modal | idem |
| C Ativo | ticker | idem |
| D Qtd | `+qtd` | `−qtd` |
| E Preço médio | preço pago | PM consolidado no momento, **precisão total** (sem arredondar) |
| F Total investido | fórmula `=Dn*En` | fórmula `=Dn*En` (= −qtd × PM) |
| G Retorno | `0` | `0` |
| H Preço venda *(nova)* | vazio | preço de venda |

- **Formatação:** a linha nova copia a formatação da última linha usada (`copyRange`
  no LibreOffice) e depois tem os valores sobrescritos.
- **Cabeçalho:** na primeira venda, se `H1` estiver vazio, grava `Preço venda`.
- **E sem arredondar na venda:** arredondar desloca o PM que sobra. Ex.: 3 ações com
  Total 10,00 (PM 3,3333…) → vende 1 com Total −3,33 → sobra 6,67 ÷ 2 = 3,335
  (exibe 3,34 em vez de 3,33).
- **G (Retorno) = 0**, como nas linhas manuais de hoje: só é usado no fallback sem
  preço (`valor_atual = investido + retorno`).

## 2. Consolidação e regra do PM

Nova função pura `portfolio_service.consolidate(rows)` — fonte única usada por
`load()`, `load_tickers()`, `load_avg_prices()` e pelas operações.

- **Linha válida:** ticker não vazio, D numérico ≠ 0, F numérico. E e H são
  informativos; G numérico (ou 0 se vazio/inválido).
- **Por ticker** (maiúsculas, sem espaços): `qtd = Σ D`, `total_inv = Σ F`,
  `retorno = Σ G`, `preco_medio = total_inv ÷ qtd`, `brokers = {corretora: Σ D}`.
- **Posição zerada:** ticker com `qtd ≤ 0` não está em custódia. Some da Carteira, de
  `load_tickers()` (destaque no Screening) e de `load_avg_prices()` (linha de PM no
  gráfico). As linhas ficam na planilha como histórico.
- **PM consolidado entre corretoras** (regra da Receita: por CPF).
- **Compra:** `PM novo = (total_inv + qtd × preço) ÷ (qtd_atual + qtd)`.
- **Venda:** PM inalterado; `total_inv` cai `qtd × PM`; lucro realizado =
  `(preço de venda − PM) × qtd`.
- **Paridade com hoje:** todas as linhas da planilha atual são válidas pelos critérios
  antigos e pelos novos, e nos tickers de linha única `round(F ÷ D, 2) == E`
  (conferido nos 29 tickers) — o PM exibido não muda em nenhum ticker.
- `load()` mantém a separação Ações × FIIs **depois** da consolidação (mesma regra de
  hoje: ticker em `valuations.json` ou em `stocks_list` → ação; senão → FII).

## 3. Operações — validação e cálculo

Entrada: `{ticker, side: "buy"|"sell", qty, price, date: "YYYY-MM-DD", broker}`.

Validações (o backend decide; mensagens em PT-BR; qualquer erro → nada é gravado):

1. `side` ∈ {`buy`, `sell`}.
2. Ticker em custódia (`qtd > 0` na consolidação). Ex.: "XPTO3 não está na carteira".
3. `qty` inteiro ≥ 1 (rejeita 0, negativo, 1.5, texto).
4. `price` > 0.
5. `date` ISO válida e ≤ hoje.
6. `broker` não vazio. Na **venda**, `qty` ≤ quantidade líquida do ticker **naquela
   corretora** (ex.: "Na corretora Banco BTG você tem 90 SHUL4").
7. **Ordem cronológica**, considerando só linhas do ticker com data legível:
   - venda: `date` ≥ maior data entre todas as linhas do ticker;
   - compra: `date` ≥ maior data entre as **vendas** já registradas do ticker.

   Motivo: a venda grava o PM do momento; inserir uma operação "antes" dela tornaria
   esse PM errado. A mensagem diz qual operação bloqueou e sugere ajustar a planilha
   à mão.

Cálculo (a **mesma função** serve a prévia e a gravação): devolve
`before = {qtd, preco_medio, total_inv}`, `after` (mesmos campos; na venda total
`preco_medio` é `null` e `total_inv` é 0),
`realized` (só venda), `warnings` (`ZERA_POSICAO` quando `after.qtd == 0`) e a linha
que será gravada.

**Exemplo de referência** (planilha atual — SHUL4: 1.911 ações, Σ Total 9.336,75,
PM 4,8858; Inter 1.821, Banco BTG 90):
- compra 100 a 5,10 → 2.011 ações, Σ Total 9.846,75, PM 4,896445;
- em seguida, venda 50 a 5,40 → 1.961 ações, Σ Total 9.601,93, PM 4,896445
  (mantido), lucro realizado +25,18.

## 4. Gravação segura

### 4.1 `repositories/custody_repository.py` (novo)

Só mecânica de arquivo — não conhece regra de PM.

- **Localização:** lista `.xls/.xlsx` em `data/B3/` (sem recursão). A leitura continua
  aceitando "o primeiro" (comportamento atual); **gravação e desfazer exigem
  exatamente um arquivo**.
- **Leitura:** linhas A–H com xlrd (valores e datas), usada pelo `portfolio_service`.
- **Trava do LibreOffice:** se existe `.~lock.<nome-do-arquivo>#` em `data/B3/`, a
  planilha está aberta no Calc → recusa (senão, quando o usuário salvasse no Calc,
  apagaria a linha gravada pelo app).
- **`append_row(...)`**, sob `threading.Lock` (uma gravação por vez):
  1. pré-condições: exatamente um arquivo, extensão `.xls`, sem trava do LibreOffice;
  2. backup: cópia para `data/B3/backups/<nome>.<AAAAMMDD-HHMMSS-ffffff>.xls`,
     mantendo os `CUSTODY_BACKUP_KEEP` mais recentes;
  3. LibreOffice headless — perfil descartável num diretório temporário (criado e
     apagado a cada gravação; com perfil novo a gravação levou ~1 s no spike), pipe
     com nome único, timeout `CUSTODY_LO_TIMEOUT_SECONDS` — abre uma **cópia de
     trabalho** do arquivo num
     diretório temporário (assim a trava `.~lock` do próprio LibreOffice nunca aparece
     em `data/B3/`), anexa a linha (seção 1), recalcula e salva como "MS Excel 97"
     num temporário **em `data/B3/`** com sufixo `.tmp` (mesmo sistema de arquivos,
     para o `os.replace` ser atômico; o leitor nunca o confunde com a custódia);
  4. conferência do temporário com xlrd:
     - todas as células antigas idênticas (valor e tipo);
     - a linha nova com os valores esperados (F calculado = D × E);
     - `H1` correto;
     - callback do serviço confere a posição consolidada do ticker (qtd exata; total
       com tolerância 1e-6);
  5. `os.replace(temporário, arquivo)` — troca atômica;
  6. devolve `{backup, sha256_after}`.

  Em qualquer falha (LibreOffice ausente, timeout, conferência): apaga o temporário,
  encerra o processo do LibreOffice, a planilha fica intacta e o erro sobe.
- **`restore_backup(backup, expected_sha)`** (desfazer): mesmas pré-condições; só
  restaura se `sha256(arquivo atual) == expected_sha`; copia o backup para um
  temporário em `data/B3/` e faz `os.replace`.
- `data/B3/backups/` entra no `.gitignore`.

### 4.2 Diário `data/portfolio_operations.json`

Via `stock_repository.load/save_portfolio_operations()` (atomic write, mesmo padrão de
`swing_positions`). Cada entrada:

`id, created_at, ticker, side, qty, price, date, broker, qtd_before, pm_before,
total_before, qtd_after, pm_after, total_after, realized, file, backup, sha256_after,
undone_at`

Gravado **depois** do `os.replace`. Se a gravação do diário falhar, a operação já está
na planilha: a resposta é sucesso com o aviso "operação gravada, mas sem registro para
desfazer".

### 4.3 Desfazer

- **Candidata:** a entrada mais recente com `undone_at` nulo.
- **Desfazível se:** o arquivo de custódia é o mesmo (`file`), o backup existe e
  `sha256(arquivo atual) == sha256_after`.
- **Desfazer** = `restore_backup` + marcar `undone_at`. Encadeia naturalmente: o backup
  da operação N é o estado logo após a N−1, então o hash da N−1 volta a bater.
- Se houve edição manual no Calc ou reexportação depois, o hash não bate → recusa com
  o motivo (ex.: "a planilha mudou depois dessa operação — apague a linha N à mão no
  Calc").

## 5. Backend e API

Unidades novas/alteradas:

| Unidade | Responsabilidade |
|---|---|
| `repositories/custody_repository.py` *(novo)* | seção 4.1 |
| `services/portfolio_operations_service.py` *(novo)* | `preview(op)`, `apply(op)`, `undo_last()`, `last_operation()`; validações da seção 3; usa `consolidate()` e `custody_repository` |
| `services/portfolio_service.py` | `consolidate()`; `load()`, `load_tickers()` e `load_avg_prices()` passam a usá-la e a ler via `custody_repository` |
| `repositories/stock_repository.py` | `PATHS["portfolio_operations"]`, `load/save_portfolio_operations()` |
| `config/rules.py` | `CUSTODY_BACKUP_KEEP = 30`, `CUSTODY_LO_TIMEOUT_SECONDS = 60` |

Endpoints (`api_server.py`):

| Endpoint | Faz |
|---|---|
| `POST /api/portfolio/operations/preview` | valida e devolve `{before, after, realized, warnings, row}` **sem gravar** |
| `POST /api/portfolio/operations` | mesma conta + gravação → `{before, after, realized, warnings, operation}` |
| `POST /api/portfolio/operations/undo` | desfaz a última → `{undone}` |

- **Erros:** `400 {error}` para validação; `409 {error}` para planilha aberta no Calc,
  mais de um arquivo de custódia, formato diferente de `.xls` ou planilha alterada
  (desfazer); `500 {error}` para falha inesperada (planilha intacta, garantido pelo
  temporário + `os.replace`).
- **`GET /api/portfolio` passa a incluir:**
  - em cada posição (Ações e FIIs): `brokers` `{corretora: qtd}`;
  - no topo: `known_brokers` (corretoras presentes na planilha) e `last_operation`
    `{id, ticker, side, qty, date, undoable, reason}` (ou `null`).

## 6. Frontend (`index.html`)

- **Visual do botão (revisão de 2026-10-20, escolha do usuário entre 3 variantes):** ± em
  SVG no traço dos ícones da navegação, numa pílula 22×22 com borda e acento azul no hover;
  coluna Ativo alinhada à esquerda, com botão e ticker separados por 8px e o cabeçalho
  alinhado ao ticker.
- **Botão ±** (`.pt-op-btn`) antes do ticker nas tabelas de Ações
  (`renderPortfolioTable`) e FIIs (`renderFiiTable`), com `event.stopPropagation()`
  para não abrir o modal de detalhe.
- **Modal "Movimentar <TICKER>"** (reaproveita `modal-overlay`, `.sw-form-grid`,
  `.sw-field` e `.sw-submit` do diário de swing):
  1. posição atual: qtd, PM, investido e quantidade por corretora;
  2. escolha obrigatória **[Compra] [Venda]** — nada pré-selecionado; campos
     desabilitados até escolher;
  3. campos: Quantidade (inteiro ≥ 1); "Preço pago (R$)" ou "Preço de venda (R$)";
     Data (padrão hoje, máximo hoje); Corretora (`select` — na compra,
     `known_brokers`, com padrão = corretora com mais ações do ticker; na venda, só
     corretoras com quantidade > 0 do ticker, exibindo a quantidade);
  4. **[Revisar]** → `POST …/preview` → resumo antes → depois (Qtd, PM, Investido). Na
     venda: "PM (mantido)" e lucro realizado em verde/vermelho. Com `ZERA_POSICAO`:
     faixa vermelha "Zera a posição — <TICKER> sai da carteira";
  5. alterar qualquer campo esconde o resumo e exige nova revisão;
  6. **[Confirmar e gravar na planilha]** → `POST …/operations` → fecha o modal, mostra
     aviso por alguns segundos no cabeçalho da Carteira ("SHUL4: compra de 100
     gravada na planilha") e recarrega a carteira **sem trocar de sub-aba nem mostrar
     o overlay de carregamento** (`GET /api/portfolio` + `loadPortfolioTickers()`); se
     o conjunto de tickers mudou, re-renderiza o Screening (mesmo padrão do
     `silentRefresh`);
  7. erros do backend aparecem dentro do modal.
- **Desfazer:** botão "↶ Desfazer: <TICKER> compra|venda <qtd> (<data>)" no cabeçalho
  da Carteira, visível quando `last_operation.undoable`; `confirm()` →
  `POST …/undo` → recarrega como no passo 6.
- Não existe helper de toast no frontend; o aviso usa um `span` no cabeçalho da
  Carteira (ao lado de `#portfolioHeaderMeta`).

## 7. Testes (pytest) — sempre fora da planilha real

Nenhum teste toca `data/B3/`: o `custody_repository` aceita o diretório da custódia
como parâmetro (ou é monkeypatchado) para apontar para `tmp_path`.

- **Consolidação:** linhas negativas; venda total some de `load_tickers()` e
  `load_avg_prices()`; quantidade por corretora; linhas inválidas ignoradas; números
  de hoje preservados.
- **Operações:** exemplo SHUL4 com os números exatos (seção 3); lucro realizado;
  `ZERA_POSICAO`; cada validação da seção 3 (incluindo ordem das datas e limite por
  corretora).
- **Repositório com `.xls` real**, gerado pelo LibreOffice em `tmp_path` (fixture
  sintética com a estrutura da planilha: cabeçalho, data `dd/mm/yy`, fórmulas `=D*E`,
  e o **mesmo nome com `$`** do arquivo real — sem copiar dados pessoais):
  - anexar preserva células antigas e fórmulas (contagem de registros FORMULA);
  - data `dd/mm/yy` e `H1`;
  - backup criado e rotação;
  - recusa com trava do LibreOffice e com dois arquivos;
  - conferência que falha deixa o original intacto;
  - desfazer com hash ok e com hash alterado.

  Um teste extra anexa numa **cópia** da planilha real em `tmp_path` (pulado se o
  arquivo não existir). Testes que dependem do LibreOffice são pulados (`skipif`) se
  `uno`/`soffice` não estiverem disponíveis.
- **Existentes:** `test_portfolio_tickers.py` adaptado à nova leitura (mesmos
  cenários).

## 8. Documentação

- `brain_architecture.md`: §4 (novos arquivos), §5.10 (consolidação e linhas de
  venda), subseção nova para `custody_repository` + `portfolio_operations_service`,
  endpoints em §5.11, dependência de sistema LibreOffice + `python3-uno`.
- `brain_frontend.md` §9.2: botão ±, modal, desfazer e os campos `brokers`,
  `known_brokers` e `last_operation`.
- `brain_calculations.md`: regra do PM (compra × venda, consolidado entre corretoras,
  lucro realizado).

## 9. Riscos e limitações conhecidas

- Depende do LibreOffice instalado (é o editor da planilha do usuário). Sem ele: erro
  claro e nada gravado.
- Edições manuais posteriores em linhas antigas podem tornar inconsistente o PM gravado
  numa venda; o app só garante as linhas que ele mesmo grava.
- O Retorno (G) exportado pela B3 não é reduzido em vendas parciais; afeta só o
  fallback sem preço.
- A primeira operação real na planilha é feita pelo usuário, pela tela.
