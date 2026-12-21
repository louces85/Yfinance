---
name: yfinance-pipeline
description: >-
  Use this skill when updating market prices, historical dividends, 10-year
  financial statements, stock valuations, decision rankings, swing signals, or
  running backend verification tests in the YFinance B3 application.
---

# Pipeline de Dados e Validação — YFinance B3

Procedimento operacional seguro para atualizar as bases JSON do backend e validar cálculos sem corromper o cache ou a custódia da B3.

## Ordem Oficial de Atualização Manual (CLI)

Execute os comandos a partir de `src/backend/`:

1. **Validar tickers ativos na B3 (intervalo padrão: 7 dias):**
   `python3 services/stock_validator.py`
2. **Atualizar histórico 6m, dividendos 5a, payout e fluxo de caixa Buffett (intervalo: 7 dias):**
   `python3 services/history_fetcher.py`
   *(Para tickers específicos ou forçar recarga: `python3 services/history_fetcher.py BBAS3 WEGE3 --force`)*
3. **Atualizar DRE, Balanço e FCO de 10 anos via StatusInvest (intervalo: 30 dias):**
   - Apenas tickers defasados (≥ 2 anos): `python3 services/financials_fetcher.py --update`
   - Forçar tickers específicos: `python3 services/financials_fetcher.py BBAS3 --force`
4. **Recalcular os 21 critérios, Weighted Score, Piotroski, Buffett Moat e DCF:**
   `python3 services/valuation_calculator.py`
   *(Gera `data/valuations.json` e `data/monitoring_stocks.json`)*
5. **Gerar o ranking final de decisão com preços ao vivo e `unified_rank` (BRank):**
   `python3 services/decision_service.py`
   *(Gera `data/decision_stocks.json`)*

## Verificação Pós-Alteração

1. **Testes automatizados:**
   Execute da raiz do repositório (separando as duas suítes que têm `test_swing_service.py` homônimos):
   `python3 -m pytest src/backend/tests -v && python3 -m pytest tests -v`
2. **Checagem rápida da API local:**
   Suba `python3 src/backend/api_server.py` e valide os endpoints principais:
   - `curl -s http://localhost:5000/api/decision | head -c 400`
   - `curl -s http://localhost:5000/api/market`
   - `curl -s http://localhost:5000/api/swing/refresh/status`
3. **Integridade de Custódia:**
   Nunca modifique `src/backend/data/B3/Custodia*.xls` fora dos endpoints `/api/portfolio/operations*` ou de `custody_repository.py`.
