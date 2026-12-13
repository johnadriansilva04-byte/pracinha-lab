"""Motor de auditoria documental da esteira Pracinha.

Processa UM documento por vez e devolve, na hora:

  1. resumo do documento (o que é, data, papel em A/B¹/B₂/D, o que faz);
  2. fragilidades localizadas — contradição, cronologia, omissão, alegação
     genérica e desvio — cada uma com documento, seção, linha e trecho;
  3. o que mudou no quadro do caso.

Só usa o texto enviado e o histórico do próprio caso. Não estima, não infere
fato novo e não calcula estatística: todo achado é conferível no documento.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Iterable, Optional

from .destrinchar import destrinchar
from .macro import NEGA
from .hipoteses import avaliar as avaliar_hipoteses
from .manobras import MANOBRAS, Manobra
from .prova import conferir as conferir_prova
from .vozes import (ausentes as vozes_ausentes, dividir_peca,
                    e_institucional, necessidades_em, trechos_do_cidadao)
from .pessoas import data_iso, mesma_pessoa, nome_legivel, pessoas
from .extrair import (limpar_leitura, rotulo_legivel, CONCLUSAO, CONDICAO, IMPUTACAO, PEDIDO, RETIFICACAO,
                      Trecho, contem, datas, duracoes, entidades, idades,
                      normalizar, numeros, parse_data, dispositivos, rotulos,
                      sentencas, tem_especificidade, termos_de,
                      temas as temas_texto, valores)

# Endereço e telefone identificam o balcão que preencheu o formulário, não a
# pessoa auditada: comparar CEP entre repartições só produz falso positivo.
CAMPOS_DO_ORGAO = {"cep", "endereco", "telefone", "email", "orgao expedidor"}

PADROES = {
    "CRO": "cronologia impossível",
    "CTR": "contradição de dado/registro",
    "OMS": "omissão / quebra de continuidade",
    "GEN": "alegação genérica",
    "DES": "desvio / inversão",
    "ARI": "aritmética incompatível (datas/durações)",
    "AUS": "ausente no texto (não é contradição)",
    "MAC": "não enfrenta o fato declarado",
}

SEVERIDADES = ("alta", "media", "baixa", "observacao")
_RANK = {s: i for i, s in enumerate(SEVERIDADES)}

PAPEIS = {
    "A": "A — registro primário (fato de fé pública)",
    "B1": "B¹ — tese, pedido ou prova da parte",
    "B2": "B² — manifestação institucional",
    "B3": "B³ — réplica da parte",
    "B4": "B₄ — nova manifestação institucional",
    "D": "D — decisão, despacho ou encaminhamento",
    "INDEFINIDO": "não classificado (papel não declarado)",
}

# o método emparelha as teses: B ímpar é do cidadão, B par é do Estado.
CIDADAO = {"B1", "B3", "B5"}
ESTADO = {"B2", "B4", "B6"}


# ------------------------------------------------------------------ dados

@dataclass(frozen=True)
class Local:
    """Onde exatamente o achado está — para conferência direta no documento."""
    documento: str
    secao: str = ""
    linha: Optional[int] = None
    trecho: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "trecho", limpar_leitura(self.trecho)[:180])

    def __str__(self) -> str:
        onde = self.documento
        if self.secao:
            onde += f" §{self.secao}"
        if self.linha:
            onde += f", linha {self.linha}"
        return f'{onde} — "{self.trecho}"' if self.trecho else onde

    def to_dict(self) -> dict:
        return {"documento": self.documento, "secao": self.secao,
                "linha": self.linha, "trecho": self.trecho}


@dataclass
class Registro:
    """Campo declarado no documento (nome, data, número, valor...)."""
    campo: str
    valor: str
    local: Local
    origem: str = "declarado"

    def to_dict(self) -> dict:
        return {"campo": self.campo, "valor": self.valor,
                "local": self.local.to_dict(), "origem": self.origem}


@dataclass
class Alegacao:
    """Frase com função argumentativa: pedido, fato, prova, condição, conclusão."""
    tipo: str                       # pedido | fato | prova | condicao | imputacao | conclusao
    texto: str
    local: Local
    base: tuple[str, ...] = ()
    especifico: Optional[bool] = None
    origem: str = "declarado"

    def to_dict(self) -> dict:
        return {"tipo": self.tipo, "texto": self.texto,
                "local": self.local.to_dict(), "base": list(self.base),
                "especifico": self.especifico, "origem": self.origem}


@dataclass
class Fato:
    """Elemento de A: fato verificável, com os termos que o localizam."""
    id: str
    descricao: str
    termos: tuple[str, ...]
    documento: str
    local: Optional[Local] = None
    natureza: str = "campo"          # campo | condicao

    def to_dict(self) -> dict:
        return {"id": self.id, "descricao": self.descricao,
                "termos": list(self.termos), "documento": self.documento,
                "local": self.local.to_dict() if self.local else None,
                "natureza": self.natureza}


@dataclass
class Pendencia:
    """Item que entrou no caso e ainda não foi enfrentado."""
    id: str
    tipo: str                       # pedido | prova | condicao | resposta
    texto: str
    termos: tuple[str, ...]
    documento: str
    local: Local
    desde: Optional[date] = None
    prazo_dias: Optional[int] = None
    status: str = "aberta"          # aberta | atendida
    resolvida_por: str = ""

    def to_dict(self) -> dict:
        return {"id": self.id, "tipo": self.tipo, "texto": self.texto,
                "termos": list(self.termos), "documento": self.documento,
                "local": self.local.to_dict(),
                "desde": self.desde.isoformat() if self.desde else None,
                "prazo_dias": self.prazo_dias, "status": self.status,
                "resolvida_por": self.resolvida_por}


@dataclass
class Achado:
    """Um B.O. documental: código, local, confronto e razão da fragilidade."""
    n: int
    codigo: str
    padrao: str
    severidade: str
    local: Local
    diz: str
    porque: str
    confronta: list[Local] = field(default_factory=list)
    origem: str = "extraido"
    status: str = "aberto"          # aberto | resolvido
    resolvido_por: str = ""
    metadados: dict = field(default_factory=dict)

    @property
    def id(self) -> str:
        return f"BO-{self.n:02d}"

    def to_dict(self) -> dict:
        return {"id": self.id, "codigo": self.codigo, "padrao": self.padrao,
                "severidade": self.severidade, "local": self.local.to_dict(),
                "diz": self.diz, "porque": self.porque,
                "confronta": [c.to_dict() for c in self.confronta],
                "origem": self.origem, "status": self.status,
                "resolvido_por": self.resolvido_por,
                "metadados": self.metadados}


@dataclass
class Documento:
    id: str
    tipo: str = "outro"
    papel: str = "INDEFINIDO"
    titulo: str = ""
    autor: str = ""
    data_documento: Optional[date] = None
    data_fato: Optional[date] = None
    texto: str = ""
    registros: list[Registro] = field(default_factory=list)
    alegacoes: list[Alegacao] = field(default_factory=list)
    fatos: list[Fato] = field(default_factory=list)
    retifica: list[str] = field(default_factory=list)
    referencias: list[str] = field(default_factory=list)
    prazo_dias: Optional[int] = None
    objeto: str = ""
    metadados: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict) -> "Documento":
        def _data(v):
            if isinstance(v, date):
                return v
            return parse_data(str(v)) if v else None

        def _local(x: dict | None, doc_id: str) -> Local:
            x = x or {}
            return Local(x.get("documento", doc_id), x.get("secao", ""),
                         x.get("linha"), x.get("trecho", ""))

        doc_id = str(d.get("id") or "")
        papel = str(d.get("papel") or d.get("role") or "INDEFINIDO").upper()
        papel = {"B¹": "B1", "B₂": "B2", "B³": "B3", "B₄": "B4",
                 "B-1": "B1", "B-2": "B2"}.get(papel, papel)
        if papel not in PAPEIS:
            papel = "INDEFINIDO"
        return cls(
            id=doc_id,
            tipo=str(d.get("tipo") or "outro"),
            papel=papel,
            titulo=str(d.get("titulo") or d.get("nome") or ""),
            autor=str(d.get("autor") or d.get("orgao") or ""),
            data_documento=_data(d.get("data_documento") or d.get("data")),
            data_fato=_data(d.get("data_fato")),
            texto=str(d.get("texto") or d.get("conteudo") or ""),
            registros=[Registro(str(r.get("campo", "")), str(r.get("valor", "")),
                                _local(r.get("local"), doc_id),
                                str(r.get("origem", "declarado")))
                       for r in d.get("registros", [])],
            alegacoes=[Alegacao(str(a.get("tipo", "fato")), str(a.get("texto", "")),
                                _local(a.get("local"), doc_id),
                                tuple(a.get("base", ())), a.get("especifico"),
                                str(a.get("origem", "declarado")))
                       for a in d.get("alegacoes", [])],
            fatos=[Fato(str(f.get("id", "")), str(f.get("descricao", "")),
                        tuple(f.get("termos", ())), doc_id,
                        _local(f.get("local"), doc_id) if f.get("local") else None)
                   for f in d.get("fatos", [])],
            retifica=[str(x) for x in d.get("retifica", [])],
            referencias=[str(x) for x in d.get("referencias", [])],
            prazo_dias=d.get("prazo_dias"),
            objeto=str(d.get("objeto") or ""),
            metadados=dict(d.get("metadados", {})),
        )

    def to_dict(self) -> dict:
        return {"id": self.id, "tipo": self.tipo, "papel": self.papel,
                "titulo": self.titulo, "autor": self.autor,
                "data_documento": self.data_documento.isoformat() if self.data_documento else None,
                "data_fato": self.data_fato.isoformat() if self.data_fato else None,
                "texto": self.texto,
                "registros": [r.to_dict() for r in self.registros],
                "alegacoes": [a.to_dict() for a in self.alegacoes],
                "fatos": [f.to_dict() for f in self.fatos],
                "retifica": list(self.retifica),
                "referencias": list(self.referencias),
                "prazo_dias": self.prazo_dias, "objeto": self.objeto,
                "metadados": {k: v for k, v in self.metadados.items()
                              if not k.startswith("_")}}


# ------------------------------------------------------- normalização de campo

_CAMPOS_META = {
    "data", "data documento", "data assinatura", "data de assinatura",
    "assinado em", "data protocolo", "protocolo", "protocolo nº",
    "oficio", "oficio nº", "documento", "documento nº", "doc", "doc.",
    "numero documento", "obs", "observacao", "fonte", "fls", "pagina",
    "pagina nº", "secao", "seção",
}


# quem fala *sobre* o caso não é o caso: o termo de declaração da polícia
# qualifica o declarante, e o nome dele não confronta com o do assistido
_PAPEIS_DE_TERCEIRO = (
    (r"termo\s*de\s*declaracao|declarante", "declarante"),
    (r"comunicante", "comunicante"),
    (r"solicitante", "solicitante"),
    (r"entrevistad[oa]", "entrevistado"),
)


def _campo_com_sujeito(campo: str, texto: str, linha: Optional[int]) -> str:
    linhas = (texto or "").splitlines()
    fim = linha if linha and linha <= len(linhas) else len(linhas)
    n = normalizar(" ".join(linhas[max(0, fim - 4):fim]))
    for marca, papel in _PAPEIS_DE_TERCEIRO:
        if re.search(marca, n):
            return f"{campo} ({papel})"
    return campo


def _campo_chave(campo: str) -> Optional[str]:
    """Chave genérica do rótulo: qualquer campo do documento, não só identidade.

    Rótulos de identidade do próprio papel (data do documento, protocolo, fls.)
    ficam de fora porque variam de peça para peça por natureza.
    """
    n = normalizar(campo)
    n = re.sub(r"[º°ª]", "", n)
    n = re.sub(r"\b(do|da|de|dos|das|no|na|em|n)\b", " ", n)
    n = re.sub(r"\s+", " ", n).strip(" .:-")
    if not n or n in _CAMPOS_META:
        return None
    if n.startswith(("fls", "pagina", "pag ")):
        return None
    return n


def _valor_chave(valor: str) -> str:
    d = parse_data(valor)
    if d:
        return f"data:{d.isoformat()}"
    # "Guarapuava/PR" e "Guarapuava" são o mesmo lugar; a UF não muda o dado
    valor = re.sub(r"\s*[/-]\s*[A-Za-z]{2}\s*$", "", valor.strip())
    # OCR perde espaço entre palavras ("Joaode Jesus") e máscara de CPF/CEP
    # não muda o dado: comparar sem espaço nem pontuação
    return re.sub(r"[^0-9a-z]", "", normalizar(valor))


def _contem_valor(texto_norm: str, valor: str) -> bool:
    if valor and normalizar(valor) in texto_norm:
        return True
    d = parse_data(valor)
    if d:
        return any(d.strftime(f) in texto_norm for f in ("%d/%m/%Y", "%d/%m/%y",
                                                         "%Y-%m-%d"))
    return False


TIPOS_REGISTRO = ("certidao", "registro", "ata", "laudo", "boletim",
                  "relatorio", "estudo", "diploma", "escritura", "carta",
                  "censo", "anuari", "mapa", "fotografia", "documento",
                  "manuscrito", "inventario", "artigo")
TIPOS_MANIFESTACAO = ("oficio", "manifestacao", "parecer", "portaria",
                      "comunicado", "nota tecnica", "resposta", "informacao")


def inferir_papel(tipo: str, titulo: str, autor: str, texto: str) -> Optional[str]:
    """Palpite conservador de papel (A/B1/B2/D), só quando o texto dá sinal."""
    tipo_n = normalizar(tipo)
    titulo_n = normalizar(titulo)
    autor_n = normalizar(autor)
    n_dec = sum(1 for tr in sentencas(texto) if contem(tr.texto, CONCLUSAO))
    n_ped = sum(1 for tr in sentencas(texto) if contem(tr.texto, PEDIDO))
    institucional = any(m in autor_n for m in (
        "ministerio", "secretaria", "departamento", "instituto", "tribunal",
        "vara", "juizo", "prefeitura", "governo", "universidade", "comissao",
        "conselho", "defensoria", "procuradoria")) or e_institucional(texto)

    if n_dec and any(m in tipo_n or m in titulo_n for m in
                     ("decis", "despacho", "sentenca", "acordao", "julgado")):
        return "D"
    if any(m in tipo_n for m in TIPOS_MANIFESTACAO):
        return "B2"
    if n_ped and not institucional and not any(m in tipo_n for m in TIPOS_REGISTRO):
        return "B1"
    if any(m in tipo_n for m in TIPOS_REGISTRO):
        return "A"
    if texto and (datas(texto) or numeros(texto) or entidades(texto, 1)):
        return "A"
    return None


# ------------------------------------------------------------------- esteira

class Esteira:
    """Estado acumulado de um caso — um documento por vez, append-only."""

    def __init__(self, caso_id: str, tese: str = ""):
        self.caso_id = caso_id
        self.tese = tese
        self.docs: list[Documento] = []
        self.fatos: dict[str, Fato] = {}
        self.pendencias: list[Pendencia] = []
        self.achados: list[Achado] = []
        self.a_conferir: list[Achado] = []
        self.retificacoes: list[dict] = []
        self._idx: dict[str, list[tuple[Documento, str, Local]]] = {}
        self._pares: set[tuple] = set()
        self._n = 0
        self._corpus_institucional = ""
        self.fatos_macro: list[dict] = []
        self.voz_cidadao: dict[str, dict] = {}
        self._pedidos_b2 = ""
        self._b2_principal: Optional[str] = None
        self._b2_titulo = ""
        self._oms06: dict[str, Achado] = {}
        self.aprovado: bool = False
        self.nota: str = ""
        self.revisoes: int = 0

    # -- entrada ---------------------------------------------------------
    def processar(self, doc: Documento) -> "RelatorioDoc":
        doc = self._preparar(doc)
        self._atual = doc
        if any(d.id == doc.id for d in self.docs):
            raise ValueError(f"documento já processado: {doc.id}")

        voz = "cidadao" if doc.papel in CIDADAO else "relator"
        dz = destrinchar(doc.texto, voz=voz)
        achados: list[Achado] = []
        recusados_todos: list[Achado] = []
        feitas: list[str] = []
        trilha: list[dict] = []
        for manobra in MANOBRAS:
            faltando = [e for e in manobra.exige if e not in feitas]
            if faltando:
                raise RuntimeError(f"manobra {manobra.codigo} exige {faltando}")
            novos, recusados = self._peneirar(self._manobrar(manobra.codigo, doc, dz))
            achados.extend(novos)
            recusados_todos.extend(recusados)
            feitas.append(manobra.codigo)
            trilha.append({"codigo": manobra.codigo, "titulo": manobra.titulo,
                           "pergunta": manobra.pergunta,
                           "entrega": manobra.entrega,
                           "achados": [a.codigo for a in novos],
                           "recusados": [{"codigo": a.codigo,
                                          "motivo": a.metadados.get("motivo_prova", "")}
                                         for a in recusados]})

        for a in achados:
            self._n += 1
            a.n = self._n
        self.achados.extend(achados)
        self._resolver(doc)
        self._atualizar(doc)

        rel = RelatorioDoc(
            documento=doc,
            resumo=self._resumo(doc),
            formula=self._formula(doc, dz),
            achados=achados,
            ausentes=self._ausentes(doc),
            estado=self.estado(),
            mudancas=self._mudancas(doc, achados),
            destrinchamento=dz,
            b1_sugerido=self._b1_sugerido(doc, achados, dz),
            d_paralelo=self._d_paralelo(achados, dz),
            manobras=trilha,
            a_conferir=[{"codigo": a.codigo, "diz": a.diz,
                         "motivo": a.metadados.get("motivo_prova", "")}
                        for a in recusados_todos],
        )
        self.docs.append(doc)
        return rel

    def _peneirar(self, achados: list[Achado]) -> tuple[list[Achado], list[Achado]]:
        """Portão de prova: o que não se confere no texto não é afirmado."""
        provados: list[Achado] = []
        recusados: list[Achado] = []
        for a in achados:
            ok, motivo = conferir_prova(a, self)
            a.metadados["prova"] = "conferida" if ok else "recusada"
            if ok:
                provados.append(a)
            else:
                a.metadados["motivo_prova"] = motivo
                self.a_conferir.append(a)
                recusados.append(a)
        return provados, recusados

    def _manobrar(self, codigo: str, doc: Documento, dz: dict) -> list[Achado]:
        """Executa uma manobra. A ordem e as dependências estão em `manobras.py`."""
        if codigo == "ficha":
            return []
        if codigo == "cronologia":
            return self._cronologia(doc)
        if codigo == "coerencia":
            return self._contradicao_interna(doc)
        if codigo == "vozes":
            self._colher_voz(doc)
            return []
        if codigo == "cotejo":
            return (self._contradicao_externa(doc)
                    + self._pedido_ausente(doc)
                    + self._omissao(doc))
        if codigo == "linguagem":
            return self._generico(doc) + self._desvio(doc)
        if codigo == "contas":
            return (self._aritmetica(doc)
                    + self._salto_causal(doc, dz)
                    + self._fato_macro(doc))
        if codigo == "fecho":
            return []
        raise ValueError(f"manobra desconhecida: {codigo}")

    _REPLICA = {
        "CRO": lambda a: ("O documento narra fato posterior à própria assinatura ou "
                          f"protocolo ({a.diz}); logo, não pode ser lido como registro "
                          "do que ocorreu — a cronologia declarada invalida a narrativa."),
        "CTR": lambda a: ("O mesmo dado aparece com valores incompatíveis "
                          f"({a.diz}); sem retificação formal, o registro não prova "
                          "o fato que afirma."),
        "OMS": lambda a: (f"O ponto não foi enfrentado ({a.diz}); a decisão que o "
                          "ignora decide sem contraditório sobre ele."),
        "GEN": lambda a: (f"A imputação \"{a.diz}\" não descreve ato, data nem "
                          "prova; etiqueta não substitui fato."),
        "DES": lambda a: (f"A resposta desloca o objeto ({a.diz}); o pedido central "
                          "segue sem enfrentamento."),
        "ARI": lambda a: f"A conta não fecha ({a.diz}); {a.porque}",
    }

    _D_METODO = {
        "CRO": "refazer a narrativa a partir do fato: o documento não pode "
               "registrar o que ainda não ocorreu.",
        "CTR": "suspender o uso do dado até retificação formal.",
        "OMS": "decidir sobre o ponto omitido antes de concluir.",
        "GEN": "substituir a etiqueta por fato, data, conduta e prova.",
        "DES": "decidir sobre o pedido central, não sobre outro.",
        "ARI": "corrigir a conta antes de decidir.",
    }

    def _d_paralelo(self, achados: list[Achado], dz: dict) -> dict:
        """O que o documento diz que é × o que o método diz que deveria ser."""
        real = [i["texto"] for i in dz.get("D", [])]
        metodo: list[str] = []
        for a in achados:
            t = self._D_METODO.get(a.padrao)
            if t and t not in metodo:
                metodo.append(t)
        acordo = not achados
        if acordo and not real:
            metodo = ["o documento não declara resultado; A está no texto e "
                      "não há divergência a apontar."]
            return {"real": real, "metodo": metodo, "acordo": True,
                    "divergencia": False, "sem_resultado": True}
        if acordo:
            principal = (dz.get("resumo") or {}).get("principal")
            metodo = ([principal] if principal else
                      ["o resultado declarado é o que A sustenta."])
        return {"real": real, "metodo": metodo, "acordo": acordo,
                "divergencia": not acordo, "sem_resultado": not real}

    def _b1_sugerido(self, doc: Documento, achados: list[Achado],
                     dz: dict) -> list[dict]:
        """Rascunha a réplica do cidadão a partir do que a auditoria encontrou."""
        out: list[dict] = []
        for a in achados:
            if a.severidade not in ("alta", "media"):
                continue
            modelo = self._REPLICA.get(a.padrao)
            if not modelo:
                continue
            out.append({"texto": modelo(a), "de": a.id, "codigo": a.codigo,
                        "local": a.local.to_dict()})
        ja = {(i["local"].get("linha"), normalizar(i["local"].get("trecho", ""))[:40])
              for i in out}
        for i in dz.get("B2", []):
            if not i.get("causal"):
                continue
            if (i.get("linha"), normalizar(i["texto"])[:40]) in ja:
                continue
            out.append({
                "texto": (f"A peça afirma causalidade (\"{i['texto'][:140]}\") sem "
                          "documento que a comprove: a causa é tese, não fato."),
                "de": "destrinchamento", "codigo": "B1-CAU",
                "local": {"documento": doc.id, "secao": i.get("secao", ""),
                          "linha": i.get("linha"), "trecho": i["texto"][:160]}})
        return out[:8]

    # -- preparação do documento ----------------------------------------
    def _preparar(self, doc: Documento) -> Documento:
        if not doc.id:
            doc.id = f"doc_{len(self.docs) + 1:02d}"
        if doc.papel not in PAPEIS:
            doc.papel = "INDEFINIDO"
        if doc.papel == "INDEFINIDO" and doc.texto:
            inferido = self._inferir_papel(doc)
            if inferido:
                doc.papel = inferido
                doc.metadados["papel_inferido"] = True
        texto = doc.texto or ""
        doc.metadados["_norm"] = normalizar(
            " ".join([texto, doc.titulo, doc.autor, doc.objeto]))

        if doc.data_documento is None:
            doc.data_documento = self._inferir_data_documento(doc)

        if texto:
            extraidos = [Registro(_campo_com_sujeito(c, texto, tr.linha), v,
                                  Local(doc.id, tr.secao, tr.linha, tr.texto),
                                  "extraido")
                         for c, v, tr in rotulos(texto)]
            chaves = {(normalizar(r.campo), _valor_chave(r.valor)) for r in doc.registros}
            for r in extraidos:
                k = (normalizar(r.campo), _valor_chave(r.valor))
                if k not in chaves:
                    chaves.add(k)
                    doc.registros.append(r)
            if not doc.alegacoes:
                doc.alegacoes = self._extrair_alegacoes(doc)
            refs = {d.id for d in self.docs if d.id in texto}
            doc.referencias = sorted(set(doc.referencias) | refs)
        return doc

    def _inferir_data_documento(self, doc: Documento) -> Optional[date]:
        for r in doc.registros:
            if normalizar(r.campo) in ("data", "data do documento", "assinado em",
                                       "data da assinatura", "data do protocolo"):
                d = parse_data(r.valor)
                if d:
                    doc.metadados["data_inferida"] = True
                    return d
        linhas = [l.strip() for l in doc.texto.splitlines() if l.strip()]
        for linha in reversed(linhas[-4:]):
            if re.search(r"^\S.*,\s*\d{1,2}\s*(?:/|de)\s*", linha, re.I):
                for d, _ in datas(linha):
                    doc.metadados["data_inferida"] = True
                    return d
        return None

    def _extrair_alegacoes(self, doc: Documento) -> list[Alegacao]:
        saida = []
        for tr in sentencas(doc.texto):
            if contem(tr.texto, CONCLUSAO):
                tipo = "conclusao"
            elif contem(tr.texto, IMPUTACAO):
                tipo = "imputacao"
            elif contem(tr.texto, PEDIDO):
                tipo = "pedido"
            elif contem(tr.texto, CONDICAO):
                tipo = "condicao"
            elif any(m in normalizar(tr.texto) for m in RETIFICACAO):
                tipo = "fato"
            elif contem(tr.texto, ("junto", "juntada", "apresento", "apresenta",
                                   "instrui", "comprovante", "certidao", "laudo")):
                tipo = "prova"
            elif contem(tr.texto, ("alega", "sustenta", "afirma", "informa", "relata")):
                tipo = "fato"
            else:
                continue
            saida.append(Alegacao(tipo, tr.texto,
                                  Local(doc.id, tr.secao, tr.linha, tr.texto),
                                  origem="extraido"))
        return saida

    # -- detectores -------------------------------------------------------
    def _cronologia(self, doc: Documento) -> list[Achado]:
        out: list[Achado] = []
        if doc.data_fato and doc.data_documento and doc.data_fato > doc.data_documento:
            ancora = next((r.local for r in doc.registros
                           if _campo_chave(r.campo) == "data_fato"), None)
            if ancora is None:
                marca = doc.data_fato.strftime("%d/%m/%Y")
                citacao = next((tr for tr in sentencas(doc.texto)
                                if marca in tr.texto), None)
                ancora = (Local(doc.id, citacao.secao, citacao.linha, citacao.texto)
                          if citacao else
                          Local(doc.id, "", None, f"data do fato declarada: {marca}"))
            out.append(Achado(
                0, "CRO-01", "CRO", "alta", ancora,
                f"fato datado de {doc.data_fato:%d/%m/%Y} em documento de "
                f"{doc.data_documento:%d/%m/%Y}",
                "o documento registra como ocorrido um fato posterior à própria data; "
                "a peça não poderia narrar evento que ainda não aconteceu.",
                origem="declarado",
                metadados={"campo": "data_fato", "prova_tipo": "declarado"}))

        for r in doc.registros:
            chave = _campo_chave(r.campo) or ""
            if not any(t in chave for t in ("nascimento", "obito", "casamento",
                                            "data fato")):
                continue
            d = parse_data(r.valor)
            if d and doc.data_documento and d > doc.data_documento:
                out.append(Achado(
                    0, "CRO-04", "CRO", "alta",
                    Local(doc.id, r.local.secao, r.local.linha, r.local.trecho),
                    f"{r.campo} = {r.valor}",
                    f"a data registrada é posterior à data do próprio documento "
                    f"({doc.data_documento:%d/%m/%Y}).",
                    metadados={"campo": chave}))

        for ref_id in doc.referencias:
            ref = next((d for d in self.docs if d.id == ref_id), None)
            if ref is None or not (doc.data_documento and ref.data_documento):
                continue
            if ref.data_documento > doc.data_documento:
                codigo = "CRO-03" if doc.papel == "D" else "CRO-02"
                citacao = next((tr for tr in sentencas(doc.texto) if ref.id in tr.texto),
                               None)
                local = (Local(doc.id, citacao.secao, citacao.linha, citacao.texto)
                         if citacao else self._ancora(doc))
                out.append(Achado(
                    0, codigo, "CRO", "alta", local,
                    f"cita {ref.id} ({ref.data_documento:%d/%m/%Y})",
                    f"o documento é de {doc.data_documento:%d/%m/%Y} e só poderia "
                    f"referir peça anterior; a peça citada é posterior.",
                    confronta=[Local(ref.id, "", None, ref.titulo or ref.tipo)],
                    metadados={"ref": ref.id, "prova_tipo": "declarado"}))

        for secao in self._secoes_de(doc, ("cronolog", "histor", "linha do tempo")):
            ds = [(d, tr) for d, tr in datas(doc.texto) if tr.secao == secao]
            for (d1, t1), (d2, t2) in zip(ds, ds[1:]):
                if d2 < d1:
                    out.append(Achado(
                        0, "CRO-05", "CRO", "baixa",
                        Local(doc.id, t2.secao, t2.linha, t2.texto),
                        f"data {d2:%d/%m/%Y} após {d1:%d/%m/%Y} no mesmo histórico",
                        "a linha do tempo interna recua: o evento seguinte está "
                        "datado antes do anterior, sem explicação no texto.",
                        confronta=[Local(doc.id, t1.secao, t1.linha, t1.texto)]))
        return out

    def _secoes_de(self, doc: Documento, termos: Iterable[str]) -> set[str]:
        return {tr.secao for tr in sentencas(doc.texto)
                if tr.secao and any(t in normalizar(tr.secao) for t in termos)}

    def _contradicao(self, doc: Documento) -> list[Achado]:
        return self._contradicao_interna(doc) + self._contradicao_externa(doc)

    def _contradicao_interna(self, doc: Documento) -> list[Achado]:
        """Manobra coerência: o próprio documento diz duas coisas do mesmo campo."""
        out: list[Achado] = []
        vistos: set[tuple] = set()

        # dentro do próprio documento
        por_campo: dict[str, list[tuple[str, Local]]] = {}
        for r in doc.registros:
            chave = _campo_chave(r.campo)
            if chave and chave not in CAMPOS_DO_ORGAO:
                por_campo.setdefault(chave, []).append((r.valor, r.local))
        for chave, itens in por_campo.items():
            distintos = {}
            for valor, local in itens:
                if "XXX" in valor.upper():
                    continue
                distintos.setdefault(_valor_chave(valor), (valor, local))
            if len(distintos) > 1:
                vals = list(distintos.values())
                if ("CTR-02", chave, _valor_chave(vals[1][0])) in vistos:
                    continue
                vistos.add(("CTR-02", chave, _valor_chave(vals[1][0])))
                out.append(Achado(
                    0, "CTR-02", "CTR", "alta",
                    vals[1][1], f"{rotulo_legivel(chave)}: {limpar_leitura(vals[1][0])}",
                    "o mesmo campo aparece com valores diferentes no próprio "
                    "documento, sem retificação.",
                    confronta=[vals[0][1]],
                    metadados={"campo": chave, "valor": vals[1][0],
                               "anterior": vals[0][0]}))
        return out

    def _contradicao_externa(self, doc: Documento) -> list[Achado]:
        """Manobra cotejo: o dado deste documento contra o que já entrou."""
        out: list[Achado] = []
        vistos: set[tuple] = set()

        for r in doc.registros:
            chave = _campo_chave(r.campo)
            if not chave or chave in CAMPOS_DO_ORGAO:
                continue
            for outro, valor_ant, local_ant in self._idx.get(chave, []):
                if outro.id == doc.id:
                    continue
                if _valor_chave(valor_ant) == _valor_chave(r.valor):
                    continue
                par = (chave, outro.id, doc.id, _valor_chave(valor_ant),
                       _valor_chave(r.valor))
                if par in self._pares:
                    continue
                if "XXX" in valor_ant.upper() or "XXX" in r.valor.upper():
                    continue
                if self._retificado(doc, chave, valor_ant):
                    continue
                self._pares.add(par)
                if (codigo_par := ("CTR-01", chave, _valor_chave(r.valor))) in vistos:
                    continue
                vistos.add(codigo_par)
                sim = difflib.SequenceMatcher(
                    None, normalizar(valor_ant), normalizar(r.valor)).ratio()
                numerico = bool(re.search(r"\d", r.valor)) or parse_data(r.valor) is not None
                temporal = bool(outro.data_documento and doc.data_documento
                                and outro.data_documento.year != doc.data_documento.year)
                indicador = any(t in chave for t in (
                    "taxa", "indice", "preco", "pib", "inflacao", "salario",
                    "cambio", "juros", "producao", "estoque", "populacao",
                    "desemprego", "renda", "deficit", "superavit"))
                if numerico and indicador and temporal:
                    grave, motivo = "baixa", ("indicador registrado em períodos distintos; "
                                              "a diferença pode ser variação temporal, não erro.")
                elif "nome" in chave and sim >= 0.85:
                    grave, motivo = "baixa", "divergência de grafia entre peças, sem retificação."
                elif numerico:
                    grave, motivo = "alta", ("mesmo dado numérico/data com valores "
                                             "distintos e sem retificação formal.")
                else:
                    grave, motivo = "media", ("mesmo campo com valores distintos e sem "
                                              "retificação; confirmar se é o mesmo sujeito.")
                out.append(Achado(
                    0, "CTR-01", "CTR", grave,
                    r.local, f"{rotulo_legivel(r.campo)}: {limpar_leitura(r.valor)}",
                    motivo, confronta=[local_ant],
                    metadados={"campo": chave, "valor": r.valor,
                               "anterior": valor_ant}))

        out.extend(self._contradicao_pessoas(doc))
        return out

    def _contradicao_pessoas(self, doc: Documento) -> list[Achado]:
        """Mesmo nome, dois nascimentos: o dado que não fecha entre as peças."""
        out: list[Achado] = []
        atuais = pessoas(doc.texto)
        if not atuais:
            return out
        for anterior in self.docs:
            if anterior.id == doc.id:
                continue
            for pa in pessoas(anterior.texto):
                for pb in atuais:
                    if not mesma_pessoa(pa["nome"], pb["nome"]):
                        continue
                    if data_iso(pa["nascimento"]) == data_iso(pb["nascimento"]):
                        continue
                    par = ("nasc", pa["nascimento"], pb["nascimento"],
                           anterior.id, doc.id)
                    if par in self._pares:
                        continue
                    self._pares.add(par)
                    nome = nome_legivel(pa["nome"], pb["nome"])
                    out.append(Achado(
                        0, "CTR-03", "CTR", "alta",
                        Local(doc.id, "", pb["linha"], pb["trecho"]),
                        f"Data de nascimento: {pb['nascimento']} — {nome}",
                        f"o mesmo nome consta em {anterior.id} com nascimento em "
                        f"{pa['nascimento']}. Duas datas para a mesma pessoa, sem "
                        "retificação formal nos autos.",
                        confronta=[Local(anterior.id, "", pa["linha"], pa["trecho"])],
                        metadados={"campo": "nascimento", "valor": pb["nascimento"],
                                   "anterior": pa["nascimento"],
                                   "nome": nome}))
        return out

    def _colher_voz(self, doc: Documento) -> None:
        """Guarda o que o assistido declarou e o que a peça reproduziu dele."""
        if doc.papel in CIDADAO:
            trechos = [{"texto": doc.texto, "linha": None, "origem": "assistido"}]
        elif doc.papel == "A":
            trechos = [{"texto": doc.texto, "linha": None, "origem": "registro"}]
        else:
            trechos = [{**t, "origem": "peca"} for t in trechos_do_cidadao(doc.texto)]
            trechos.append({"texto": doc.texto, "linha": None, "origem": "peca"})
        forca = {"peca": 0, "registro": 1, "assistido": 2}
        for tr in trechos:
            for n in necessidades_em(tr["texto"]):
                atual = self.voz_cidadao.get(n["id"])
                if atual and forca.get(atual["origem"], 0) >= forca[tr["origem"]]:
                    continue
                self.voz_cidadao[n["id"]] = {
                    "documento": doc.id, "linha": n["linha"] or tr["linha"],
                    "origem": tr["origem"],
                    "necessidades": [n]}

    def _pedido_ausente(self, doc: Documento) -> list[Achado]:
        """O assistido disse o que precisava e a peça não pediu isso ao juízo."""
        out: list[Achado] = []
        if doc.papel in ("B2", "D"):
            # o que a instituição pede é a seção de pedido; o relato que ela
            # reproduz não é pedido e não pode "cobrir" a omissão
            _, pedido = dividir_peca(doc.texto)
            self._pedidos_b2 += " " + normalizar(pedido or doc.texto)
            if not self._b2_principal:
                self._b2_principal = doc.id
                self._b2_titulo = doc.titulo or doc.tipo
        if not self._pedidos_b2 or not self.voz_cidadao:
            return out
        relatos = list(self.voz_cidadao.values())
        for a in vozes_ausentes(relatos, self._pedidos_b2):
            alta = a.get("origem") == "assistido"
            anterior = self._oms06.get(a["id"])
            if anterior is not None:
                # o próprio assistido confirmou a necessidade: o indício sobe
                if alta and anterior.severidade != "alta":
                    anterior.severidade = "alta"
                    anterior.local = Local(a["documento"], "", a.get("linha"),
                                           a.get("relato") or "")
                    anterior.porque = (
                        f'o próprio assistido registra "'
                        f'{limpar_leitura(a.get("relato") or "")[:120]}"; a peça '
                        f"{self._b2_principal} ({self._b2_titulo}) não contém "
                        f"pedido de {a['rotulo']}.")
                continue
            self._oms06[a["id"]] = None  # reserva antes de montar o achado
            out.append(Achado(
                0, "OMS-06", "OMS", "alta" if alta else "media",
                Local(a["documento"], "", a.get("linha"), a.get("relato") or ""),
                f"{a['rotulo']}: dito pelo assistido e não pedido na peça",
                f'o relato registra "{limpar_leitura(a.get("relato") or "")[:120]}"; '
                f"a peça {self._b2_principal} ({self._b2_titulo}) não contém pedido "
                f"de {a['rotulo']} — a necessidade entrou nos autos e não foi "
                "levada ao juízo.",
                confronta=[Local(self._b2_principal or "", "", None,
                                 self._b2_titulo)],
                metadados={"necessidade": a["id"], "origem": a.get("origem")}))
            self._oms06[a["id"]] = out[-1]
        return out

    def _omissao(self, doc: Documento) -> list[Achado]:
        out: list[Achado] = []
        if doc.papel not in ("B2", "D"):
            return out

        codigos = {"pedido": "OMS-02", "prova": "OMS-03",
                   "condicao": "OMS-04", "resposta": "OMS-05"}
        for p in self.pendencias:
            if p.status != "aberta" or p.documento == doc.id:
                continue
            # duas peças ao juízo não precisam repetir o mesmo pedido: omissão
            # só se mede contra registro (A) ou contra a voz do assistido (B¹)
            origem = next((d for d in self.docs if d.id == p.documento), None)
            if p.tipo == "resposta":
                if not (p.desde and doc.data_documento and p.prazo_dias):
                    continue
                atraso = (doc.data_documento - p.desde).days
                if atraso > p.prazo_dias:
                    out.append(Achado(
                        0, "OMS-05", "OMS", "alta",
                        Local(doc.id, "", None, doc.titulo or doc.tipo),
                        f"resposta em {doc.data_documento:%d/%m/%Y}, "
                        f"{atraso} dias após {p.documento}",
                        f"o prazo declarado era de {p.prazo_dias} dias; a "
                        "manifestação saiu fora do prazo.",
                        confronta=[p.local]))
                continue
            if self._menciona(doc, p.termos):
                continue
            # relato do assistido não vira omissão genérica: quem mede a
            # distância entre a voz dele e a peça é o OMS-06
            if origem is not None and origem.papel in CIDADAO:
                continue
            if doc.papel == "B2" and origem is not None and origem.papel == "B2":
                continue
            rotulo = {"pedido": "pedido", "prova": "prova",
                      "condicao": "condição"}.get(p.tipo, p.tipo)
            out.append(Achado(
                0, codigos[p.tipo], "OMS",
                "alta" if doc.papel == "D" else "media", self._ancora(doc),
                f"{rotulo} de {p.documento} não aparece nesta peça",
                f'a peça anterior registrou: "{p.texto[:160]}" — e este documento '
                "não enfrenta o ponto, sem dizer por que o deixa de fora.",
                confronta=[p.local],
                metadados={"pendencia": p.id, "prova_tipo": "ausencia",
                           "termos_do_fato": p.termos}))
        return out

    def _salto_causal(self, doc: Documento, dz: dict) -> list[Achado]:
        """Conclusão causal apresentada como fato, sem documento que a sustente."""
        out: list[Achado] = []
        vistos = {(a.local.linha, normalizar(a.local.trecho)[:50])
                  for a in self.achados}
        for i in dz.get("B2", []) + dz.get("B1", []):
            if not i.get("causal") or i.get("documentado"):
                continue
            chave = (i.get("linha"), normalizar(i["texto"])[:50])
            if chave in vistos:
                continue
            vistos.add(chave)
            out.append(Achado(
                0, "GEN-03", "GEN", "media",
                Local(doc.id, i.get("secao", ""), i.get("linha"), i["texto"]),
                i["texto"],
                "conclusão causal apresentada como fato, sem documento citado "
                "que a comprove.", metadados={"tipo": "causal"}))
        return out

    _STOP_MACRO = {"sobre", "entre", "desde", "contra", "depois", "antes",
                   "pelos", "pelas", "como", "onde", "ainda", "mesmo", "todos",
                   "todas", "outros", "outras", "federal", "estadual", "brasil"}

    _NORMA = {"lei", "decreto", "decreto-lei", "decretolei", "portaria",
              "resolucao", "constituicao", "tratado", "regimento", "alvara",
              "instrucao", "medida-provisoria"}

    _NEGA = NEGA

    def _fato_macro(self, doc: Documento) -> list[Achado]:
        """Confere o documento contra o fato declarado no topo do caso.

        Duas falhas distintas, ambas comprováveis no texto:
        MAC-01 — o documento silencia sobre o fato;
        MAC-02 — o documento cita o fato e afasta a obrigação que ele impõe.
        """
        if not self.fatos_macro:
            return []
        texto = normalizar(doc.texto)
        frases = [(normalizar(t.texto), t) for t in sentencas(doc.texto)]
        out: list[Achado] = []
        for fato in self.fatos_macro:
            titulo = str(fato.get("titulo") or "").strip()
            termos = {t.strip(".") for t in re.findall(r"[a-z0-9.]{4,}", normalizar(titulo))}
            termos = {t for t in termos if t and t not in self._STOP_MACRO}
            if not termos:
                continue
            presentes = sum(1 for t in termos if t in texto)
            razao = presentes / len(termos)
            norma = normalizar(str(fato.get("tipo") or "")) in self._NORMA
            gravidade = "alta" if norma else "media"
            base = {"fato_id": fato.get("id", ""),
                    "fato_titulo": titulo,
                    "fonte": fato.get("fonte", ""),
                    "termos_presentes": presentes,
                    "termos": len(termos),
                    "norma": norma}

            afastou = None
            if razao >= 0.25:
                for norm_frase, tr in frases:
                    if (any(t in norm_frase for t in termos)
                            and self._NEGA.search(norm_frase)):
                        afastou = tr
                        break

            if afastou is not None:
                out.append(Achado(
                    0, "MAC-02", "MAC", "alta",
                    Local(doc.id, afastou.secao, afastou.linha, afastou.texto),
                    afastou.texto,
                    "o documento cita o fato declarado e afasta a obrigação que ele "
                    "impõe: o registro diverge do parâmetro que deveria observar.",
                    metadados=dict(base, divergencia=True)))
            elif razao < 0.4:
                out.append(Achado(
                    0, "MAC-01", "MAC", gravidade,
                    Local(doc.id, "", 1, titulo), titulo,
                    "o fato declarado no topo do caso não é enfrentado pelo "
                    "documento: ele silencia sobre o registro que deveria conter.",
                    metadados=dict(base, divergencia=False, prova_tipo="ausencia",
                                   termos_do_fato=termos)))
        return out

    def _generico(self, doc: Documento) -> list[Achado]:
        """Alegação genérica é vício da tese institucional: A e B¹ descrevem,
        o Estado decide. Só B₂/B₄ e D podem incorrer nele."""
        out: list[Achado] = []
        if doc.papel not in ESTADO and doc.papel != "D":
            return out
        FECHO = ("pede deferimento", "termos em que pede", "nestes termos",
                 "espera deferimento", "requer o deferimento",
                 "aguarda deferimento")
        for a in doc.alegacoes:
            if a.tipo not in ("conclusao", "imputacao"):
                continue
            if any(f in normalizar(a.texto) for f in FECHO):
                continue
            if a.especifico is True:
                continue
            if a.especifico is None and tem_especificidade(a.texto):
                continue
            grave = {"D": "alta"}.get(doc.papel, "media")
            out.append(Achado(
                0, "GEN-01" if a.tipo == "conclusao" else "GEN-02", "GEN",
                grave, a.local, a.texto,
                "conclusão/imputação sem fato, data, prova ou fundamento "
                "identificável no próprio trecho.",
                metadados={"tipo": a.tipo}))
        return out

    def _desvio(self, doc: Documento) -> list[Achado]:
        out: list[Achado] = []

        if doc.papel == "D" and doc.objeto:
            for outro in self.docs:
                if outro.papel != "B1" or not outro.objeto:
                    continue
                a, b = normalizar(outro.objeto), normalizar(doc.objeto)
                if a and b and a not in b and b not in a:
                    out.append(Achado(
                        0, "DES-01", "DES", "alta",
                        Local(doc.id, "", None, doc.objeto),
                        f"decide sobre «{doc.objeto}»",
                        f"o pedido era «{outro.objeto}»; a decisão muda o objeto "
                        "sem declarar que o pedido anterior ficou prejudicado.",
                        confronta=[Local(outro.id, "", None, outro.objeto)],
                        metadados={"prova_tipo": "declarado"}))
                    break

        for tr in sentencas(doc.texto):
            n = normalizar(tr.texto)
            if any(m in n for m in ("cabe ao requerente", "deve o requerente",
                                    "requerente devera", "onus da prova",
                                    "incumbe ao requerente")):
                termos = set(termos_de(tr.texto))
                if termos and any(t in self._corpus_institucional for t in termos):
                    out.append(Achado(
                        0, "DES-02", "DES", "media",
                        Local(doc.id, tr.secao, tr.linha, tr.texto),
                        tr.texto,
                        "atribui ao cidadão o ônus de comprovar ponto que já "
                        "constava de peça institucional anterior.",
                        origem="extraido"))
                continue

            m = re.search(r"\b(?:o|a)\s+(?:requerente|cidad[ãa]o|autor|autora|"
                          r"parte|reclamante)\s+(?:afirma|alega|alegou|sustenta|"
                          r"sustentou|informa|relata)\s+(?:que\s+)?(.{20,240})",
                          tr.texto, re.I)
            if m:
                citado = normalizar(m.group(1))
                for outro in self.docs:
                    if outro.papel not in ("B2", "D"):
                        continue
                    for tr2 in sentencas(outro.texto):
                        if difflib.SequenceMatcher(
                                None, citado, normalizar(tr2.texto)).ratio() >= 0.7:
                            out.append(Achado(
                                0, "DES-03", "DES", "alta",
                                Local(doc.id, tr.secao, tr.linha, tr.texto),
                                tr.texto,
                                "atribui ao cidadão formulação que consta de peça "
                                "institucional anterior — inversão de autoria.",
                                confronta=[Local(outro.id, tr2.secao, tr2.linha,
                                                 tr2.texto)]))
                            break
                    else:
                        continue
                    break
        return out

    def _aritmetica(self, doc: Documento) -> list[Achado]:
        """Subtração de datas: idade x nascimento e duração declarada x intervalo."""
        out: list[Achado] = []
        ds = datas(doc.texto)

        nasc = next((r for r in doc.registros
                     if "nascimento" in (_campo_chave(r.campo) or "")), None)
        nasc_d = parse_data(nasc.valor) if nasc else None
        if nasc_d:
            ref = doc.data_documento or (max((d for d, _ in ds), default=None))
            candidatos = [(n, Local(doc.id, tr.secao, tr.linha, tr.texto))
                          for n, tr in idades(doc.texto)]
            for r in doc.registros:
                if (_campo_chave(r.campo) or "") == "idade":
                    m = re.search(r"\d{1,3}", r.valor)
                    if m:
                        candidatos.append((int(m.group()), r.local))
            if ref:
                calc = (ref.year - nasc_d.year
                        - ((ref.month, ref.day) < (nasc_d.month, nasc_d.day)))
                for anos, local in candidatos:
                    if abs(calc - anos) > 1:
                        out.append(Achado(
                            0, "ARI-01", "ARI", "alta", local,
                            f"idade declarada: {anos} anos",
                            f"pela data de nascimento ({nasc_d:%d/%m/%Y}) e a data de "
                            f"referência ({ref:%d/%m/%Y}) a idade seria {calc} anos.",
                            confronta=[nasc.local],
                            metadados={"idade_declarada": anos,
                                       "idade_calculada": calc}))

        por_secao: dict[str, list] = {}
        for d, tr in ds:
            por_secao.setdefault(tr.secao, []).append((d, tr))
        for qtd, tr in duracoes(doc.texto):
            if not re.search(r"\bprazo\b|\bem at[eé]\b|\bno prazo\b|"
                             r"\bdura[cç][aã]o\b|\bdepois\b|\bap[oó]s\b|"
                             r"\bdecorrid", normalizar(tr.texto)):
                continue
            # uma "frase" de OCR com 300+ caracteres é bloco de página, não
            # frase: datas soltas ali dentro não formam intervalo
            if len(tr.texto) > 300:
                continue
            na_frase = [d for d, _ in datas(tr.texto)]
            if not na_frase:
                continue
            # "prazo de 30 dias" é prazo declarado, não intervalo decorrido:
            # só se mede quando o intervalo está escrito na mesma frase. Para
            # duração relativa ("nove meses depois") a data de origem pode
            # estar nas linhas imediatamente acima.
            texto_n = normalizar(tr.texto)
            relativa = bool(re.search(r"\bdepois\b|\bap[oó]s\b|\bdecorrid", texto_n))
            if not relativa and len(na_frase) < 2:
                continue
            if len(na_frase) >= 2:
                alvo, referencia = max(na_frase), min(na_frase)
            else:
                anteriores = [d for d, t in por_secao.get(tr.secao, [])
                              if t.linha and tr.linha and 0 < tr.linha - t.linha <= 3]
                if not anteriores:
                    continue
                alvo, referencia = na_frase[0], max(anteriores)
            diff = abs((alvo - referencia).days)
            tolerancia = max(3, int(qtd * 0.12))
            if abs(diff - qtd) > tolerancia:
                out.append(Achado(
                    0, "ARI-02", "ARI", "alta",
                    Local(doc.id, tr.secao, tr.linha, tr.texto),
                    f"duração declarada: {qtd} dias",
                    f"entre {referencia:%d/%m/%Y} e {alvo:%d/%m/%Y} há {diff} dias; "
                    "a conta não fecha com a duração escrita.",
                    confronta=[Local(doc.id, "", None,
                                     f"data anterior: {referencia:%d/%m/%Y}")]))
        return out

    # -- resolução de conflitos por retificação --------------------------
    def _retificado(self, doc: Documento, chave: str,
                    anterior: Optional[str] = None) -> bool:
        """Retificação vale em peça formal (A/B₂/D) ou quando a parte corrige
        explicitamente para o valor que já constava do outro documento."""
        palavra = chave.replace("_", " ")
        partes = [x for x in palavra.split() if len(x) > 2]

        def menciona(alvo: str) -> bool:
            return palavra in alvo or (bool(partes) and all(x in alvo for x in partes))

        if chave and menciona(normalizar(" ".join(doc.retifica))):
            return True
        formal = doc.papel in ("A", "B2", "D")
        if formal and "retific" in normalizar(doc.titulo) \
                and menciona(normalizar(doc.titulo)):
            self._registrar_retificacao(doc, chave, None, doc.titulo)
            return True
        for tr in sentencas(doc.texto):
            n = normalizar(tr.texto)
            if not any(m in n for m in RETIFICACAO) or not menciona(n):
                continue
            if any(m in n for m in ("requer", "pleiteia", "pede", "solicita",
                                    "pretende", "deve ser")):
                continue
            if formal or (anterior and _contem_valor(n, anterior)):
                self._registrar_retificacao(doc, chave, tr, tr.texto)
                return True
        return False

    def _registrar_retificacao(self, doc: Documento, chave: str,
                               tr: Optional[Trecho], trecho: str) -> None:
        registro = {"documento": doc.id, "campo": chave,
                    "local": Local(doc.id, tr.secao if tr else "",
                                   tr.linha if tr else None, trecho).to_dict()}
        if registro not in self.retificacoes:
            self.retificacoes.append(registro)

    def _resolver(self, doc: Documento) -> None:
        for a in self.achados:
            if a.status != "aberto" or a.codigo not in ("CTR-01", "CTR-02",
                                                        "CRO-01", "CRO-04"):
                continue
            campo = a.metadados.get("campo")
            if campo and self._retificado(doc, campo, a.metadados.get("anterior")):
                a.status = "resolvido"
                a.resolvido_por = doc.id

    # -- atualização do estado --------------------------------------------
    @staticmethod
    def _corte_cabecalho(doc: Documento) -> int:
        """Linha a partir da qual começa o conteúdo: pula título, resumo e
        palavras-chave, que não são fatos do caso."""
        resumo = 0
        for i, linha in enumerate(doc.texto.split("\n"), 1):
            if re.match(r"^\s*(introdu[cç][aã]o|1\.?\s+introdu)", linha, re.I):
                return i
            if not resumo and re.match(r"^\s*(resumo|resumen|abstract)", linha, re.I):
                resumo = i
        return resumo

    def _atualizar(self, doc: Documento) -> None:
        corte = self._corte_cabecalho(doc) if doc.papel == "A" else 0
        for r in doc.registros:
            chave = _campo_chave(r.campo)
            if chave:
                self._idx.setdefault(chave, []).append((doc, r.valor, r.local))

        if doc.papel == "A":
            for r in doc.registros:
                if corte and r.local and r.local.linha and r.local.linha <= corte:
                    continue
                fid = f"{doc.id}:{normalizar(r.campo)}"
                if fid not in self.fatos:
                    self.fatos[fid] = Fato(fid, f"{r.campo}: {r.valor}",
                                           termos_de(r.valor, 4) or (normalizar(r.valor),),
                                           doc.id, r.local)
            for a in doc.alegacoes:
                if a.tipo == "condicao":
                    fid = f"{doc.id}:condicao:{len(self.fatos)}"
                    self.fatos[fid] = Fato(fid, a.texto[:160],
                                           termos_de(a.texto, 6), doc.id,
                                           a.local, "condicao")
            if not [r for r in doc.registros
                    if not (corte and r.local and r.local.linha
                            and r.local.linha <= corte)]:
                titulo_norm = normalizar(doc.titulo or "")
                for tr in sentencas(doc.texto):
                    if len(self.fatos) >= 60:
                        break
                    if len(tr.texto) < 40:
                        continue
                    if corte and tr.linha <= corte:
                        continue
                    if re.match(r"^\s*(palavras|palabras|keywords|resumo|resumen|"
                                r"abstract|nota de contribui)", tr.texto, re.I):
                        continue
                    if len(tr.texto) < 90 and not tr.texto.rstrip().endswith(
                            (".", "!", "?", ";", ":")):
                        continue
                    if titulo_norm and normalizar(tr.texto) == titulo_norm:
                        continue
                    if not (re.search(r"\d", tr.texto)
                            or len(re.findall(r"\b[A-ZÁÉÍÓÚÂÊÔÃÕÇ]"
                                              r"[a-záéíóúâêôãõç]{2,}",
                                              tr.texto)) >= 2):
                        continue
                    fid = f"{doc.id}:s{tr.linha}"
                    if fid not in self.fatos:
                        self.fatos[fid] = Fato(
                            fid, tr.texto[:200], termos_de(tr.texto, 5), doc.id,
                            Local(doc.id, tr.secao, tr.linha, tr.texto), "narrativa")
            for f in doc.fatos:
                self.fatos[f.id or f"{doc.id}:{len(self.fatos)}"] = f

        for a in doc.alegacoes:
            # pedido em peça ao juízo (B₂) também é pendência: alguém tem de
            # responder por ele
            if a.tipo in ("pedido", "prova", "condicao") and (
                    doc.papel in ("A", "B2") or doc.papel in CIDADAO):
                termos = termos_de(a.texto) or (normalizar(a.texto[:40]),)
                if self._pendencia_repetida(a.tipo, termos):
                    continue
                self.pendencias.append(Pendencia(
                    id=f"P{len(self.pendencias) + 1:02d}", tipo=a.tipo,
                    texto=a.texto, termos=termos,
                    documento=doc.id, local=a.local, desde=doc.data_documento,
                    prazo_dias=doc.prazo_dias if a.tipo == "pedido" else None))

        if doc.prazo_dias and (doc.papel in ("A", "B2")
                               or doc.papel in CIDADAO):
            self.pendencias.append(Pendencia(
                id=f"P{len(self.pendencias) + 1:02d}", tipo="resposta",
                texto=f"resposta a {doc.id} no prazo de {doc.prazo_dias} dias",
                termos=termos_de(doc.titulo or doc.texto[:80]),
                documento=doc.id, local=Local(doc.id, "", None, doc.titulo),
                desde=doc.data_documento, prazo_dias=doc.prazo_dias))

        if doc.papel in ESTADO or doc.papel == "D":
            for p in self.pendencias:
                if p.status != "aberta" or p.documento == doc.id:
                    continue
                if p.tipo == "resposta":
                    if doc.data_documento and p.desde and doc.data_documento >= p.desde:
                        p.status = "atendida"
                        p.resolvida_por = doc.id
                elif self._menciona(doc, p.termos):
                    p.status = "atendida"
                    p.resolvida_por = doc.id
            self._corpus_institucional += " " + doc.metadados.get("_norm", "")

    # -- consultas ---------------------------------------------------------
    def _ancora(self, doc: Documento) -> Local:
        """Onde apontar quando o vício é do documento como um todo."""
        for a in doc.alegacoes:
            if a.tipo in ("conclusao", "imputacao"):
                return a.local
        for tr in sentencas(doc.texto):
            return Local(doc.id, tr.secao, tr.linha, tr.texto)
        return Local(doc.id, "", None, doc.titulo or doc.tipo)

    def _pendencia_repetida(self, tipo: str, termos: Iterable[str]) -> bool:
        novos = set(termos)
        return any(p.status == "aberta" and p.tipo == tipo
                   and len(novos & set(p.termos)) >= 2 for p in self.pendencias)

    def _menciona(self, doc: Documento, termos: Iterable[str]) -> bool:
        alvo = doc.metadados.get("_norm", "")
        return any(t and len(t) >= 4 and t in alvo for t in termos)

    def _voz_institucional(self, doc: Documento, termos: Iterable[str]) -> bool:
        """O fato aparece na parte que a instituição assina (o pedido), não no
        relato que ela apenas reproduz."""
        if doc.papel in CIDADAO or doc.papel == "A":
            return False
        _, pedido = dividir_peca(doc.texto)
        alvo = normalizar(pedido) if pedido else doc.metadados.get("_norm", "")
        # uma palavra em comum ("registro") não significa que o pedido
        # enfrentou o fato; exigir dois termos do fato
        achados = sum(1 for t in termos if t and len(t) >= 4 and t in alvo)
        return achados >= min(2, len([t for t in termos if t and len(t) >= 4]))

    def _voz_do_cidadao(self, doc: Documento, termos: Iterable[str]) -> bool:
        """O fato aparece na boca do assistido (relato ou narrativa da peça)."""
        if doc.papel in CIDADAO:
            return self._menciona(doc, termos)
        for tr in trechos_do_cidadao(doc.texto):
            alvo = normalizar(tr["texto"])
            if any(t and len(t) >= 4 and t in alvo for t in termos):
                return True
        return False

    def _ausentes(self, doc: Documento) -> list[dict]:
        """Fato invocado pela parte que a peça institucional não menciona.

        É lacuna a confirmar, não contradição: o fato existe no registro e
        simplesmente não aparece nesta peça.
        """
        if doc.papel not in ("B2", "D") or not self.fatos:
            return []
        invocados = [f for f in self.fatos.values()
                     if f.natureza == "campo"
                     and any(self._voz_do_cidadao(d, f.termos)
                             for d in self.docs)]
        return [{"fato": f.descricao, "documento": f.documento,
                 "local": f.local.to_dict() if f.local else None}
                for f in invocados if not self._menciona(doc, f.termos)]

    def fracionamento(self) -> dict:
        """Matriz fato × documento: o que atravessou para o lado institucional."""
        linhas, so_parte = [], []
        for f in self.fatos.values():
            parte = [d.id for d in self.docs
                     if self._voz_do_cidadao(d, f.termos)]
            inst = [d.id for d in self.docs
                    if self._voz_institucional(d, f.termos)]
            linha = {"fato": f.descricao, "origem": f.documento,
                     "parte": parte, "institucional": inst}
            linhas.append(linha)
            if parte and not inst:
                so_parte.append(linha)
        return {"fatos": linhas, "so_na_parte": so_parte,
                "por_documento": {d.id: [f.descricao for f in self.fatos.values()
                                         if self._menciona(d, f.termos)]
                                  for d in self.docs}}

    def estado(self) -> dict:
        def _doc(d: Documento) -> dict:
            return {"id": d.id, "tipo": d.tipo, "papel": d.papel,
                    "titulo": d.titulo, "autor": d.autor,
                    "data": d.data_documento.isoformat() if d.data_documento else None}

        return {
            "caso": self.caso_id,
            "tese": self.tese,
            "fatos_macro": list(self.fatos_macro),
            "aprovado": self.aprovado,
            "nota": self.nota,
            "revisoes": self.revisoes,
            "documentos": [_doc(d) for d in self.docs],
            "A": [f.to_dict() for f in self.fatos.values()],
            "B1": [_doc(d) for d in self.docs if d.papel == "B1"],
            "B2": [_doc(d) for d in self.docs if d.papel == "B2"],
            "D": [_doc(d) for d in self.docs if d.papel == "D"],
            "pendencias_abertas": [p.to_dict() for p in self.pendencias
                                   if p.status == "aberta"],
            "achados": [a.to_dict() for a in self.achados],
            "conflitos_abertos": [a.to_dict() for a in self.achados
                                  if a.status == "aberto"],
            "retificacoes": list(self.retificacoes),
            "fracionamento": self.fracionamento(),
        }

    def _destaques(self, doc: Documento) -> list[dict]:
        """Frases curtas que o scanner 'extraiu' — para a leitura rápida."""
        out: list[dict] = []
        for d, tr in datas(doc.texto)[:4]:
            out.append({"tipo": "data", "texto": f"{d:%d/%m/%Y} · {tr.texto[:90]}"})
        for n in numeros(doc.texto, 4):
            out.append({"tipo": "numero", "texto": n})
        for e in entidades(doc.texto, 3):
            out.append({"tipo": "entidade", "texto": e})
        for tr in sentencas(doc.texto):
            if len(out) >= 10:
                break
            if len(tr.texto) >= 30 and (contem(tr.texto, CONCLUSAO + PEDIDO)
                                        or re.search(r"\d", tr.texto)):
                out.append({"tipo": "frase", "texto": tr.texto[:120]})
        vistos, unicos = set(), []
        for item in out:
            if item["texto"] not in vistos:
                vistos.add(item["texto"])
                unicos.append(item)
        return unicos[:8]

    def _contexto(self, doc: Documento) -> dict:
        ds = datas(doc.texto)
        return {
            "temas": [{"tema": t, "n": n} for t, n in temas_texto(doc.texto)[:3]],
            "entidades": entidades(doc.texto, 6),
            "numeros": numeros(doc.texto, 8),
            "periodo": ([min(d for d, _ in ds).isoformat(),
                         max(d for d, _ in ds).isoformat()] if ds else None),
        }

    def _inferir_papel(self, doc: Documento) -> Optional[str]:
        return inferir_papel(doc.tipo, doc.titulo, doc.autor, doc.texto)

    # -- resumo / fórmula / mudanças -----------------------------------------
    def _formula(self, doc: Documento, dz: Optional[dict] = None) -> dict:
        """A fórmula do método aplicada a este documento, com o δ do papel D."""
        def textos(papel, tipos):
            return [a.texto for d in self.docs + [doc] if d.papel == papel
                    for a in d.alegacoes if a.tipo in tipos]

        if doc.papel == "D":
            d_txt = [a.texto for a in doc.alegacoes if a.tipo == "conclusao"]
        else:
            d_txt = []
            for anterior in reversed(self.docs):
                if anterior.papel == "D":
                    d_txt = [a.texto for a in anterior.alegacoes
                             if a.tipo == "conclusao"]
                    break
        delta = None
        a_ok = any(f.natureza == "campo" for f in self.fatos.values())
        if doc.papel == "D" and self.fatos and a_ok:
            mencionados = sum(1 for f in self.fatos.values()
                              if self._menciona(doc, f.termos))
            delta = round(1 - mencionados / len(self.fatos), 2)
        admissivel = any(f.natureza == "campo" for f in self.fatos.values())
        pares = []
        for par, (cid, est) in enumerate((("B1", "B2"), ("B3", "B4")), 1):
            c = [a.texto for d in self.docs + [doc] if d.papel == cid
                 for a in d.alegacoes if a.tipo in ("pedido", "fato", "condicao")]
            e = [a.texto for d in self.docs + [doc] if d.papel == est
                 for a in d.alegacoes if a.tipo in ("fato", "conclusao", "imputacao")]
            if c or e:
                pares.append({"par": par, "cidadao": c[-4:], "estado": e[-4:]})
        out = {"A": [f.descricao for f in self.fatos.values()][:8],
               "B1": textos("B1", ("pedido", "fato", "condicao"))[-6:],
               "B2": textos("B2", ("fato", "conclusao", "imputacao"))[-6:],
               "B3": textos("B3", ("pedido", "fato", "condicao"))[-4:],
               "B4": textos("B4", ("fato", "conclusao", "imputacao"))[-4:],
               "D": d_txt[:4], "delta": delta, "pares": pares,
               "A_admissivel": admissivel}
        if dz:
            for chave in ("A", "B1", "B2", "D"):
                extras = [i["texto"] for i in dz.get(chave, [])]
                out[chave] = list(dict.fromkeys(extras + out[chave]))[:8]
        return out

    def _resumo(self, doc: Documento) -> dict:
        pedidos = [a.texto for a in doc.alegacoes if a.tipo == "pedido"]
        conclusoes = [a.texto for a in doc.alegacoes if a.tipo == "conclusao"]
        if pedidos:
            pratica = f'Pede: "{pedidos[0][:180]}"'
        elif conclusoes:
            pratica = f'Conclui: "{conclusoes[0][:180]}"'
        elif doc.papel == "D":
            pratica = "Encaminha/decide sem conclusão explícita identificável."
        elif doc.papel == "A" and doc.registros:
            pratica = "Registra " + "; ".join(f"{r.campo} = {r.valor}"
                                              for r in doc.registros[:3])
        elif doc.papel == "B2":
            pratica = "Manifesta-se sem conclusão explícita identificável."
        else:
            pratica = "Registra conteúdo sem pedido ou conclusão identificável."

        datas_doc = datas(doc.texto)
        return {
            "o_que_e": doc.tipo[:1].upper() + doc.tipo[1:] + (f" — {doc.titulo}" if doc.titulo else ""),
            "data_documento": (doc.data_documento.isoformat()
                               if doc.data_documento else "não declarada"),
            "data_inferida": bool(doc.metadados.get("data_inferida")),
            "data_fato": doc.data_fato.isoformat() if doc.data_fato else None,
            "autor": doc.autor or "não declarado",
            "papel": doc.papel,
            "papel_descricao": PAPEIS.get(doc.papel, PAPEIS["INDEFINIDO"]),
            "na_pratica": pratica,
            "contexto": self._contexto(doc),
            "destaques": self._destaques(doc),
            "papel_inferido": bool(doc.metadados.get("papel_inferido")),
            "fato_primordial": (doc.registros[0].campo + " = " + doc.registros[0].valor
                                if doc.papel == "A" and doc.registros
                                else next(iter(self.fatos.values())).descricao
                                if self.fatos else None),
            "n_registros": len(doc.registros),
            "n_datas": len(datas_doc),
            "n_dispositivos": len(dispositivos(doc.texto)),
            "n_valores": len(valores(doc.texto)),
        }

    def _mudancas(self, doc: Documento, achados: list[Achado]) -> dict:
        return {
            "entrou": [f"documento {doc.id} ({doc.papel}) na esteira"],
            "continua_pendente": [p.texto[:160] for p in self.pendencias
                                  if p.status == "aberta"],
            "novo_conflito": [f"{a.id} {a.codigo} — {a.diz[:120]}"
                              for a in achados if a.severidade in ("alta", "media")],
            "resolvido": [f"{a.id} por {a.resolvido_por}" for a in self.achados
                          if a.status == "resolvido" and a.resolvido_por == doc.id],
        }

    def _direcao(self) -> dict:
        """O que a auditoria encontrou e o que ainda falta olhar, frente à tese."""
        if not self.tese:
            return {"tese": "", "leitura": "sem tese prévia declarada — "
                                           "o caso só descreve o que encontra."}
        vazios = {"provar", "mostrar", "demonstrar", "verificar", "analisar",
                  "entender", "afirmar", "afirmada", "dizer", "falar", "querer",
                  "quero", "preciso", "buscar", "trata", "fazer"}
        termos = [t for t in termos_de(self.tese, 12)
                  if len(t) >= 5 and t not in vazios]
        radicais = {t[:6] for t in termos}
        corpus = normalizar(" ".join(d.texto for d in self.docs))
        ausentes = [t for t in termos if t[:6] not in corpus]
        tocam = [a for a in self.achados
                 if any(r in normalizar(f"{a.diz} {a.porque} {a.local.trecho}")
                        for r in radicais)]
        com_achado = {a.local.documento for a in self.achados}
        sem_achado = [d.id for d in self.docs if d.id not in com_achado]
        por_padrao: dict[str, int] = {}
        for a in self.achados:
            por_padrao[a.codigo[:3]] = por_padrao.get(a.codigo[:3], 0) + 1
        if not self.achados:
            leitura = (f"nada encontrado nos {len(self.docs)} documento(s): "
                       "nenhuma inconsistência localizada no texto analisado.")
        else:
            mecanismos = ", ".join(f"{k} {v}" for k, v in
                                   sorted(por_padrao.items(), key=lambda kv: -kv[1]))
            leitura = (f"{len(self.achados)} achado(s) em {len(com_achado)} de "
                       f"{len(self.docs)} documento(s) — mecanismos: {mecanismos}; "
                       f"{len(tocam)} citam termo da tese.")
        return {"tese": self.tese, "achados": len(self.achados),
                "por_padrao": por_padrao,
                "tocam": [a.to_dict() for a in tocam[:6]],
                "documentos_sem_achado": sem_achado,
                "termos_ausentes": ausentes,
                "leitura": leitura}

    # -- resumo final do caso ----------------------------------------------
    def resumo_final(self) -> dict:
        por_padrao: dict[str, int] = {}
        por_sev: dict[str, int] = {}
        for a in self.achados:
            por_padrao[a.codigo[:3]] = por_padrao.get(a.codigo[:3], 0) + 1
            por_sev[a.severidade] = por_sev.get(a.severidade, 0) + 1
        docs_com = sorted({a.local.documento for a in self.achados})
        imediatos = [a for a in self.achados
                     if a.status == "aberto" and a.severidade == "alta"]
        imediatos.sort(key=lambda a: a.n)
        temas_caso: dict[str, int] = {}
        for d in self.docs:
            for t, _ in temas_texto(d.texto)[:2]:
                temas_caso[t] = temas_caso.get(t, 0) + 1
        n_docs_com = len(docs_com)
        total = len(self.achados)
        dominante = max(por_padrao.items(), key=lambda kv: kv[1]) if por_padrao else None
        return {
            "caso": self.caso_id,
            "n_documentos": len(self.docs),
            "por_papel": {p: sum(1 for d in self.docs if d.papel == p)
                          for p in ("A", "B1", "B2", "D", "INDEFINIDO")},
            "achados_total": len(self.achados),
            "achados_por_padrao": por_padrao,
            "achados_por_severidade": por_sev,
            "documentos_com_achados": docs_com,
            "hipoteses": avaliar_hipoteses(self.achados),
            "abertos": sum(1 for a in self.achados if a.status == "aberto"),
            "resolvidos": sum(1 for a in self.achados if a.status == "resolvido"),
            "pendencias_abertas": len([p for p in self.pendencias
                                       if p.status == "aberta"]),
            "fracionamento": self.fracionamento()["so_na_parte"],
            "mais_imediatos": [a.to_dict() for a in imediatos[:8]],
            "temas": temas_caso,
            "tese": self.tese,
            "direcao": self._direcao(),
            "convergencia": {
                "documentos_com_achado": n_docs_com,
                "documentos": len(self.docs),
                "achados": total,
                "padrao_dominante": dominante[0] if dominante else None,
                "padrao_dominante_ocorrencias": dominante[1] if dominante else 0,
                "por_padrao": dict(por_padrao),
            },
        }

    # -- persistência -------------------------------------------------------
    def to_dict(self) -> dict:
        return {"caso": self.caso_id,
                "tese": self.tese,
                "fatos_macro": list(self.fatos_macro),
                "aprovado": self.aprovado,
                "nota": self.nota,
                "revisoes": self.revisoes,
                "documentos": [d.to_dict() for d in self.docs]}

    @classmethod
    def from_dict(cls, d: dict) -> "Esteira":
        est = cls(d.get("caso", "caso"), str(d.get("tese") or ""))
        est.fatos_macro = list(d.get("fatos_macro") or [])
        est.aprovado = bool(d.get("aprovado"))
        est.nota = str(d.get("nota") or "")
        est.revisoes = int(d.get("revisoes") or 0)
        for raw in d.get("documentos", []):
            est.processar(Documento.from_dict(raw))
        return est


# ---------------------------------------------------------------- relatório

def _plural(n: int, um: str, muitos: str) -> str:
    return f"{n} {um if n == 1 else muitos}"


@dataclass
class RelatorioDoc:
    documento: Documento
    resumo: dict
    formula: dict
    achados: list[Achado]
    ausentes: list[dict]
    estado: dict
    mudancas: dict
    destrinchamento: dict = field(default_factory=dict)
    b1_sugerido: list[dict] = field(default_factory=list)
    d_paralelo: dict = field(default_factory=dict)
    manobras: list[dict] = field(default_factory=list)
    a_conferir: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"documento": self.documento.to_dict(), "resumo": self.resumo,
                "formula": self.formula,
                "destrinchamento": self.destrinchamento,
                "b1_sugerido": self.b1_sugerido,
                "d_paralelo": self.d_paralelo,
                "achados": [a.to_dict() for a in self.achados],
                "ausentes": self.ausentes, "estado": self.estado,
                "mudancas": self.mudancas, "manobras": self.manobras,
                "a_conferir": self.a_conferir}

    def texto(self) -> str:
        d = self.documento
        L = ["═" * 68,
             f" {d.id} · {(d.titulo or d.tipo).upper()}",
             "═" * 68, "RESUMO"]
        r = self.resumo
        L.append(f"  O que é ..... {r['o_que_e']}")
        data = r["data_documento"] + (" (inferida do texto)" if r["data_inferida"] else "")
        L.append(f"  Data ........ {data}")
        if r["data_fato"]:
            L.append(f"  Data do fato  {r['data_fato']}")
        L.append(f"  Autor ....... {r['autor']}")
        L.append(f"  Papel ....... {r['papel']} — {r['papel_descricao'].split(' — ', 1)[1]}")
        L.append(f"  Na prática .. {r['na_pratica']}")
        if r.get("fato_primordial"):
            L.append(f"  Fato A ...... {r['fato_primordial']}")
        L.append(f"  Conteúdo .... {_plural(r['n_registros'], 'campo', 'campos')}"
                 f" · {_plural(r['n_datas'], 'data', 'datas')}"
                 f" · {_plural(r['n_dispositivos'], 'dispositivo', 'dispositivos')} citado(s)")

        if self.manobras:
            L.append("")
            L.append("MANOBRAS, NA ORDEM EM QUE RODARAM")
            for i, m in enumerate(self.manobras, 1):
                n = len(m.get("achados") or [])
                marca = f"{n} vício(s): {', '.join(m['achados'])}" if n else "nada"
                L.append(f"  {i}. {m['titulo']:<26} {marca}")
                L.append(f"     pergunta .. {m['pergunta']}")
                L.append(f"     entrega ... {m['entrega']}")

        f = self.formula
        L.append("")
        L.append("FÓRMULA APLICADA — A + B¹/B₂ = D")
        for chave in ("A", "B1", "B2", "B3", "B4", "D"):
            itens = f.get(chave) or []
            if not itens:
                continue
            rotulo = {"A": "A ", "B1": "B¹", "B2": "B₂",
                      "B3": "B³", "B4": "B₄", "D": "D "}[chave]
            L.append(f"  {rotulo} ({len(itens)})")
            L.extend(f"     · {i[:150]}" for i in itens)
        dp = self.d_paralelo or {}
        if dp.get("real") or dp.get("metodo"):
            L.append("")
            L.append("D PARALELO — O QUE O DOCUMENTO DIZ × O QUE O MÉTODO DIZ")
            for t in dp.get("real", []):
                L.append(f"  diz ......... {t[:180]}")
            if dp.get("sem_resultado"):
                L.append("  diz ......... (o documento não declara resultado)")
            for t in dp.get("metodo", []):
                L.append(f"  deveria ..... {t[:180]}")
        if self.b1_sugerido:
            L.append("")
            L.append("B¹ SUGERIDO PELA AUDITORIA (réplica do cidadão)")
            for i in self.b1_sugerido:
                L.append(f"  · {i['texto'][:200]}")
        dz = self.destrinchamento.get("resumo") if self.destrinchamento else None
        if dz:
            L.append("")
            L.append("DESTRINCHAMENTO AUTOMÁTICO")
            L.append(f"  {dz['leitura']}")
        if f.get("delta") is not None:
            L.append(f"  δ = {f['delta']:.2f} — desvio: fração de A não endereçada por D")
        elif f.get("A_admissivel") is False:
            L.append("  A não admissível: sem registro primário, a fórmula não mede desvio")

        L.append("")
        if self.achados:
            L.append(f"FRAGILIDADES E CONTRADIÇÕES ({len(self.achados)})")
            for a in sorted(self.achados, key=lambda x: (_RANK[x.severidade], x.n)):
                L.append(f"  [{a.id}] {a.codigo} · {PADROES[a.codigo[:3]]} · severidade {a.severidade}")
                L.append(f"    Onde ....... {a.local}")
                L.append(f"    Diz ........ {a.diz}")
                for c in a.confronta:
                    L.append(f"    Confronta .. {c}")
                L.append(f"    Por quê .... {a.porque}")
        else:
            L.append("FRAGILIDADES E CONTRADIÇÕES (0) — nada localizável neste documento.")

        if self.ausentes:
            L.append("")
            L.append("AUSENTE NO TEXTO (não é contradição; é lacuna a confirmar)")
            for x in self.ausentes:
                L.append(f"  - fato «{x['fato']}» (de {x['documento']}) não aparece aqui")

        L.append("")
        L.append("O QUE MUDOU NO QUADRO DO CASO")
        for k, titulo in (("entrou", "Entrou"),
                          ("continua_pendente", "Continua pendente"),
                          ("novo_conflito", "Novo conflito"),
                          ("resolvido", "Resolvido por retificação")):
            itens = self.mudancas.get(k, [])
            if itens:
                L.append(f"  {titulo}:")
                L.extend(f"    - {i}" for i in itens)
        return "\n".join(L)


def texto_final(est: Esteira) -> str:
    r = est.resumo_final()
    p = r["por_papel"]
    L = ["═" * 68, f" RESUMO FINAL DO CASO — {r['caso']}", "═" * 68,
         f"Documentos na esteira: {r['n_documentos']} "
         f"(A {p['A']} · B¹ {p['B1']} · B₂ {p['B2']} · D {p['D']}"
         + (f" · sem papel {p['INDEFINIDO']}" if p["INDEFINIDO"] else "") + ")",
         f"Achados: {r['achados_total']} em {len(r['documentos_com_achados'])} documento(s)"]
    if r["achados_total"]:
        padroes = " · ".join(f"{k} {v}" for k, v in sorted(r["achados_por_padrao"].items()))
        sev = " · ".join(f"{k} {v}" for k, v in
                         sorted(r["achados_por_severidade"].items(), key=lambda kv: _RANK[kv[0]]))
        L.append(f"  por padrão .... {padroes}")
        L.append(f"  por severidade  {sev}")
        L.append(f"  situação ...... {r['abertos']} aberto(s) · {r['resolvidos']} resolvido(s) por retificação")
    if r["mais_imediatos"]:
        L.append("")
        L.append("MAIS IMEDIATOS (abertos, severidade alta)")
        for a in r["mais_imediatos"]:
            onde = a["local"]["documento"]
            if a["local"]["linha"]:
                onde += f" linha {a['local']['linha']}"
            L.append(f"  {a['id']} {a['codigo']} · {onde} — {a['diz'][:110]}")
    if r["fracionamento"]:
        L.append("")
        L.append("FILTRO DE FRACIONAMENTO — fatos que só aparecem em peça da parte")
        for f in r["fracionamento"]:
            L.append(f"  - {f['fato']} (origem {f['origem']}; mencionado em {', '.join(f['parte'])})")
    c = r["convergencia"]
    if r.get("temas"):
        L.append("")
        L.append("TEMAS DO CASO (vocabulário dos próprios documentos)")
        L.append("  " + " · ".join(f"{k} ({v} doc.)" for k, v in
                                   sorted(r["temas"].items(), key=lambda kv: -kv[1])))
    if r.get("direcao") and r["direcao"].get("tese"):
        d = r["direcao"]
        L.append("")
        L.append("DIREÇÃO — FRENTE À TESE PRÉVIA")
        L.append(f"  tese ....... {d['tese']}")
        L.append(f"  leitura .... {d['leitura']}")
        if d["documentos_sem_achado"]:
            L.append("  sem achado .. " + ", ".join(d["documentos_sem_achado"]))
        if d["termos_ausentes"]:
            L.append("  não achado .. " + ", ".join(d["termos_ausentes"]) +
                     " (termo da tese sem ocorrência no corpus)")
    L.append("")
    L.append("CONVERGÊNCIA")
    L.append(f"  documentos com achado .... {c['documentos_com_achado']} "
             f"de {c['documentos']} (contagem, não medida)")
    if c["padrao_dominante"]:
        L.append(f"  padrão dominante ......... {c['padrao_dominante']} "
                 f"em {c['padrao_dominante_ocorrencias']} de {c['achados']} achados citados")
    L.append("")
    L.append(f"Pendências abertas: {r['pendencias_abertas']}")
    return "\n".join(L)


# ---------------------------------------------------------------------- CLI

def _carregar(caminho: str) -> list[dict]:
    if caminho == "-":
        saida = []
        for linha in sys.stdin:
            linha = linha.strip()
            if linha:
                saida.append(json.loads(linha))
        return saida
    raw = json.loads(Path(caminho).read_text("utf-8"))
    return raw if isinstance(raw, list) else [raw]


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="pracinha.scanner",
                                 description="Esteira de auditoria documental Pracinha")
    ap.add_argument("--caso", default="caso", help="identificador do caso")
    ap.add_argument("--arquivos", nargs="*", default=[],
                    help="JSONs de documento, na ordem da esteira ('-' lê JSONL do stdin)")
    ap.add_argument("--json", action="store_true", help="saída JSON")
    ap.add_argument("--final", action="store_true", help="imprime também o resumo final")
    args = ap.parse_args(argv)

    est = Esteira(args.caso)
    relatorios = []
    for caminho in args.arquivos:
        for raw in _carregar(caminho):
            rel = est.processar(Documento.from_dict(raw))
            relatorios.append(rel)
            if not args.json:
                print(rel.texto())
                print()
    if args.json:
        print(json.dumps({"relatorios": [r.to_dict() for r in relatorios],
                          "final": est.resumo_final()}, ensure_ascii=False, indent=2))
    elif args.final or not relatorios:
        print(texto_final(est))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
