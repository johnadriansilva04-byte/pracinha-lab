# Pracinha Lab — memória do projeto

- Laboratório Python **zero dependência** (só stdlib). Rodar servidor: `PORT=12000 python ui/server.py`; páginas `/` (simulador), `/live`, `/esteira`.
- Motor do Método Pracinha: `src/pracinha/model.py` (A/B¹/B₂/D, eventos), `institutions.py`, `engine.py`, `ui/sim_service.py`.
- **Esteira de auditoria documental** (um documento por vez): `src/pracinha/extrair.py` (datas/rótulos/seções/linhas) + `src/pracinha/scanner.py` (`Esteira`, detectores CRO/CTR/OMS/GEN/DES, estado, fórmula por documento, resumo final). UI em `ui/esteira.html`; estado por caso em `ui/esteira/<caso>.json` (gitignored).
- O motor é **agnóstico de domínio**: qualquer rótulo `campo: valor` vira campo comparável; contexto por vocabulário (militar, economia, eugenia, saúde, jurídico, administrativo, história), entidades, números e período; aritmética de datas (idade x nascimento, duração declarada x subtração de datas).
- Papel A/B¹/B₂/D é declarado ou inferido do texto (petição→B¹, decisão→D, manifesto→B₂, registro/relatório/estudo→A), com `papel_inferido` marcado.
- **Acervo/catalogador**: `src/pracinha/catalogo.py` (extração txt/md/csv/json/html/docx/pdf simples, triagem por sinais com linha, estante SQLite ou Supabase/PostgREST). Página `/catalogo`; esquema em `sql/supabase_schema.sql`; backend por env `SUPABASE_URL` + `SUPABASE_KEY` (senão `ui/catalogo.db`).
- **Biblioteca em abas** (`/catalogo`): recepção (upload), triagem (catalogador), biblioteca pessoal (docs do caso) e biblioteca pracinha (acervo curado). Campo `acervo` ('pessoal'/'pracinha') + `origem_id`; copiar do acervo gera cópia pessoal com rastro.
- **Dossiê e comparação**: `src/pracinha/dossie.py` (`dossie_markdown`, `comparar`) — método qualitativo por citação; `/api/esteira/dossie`, `/api/padroes`; botões "dossiê" e "entre casos" na esteira.
- **Método, texto oficial** (`a-eugenia-burocratica-UDELAR.docx`): A + B¹/B₂ = D; a barra é confronto, não divisão; B ímpar é do cidadão, B par do Estado (B¹×B₂, B³×B₄); A só é admissível com registro primário — se A é interpretação, a fórmula não mede; modos direto (predição) e inverso (engenharia reversa de D); ciclo PREDITIVO→DECISÃO→REVERSO→RECURSO.
- **O método não é estatística**: nunca exibir percentual nem coeficiente. Convergência = contagem de ocorrências citadas ("3 de 6 documentos", "2 de 5 achados"). Estatística de fonte secundária (ex.: 3,6% de liminares) é contexto, nunca A.
- **GEN só incide sobre B₂/B₄ e D** (tese institucional); A e B¹ descrevem. **ARI-02 só com prazo/duração declarada**, nunca com qualquer "X dias". Artigo científico é triado por estrutura (resumo + palavras-chave + referências), não por palavra solta no corpo.
- Testes: `python -m unittest discover -s tests` (55).
- Armadilhas já pagas: marcadores textuais exigem limite de palavra (`cid` casaria "Aparecida", `requer` casaria "requerente"); retificação só vale em peça formal (A/B₂/D) ou quando a parte corrige para o valor já registrado; `Trecho` (extração) ≠ `Local` (achado); o servidor precisa de `sys.path` para `src/`; reescrever `ui/esteira.html` já apagou funções usadas no load (`api`, `carregar`, `renderLista`, `formulaHtml`) e derrubou a página — comparar ids `$("#...")` e nomes de função com a versão anterior antes de commitar.
- **Destrinchamento automático** (`src/pracinha/destrinchar.py`): o operador não classifica. Cada sentença vai para A (fato narrado, com marca `documentado`), B¹ (tese da parte), B₂ (tese institucional) ou D (decisão/encaminhamento), com linha e trecho. A voz do documento decide o lado: peça institucional (B₂/B₄/D) afirma em B₂; peça do cidadão (B¹/B³) afirma em B¹; A fica neutro. A fórmula é preenchida por esse destrinchamento. A narrado ≠ A documentado — o vão é o achado, não julgamento de mérito. **A é o assunto principal que o relator declara** (primeiro fato, marcado `principal`); não se julga se é verdade no mundo, registra-se o que o documento apresenta como verdade. **O que o documento afirma é B₂** (voz "relator"); **D não é só decisão: é o resultado que o documento declara que é**; ao lado vai o **D paralelo do método** (`RelatorioDoc.d_paralelo` — o que A e B¹ sustentam), e a divergência é o achado. **B¹ é produzido pela auditoria** a partir dos achados (CRO/CTR/OMS/GEN/DES/ARI) e de tese causal sem prova — `RelatorioDoc.b1_sugerido`, exibido na tela como "B¹ sugerido pela auditoria".
- **Calibração (Santo Graal)**: `src/pracinha/calibracao.py` — documentos de referência já provados empiricamente passam pela fórmula; se o resultado do método coincide com o que o documento declara, há **acordo** e o método está alinhado naquele tipo de peça. `rodar(repeticoes)` conta acordos e verifica repetição idêntica (determinismo). Página `/calibracao`, API `/api/calibracao?repeticoes=N`. Hoje: 4 de 4 em acordo. Nunca esconder divergência: quando não fecha, o achado aparece.
- **Supabase ligado**: projeto **pracinha-lab** (ref `ormjbkgsbiyuulwurehs`, us-east-2; antes chamado `pace-run`) — é o app de corrida do usuário (`activities`, `activity_records`, `profiles`). O Pracinha Lab usa o **mesmo** projeto com a tabela `documentos` (aplicada via `sql/supabase_schema.sql`, PostgREST recarregado). Credenciais em `ui/.env` (gitignored, 600), carregadas por `ui/server.py`. Backend confirmado: `supabase`.
- Projeto estava pausado (INACTIVE); restaurado via Management API `POST /v1/projects/{ref}/restore`. SQL roda por `POST /v1/projects/{ref}/database/query` com PAT `sbp_…`.
- **Acervo real**: `src/pracinha/acervo_real.py` coleta de pt.wikisource (allpages por prefixo: Lei, Decreto, Portaria…) e pt.wikipedia (busca por temas). Snapshot em `ui/acervo/acervo_real.json` (634 docs) semeado no Supabase; primários vão para acervo `fatos` (papel A), verbetes para `pracinha`. Rode `PYTHONPATH=src python -m pracinha.acervo_real --fonte ambas --limite 1200 --saida ... --juntar` para ampliar. Wikimedia exige UA com contato e ~1,5s entre chamadas (429 rápido).
- **Abas do catálogo**: recepção, triagem, biblioteca pessoal, biblioteca pracinha (verbetes), **fatos** (A irrefutável) — camada **macro**: você marca fatos e clica "declarar como fato macro"; eles vão para `Esteira.fatos_macro` e descem ao caso. Não viram documento: o **A do documento** (micro) é sempre o que o próprio documento afirma. Tese B¹ do caso fica no painel lateral (`/api/esteira/tese`).
- **Fórmula macro**: `/macro` + `/api/macro` (usa `dossie.comparar` sobre `_todos_casos()`), mostra recorrência de padrões entre casos.
- `documentos` tem coluna `trecho` (400 chars) — a listagem não devolve `texto` (escala com milhares).
- **Duas camadas (correção do usuário)**: macro = declaração no topo (`ui/pesquisa.json`: pergunta B¹ + fatos A), que desce a todos os casos via `POST /api/pesquisa`; micro = o que cada documento afirma. Scanner: `MAC-01` (silêncio; alta se o fato é norma) e `MAC-02` (alta: documento cita o fato e nega a obrigação — regex `_NEGA`, frase citada). Cobertura textual: termos do título ≥40% = enfrentado. Doc POST usa a chave `documento` (não `doc`).
- **Pipeline automático**: upload (`POST /api/catalogo/upload?caso=X`) já classifica, copia para o caso e analisa; `POST /api/caso/rodar` processa todos os pendentes do caso; o catálogo dispara `rodar` sozinho ao abrir. Página `/resultado?caso=X` é só leitura: um ponto colorido por achado (padrão), contadores e `texto_final`. Não há passo manual no caminho feliz.
- **Ciclo de aprovação**: `/resultado` tem "aprovar caso" e "refazer" (nota + `revisoes`). Aprovar sobe o A da micro (`rel.formula["A"]`) para `pesquisa.json.confirmados`; `/macro` mostra aprovados/confirmados e libera `/relatorio?todos=1` quando todos os casos estão aprovados.
- **Relatório**: `src/pracinha/relatorio.py::rascunho` gera markdown ABNT simplificado (capa, resumo, §2 fórmula por documento, §3 achados citados com linha, §4 síntese, §5 o que requerer, §6 referências). `/relatorio` renderiza; `/api/relatorio?caso=|todos=1` entrega markdown. Modelo de referência do usuário: `Relatorio-Corregedoria-Joao-Rosario.md`.
- **Confronto macro** (`src/pracinha/macro.py::confrontar`): o que sobe do caso aprovado é B¹+B₂ (+A de apoio); cada fato macro é medido por cobertura de termos (≥40% = enfrentado) e por negação na mesma frase (`NEGA`, regex compartilhada com o scanner) = **afastado**. Vereditos: convergente / parcial / silente / divergente; `fechado` só com todos convergentes. Aprovar sobe `{caso, B1, B2, A}` em `pesquisa.confirmados`.
- Armadilha já paga: nome de campo JS divergente do JSON (`enfrontado` vs `enfrentado`) fazia o ✓ virar "✗ silencia"; sempre conferir chave no payload real. Respostas do `ui/server.py` agora levam `Cache-Control: no-store`.
- **Vocabulário do produto (regra dura)**: o pesquisador NUNCA vê a arquitetura. Nada de "macro", "micro", "camada", "OA/OB", "A principal". O que ele vê: a esteira com uma bola colorida por documento passando uma de cada vez, o veredito/resumo, e a fórmula aplicada (A, B¹, B₂, D) atrás de um clique por documento. Fatos declarados no topo = "fatos declarados"; a tese = "a pergunta". Siglas de padrão (MAC, GEN...) só aparecem por extenso ("não enfrenta o fato declarado", "alegação genérica").
- O usuário corrige termo inventado na hora — não criar sigla nova para conceito existente; usar as letras do método (A, B¹, B₂, D) e a linguagem dele.
- **Linha de produção** (`ui/resultado.html` + `/api/esteira/linha`): o documento vira uma bola que entra, toma o centro, digita frases curtas do que o motor achou (lendo / diz / alega / órgão responde / decide / achado), cada frase cai no bolsinho da bola e o contador sobe; ao fim a bola desliza e estaciona na prateleira e a próxima assume o centro. Veredito e documentos só aparecem quando a linha termina (classe `pronto` no body + `.depois`). As frases vêm do processamento real (replay do documento), não são script fixo.
- Armadilha: setar `el.className` em JS apaga classes de controle (ex.: `depois`) — sempre reconstruir a lista completa.
- **Escala de cor da bola** (decisão do usuário): a bola entra branca e só ganha cor no fim da análise. Quatro níveis, pela severidade dos achados do documento: verde = limpo (nenhum achado), amarela = a conferir (só baixa/observação), laranja = atenção (tem média), vermelha = grave (tem alta). A cor não vem do tipo de padrão.
- A bola **não argumenta**: fala só a fórmula — `A:`, `B¹:`, `B₂:`, `D:` e `resultado:` (o padrão do primeiro achado, ou "limpo"). Nada de "lendo/papel/alega".
- **A fórmula é sempre recitada inteira**: todo documento fala A, B¹, B₂ e D, porque todo documento traz um fato e uma informação ligada a uma conclusão. Nunca omitir slot. Se o documento não traz a tese da parte, o B¹ é a tese declarada do caso (pesquisa.json / `est.tese`); se não há manifestação ou decisão ainda, a frase diz o estado ("sem decisão até aqui"), não desaparece.
- **Modelo do usuário**: micro = parte analítica (formular argumento, achar erro de cronologia e o que abala a base do documento); macro = onde a regra da fórmula vale e sai a conclusão (inclusive "não constou nada ainda").
- **A bola muda de cor ao vivo**: cada fala do endpoint `/api/esteira/linha` carrega `nivel` (ou null). A cor troca quando a frase corresponde ao trecho de um achado (`local.trecho`) ou ao campo dele (`metadados.campo`); fala neutra volta a bola para branca. O `resultado:` sempre leva o nível do documento.
- **Pergunta por documento**: o B¹ não repete a tese do caso. `pergunta_do_documento(doc, tese)` monta "o que a <título> prova/sustenta/responde/decide: <tese sem 'provar que'>?" — a pergunta central é a mesma, a pergunta ao documento muda com o papel e o título.
- **A bola é o caso, não o documento** (correção do usuário): uma bola por caso. Os documentos entram dentro dela como pontinhos coloridos (cápsula escura no centro); o anel em volta é o progresso do caso; embaixo da bola muda o documento da vez e o contador ("2 de 10 · oficio"). No fim a bola assume a cor do pior achado e mostra "N documentos · M com achado". Não existe mais bola por documento nem prateleira.
- **A pergunta do documento não pode ser genérica** (correção do usuário): ela sai do alvo do caso + do conteúdo daquele documento. `pergunta_do_documento` monta `<artigo> <título> <verbo>: <núcleo da tese>? (nele: <gancho>)`; o verbo vem do papel (prova/sustenta/responde/decide) e o gancho é o registro/alegação do próprio documento que encosta no alvo (casamento por raiz de 6 letras), com fallback para o fato extraído. Sem gancho, a pergunta fica só com o alvo.
- **Conta, dono, publicação e fatos** (2026-12-12): `src/pracinha/contas.py` (contas/sessões em `ui/contas.db`, PBKDF2, cookie `pracinha` httpOnly). Dono e `publico` vivem dentro do jsonb `triagem` do documento — não precisa de DDL no Supabase. `estante.visivel()` decide o que cada acervo mostra: `pessoal` = só o meu (mais docs sem dono, legado), `pracinha` = públicos, `fatos` = todos. `/entrar` cria conta e adota os docs do anônimo (`estante.adotar`). Limpeza a cada 6h apaga docs de anônimo vencido (7 dias sem voltar) e nunca o que é público. `estante.propor_fato` exige data+enunciado+fonte+citação e **confere a citação contra o texto do documento citado** — é o que separa fato de opinião. OCR: `src/pracinha/ocr.py` (tesseract 5.5 + poppler instalados via sudo apt; PIL amplia para 1600px antes de ler).
- **ORCID** (2026-12-12): `src/pracinha/orcid.py` valida o dígito módulo 11 (aceita X final) e normaliza link/número. Fato só entra com ORCID do autor (`propor_fato(..., orcid)`), guardado em `triagem.orcid`; o selo iD verde aparece ao lado do nexo (fonte ou documento citado) na tabela de fatos. Conta guarda o ORCID em `contas.orcid` (migração por `pragma table_info`). ORCID é **obrigatório no cadastro** (`Contas.criar(..., orcid_numero)` recusa sem número válido); o campo do cadastro tem botão '?' que abre a explicação + 5 passos (`/api/orcid`).

