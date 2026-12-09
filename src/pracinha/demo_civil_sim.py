"""Cenário: trajetória civil real de João de Jesus do Rosário (TJSC 0012026-03569).

Calibrado no Relatorio-Corregedoria + artigo UdeLaR. Mostra o caso REAL
(fragmentação + omissões) vs CONTRAFACTUAL (janela única com visão plena de A
e prioridade PCD efetiva) — o coração do projeto: mesma população, mesma lei,
diferente arquitetura institucional.
"""

import random
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pracinha.model import CaseLog, Fact, relatorio, AgentRole
from pracinha.institutions import Agency
from pracinha.engine import Citizen, FailureProfile, Petition, simular_episcodio, proxima_acao

# ---------------- população de UM cidadão (fatia vertical) ----------------
def fazer_cidadao() -> Citizen:
    facts = {
        "nome": Fact("nome", "Nome civil João de Jesus do Rosário",
                     "certidao_selo_digital", metadados={"dominio": "identidade"}),
        "nascimento": Fact("nascimento", "06/06/1972 Guarapuava-PR",
                           "certidao_selo_digital + BO_22042026",
                           metadados={"dominio": "identidade"}),
        "pcd": Fact("pcd", "Deficiência visual monocular (visível, declarada em BO)",
                    "BO_cartorio + CRAS_BPC", metadados={"dominio": "pcd", "sensivel": True}),
        "trajetoria_sp": Fact("trajetoria_sp", "12 anos em Santos: CRAS, DPE-SP 8389060, BOs",
                              "CRAS_2023 + DPE_SP + BOs",
                              metadados={"dominio": "trajetoria", "sensivel": True}),
        "prioridade": Fact("prioridade", "Prioridade processual PCD (Lei 13.146 art.9 VII)",
                           "Lei_13146", metadados={"dominio": "juridico"}),
        "cert_neg": Fact("cert_neg", "Certidão negativa: não existe registro 'João de Jesus'",
                         "cartorio_Guarapuava", metadados={"dominio": "identidade"}),
    }
    return Citizen(
        id="JJ", nome="João de Jesus do Rosário",
        facts=facts,
        docs={"certidao", "bo", "rg", "cpf", "comprovante_residencia"},
        vulneravel=True, estrategia="persistente",
    )

# ---------------- agências do percurso real ----------------
def agências_reais() -> dict[str, Agency]:
    return {
        # Defensoria: vê só o 'processo', não a pessoa (registro seletivo alto)
        "dpe_sc": Agency("dpe_sc", "Defensoria Pública SC", papel=AgentRole.DEFESA,
                         escopo=frozenset({"identidade", "juridico"}),  # NÃO vê pcd/trajetoria
                         docs_exigidos=frozenset({"certidao"}),
                         capacidade_por_mes=2, prazo_max_meses=3),
        # Vara TJSC: decide só sobre o que a peça registrou
        "vara_tjsc": Agency("vara_tjsc", "Vara Sucessões TJSC", papel=AgentRole.JUIZ,
                            escopo=frozenset({"identidade"}),
                            docs_exigidos=frozenset({"certidao", "bo"}),
                            capacidade_por_mes=1, prazo_max_meses=6),
        # MP: exige a prova que faltava (entra só no fim)
        "mp": Agency("mp", "Ministério Público", papel=AgentRole.ORGAO,
                     escopo=frozenset({"identidade", "juridico"}),
                     docs_exigidos=frozenset({"certidao", "cert_neg"}),
                     capacidade_por_mes=1, prazo_max_meses=12),
    }

def agências_contrafactual() -> dict[str, Agency]:
    """Arquitetura alternativa: janela única com visão plena + prioridade PCD."""
    return {
        "guiche_unico": Agency("guiche_unico", "Guichê Único de Regularização",
                               papel=AgentRole.ORGAO,
                               escopo=frozenset({"identidade", "pcd",
                                                 "trajetoria", "juridico"}),
                               docs_exigidos=frozenset({"certidao", "bo"}),
                               capacidade_por_mes=3, prazo_max_meses=2,
                               prob_omissao=0.0),
    }

