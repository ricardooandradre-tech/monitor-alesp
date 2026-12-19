import unittest

from scripts.inspeciona_plenario import parse_page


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


if __name__ == "__main__":
    unittest.main()