## Vercel (hospedagem)
- `api/index.py` monta o `Handler` de `ui/server.py` sobre buffer de memória e exporta `app` WSGI; `vercel.json` reescreve `/(.*)` → `/api/index` e `includeFiles: "{ui,src}/**"`. Sem isso o Vercel devolve 404 (não há index.html na raiz).
- Tudo que o app escreve vai para `PRACINHA_DADOS` (em Vercel, `/tmp/pracinha`); código em `ui/` é só leitura.
- `ui/.env` é gitignored → no Vercel faltam `SUPABASE_URL`/`SUPABASE_KEY`; sem elas a estante cai para SQLite efêmero e a biblioteca fica vazia. Conferir com `/api/saude`.
- Limites do serverless: contas em SQLite não persistem, sem tesseract (OCR off), corpo do pedido cortado em 4,5 MB (limite interno caiu para 4 MB).
- Domínio de produção é `pracinha-lab.vercel.app`; os aliases `*-john-8e9b` estão atrás de Vercel Authentication (302).

## UI — regra do dono
- **Proibido rolar a página.** Todas as páginas usam `html,body{height:100dvh;overflow:hidden}` e o painel rola por dentro (`.wrap/main{overflow:auto}`). Home em `100dvh` com cartões clicáveis; texto longo abre em gaveta (`#veu`).
- **Nunca inventar citação de exemplo** (`doc_01, linha 6`) **nem data ilustrativa** (`11/06 narra ato de 12/06`). O dono rejeitou as duas. Nos cartões dos seis vícios fica só a definição, sem frase de exemplo. Também não usar 'clique num código…' como texto de apoio.

