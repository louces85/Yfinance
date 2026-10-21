# Vendido no mês — card único de vendas de ações (Carteira + Swing)

**Data:** 2026-10-21
**Objetivo:** mostrar o card "Vendido no mês" também na Carteira → aba Ações e fazer os
dois cards (Carteira e Swing) exibirem **o mesmo valor**: a soma das vendas de ações do
mês registradas pelo app — botão ± da Carteira **e** diário de swing — contra o limite
de isenção de IR de R$ 20.000/mês.

Decisões do usuário (brainstorm de 2026-10-21):
- **somar os dois diários** (`data/portfolio_operations.json` + `data/swing_positions.json`);
- o swing **continua gravando só no diário dele**: não grava na planilha de custódia, e a
  venda de BMEB4 (09/10) não é lançada retroativamente na planilha — não é preciso, ela
  já está no diário de swing.

Isso revê a decisão registrada no `brain_frontend.md` ("a soma considera apenas as vendas
deste diário de swing … não há fonte confiável de vendas de longo prazo"): desde
2026-10-20 o diário do botão ± é essa fonte.

## Contexto

- **Swing:** `swing_journal_service.darf_summary(positions, month)` soma
  `exit_price × qty` das operações `closed` com `exit_date` no mês; `list_positions()`
  devolve o resultado em `darf`; o frontend desenha `#swDarfCard` (`renderSwDarf`) nas
  sub-abas Minhas Operações e Histórico, com o aviso "Conta só as vendas deste diário de
  swing…".
- **Carteira:** cada operação do ± vai para a planilha **e** para o diário
  `portfolio_operations.json` (`side`, `ticker`, `qty`, `price`, `date`, `undone_at`, …).
  O spec de 2026-10-20 deixou esse diário pronto para o card de DARF.
- **Regra fiscal** (`brain_calculations.md` §7.13): vendas de **ações** no mercado à
  vista até R$ 20.000 no mês (somando todas as vendas do CPF) são isentas de IR. FIIs
  (20%, sem isenção), ETFs e day trade não entram. O ± também vende FIIs (tabela de FIIs).
- **Números de hoje (outubro/2026):**
  - Carteira: venda de GOAU4, 200 × 11,83 = R$ 2.366,00 (20/10);
  - Swing: venda de BMEB4, 2 × 74,92 = R$ 149,84 (09/10);
  - total **R$ 2.515,84** (12,58% do limite, "Isento").

## Fora de escopo

- Swing gravando na planilha de custódia e lançamento retroativo da BMEB4 na planilha
  (decisão do usuário).
- Vendas lançadas à mão no Calc, sem passar pelo ±: o card soma o que foi registrado
  **pelo app**.
- Imposto devido, emissão de DARF, compensação de prejuízo, day trade.
- Meses anteriores: o card mostra o mês corrente, como hoje.

## 1. Regra da soma

Para o mês `AAAA-MM` (mês corrente do servidor):

| Fonte | Entra quando | Valor |
|---|---|---|
| Carteira (`portfolio_operations.json`) | `side == "sell"`, `undone_at` vazio, `date` no mês, ticker é ação | `qty × price` (preço de venda) |
| Swing (`swing_positions.json`) | `status == "closed"`, `exit_date` no mês, ticker é ação | `qty × exit_price` |

- **Ticker é ação** se está em `stocks_list.json` (`repo.get_tickers_list()`), a mesma
  regra com que a Carteira separa Ações × FIIs (`valuations.json` ⊂ `stocks_list`,
  conferido em 2026-10-21). FIIs e ETFs ficam de fora nas duas fontes.
- Compras, posições abertas do swing e operações desfeitas (`undone_at` preenchido) não
  entram.
- `total_sales = round(Σ valores, 2)`; cada parcial de `by_source` também com 2 casas;
  `pct = round(total_sales ÷ limite × 100, 2)`.
- Status (como hoje): `over` se `total_sales ≥ limite`; `warn` se
  `total_sales ≥ limite × DARF_WARN_RATIO`; senão `ok`.
- Cada venda deve ser registrada em um lugar só (± **ou** swing); o app não deduplica.

## 2. Backend

| Unidade | Mudança |
|---|---|
| `services/darf_service.py` *(novo)* | `monthly_summary(month, swing_positions, portfolio_ops, is_stock)`: função pura da seção 1. `current_month()`: lê os dois diários e o `stocks_list` via `stock_repository` e chama a função pura com o mês de hoje |
| `services/swing_journal_service.py` | sai `darf_summary()`; `list_positions()` deixa de devolver `darf` |
| `config/rules.py` | `SWING_DARF_MONTHLY_LIMIT` → `DARF_MONTHLY_LIMIT` e `SWING_DARF_WARN_RATIO` → `DARF_WARN_RATIO` (agora valem para Carteira + Swing) |
| `api_server.py` | `GET /api/darf` → `darf_service.current_month()`; falha de leitura → `500 {error}` |

Resposta de `GET /api/darf`:

```json
{
  "month": "2026-10",
  "total_sales": 2515.84,
  "by_source": {"carteira": 2366.0, "swing": 149.84},
  "sales": [
    {"source": "swing",    "ticker": "BMEB4", "date": "2026-10-09", "qty": 2,   "price": 74.92, "value": 149.84},
    {"source": "carteira", "ticker": "GOAU4", "date": "2026-10-20", "qty": 200, "price": 11.83, "value": 2366.0}
  ],
  "limit": 20000.0,
  "warn_threshold": 18000.0,
  "pct": 12.58,
  "status": "ok"
}
```

`sales` lista só as vendas que entraram na soma, em ordem de data (desempate: fonte,
ticker).

## 3. Frontend (`index.html`)

- **Card na Carteira:** `<div id="ptDarfCard" class="sw-darf">` no topo de
  `#acoesSection`, acima da tabela. Aparece só na aba Ações e rola com a página (fica
  fora do bloco sticky de abas + resumo).
- **Um só desenho:** `renderSwDarf()` vira `_renderDarfCard(el, d)`, e
  `renderDarfCards()` desenha `#swDarfCard` e `#ptDarfCard` a partir do mesmo estado
  `_darf`. A linha de cima não muda: rótulo, valor "de R$ 20.000,00", barra e badge
  `Isento` / `Perto do limite` / `Atenção: pode haver IR`.
- **Rodapé** (substitui o aviso "Conta só as vendas deste diário de swing…"):
  `Carteira R$ 2.366,00 · Swing R$ 149,84 — vendas de ações; FIIs não entram no limite.`
  O valor total tem `title` com a lista das vendas, uma por linha (ex.:
  `09/10 BMEB4 2 × 74,92 = R$ 149,84 (Swing)`).
- **Card vazio some:** `.sw-darf:empty { display:none }`. Sem dados (erro na API), os
  dois cards ficam escondidos. A visibilidade por sub-aba continua com os handlers de hoje.
- **`loadDarf()`** (`GET /api/darf` → `_darf` → `renderDarfCards()`; erro →
  `_darf = null`) é chamado:
  - ao abrir a Carteira (primeira carga e cada volta à aba) e ao voltar para a sub-aba
    Ações;
  - em `_ptReloadAfterChange()`, depois do ± e do desfazer;
  - ao abrir as sub-abas Minhas Operações / Histórico do swing;
  - em `loadSwingPositions()`, depois de adicionar, vender, editar ou excluir no swing.
- Sai `_swingPositions.darf`.

## 4. Testes (pytest)

- `tests/test_darf_service.py` *(novo)*, função pura:
  - soma as duas fontes e devolve `by_source` (exemplo de outubro:
    2.366,00 + 149,84 = 2.515,84);
  - ignora compras, swing aberto, outro mês e operação desfeita;
  - ignora FII nas duas fontes;
  - status nos limites: 17.999,99 → `ok`; 18.000,00 → `warn`; 20.000,00 → `over`;
  - `sales` em ordem de data;
  - `current_month()` com repositório em memória (monkeypatch) e data fixa.
- `tests/test_swing_journal_service.py`: os testes de `darf_summary` saem (cobertos pelo
  arquivo novo); `list_positions()` sem `darf`.
- API: `GET /api/darf` devolve o resumo (cliente de teste do Flask com o serviço
  monkeypatchado), no padrão de `test_portfolio_operations_api.py`.
- Verificação de tela numa cópia do app com diários e planilha sintéticos, nunca nos
  dados reais: os dois cards com o mesmo valor; uma venda pelo ± e uma venda no swing
  atualizam os dois.

## 5. Documentação

- `brain_calculations.md` §7.13: o DARF passa a vir do `darf_service` (duas fontes, só
  ações, operação desfeita fora); tabela de constantes com os nomes novos.
- `brain_frontend.md`: card do swing sem o aviso antigo (decisão revista) e card novo na
  Carteira → Ações; `GET /api/darf`.
- `brain_architecture.md`: `darf_service` e o endpoint; o DARF sai da descrição do
  `swing_journal_service`.

## 6. Riscos e limitações

- Venda registrada nos dois lugares conta duas vezes.
- Venda feita no Calc sem passar pelo ± não entra.
- Ação que não esteja em `stocks_list.json` (listagem nova) seria tratada como não-ação
  e ficaria fora da soma.
- Diário ilegível → `/api/darf` responde 500 e os cards somem; o resto da Carteira e do
  Swing continua funcionando.
