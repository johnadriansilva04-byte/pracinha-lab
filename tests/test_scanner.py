"""Testes da esteira de auditoria documental (stdlib unittest)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pracinha.extrair import datas, rotulos
from pracinha.scanner import Documento, Esteira


def doc(**kw) -> Documento:
    return Documento.from_dict(kw)


CERTIDAO = dict(
    id="doc_01", tipo="certidão", papel="A", titulo="Certidão de nascimento",
    autor="Cartório", data_documento="2019-03-04",
    texto=("CERTIDÃO DE NASCIMENTO\n\n"
           "Nome: Maria Aparecida de Souza\n"
           "Data de nascimento: 06/06/1972\n"))


class ExtracaoTest(unittest.TestCase):
    def test_datas_com_linha(self):
        achadas = datas("Brasília, 11 de junho de 2026.\n\nData do fato: 14/05/2026")
        self.assertEqual([d.isoformat() for d, _ in achadas],
                         ["2026-06-11", "2026-05-14"])

    def test_rotulos_ignoram_titulo(self):
        pares = rotulos("DOS FATOS\n\nData de nascimento: 02/06/1972")
        self.assertEqual([(c, v) for c, v, _ in pares],
                         [("Data de nascimento", "02/06/1972")])
        self.assertEqual(pares[0][2].linha, 3)


class CronologiaTest(unittest.TestCase):
    def test_fato_posterior_ao_documento(self):
        est = Esteira("c")
        rel = est.processar(doc(id="doc_01", tipo="decisão", papel="D",
                                data_documento="2026-05-20",
                                data_fato="2026-07-01",
                                texto="DECISÃO\n\nIndefiro."))
        self.assertIn("CRO-01", [a.codigo for a in rel.achados])

    def test_decisao_antes_da_peca_que_decide(self):
        est = Esteira("c")
        est.processar(doc(**CERTIDAO))
        est.processar(doc(id="doc_02", tipo="petição", papel="B1",
                          data_documento="2026-06-02",
                          texto="PETIÇÃO INICIAL\n\nRequer a retificação."))
        rel = est.processar(doc(id="doc_03", tipo="decisão", papel="D",
                                data_documento="2026-05-20",
                                texto="DECISÃO\n\nVistos os autos da petição doc_02.\n\nIndefiro."))
        self.assertIn("CRO-03", [a.codigo for a in rel.achados])

    def test_historico_interno_fora_de_ordem(self):
        est = Esteira("c")
        rel = est.processar(doc(
            id="doc_01", tipo="decisão", papel="D", data_documento="2026-12-01",
            texto=("DECISÃO\n\nHISTÓRICO\n\nEm 10/05/2026 foi protocolado.\n"
                   "Em 02/03/2026 o cartório informou.\n")))
        self.assertIn("CRO-05", [a.codigo for a in rel.achados])


class ContradicaoTest(unittest.TestCase):
    def test_contradicao_entre_pecas_com_localizacao(self):
        est = Esteira("c")
        est.processar(doc(**CERTIDAO))
        rel = est.processar(doc(
            id="doc_02", tipo="petição", papel="B2", data_documento="2026-06-02",
            texto="PETIÇÃO INICIAL\n\nDOS FATOS\n\nData de nascimento: 02/06/1972\n"))
        ctr = [a for a in rel.achados if a.codigo == "CTR-01"]
        self.assertEqual(len(ctr), 1)
        self.assertEqual(ctr[0].local.linha, 5)
        self.assertEqual(ctr[0].confronta[0].linha, 4)
        self.assertIn("06/06/1972", ctr[0].confronta[0].trecho)

    def test_contradicao_interna_no_mesmo_documento(self):
        est = Esteira("c")
        rel = est.processar(doc(
            id="doc_01", tipo="petição", papel="B1", data_documento="2026-06-02",
            texto=("PETIÇÃO\n\nData de nascimento: 02/06/1972\n"
                   "Data de nascimento: 06/06/1972\n")))
        self.assertIn("CTR-02", [a.codigo for a in rel.achados])

    def test_emenda_que_corrige_resolve_o_conflito(self):
        est = Esteira("c")
        est.processar(doc(**CERTIDAO))
        est.processar(doc(
            id="doc_02", tipo="petição", papel="B2", data_documento="2026-06-02",
            texto="PETIÇÃO\n\nData de nascimento: 02/06/1972\n"))
        rel = est.processar(doc(
            id="doc_03", tipo="emenda", papel="B1", data_documento="2026-06-22",
            texto=("EMENDA\n\nRetifico a data de nascimento informada para "
                   "06/06/1972, conforme a certidão doc_01.\n")))
        self.assertEqual(rel.achados, [])
        self.assertEqual(est.achados[0].status, "resolvido")
        self.assertEqual(est.achados[0].resolvido_por, "doc_03")
        self.assertEqual(len(est.retificacoes), 1)

    def test_pedido_de_retificacao_nao_e_retificacao(self):
        est = Esteira("c")
        est.processar(doc(**CERTIDAO))
        rel = est.processar(doc(
            id="doc_02", tipo="petição", papel="B2", data_documento="2026-06-02",
            texto=("PETIÇÃO\n\nData de nascimento: 02/06/1972\n\n"
                   "Requer a retificação da data de nascimento.\n")))
        self.assertIn("CTR-01", [a.codigo for a in rel.achados])


class OmissaoTest(unittest.TestCase):
    def _caso(self):
        est = Esteira("c")
        est.processar(doc(**CERTIDAO))
        est.processar(doc(
            id="doc_02", tipo="petição", papel="B2", data_documento="2026-06-02",
            texto=("PETIÇÃO INICIAL\n\nMaria Aparecida de Souza é pessoa com "
                   "deficiência visual monocular, conforme laudo anexo.\n\n"
                   "DO PEDIDO\n\nRequer a retificação do registro civil de "
                   "nascimento.\n")))
        return est

    def test_decisao_que_nao_enfrenta_pedido(self):
        est = self._caso()
        rel = est.processar(doc(id="doc_03", tipo="decisão", papel="D",
                                data_documento="2026-06-11",
                                texto="DECISÃO\n\nIndefiro o pedido."))
        codigos = [a.codigo for a in rel.achados]
        self.assertIn("OMS-02", codigos)
        self.assertIn("OMS-04", codigos)

    def test_manifestacao_que_enfrenta_encerra_pendencia(self):
        est = self._caso()
        est.processar(doc(
            id="doc_03", tipo="manifestação", papel="B2", data_documento="2026-10-23",
            texto=("MANIFESTAÇÃO\n\nSobre a deficiência visual monocular, o laudo "
                   "anexo comprova a condição.\n\nQuanto à retificação do registro "
                   "civil, manifesta-se pelo indeferimento.\n")))
        tipos = {p.tipo for p in est.pendencias if p.status == "aberta"}
        self.assertNotIn("pedido", tipos)
        self.assertNotIn("condicao", tipos)

    def test_resposta_fora_do_prazo(self):
        est = Esteira("c")
        est.processar(doc(id="doc_01", tipo="petição", papel="B1",
                          data_documento="2026-06-02", prazo_dias=15,
                          texto="PETIÇÃO\n\nRequer a retificação do registro."))
        rel = est.processar(doc(id="doc_02", tipo="decisão", papel="D",
                                data_documento="2026-07-30",
                                texto="DECISÃO\n\nIndefiro."))
        self.assertIn("OMS-05", [a.codigo for a in rel.achados])

    def test_ausente_nao_vira_contradicao(self):
        est = self._caso()
        rel = est.processar(doc(id="doc_03", tipo="decisão", papel="D",
                                data_documento="2026-06-11",
                                texto="DECISÃO\n\nIndefiro o pedido."))
        self.assertTrue(all("CTR" not in a.codigo for a in rel.achados))
        self.assertTrue(rel.ausentes)


class GenericoTest(unittest.TestCase):
    def test_conclusao_sem_fundamento(self):
        est = Esteira("c")
        rel = est.processar(doc(id="doc_01", tipo="decisão", papel="D",
                                data_documento="2026-06-11",
                                texto="DECISÃO\n\nIndefiro o pedido."))
        gen = [a for a in rel.achados if a.codigo == "GEN-01"]
        self.assertEqual(len(gen), 1)
        self.assertEqual(gen[0].local.linha, 3)

    def test_conclusao_com_data_e_fundamento_nao_e_generica(self):
        est = Esteira("c")
        rel = est.processar(doc(
            id="doc_01", tipo="decisão", papel="D", data_documento="2026-06-11",
            texto=("DECISÃO\n\nIndefiro o pedido formulado em 02/06/2026, com "
                   "fundamento no art. 5º da Lei 13.146/2015.\n")))
        self.assertNotIn("GEN-01", [a.codigo for a in rel.achados])


class DesvioTest(unittest.TestCase):
    def test_decisao_sobre_objeto_diverso(self):
        est = Esteira("c")
        est.processar(doc(id="doc_01", tipo="petição", papel="B1",
                          data_documento="2026-06-02", objeto="retificação de registro",
                          texto="PETIÇÃO\n\nRequer a retificação do registro."))
        rel = est.processar(doc(id="doc_02", tipo="decisão", papel="D",
                                data_documento="2026-06-11", objeto="prioridade processual",
                                texto="DECISÃO\n\nIndefiro."))
        self.assertIn("DES-01", [a.codigo for a in rel.achados])

    def test_inversao_de_autoria(self):
        est = Esteira("c")
        est.processar(doc(
            id="doc_01", tipo="manifestação", papel="B2", data_documento="2026-06-05",
            texto="MANIFESTAÇÃO\n\nNão comprovou a deficiência visual monocular.\n"))
        rel = est.processar(doc(
            id="doc_02", tipo="decisão", papel="D", data_documento="2026-06-11",
            texto=("DECISÃO\n\nO requerente afirma que não comprovou a "
                   "deficiência visual monocular.\n")))
        self.assertIn("DES-03", [a.codigo for a in rel.achados])

    def test_onus_atribuido_ao_cidadao(self):
        est = Esteira("c")
        est.processar(doc(
            id="doc_01", tipo="laudo", papel="B2", data_documento="2026-06-01",
            texto="LAUDO\n\nAtesta deficiência visual monocular.\n"))
        rel = est.processar(doc(
            id="doc_02", tipo="decisão", papel="D", data_documento="2026-06-11",
            texto=("DECISÃO\n\nCabe ao requerente comprovar a deficiência "
                   "visual monocular.\n")))
        self.assertIn("DES-02", [a.codigo for a in rel.achados])


class EstadoTest(unittest.TestCase):
    def test_estado_e_resumo_final(self):
        est = Esteira("caso_teste")
        est.processar(doc(**CERTIDAO))
        est.processar(doc(
            id="doc_02", tipo="petição", papel="B2", data_documento="2026-06-02",
            texto=("PETIÇÃO\n\nMaria Aparecida de Souza é pessoa com deficiência "
                   "visual monocular.\n\nRequer a retificação do registro civil.\n")))
        est.processar(doc(id="doc_03", tipo="decisão", papel="D",
                          data_documento="2026-06-11",
                          texto="DECISÃO\n\nIndefiro o pedido."))
        estado = est.estado()
        self.assertEqual([d["id"] for d in estado["documentos"]],
                         ["doc_01", "doc_02", "doc_03"])
        self.assertEqual(estado["D"][0]["id"], "doc_03")
        self.assertTrue(estado["pendencias_abertas"])
        final = est.resumo_final()
        self.assertEqual(final["n_documentos"], 3)
        self.assertEqual(final["achados_total"], len(est.achados))
        # a peça diz que a assistida tem deficiência visual e não pede
        # prioridade de tramitação: a omissão nasce junto com a peça
        self.assertEqual(final["documentos_com_achados"], ["doc_02", "doc_03"])
        self.assertTrue(final["mais_imediatos"])
        self.assertTrue(any(f["fato"] for f in final["fracionamento"]))

    def test_replay_preserva_achados(self):
        est = Esteira("c")
        for d in (dict(**CERTIDAO),
                  dict(id="doc_02", tipo="petição", papel="B1",
                       data_documento="2026-06-02",
                       texto="PETIÇÃO\n\nData de nascimento: 02/06/1972\n")):
            est.processar(doc(**d))
        copia = Esteira.from_dict(est.to_dict())
        self.assertEqual([a.codigo for a in copia.achados],
                         [a.codigo for a in est.achados])
        self.assertEqual(copia.resumo_final()["achados_total"],
                         est.resumo_final()["achados_total"])


if __name__ == "__main__":
    unittest.main()


class AritmeticaTest(unittest.TestCase):
    def test_idade_incompativel_com_nascimento(self):
        est = Esteira("c")
        rel = est.processar(doc(
            id="doc_01", tipo="relatório", papel="A", data_documento="2026-06-02",
            texto=("RELATÓRIO\n\nData de nascimento: 06/06/1972\nIdade: 49\n")))
        self.assertIn("ARI-01", [a.codigo for a in rel.achados])

    def test_duracao_declarada_incompativel_com_as_datas(self):
        est = Esteira("c")
        rel = est.processar(doc(
            id="doc_01", tipo="relatório", papel="A", data_documento="2026-06-02",
            texto=("RELATÓRIO\n\nEm 02/09/2025 o contingente foi mobilizado.\n"
                   "Nove meses depois, em 02/01/2026, a tropa desembarcou.\n")))
        self.assertIn("ARI-02", [a.codigo for a in rel.achados])

    def test_duracao_coerente_nao_gera_achado(self):
        est = Esteira("c")
        rel = est.processar(doc(
            id="doc_01", tipo="relatório", papel="A", data_documento="2026-06-02",
            texto=("RELATÓRIO\n\nEm 02/09/2025 o contingente foi mobilizado.\n"
                   "Nove meses depois, em 02/06/2026, a tropa desembarcou.\n")))
        self.assertNotIn("ARI-02", [a.codigo for a in rel.achados])


class GenericoCampoTest(unittest.TestCase):
    def test_contradicao_de_indicador_economico(self):
        est = Esteira("c")
        est.processar(doc(id="doc_01", tipo="boletim", papel="A",
                          data_documento="1944-12-31",
                          texto="BOLETIM\n\nTaxa de inflação: 12%\n"))
        rel = est.processar(doc(id="doc_02", tipo="boletim", papel="A",
                                data_documento="1945-12-31",
                                texto="BOLETIM\n\nTaxa de inflação: 9%\n"))
        ctr = [a for a in rel.achados if a.codigo == "CTR-01"]
        self.assertEqual(len(ctr), 1)
        self.assertEqual(ctr[0].severidade, "baixa")

    def test_contradicao_de_campo_qualquer_no_mesmo_periodo(self):
        est = Esteira("c")
        est.processar(doc(id="doc_01", tipo="estudo", papel="A",
                          data_documento="1935-08-10",
                          texto="ESTUDO\n\nPopulação estimada: 40 milhões\n"))
        rel = est.processar(doc(id="doc_02", tipo="estudo", papel="A",
                                data_documento="1935-09-10",
                                texto="ESTUDO\n\nPopulação estimada: 52 milhões\n"))
        self.assertIn("CTR-01", [a.codigo for a in rel.achados])


class ContextoTest(unittest.TestCase):
    def test_tema_militar_e_entidades(self):
        est = Esteira("c")
        rel = est.processar(doc(
            id="doc_01", tipo="relatório", papel="A",
            data_documento="2026-06-02",
            texto=("A Força Expedicionária Brasileira combateu na Itália.\n"
                   "O contingente desembarcou em Monte Castello em 1944.\n")))
        temas = [t["tema"] for t in rel.resumo["contexto"]["temas"]]
        self.assertIn("militar", temas)
        self.assertTrue(any("Itália" in e for e in rel.resumo["contexto"]["entidades"]))

    def test_tema_eugenia(self):
        est = Esteira("c")
        rel = est.processar(doc(
            id="doc_01", tipo="estudo", papel="A", data_documento="1935-08-10",
            texto=("A eugenia defendia a seleção e o aperfeiçoamento da população.\n"
                   "O relatório propunha esterilização e branqueamento.\n")))
        temas = [t["tema"] for t in rel.resumo["contexto"]["temas"]]
        self.assertIn("eugenia", temas)


class PapelInferidoTest(unittest.TestCase):
    def test_peticao_vira_b1(self):
        est = Esteira("c")
        rel = est.processar(doc(
            id="doc_01", tipo="petição", autor="Associação de Veteranos",
            data_documento="2026-09-01",
            texto="PETIÇÃO\n\nRequer o reconhecimento dos pracinhas.\n"))
        self.assertEqual(rel.documento.papel, "B1")
        self.assertTrue(rel.resumo["papel_inferido"])

    def test_relatorio_vira_registro_a(self):
        est = Esteira("c")
        rel = est.processar(doc(
            id="doc_01", tipo="relatório", autor="Arquivo Histórico",
            data_documento="2026-06-02",
            texto="RELATÓRIO\n\nO contingente era de 25 mil soldados.\n"))
        self.assertEqual(rel.documento.papel, "A")

    def test_decisao_vira_d(self):
        est = Esteira("c")
        rel = est.processar(doc(
            id="doc_01", tipo="decisão", autor="Ministério",
            data_documento="2026-09-20",
            texto="DECISÃO\n\nIndefiro o pedido.\n"))
        self.assertEqual(rel.documento.papel, "D")

    def test_narrativa_sem_rotulos_gera_fatos(self):
        est = Esteira("c")
        est.processar(doc(
            id="doc_01", tipo="relatório", papel="A", data_documento="2026-06-02",
            texto=("RELATÓRIO\n\nO efetivo era de 25 mil soldados em Monte Castello.\n"
                   "A tropa desembarcou na Itália em 1944.\n")))
        self.assertTrue(est.fatos)
        self.assertTrue(all(f.natureza == "narrativa" for f in est.fatos.values()))


if __name__ == "__main__":
    unittest.main()


class FatoMacroTest(unittest.TestCase):
    """Camada macro: o fato declarado no topo desce e é conferido documento a documento."""

    FATO = {"id": "f1", "titulo": "Lei Complementar 101 de 2000 responsabilidade fiscal"}

    def test_documento_que_silencia_sobre_o_fato_macro(self):
        est = Esteira("caso")
        est.fatos_macro = [self.FATO]
        rel = est.processar(doc(
            id="doc_01", tipo="ofício", papel="B2", titulo="Ofício resposta",
            texto="OFÍCIO 12/2024\nEm 10 de março de 2024, a secretaria informa "
                  "que não há registros sobre o assunto.\nNada mais a declarar."))
        self.assertTrue(any(a.padrao == "MAC" for a in rel.achados))

    def test_documento_que_enfrenta_o_fato_macro(self):
        est = Esteira("caso")
        est.fatos_macro = [self.FATO]
        rel = est.processar(doc(
            id="doc_01", tipo="parecer", papel="D", titulo="Parecer",
            texto="PARECER\nA Lei Complementar 101 de 2000, que trata da "
                  "responsabilidade fiscal, foi observada no exercício."))
        self.assertFalse(any(a.padrao == "MAC" for a in rel.achados))

    def test_sem_fato_macro_nao_gera_achado(self):
        est = Esteira("caso")
        rel = est.processar(doc(
            id="doc_01", tipo="ofício", papel="B2", titulo="Ofício",
            texto="OFÍCIO\nNada a informar."))
        self.assertFalse(any(a.padrao == "MAC" for a in rel.achados))

    def test_fato_macro_sobrevive_ao_salvar_e_carregar(self):
        est = Esteira("caso", "tese")
        est.fatos_macro = [self.FATO]
        est.processar(doc(id="doc_01", tipo="ofício", papel="B2",
                          titulo="Ofício", texto="OFÍCIO\nNada a informar."))
        volta = Esteira.from_dict(est.to_dict())
        self.assertEqual(volta.fatos_macro, [self.FATO])


class DivergenciaMacroTest(unittest.TestCase):
    """O fato macro é parâmetro: o documento que o afasta diverge da realidade."""

    FATO = {"id": "f1", "tipo": "lei",
            "titulo": "Lei 8.080 de 1990 assistencia a saude", "fonte": "Wikisource"}

    def _roda(self, texto, tipo="lei"):
        est = Esteira("caso")
        est.fatos_macro = [dict(self.FATO, tipo=tipo)]
        rel = est.processar(doc(id="doc_01", tipo="ofício", papel="B2",
                                titulo="Ofício", texto=texto))
        return [a for a in rel.achados if a.padrao == "MAC"]

    def test_documento_que_afasta_a_obrigacao(self):
        achados = self._roda("OFÍCIO\nA Lei 8.080 de 1990 não se aplica a este "
                             "caso, pois o atendimento compete ao município.")
        self.assertEqual([a.codigo for a in achados], ["MAC-02"])
        self.assertEqual(achados[0].severidade, "alta")
        self.assertIn("não se aplica", achados[0].diz)

    def test_documento_convergente_nao_gera_achado(self):
        self.assertEqual(self._roda(
            "PARECER\nA Lei 8.080 de 1990, que trata da assistência à saúde, "
            "foi observada no atendimento."), [])

    def test_silencio_sobre_norma_e_grave(self):
        achados = self._roda("OFÍCIO\nNada a informar sobre o pedido.")
        self.assertEqual([a.codigo for a in achados], ["MAC-01"])
        self.assertEqual(achados[0].severidade, "alta")

    def test_silencio_sobre_fato_nao_normativo_e_medio(self):
        achados = self._roda("OFÍCIO\nNada a informar.", tipo="verbete")
        self.assertEqual(achados[0].severidade, "media")


class NascimentoDivergenteTest(unittest.TestCase):
    """O erro que a Defensoria teve de corrigir: duas datas para o mesmo nome."""

    INICIAL = dict(
        id="doc_01", tipo="petição", papel="B1", titulo="Inicial",
        data_documento="2026-06-02",
        texto=("JOÃO DE JESUS DO ROSÁRIO, brasileiro, solteiro, nascido em "
               "02/06/1972, filho de OSVALDO BAHLS DO ROSÁRIO, propõe ação de "
               "restauração de registro civil."))

    CERTIDAO = dict(
        id="doc_02", tipo="certidão", papel="A", titulo="Certidão localizada",
        data_documento="2026-07-01",
        texto=("CERTIDAO DE NASCIMENTO | Nome | CRCPN | JOAODEDEUSDOROSARIO | "
               "-NumerodoCPF | NAO CONSTA | Matricula | 0824950155197510 | "
               "Dia | -Datadenascimento | Mes | Ano | 06 | 06 | seis de junho "
               "de um mil novecentos e setenta e dois | 1972"))

    def test_ocr_colado_ainda_casa_o_nome(self):
        from pracinha.pessoas import mesma_pessoa
        self.assertTrue(mesma_pessoa("JOÃO DE JESUS DO ROSÁRIO",
                                     "JOAODEDEUSDOROSARIO"))
        self.assertFalse(mesma_pessoa("JOHNADRIANDASILVADOROSARIO",
                                      "JOAODEJESUSDOROSARIO"))

    def test_data_da_certidao_sai_da_tabela(self):
        from pracinha.pessoas import pessoas
        achadas = pessoas(self.CERTIDAO["texto"])
        self.assertEqual([(p["nome"], p["nascimento"]) for p in achadas],
                         [("JOAODEDEUSDOROSARIO", "06/06/1972")])

    def test_ctr03_aponta_o_documento_que_divergiu(self):
        est = Esteira("c")
        est.processar(doc(**self.INICIAL))
        rel = est.processar(doc(**self.CERTIDAO))
        ctr = [a for a in rel.achados if a.codigo == "CTR-03"]
        self.assertEqual(len(ctr), 1)
        self.assertIn("06/06/1972", ctr[0].diz)
        self.assertEqual(ctr[0].confronta[0].documento, "doc_01")

    def test_mesma_data_nao_gera_achado(self):
        est = Esteira("c")
        est.processar(doc(**self.INICIAL))
        igual = dict(self.CERTIDAO, texto=self.CERTIDAO["texto"].replace(
            "| 06 | 06 |", "| 02 | 06 |"))
        rel = est.processar(doc(**igual))
        self.assertNotIn("CTR-03", [a.codigo for a in rel.achados])
