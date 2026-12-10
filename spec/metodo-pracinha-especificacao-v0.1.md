# Especificação Computacional do Método Pracinha — v0.1

**Status:** proposta de formalização — 09/12/2026
**Fórmula canônica:** A + B¹/B₂ = D (versão dos artigos submetidos)
**Base documental:** artigos UdeLaR, mecanismos de neutralização, vitimologia; dossiês civil e penal

---

## 1. Definições formais

Seja um caso `c` composto por uma sequência temporal de eventos
`E_c = ⟨e₁, e₂, ..., e_n⟩` ordenados por timestamp.

### 1.1 A — Realidade Factual

`A` é o conjunto de proposições factuais **de direito positivo, incontroversas e palpáveis**:

```
A = { a_i | a_i é fato verificável em documento primário com fé pública,
            reconhecido pelo próprio Estado, sem depender de interpretação }
```

**Condição de admissibilidade (inegociável):** `a_i` deve satisfazer:
- `verificável(a_i)`: existe documento primário (certidão com selo, decisão,
  estatuto, artigo constitucional, boletim de ocorrência)
- `incontroverso(a_i)`: o próprio Estado o reconhece em documento oficial
- `imutável_no_escopo(a_i)`: não depende de juízo discricionário

Exemplos do acervo: nome registrado em certidão, data de nascimento, condição
de PCD declarada em BO, art. 5º CF/88, condições do ANPP.

**Anti-condição:** se A é fluido (depende de interpretação), a fórmula não tem
o que medir — não há desvio calculável, apenas tese contra tese.

### 1.2 B — Teses em confronto

Para cada espaço jurídico `j` e cada confronto `k`:

```
B¹_k = tese do cidadão no confronto k   (sempre ímpar: 1,3,5,7...)
B²_k = tese do Estado   no confronto k   (sempre par:   2,4,6,8...)
```

A barra da fração **não é divisão aritmética**: representa confrontação/impasse
dentro do mesmo espaço jurídico. A ordem ímpar-em-cima/par-em-baixo codifica a
hierarquia constitucional (povo → Estado), não uma convenção visual.

```
B¹_k = argumento_cidadão(A_visível_cidadão, documentos_cidadão, momento_k)
B²_k = argumento_estado  (A_visível_estado, regras_estado, momento_k)
```

### 1.3 D — Decisão institucional

```
D_k = decisão( B¹_k ⨯ B²_k | A, espaço_jurídico_k, t_k )
```

`⨯` = confrontação: a decisão é função das teses **e** da visibilidade de A por
cada lado. D pode ser: deferimento, indeferimento, omissão (ausência de
manifestação), arquivamento, ou não-decisão (timeout de fila).

### 1.4 Desvio (medida central)

```
δ_k = divergência( A, D_k )   ∈ [0,1]
```

`δ` é calculado por comparação factual A↔D, **não** por avaliação da qualidade
do argumento. Casos do acervo: D que resume A em "nome divergente" sem registrar
deficiência → δ alto; D que endereça todos os pontos de A → δ baixo.

---

## 2. Categorias analíticas derivadas

### 2.1 Filtro de fracionamento

Mecanismo em que a demanda do cidadão é recortada em `m` processos isolados
por `n` órgãos distintos, tal que:

```
fragmentação(c) = |órgãos(c)| × (1 - sobreposição_visibilidade(A entre órgãos))
```

Cada órgão `o_i` recebe `A_i ⊂ A` (visão parcial). A responsabilidade do todo é
diluída porque nenhum órgão detém `A` completo.

### 2.2 Omisão (distinções obrigatórias)

O método distingue três estados que sistemas de registro costumam confundir:

| Estado | Definição computacional | Sinal no log |
|---|---|---|
| `respondeu` | B²_k endereça ponto de A | evento de manifestação |
| `ausência_de_menção` | A_i ⊄ B²_k mas sem dever de resposta | lacuna de cobertura |
| `omissão` | existia dever de resposta (regra/prázo) e não houve | evento esperado não ocorreu |
| `resposta_sem_endereçamento` | B²_k ≠ ∅ **e** B²_k ∩ A = ∅ | evento `resposta_vazia` |

O quarto estado é o que o registro comum apaga: o protocolo foi respondido
(não há omissão formal) e nenhuma pergunta foi respondida. Mede-se por
`taxa_enderecamento` — fatos de A endereçados ÷ oportunidades de endereçar.
Um órgão pode ter 100% dos protocolos respondidos e 0% de endereçamento.