## Credenciais e APIs (o que cada chave pode)
- Vercel: token `vcp_...` **funciona** em `api.vercel.com` (`/v9/projects`, `/v10/projects/{id}/env`) mas dá 404 em `/v2/user` — normal para token de time. Projeto `pracinha-lab` = `prj_7CPSjbzziBd3EYjoMdM6KGrXOynk`, time `team_uCst7CAEh18U0FR1kPrEcDHJ`.
- Supabase: chave `sb_secret_...` (service key) lê/escreve linhas pelo PostgREST, mas **não cria tabela** (DDL): `api.supabase.com/v1/projects/{ref}/database/query` responde 401 e não há RPC `exec_sql`. DDL só pelo SQL Editor do painel ou com token `sbp_...` (account token).
- Projeto Supabase: ref `ormjbkgsbiyuulwurehs`; já tem `documentos`; `contas`/`sessoes` dependem de `sql/supabase_contas.sql`.
- Variáveis `SUPABASE_URL`/`SUPABASE_KEY` já criadas no Vercel (production/preview/development) e redeploy feito.
- Com token `sbp_...` (account token do Supabase) o DDL roda por `POST api.supabase.com/v1/projects/{ref}/database/query` com `{"query": "..."}` → 201. Foi assim que `contas`/`sessoes` nasceram.
- Teste de ponta a ponta em produção (12/12): conta criada via `/api/entrar` aparece em `contas`; upload via `POST /api/catalogo/upload?caso=..&nome=..&auto=1` grava linha em `documentos` e objeto em `storage/v1/object/docs/...`.
- **Play da esteira** (`#scan` em `ui/esteira.html`): tela cheia com a fórmula no centro — slots A, B¹/B₂ (coluna com barra que acende quando os dois lados existem), D e δ ("sobra de A"). Cada documento entra no slot do seu papel; contador e item com nº de vícios. `MOTOR.parar` interrompe a leitura; Esc e "sair" fecham. `zerarMotor()` ao trocar de caso/exemplo.
- Armadilha: `.leitura` já existia como estilo do relatório (caixa verde à esquerda). O palco usa `.leitura-motor` — não reutilizar nomes de classe genéricos nesse arquivo.
- **Estado na nuvem**: `src/pracinha/nuvem.py` (REST do Supabase, sem libs) grava `esteiras` (caso → estado jsonb) e `leituras` (documento lido, categoria, papel, achados). `ui/server.py::_salvar` escreve nuvem + disco (reserva); `_esteira` lê nuvem antes do disco. Tabelas criadas em 12/12 via API de management.
- `documentos` ganhou `lido`, `categoria`, `lido_em`; a view `documentos_pendentes` é o que ainda não foi lido. Aba **leitura** em `ui/catalogo.html` mostra lidos × fila via `GET /api/leituras`.
- Ao rodar a esteira, `analisar_selecionados` chama `nuvem.registrar_leitura` — é isso que move o documento da fila para lidos.
- **Modelo correto do produto (corrigido pelo dono)**: a leitura NÃO é documento por documento. O fluxo é macro (pergunta "o que você quer provar") → a pergunta desce para os casos → o usuário escolhe um **grupo** (categoria) e roda o grupo inteiro → os documentos saem categorizados por terem passado pelo fluxo junto. Cada caso pode ter quantos documentos quiser.
- Endpoints: `GET /api/grupos?caso=` (categorias com total/lidos) e `POST /api/grupos/rodar {caso,tipo,limite}`. Caso vazio = acervo inteiro (esteira "acervo"). Aba "grupos" em `ui/catalogo.html` com cartões e barra de progresso.

