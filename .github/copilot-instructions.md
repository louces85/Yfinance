# GitHub Copilot Instructions

Todas as regras arquiteturais, invariantes de negócio e padrões de código deste projeto estão centralizados em [AGENTS.md](../AGENTS.md) na raiz do repositório.

Antes de iniciar qualquer alteração:
1. Consulte `AGENTS.md` na raiz.
2. Leia apenas o documento temático necessário em `src/brain/` (`brain_overview.md`, `brain_architecture.md`, `brain_calculations.md` ou `brain_frontend.md`). Não inspecione `src/doc_initial/` nem `src/knowledge_base/` sem solicitação explícita.
3. Preserve escrita atômica via `stock_repository.py`, thresholds centralizados em `src/backend/config/rules.py` e compatibilidade com Python 3.8+.