Detectar omissão exige o **modelo de deveres**: para cada tipo de petição e
contexto, quais respostas o Estado é obrigado a produzir (prazos, dever de
motivação art. 93, IX CF). Isso é uma camada do motor de regras.

### 2.3 Dano acumulado

```
dano(c, t) = ∫₀ᵗ custo(estado_cidadão(s), decisões_desviadas(s)) ds
```

Custos: tempo, renda perdida, saúde, capital social, dano moral. No acervo:
aposentadoria inviabilizada por ~30 anos, fila comum sem prioridade, espera de
perícia. Dano é por estrato demográfico — desigualdade de acesso é saída
mensurável, não metáfora.

### 2.4 SavePoint (instrumento complementar)

Preservação probatória a montante de A: a palavra do servidor não deixa
registro; SavePoint transforma atendimento em evidência (BO, protocolo, print
datado, testemunha nomeada). No esquema de eventos, é o campo `evidência` de
cada evento — sem ele, A não é admissível.

---

## 3. Modos de operação → modos de simulação

| Modo do método | Equivalente computacional |
|---|---|
| **Direto — preditivo (ofensivo)** | Dado A e cenário institucional, projetar distribuição de D plausíveis: "se o cidadão peticionar X, quais respostas o sistema produz?" |
| **Direto — preditivo (defensivo)** | Antecipar D adverso e projetar contramedidas antes que se consolidem |
| **Inverso — engenharia reversa** | Dado D observado (real ou simulado), reconstruir B¹, B² e visibilidade(A) que o produziram; a lacuna em B² é a matéria-prima do próximo B¹ |
| **Ciclo** | PREDITIVO → DECISÃO → REVERSA → RECURSO → NOVO PREDITIVO: cada D vira entrada da etapa seguinte; nada é apagado |

---

## 4. Esquema de eventos (núcleo do log)

```
e = ⟨
  t          : timestamp
  caso_id    : identificador do caso
  agente     : cidadão | órgão_i | juiz | defesa | perícia ...
  tipo       : petição | manifestação | decisão | omissão_detectada |
               arquivamento | recurso | evidência | timeout_fila
  A_visivel  : subconjunto de A visível ao agente naquele momento
  B1, B2     : teses produzidas (podem ser nulas em omissão)
  D          : resultado (quando houver)
  evidencia  : ponteiros para documentos/eventos SavePoint
  δ          : desvio calculado (pós-decisão)
⟩
```

Todo evento é imutável e append-only — é o equivalente computacional do dossiê.

---

## 5. Operadores de análise (a "camada Pracinha")

```
desvio_total(c)          = Σ_k δ_k  (com peso por gravidade do direito)
taxa_enderecamento(c)    = fatos_de_A_endereçados / (manifestações × |A|)
fragmentação(c)          = ver §2.1
omissões(c)              = { e ∈ E_c : tipo = omissão_detectada }
tempo_até_direito(c)     = min{ t : direito efetivamente exercido }
dano_acumulado(c, T)     = ver §2.3
distribuição_por_estrato = desvio/dano condicionados a (PCD, renda, região, raça)
```

---

## 6. Requisitos de falsificabilidade

O sistema DEVE poder refutar a tese, não apenas confirmá-la:

1. **Hipótese nula obrigatória**: "a filtragem é aleatória/não direcionada" —
   se os dados simulados não mostrarem convergência de desvios sobre o mesmo
   estrato, o resultado é nulo e deve ser publicado.
2. **Métricas simétricas**: medir conformidade (δ≈0) com a mesma atenção que
   desvio (δ→1). Um sistema que só detecta desvio é propaganda, não método.
3. **Pré-registro**: hipóteses e parâmetros fixados antes da rodada;
   variações exploratórias reportadas separadamente.
4. **Validação externa obrigatória**: trajetórias simuladas comparadas a
   dados reais (Datajud/CNJ, dossiê próprio) antes de qualquer afirmação.
5. **Intervalos de incerteza**: nenhum resultado sem faixa de confiança —
   a fórmula mede desvio documental, não produz verdade estatística.

---

## 7. O que esta especificação NÃO é

- Não é previsão de resultado judicial — é análise de cenários.
- Não presume má-fé institucional — mede **eficácia do sistema** em produzir D,
  não intenção de agentes.
- Não substitui a prova documental real — a simulação gera hipóteses a serem
  testadas contra autos reais.