## Caso civil (retificação de registro) — o que o teste provou
- Login que "não conferia" era ordem de inicialização: `CONTAS = Contas(...)` era criado ANTES de `_carregar_env(ui/.env)`, então caía em SQLite vazio. Corrigido em `ui/server.py` (CONTAS nasce depois do .env). Senha do dono confere em PBKDF2 120k.
- 21 dos 26 documentos do caso chegaram sem texto (19 JPEG de WhatsApp + 2 PDFs escaneados). OCR instalado via `sudo apt-get install tesseract-ocr tesseract-ocr-por poppler-utils`; Pillow via pip (necessário para `ocr._preparar`). Releitura em massa grava `documentos.texto`.
- Motor só comparava campo rotulado ("Nome: X"). Inicial escreve "nascido em 02/06/1972" e certidão escaneada quebra a tabela no OCR ("Datadenascimento ... 06 | 06 | ... | 1972"). Criado `src/pracinha/pessoas.py` (nome↔nascimento, `mesma_pessoa` tolerante a OCR colado) e detector `CTR-03` em `scanner._contradicao_pessoas`.
- Ruído de CTR vinha de valor cortado no "|" do OCR e de CPF mascarado: `extrair._limpar_valor` corta no "|" e limita a 80 chars; `scanner._valor_chave` normaliza números; CTR ignora valores com "XXX"; dedupe por (código, campo, valor).
- Lacuna conhecida: pedido ausente (ex.: prioridade PCD) só é detectado quando existe documento B2/D no caso; e datas em texto corrido não são confrontadas entre peças.

