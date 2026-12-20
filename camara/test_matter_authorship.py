import json
import unittest
from unittest.mock import patch

from coletor_camara import fetch_matter_authorship


class AuthorshipTests(unittest.TestCase):
    @patch("coletor_camara.fetch_payload")
    def test_extracts_promovente_authors_and_subscribers(self, fetch_payload_mock):
        fetch_payload_mock.return_value = json.dumps({
            "ProjetosAutores": [{
                "Tipo": "PL",
                "Numero": 123,
                "Ano": 2026,
                "Promovente": {"Nome": "Executivo"},
                "Autores": {"Autor": [
                    {"Nome": "Vereador A"},
                    {"Nome": "Vereadora B"},
                ]},
                "Subscritores": {"Autor": [{"Nome": "Vereador C"}]},
            }]
        }).encode("utf-8")

        result = fetch_matter_authorship("PL", "123", "2026")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["promovente"], ["Executivo"])
        self.assertEqual(result["authors"], ["Vereador A", "Vereadora B"])
        self.assertEqual(result["subscribers"], ["Vereador C"])
        fetch_payload_mock.assert_called_once()


if __name__ == "__main__":
    unittest.main()
