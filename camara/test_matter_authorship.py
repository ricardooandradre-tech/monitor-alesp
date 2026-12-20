import json
import unittest
from unittest.mock import patch

from coletor_camara import fetch_matter_authorship, enrich_vote_candidates


class AuthorshipTests(unittest.TestCase):
    @patch("coletor_camara.classify_editorial_priority", return_value="normal")
    @patch("coletor_camara.validate_candidate_vote_type")
    @patch("coletor_camara.fetch_matter_authorship", side_effect=AssertionError("consulta redundante"))
    @patch("coletor_camara.fetch_matter_summary", side_effect=AssertionError("consulta redundante"))
    def test_reuses_committee_project_metadata_without_extra_http_calls(
        self, summary_mock, authorship_mock, validate_mock, priority_mock
    ):
        candidate = {
            "title": "Votação Nominal para PL 123/2026",
            "date": "19/12/2026",
            "index_date": "19/12/2026",
            "result": "Aprovado",
            "vote_type": "nominal",
            "summary": {"Sim": 2, "Não": 1},
            "votes": [],
            "source_url": "https://official.test/vote",
        }
        cache = {
            ("PL", "123", "2026"): {
                "ementa": "Institui política municipal.",
                "promovente": "Executivo",
                "authors": ["Vereador A"],
                "subscribers": ["Vereador B"],
                "source_url": "https://official.test/committee",
            }
        }
        audit = enrich_vote_candidates([candidate], cache)
        self.assertEqual(candidate["ementa"], "Institui política municipal.")
        self.assertEqual(candidate["promovente"], "Executivo")
        self.assertEqual(candidate["autores"], ["Vereador A"])
        self.assertEqual(candidate["subscritores"], ["Vereador B"])
        self.assertEqual(candidate["vote_type_validation_status"], "official_daily_index")
        self.assertEqual(candidate["official_vote_type"], "nominal")
        self.assertEqual(audit["external_summary_queries"], 0)
        self.assertEqual(audit["external_authorship_queries"], 0)
        summary_mock.assert_not_called()
        authorship_mock.assert_not_called()
        validate_mock.assert_not_called()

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
