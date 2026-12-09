"""Demo: reconstrução computacional simplificada do caso civil (TJSC).

Fatos extraídos do dossiê real (ver INDICE-DOSSIE.md e artigos submetidos):
- nome divergente "João de Jesus" vs registros "João de Deus"
- nascimento 06/06/1972 (certidões com selo digital, cartórios Guarapuava/PG)
- PCD visual monocular declarada em BO
- tutela de urgência INDEFERIDA em 11/06/2026 resumindo o feito em
  "nome distinto" e "data de nascimento errada" — sem registrar deficiência

Este script não reproduz o caso inteiro: instancia o kernel Pracinha
com a espinha factual real para validar métricas.
"""

import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pracinha.model import (CaseLog, Fact, Thesis, Decision, EventType,
                            AgentRole, relatorio, fragmentacao, desvio)

CASO = "tjsc-0012026-03569-retificacao"

log = CaseLog(CASO)

# ---- A: realidade factual (admissível = documento primário / direito positivo)
for f in [
    Fact("nome_registrado", "Nome civil: João de Jesus do Rosário",
         fonte="certidao_nascimento_selo_digital"),
    Fact("nascimento", "Nascimento 06/06/1972, Guarapuava-PR",
         fonte="certidao_nascimento_selo_digital"),
    Fact("pcd_visual", "Pessoa com deficiência visual monocular (declarada em BO)",
         fonte="BO_cartorio"),
    Fact("direito_nome", "Direito ao nome e à identidade (CF art. 5º, VI e XXIII)",
         fonte="CF_1988"),
    Fact("prioridade_pcd", "Prioridade processual e atendimento (Lei 13.146/2015)",
         fonte="Lei_13146_2015"),
]:
    log.add_fact(f)

TODOS = tuple(log.facts)

# ---- linha do tempo institucional (simplificada do dossiê)
log.emit(date(2026, 6, 1), "JJR", AgentRole.CIDADAO, EventType.PETICAO,
         A_visivel=("nome_registrado", "nascimento", "pcd_visual"),
         B1=Thesis(1, "cidadao",
                   "Retificar registro: nome João de Jesus, nasc. 06/06/1972, "
                   "com prioridade processual por deficiência visual",
                   base_em=("nome_registrado", "nascimento", "pcd_visual",
                            "direito_nome", "prioridade_pcd"),
                   t=date(2026, 6, 1)))

# decisão interlocutória que NÃO cobre PCD nem prioridade — só nome/data
log.emit(date(2026, 6, 11), "Vara Sucessões TJSC", AgentRole.JUIZ,
         EventType.DECISAO,
         A_visivel=("nome_registrado", "nascimento"),   # PCD invisível ao juízo
         B2=Thesis(2, "estado",
                   "Registros divergem em nome e data; cumpre instrução "
                   "ordinária, sem urgência demonstrada",
                   base_em=("nome_registrado", "nascimento"),
                   t=date(2026, 6, 11)),
         D=Decision("indeferido", "retificacao_registro", confronto=1,
                    fundamentacao="nome distinto e data de nascimento divergente; "
                                  "tutela não demonstrada",
                    cobre_fatos=("nome_registrado", "nascimento"),
                    t=date(2026, 6, 11)))

# omissão: órgão não respondeu ao ponto PCD/prioridade
log.emit(date(2026, 6, 20), "Vara Sucessões TJSC", AgentRole.ORGAO,
         EventType.OMISSAO,
         A_visivel=("nome_registrado", "nascimento"),
         metadados={"dever": "fundamentação sobre todos os pontos da petição",
                    "fundamento": "art. 93, IX CF / art. 489 CPC"})

# recurso do cidadão apontando a lacuna (modo inverso → novo preditivo)
log.emit(date(2026, 7, 15), "JJR", AgentRole.CIDADAO, EventType.RECURSO,
         A_visivel=TODOS,
         B1=Thesis(3, "cidadao",
                   "A decisão omitiu a condição de PCD e a prioridade legal; "
                   "requer reexame com base no art. 489, §1º CPC",
                   base_em=("pcd_visual", "prioridade_pcd", "direito_nome"),
                   t=date(2026, 7, 15)))

print("=" * 60)
print(json.dumps(relatorio(log), ensure_ascii=False, indent=2))
print("=" * 60)
d = log.decisoes()[0]
print(f"Delta da decisao de 11/06: {desvio(d, log.facts):.2f} "
      f"(cobriu {len(d.cobre_fatos)}/{len(log.facts)} fatos de A)")
print(f"Fragmentação: {fragmentacao(log)}")