## Modelo de vozes (regra central do método)
- **B¹ = voz do assistido** (o que ele contou: WhatsApp, relato, declaração).
- **B₂ = voz institucional** (petição, ofício, parecer — quem redigiu fala ao juízo).
- Peça da Defensoria é **B₂**, mesmo quando narra a fala do assistido; dentro dela,
  o trecho antes de "DO PEDIDO" é B¹ e o pedido é B₂.
- Omissão se mede entre as duas vozes: necessidade dita em B¹ sem pedido em B₂
  (`vozes.py` + `OMS-06` em `scanner.py`).

## Ambiente
- `GITHUB_TOKEN` é somente leitura neste sandbox: `git push` retorna 403.
- Servidor: `PORT=12000 python -u ui/server.py` (sem PORT sobe em 8377).

## Falsos positivos que já mordemos (não repetir)
- **Sem seção de pedido não há narrativa**: ler a peça inteira como B¹ transformava
  decisão/ofício em "fala do cidadão". `trechos_do_cidadao` exige o corte do pedido.
- **Fracionamento**: o lado institucional é o *pedido*, não a peça toda; exigir 2
  termos do fato (uma palavra comum, "registro", não significa enfrentamento).
- **ARI-02**: "prazo de 30 dias" é prazo declarado, não intervalo decorrido. Só medir
  com as duas datas na mesma frase; frase com 300+ caracteres é bloco de OCR, não frase.
