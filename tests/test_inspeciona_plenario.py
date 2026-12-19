import unittest

from scripts.inspeciona_plenario import (extract_bundle_routes, parse_page, parse_voting_report_text, parse_individual_voting_records, validate_individual_voting_records)


class PlenaryPageParserTests(unittest.TestCase):
    def test_extracts_session_links_and_script_sources(self):
        html = """
        <html><head><title>Consulta de sessões</title>
        <script src="/assets/app.js"></script></head><body>
        <a href="/sessao-plenaria/24249/">50ª Sessão Extraordinária</a>
        <a href="/sessao-plenaria/24249/ordem-do-dia/">Ordem do Dia</a>
        <a href="https://example.org/documento">Documento</a>
        </body></html>
        """
        parsed = parse_page(html, "https://www.al.sp.gov.br/sessao-plenaria/pesquisa/")
        self.assertEqual(parsed["title"], "Consulta de sessões")
        self.assertEqual(len(parsed["links"]), 3)
        self.assertEqual(parsed["links"][0]["url"], "https://www.al.sp.gov.br/sessao-plenaria/24249/")
        self.assertEqual(parsed["scripts"], ["https://www.al.sp.gov.br/assets/app.js"])

    def test_resolves_relative_links(self):
        parsed = parse_page('<a href="../documento.pdf">Abrir documento</a>',
                            "https://www.al.sp.gov.br/sessao-plenaria/24249/")
        self.assertEqual(parsed["links"][0]["url"],
                         "https://www.al.sp.gov.br/sessao-plenaria/documento.pdf")

    def test_extracts_relevant_routes_from_spa_bundle(self):
        source = 'const a="/api/sessao-plenaria"; const b="/votacoes/nominais"; const c="/assets/logo.svg";'
        routes = extract_bundle_routes(source)
        self.assertIn("/api/sessao-plenaria", routes)
        self.assertIn("/votacoes/nominais", routes)
        self.assertNotIn("/assets/logo.svg", routes)

    def test_parses_official_voting_report_scoreboard(self):
        text = """
Assembleia Legislativa do Estado de São Paulo
Relatório de Verificação de Votação
PL 863/26 EMENDAS

48 ª Sessão Extraordinária de 16/12/2026 às 18:42:00
Votos Sim             68
Votos Não              0
Abstenção              0
Em Branco              0              Aprovado
Presidente             1
Total                 69
"""
        parsed = parse_voting_report_text(text)
        self.assertEqual(parsed["title"], "PL 863/26 EMENDAS")
        self.assertEqual(parsed["session"], "48ª Sessão Extraordinária")
        self.assertEqual(parsed["session_date"], "16/12/2026")
        self.assertEqual(parsed["session_time"], "18:42:00")
        self.assertEqual(parsed["votes_yes"], 68)
        self.assertEqual(parsed["votes_no"], 0)
        self.assertEqual(parsed["abstentions"], 0)
        self.assertEqual(parsed["blank_votes"], 0)
        self.assertEqual(parsed["president_votes"], 1)
        self.assertEqual(parsed["total_votes"], 69)
        self.assertEqual(parsed["result"], "Aprovado")


    def test_extracts_both_columns_of_individual_votes_and_reconciles_scoreboard(self):
        text = """Parlamentar                          Partido       Voto                Parlamentar                          Partido     Voto
L  ANA CAROLINA SERRA                FED PSDB/CIDSim                     BRUNO ZAMBELLI                     PL           Não
   CARLOS GIANNAZI                   FED PSOL/REDENão                    CONTE LOPES                        PL           Obstrução
   PAULA B. FEMINISTA                FED PSOL/REDESim                    ANDRÉ DO PRADO                     PL           ---
Votos Sim             2
Votos Não             2
Abstenção             0
Total                 5
"""
        records = parse_individual_voting_records(text)
        self.assertEqual(len(records), 6)
        self.assertEqual(records[0]["name"], "ANA CAROLINA SERRA")
        self.assertEqual(records[0]["marker"], "L")
        self.assertEqual(records[0]["party"], "FED PSDB/CID")
        self.assertEqual(records[0]["vote"], "Sim")
        self.assertEqual(records[1]["name"], "BRUNO ZAMBELLI")
        scoreboard = {"votes_yes": 2, "votes_no": 2, "abstentions": 0}
        validation = validate_individual_voting_records(records, scoreboard)
        self.assertTrue(validation["scoreboard_consistent"])
        self.assertEqual(validation["counts"]["obstruction"], 1)
        self.assertEqual(validation["counts"]["no_record"], 1)


if __name__ == "__main__":
    unittest.main()
