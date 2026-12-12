# Pracinha Lab — memória do projeto

- Laboratório Python **zero dependência** (só stdlib). Rodar servidor: `PORT=12000 python ui/server.py`; páginas `/` (simulador), `/live`, `/esteira`.
- Motor do Método Pracinha: `src/pracinha/model.py` (A/B¹/B₂/D, eventos), `institutions.py`, `engine.py`, `ui/sim_service.py`.
- **Esteira de auditoria documental** (um documento por vez): `src/pracinha/extrair.py` (datas/rótulos/seções/linhas) + `src/pracinha/scanner.py` (`Esteira`, detectores CRO/CTR/OMS/GEN/DES, estado, fórmula por documento, resumo final). UI em `ui/esteira.html`; estado por caso em `ui/esteira/<caso>.json` (gitignored).
- O motor é **agnóstico de domínio**: qualquer rótulo `campo: valor` vira campo comparável; contexto por vocabulário (militar, economia, eugenia, saúde, jurídico, administrativo, história), entidades, números e período; aritmética de datas (idade x nascimento, duração declarada x subtração de datas).
- Papel A/B¹/B₂/D é declarado ou inferido do texto (petição→B¹, decisão→D, manifesto→B₂, registro/relatório/estudo→A), com `papel_inferido` marcado.
- Testes: `python -m unittest discover -s tests`.
- Armadilhas já pagas: marcadores textuais exigem limite de palavra (`cid` casaria "Aparecida", `requer` casaria "requerente"); retificação só vale em peça formal (A/B₂/D) ou quando a parte corrige para o valor já registrado; `Trecho` (extração) ≠ `Local` (achado); o servidor precisa de `sys.path` para `src/`.
