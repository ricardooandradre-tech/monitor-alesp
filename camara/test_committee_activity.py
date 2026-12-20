import unittest

from coletor_camara import extract_committee_activity


class CommitteeActivityTests(unittest.TestCase):
    def test_extracts_every_commission_routing_and_opinion_metadata(self):
        payload = """<?xml version="1.0" encoding="utf-8"?>
        <Projetos xmlns="http://saopaulo.sp.leg.br">
          <Projeto>
            <Chave>460110</Chave><Tipo>PL</Tipo><Numero>595</Numero><Ano>2023</Ano>
            <Deliberacoes>
              <Deliberacao><Resultado>Favorável em reunião da comissão.</Resultado></Deliberacao>
            </Deliberacoes>
            <Encaminhamentos>
              <Encaminhamento>
                <Sequencia>1</Sequencia><Data>2026-12-16T10:00:00</Data>
                <Comissoes>
                  <Comissao>
                    <Nome>FIN</Nome><NomeCompleto>COMISSÃO DE FINANÇAS</NomeCompleto>
                    <Relator>Ver. Ana (PT)</Relator>
                    <Relatorio><Numero>2458</Numero><Ano>2026</Ano></Relatorio>
                    <DataParecer>2026-12-16T10:30:00</DataParecer>
                    <Conclusao>FAVORÁVEL</Conclusao>
                  </Comissao>
                  <Comissao>
                    <Nome>URB</Nome><NomeCompleto>COMISSÃO DE POLÍTICA URBANA</NomeCompleto>
                    <Relator>Ver. B (MDB)</Relator>
                  </Comissao>
                </Comissoes>
              </Encaminhamento>
            </Encaminhamentos>
          </Projeto>
        </Projetos>""".encode("utf-8")

        records = extract_committee_activity(payload, "https://official.test/source")
        self.assertEqual(len(records), 1)
        project = records[0]
        self.assertEqual(project["type"], "PL")
        self.assertEqual(project["number"], "595")
        self.assertEqual(project["committee_deliberations"], ["Favorável em reunião da comissão."])
        self.assertEqual(len(project["committee_assignments"]), 2)
        self.assertEqual({x["commission_code"] for x in project["committee_assignments"]}, {"FIN", "URB"})
        fin = next(x for x in project["committee_assignments"] if x["commission_code"] == "FIN")
        self.assertEqual(fin["forwarding_date"], "2026-12-16T10:00:00")
        self.assertEqual(fin["opinion_date_metadata"], "2026-12-16T10:30:00")
        self.assertEqual(fin["conclusion_metadata"], "FAVORÁVEL")
        self.assertEqual(fin["evidence_status"], "official_metadata_only")


if __name__ == "__main__":
    unittest.main()