# ---------------- perfis de falha ----------------
FALHAS_REAIS = FailureProfile(
    prob_registro_seletivo=0.9,   # DPE registrou "nada mais"; inicial saiu vazia
    prob_sem_recibo=0.8,          # atendimento 01/06 sem comprovante
    prob_dado_errado=0.5,         # data errada escrita como "correta"
    prob_compromisso_falso=0.7,   # "será alterado" sem cumprimento
    prob_omissao_resposta=0.4,    # não respondeu prioridade PCD nem fundamentação
    delay_min_meses=1, delay_max_meses=6,
)

FALHAS_CONTRA = FailureProfile(
    prob_registro_seletivo=0.0, prob_sem_recibo=0.0,
    prob_dado_errado=0.0, prob_compromisso_falso=0.0,
    prob_omissao_resposta=0.0,
    delay_min_meses=1, delay_max_meses=1,
)

# ---------------- roteiro do caso real ----------------
def rodar_cenario(nome: str, cid: Citizen, ags: dict, falhas: FailureProfile,
                  roteiro, seed=42) -> CaseLog:
    rng = random.Random(seed)
    log = CaseLog(f"sim_{nome}")
    for fid, f in cid.facts.items():
        log.add_fact(f)

    t0 = date(2023, 7, 20)  # primeiro rastro: CRAS Santos
    for passo in roteiro:
        ag = ags[passo["agencia"]]
        espera = rng.randint(falhas.delay_min_meses, falhas.delay_max_meses)
        pet = Petition(
            id=passo.get("id", f"p{len(log.events)}"),
            cidadao=cid.id, tipo=passo["tipo"],
            docs=frozenset(cid.docs),
            t_entrada=date.fromordinal(t0.toordinal() + passo["offset_meses"] * 30),
            contexto={"confronto": passo.get("confronto", 1),
                      "pede": tuple(cid.facts) if cid.pede_tudo else passo.get("pede", ()),
                      "pede_tudo": cid.pede_tudo,
                      "pedido_procedente": passo.get("procedente", True),
                      "fundamentacao": passo.get("fund", "decisão de mérito")},
        )
        res = simular_episcodio(log, cid, ag, pet, rng, falhas, espera)
        print(f"  [{passo['agencia']:>10}] {passo['tipo']:<28} -> {res.desfecho:<10} delta={res.delta:.2f}")
        # reação do cidadão (modo inverso → novo preditivo)
        prox = proxima_acao(cid, res, ags, rng)
        if prox is not None:
            prox.t_entrada = date.fromordinal(pet.t_entrada.toordinal() + 30)
            prox.contexto["offset_meses"] = passo.get("offset_meses", 0) + espera + 1
            # encadeia como próximo passo
            roteiro_aninhado = [{"agencia": ags and next(iter([a for a in ags.values() if a.id != res.agencia_id])).id,
                                 "tipo": "reiteracao", "offset_meses": prox.contexto["offset_meses"],
                                 "confronto": 3, "procedente": True}]
            # (simplificação: apenas um ciclo de reação por passo do roteiro)
    return log

# roteiro real simplificado do caso civil
ROTEIRO_REAL = [
    {"agencia": "dpe_sc", "tipo": "retificacao_registro", "offset_meses": 0,
     "confronto": 1, "procedente": True},
    {"agencia": "vara_tjsc", "tipo": "acao_retificacao", "offset_meses": 1,
     "confronto": 1, "fund": "indeferimento tutela: nome distinto, data errada"},
    {"agencia": "dpe_sc", "tipo": "cobranca_prioridade_pcd", "offset_meses": 6,
     "confronto": 3, "procedente": True},
    {"agencia": "mp", "tipo": "requerimento_cert_neg", "offset_meses": 15,
     "confronto": 5, "procedente": True},
]

ROTEIRO_CONTRA = [
    {"agencia": "guiche_unico", "tipo": "regularizacao_integrada", "offset_meses": 0,
     "confronto": 1, "procedente": True},
]

print("=" * 70)
print("CENÁRIO REAL — arquitetura fragmentada (DPE + Vara + MP, sem visão plena)")
print("=" * 70)
log_real = rodar_cenario("real", fazer_cidadao(), agências_reais(), FALHAS_REAIS, ROTEIRO_REAL)
print("\n" + str(relatorio(log_real)))

print()
print("=" * 70)
print("CONTRAFACTUAL — guichê único, visão plena de A, prioridade PCD efetiva")
print("=" * 70)
log_contra = rodar_cenario("contra", fazer_cidadao(), agências_contrafactual(),
                           FALHAS_CONTRA, ROTEIRO_CONTRA)
print("\n" + str(relatorio(log_contra)))