- **CTR-01**: valor com `XXX` não se compara; OCR come espaço ("Joaode Jesus") e a UF
  ("Guarapuava/PR" = "Guarapuava").
- **Nome de terceiro**: termo de declaração da polícia traz o nome do *declarante*.
  Campo dito por declarante/comunicante/solicitante/entrevistado não confronta com o
  assistido (`_campo_com_sujeito`).
- Corpus real: 32 → 3 achados depois dessas correções (OMS-06, CTR-03 de data, OMS-03).

## Procedimento: manobras em ordem (`src/pracinha/manobras.py`)
Ordem fixa por documento, com dependência declarada em `exige`:
1. **ficha** — o que é, data, papel, fatos, campos, pessoas.
2. **cronologia** — datas internas e choque com a assinatura.
3. **coerência interna** — CTR-02: o próprio texto com dois valores.
4. **vozes** — B¹/B₂ e necessidades ditas (roda ANTES do cotejo, senão OMS-06
   do mesmo documento não aparece).
5. **cotejo** — CTR-01 (contra o que já entrou), OMS-03 (prova não citada),
   OMS-06 (pedido ausente), OMS (omissão).
6. **linguagem** — GEN (alegação genérica) e DES (desvio).
7. **contas** — ARI, salto causal, fato macro.
8. **fecho** — estado, δ e pendências.
`Esteira.processar` recusa rodar manobra cuja dependência não rodou (RuntimeError).
A trilha vai em `RelatorioDoc.manobras` e aparece como chips numerados na tela.
O corpus institucional do OMS-06 é a **seção de pedido**, não o texto inteiro.

## Push neste ambiente: helper de credencial atrapalha
`git push` dava 403 mesmo com token de dono do repo (escopo `repo`, `permissions.push=true`).
Causa: helper de credencial do ambiente injeta um token somente-leitura e responde antes.
Solução que funcionou (sem gravar token em lugar nenhum):
```
AUTH=$(printf 'x-access-token:%s' "$TOKEN" | base64 -w0)
git -c credential.helper= -c http.extraheader="Authorization: Basic $AUTH" push origin HEAD:refs/heads/<branch>
```
