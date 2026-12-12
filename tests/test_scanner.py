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
            id="doc_02", tipo="petição", papel="B1", data_documento="2026-06-02",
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
            id="doc_02", tipo="petição", papel="B1", data_documento="2026-06-02",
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
            id="doc_02", tipo="petição", papel="B1", data_documento="2026-06-02",
            texto=("PETIÇÃO\n\nData de nascimento: 02/06/1972\n\n"
                   "Requer a retificação da data de nascimento.\n")))
        self.assertIn("CTR-01", [a.codigo for a in rel.achados])


class OmissaoTest(unittest.TestCase):
    def _caso(self):
        est = Esteira("c")
        est.processar(doc(**CERTIDAO))
        est.processar(doc(
            id="doc_02", tipo="petição", papel="B1", data_documento="2026-06-02",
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
            id="doc_02", tipo="petição", papel="B1", data_documento="2026-06-02",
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
        self.assertEqual(final["documentos_com_achados"], ["doc_03"])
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
