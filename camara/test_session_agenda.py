import unittest
from datetime import date

from coletor_camara import parse_sessions


class SessionAgendaTests(unittest.TestCase):
    def test_parses_session_status_speakers_and_agenda_items(self):
        payload = """<?xml version="1.0" encoding="utf-8"?>
        <Pautas xmlns="http://saopaulo.sp.leg.br">
          <PautaPlenaria>
            <Chave>76302</Chave>
            <Sessao>194a Sessao Ordinaria</Sessao>
            <Data>2026-12-18T15:00:00</Data>
            <Oradores>Vereadora A; Vereador B</Oradores>
            <Status>Realizada</Status>
            <Projetos>
              <Projeto>
                <Chave>90001</Chave><Tipo>PL</Tipo><Numero>10</Numero><Ano>2026</Ano>
                <Ementa>Institui política municipal.</Ementa>
                <Fase>1ª Discussão</Fase><Motivo>Discussão e votação</Motivo>
              </Projeto>
            </Projetos>
          </PautaPlenaria>
        </Pautas>""".encode("utf-8")
        sessions = parse_sessions(payload, date(2026, 12, 1), date(2026, 12, 20))
        self.assertEqual(len(sessions), 1)
        self.assertEqual(sessions[0]["key"], "76302")
        self.assertEqual(sessions[0]["status"], "Realizada")
        self.assertEqual(sessions[0]["speakers"], "Vereadora A; Vereador B")
        self.assertEqual(sessions[0]["agenda"][0]["type"], "PL")
        self.assertEqual(sessions[0]["agenda"][0]["number"], "10")
        self.assertEqual(sessions[0]["agenda"][0]["phase"], "1ª Discussão")


if __name__ == "__main__":
    unittest.main()
