import unittest

from gera_resumo_diario import build_daily_digest, render_markdown, simplify_ementa


class DailyDigestTests(unittest.TestCase):
    def test_includes_project_author_result_and_vote_breakdown(self):
        report = {
            "collected_at": "2026-12-19T09:00:00-03:00",
            "voting_audit": {"records": [{
                "app_id": "Nominal-1",
                "date": "19/12/2026",
                "title": "Votação Nominal para PL 10/2026",
                "result": "Aprovado",
                "vote_type": "nominal",
                "summary": {"Sim": 2, "Não": 1, "Abstenção": 1},
                "votes": [
                    {"vereador": "A", "partido": "PT", "voto": "Sim"},
                    {"vereador": "B", "partido": "PL", "voto": "Sim"},
                    {"vereador": "C", "partido": "MDB", "voto": "Não"},
                    {"vereador": "D", "partido": "PSOL", "voto": "Abstenção"},
                ],
            }]},
            "vote_alert_candidates": {"records": [{
                "app_id": "Nominal-1",
                "matter_identity": {"label": "PL 10/2026"},
                "ementa": "Institui política municipal.",
                "autores": ["Vereador X", "Vereadora Y"],
            }]},
        }
        digest = build_daily_digest(report)
        vote = digest["days"]["2026-12-19"]["votes"][0]
        self.assertEqual(vote["matter"], "PL 10/2026")
        self.assertEqual(vote["authors"], ["Vereador X", "Vereadora Y"])
        self.assertEqual(vote["counts"]["A favor"]["party_counts"], {"PL": 1, "PT": 1})
        self.assertEqual(vote["counts"]["Contra"]["party_counts"], {"MDB": 1})
        self.assertEqual(vote["counts"]["Abstenções"]["party_counts"], {"PSOL": 1})
        
        output = render_markdown(digest)
        self.assertIn("**Autor(es):** Vereador X, Vereadora Y", output)
        self.assertIn("**A favor:** PL: 1, PT: 1", output)
        self.assertIn("**Contra:** MDB: 1", output)
        self.assertIn("**Abstenções:** PSOL: 1", output)

    def test_symbolic_vote_does_not_invent_individual_names(self):
        report = {
            "voting_audit": {"records": [{
                "app_id": "symbolic",
                "date": "19/12/2026",
                "title": "Votação simbólica PL 20/2026",
                "result": "Aprovado",
                "vote_type": "symbolic",
                "summary": {"Sim": 30, "Não": 0, "Abstenção": 0},
                "votes": [],
            }]},
        }
        vote = build_daily_digest(report)["days"]["2026-12-19"]["votes"][0]
        self.assertIsNone(vote["counts"]["A favor"]["count"])
        output = render_markdown({"generated_at": None, "days": {"2026-12-19": {"votes": [vote]}}})
        self.assertIn("**Distribuição por partido:** não disponível na fonte", output)
        self.assertNotIn("**A favor:** 0", output)

    def test_ignores_procedural_votes_without_project_identity(self):
        report = {
            "voting_audit": {"records": [{
                "app_id": "procedural",
                "date": "19/12/2026",
                "title": "Votação Nominal para prorrogação da sessão",
                "result": "Aprovado",
                "vote_type": "nominal",
                "summary": {"Sim": 20, "Não": 10},
                "votes": [],
            }]},
        }
        self.assertEqual(build_daily_digest(report)["days"], {})

    def test_excludes_project_vote_that_is_only_an_approved_postponement(self):
        report = {
            "voting_audit": {"records": [{
                "app_id": "postponement",
                "date": "16/12/2026",
                "title": "Votação Nominal para Adiamento do PL 861/2026, do Executivo",
                "result": "Aprovado",
                "vote_type": "nominal",
                "summary": {"Sim": 27, "Não": 14},
                "votes": [],
            }]},
            "vote_alert_candidates": {"records": [{
                "app_id": "postponement",
                "alert_status": "excluded_procedural",
                "matter_identity": {"label": "PL 861/2026"},
                "ementa": "Autoriza a alienação de área pública municipal.",
                "autores": ["RICARDO NUNES"],
            }]},
        }
        self.assertEqual(build_daily_digest(report)["days"], {})

    def test_fills_missing_official_metadata_for_plo_1_2023(self):
        report = {
            "voting_audit": {"records": [{
                "app_id": "plo1",
                "date": "16/12/2026",
                "title": "Votação Nominal para PLO 1 /2023",
                "result": "Pendente de Votação",
                "vote_type": "nominal",
                "summary": {"Sim": 36, "Não": 6, "Abstenção": 1},
                "votes": [],
            }]},
        }
        vote = build_daily_digest(report)["days"]["2026-12-16"]["votes"][0]
        self.assertEqual(vote["authors"], [
            "REIS", "JOÃO ANANIAS", "HÉLIO RODRIGUES", "PROFESSOR TONINHO VESPOLI"
        ])
        self.assertIn("aposentados e pensionistas", vote["summary"])

    def test_simplifies_common_ementa_openings(self):
        self.assertEqual(
            simplify_ementa("Institui o Sistema Municipal de Cultura de São Paulo e dá outras providências."),
            "Institui o Sistema Municipal de Cultura de São Paulo."
        )
        self.assertEqual(
            simplify_ementa(
                "Dispõe sobre medidas de proteção social e readequação de débitos e, e dá outras providências."
            ),
            "Dispõe sobre medidas de proteção social e readequação de débitos."
        )
        self.assertEqual(
            simplify_ementa("Institui programa municipal,\\n cria diretrizes e dá outras providências."),
            "Institui programa municipal, cria diretrizes."
        )
        self.assertIsNone(simplify_ementa(None))


if __name__ == "__main__":
    unittest.main()
