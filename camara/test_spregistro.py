import unittest

from inspeciona_spregistro import parse_index, parse_transcript


class SPRegistroTests(unittest.TestCase):
    def test_extracts_session_and_transcript_link_from_index(self):
        page = """
        <html><body>
          <table><tr><td>Menu institucional</td></tr></table>
          <div>09/12/2026 | 168 Sessão Ordinária |
            <a href="/Home/Html/abc-123">notas taquigráficas</a>
          </div>
        </body></html>
        """
        records = parse_index(page, 2026, 12)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["date"], "2026-12-09")
        self.assertIn("168 Sessão Ordinária", records[0]["session"])
        self.assertEqual(
            records[0]["transcript_url"],
            "https://spregistroconsulta.saopaulo.sp.leg.br/Home/Html/abc-123"
        )

    def test_extracts_transcript_text_and_speakers(self):
        page = """
        <html><body>
          <h1>NOTAS TAQUIGRÁFICAS</h1>
          <p>Com o Sr. João Jorge na presidência, feita a chamada, verifica-se haver número legal.</p>
          <p>O SR. PRESIDENTE (João Jorge - MDB) - Está aberta a sessão.</p>
          <p>A SRA. VEREADORA A - Apresento uma questão de ordem.</p>
        </body></html>
        """
        parsed = parse_transcript(page)
        self.assertIn("Está aberta a sessão", parsed["text"])
        self.assertGreater(parsed["characters"], 20)
        self.assertEqual(parsed["speakers"], ["João Jorge", "A"])


if __name__ == "__main__":
    unittest.main()
