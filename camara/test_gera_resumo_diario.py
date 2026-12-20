import unittest

from gera_resumo_diario import build_daily_digest, render_markdown, simplify_ementa


class DailyDigestTests(unittest.TestCase):
    def test_includes_every_vote_and_groups_individual_positions(self):
        report = {
            "collected_at": "2026-12-19T09:00:00-03:00",
            "window_start": "2026-12-19",
            "voting_audit": {"records": [
                {
                    "app_id": "Nominal-1", "date": "19/12/2026",
                    "title": "Votação Nominal para PL 10/2026",
                    "result": "Aprovado", "vote_type": "nominal",
                    "summary": {"Sim": 2, "Não": 1, "Abstenção": 1},
                    "consistency_status": "match",
                    "votes": [
                        {"vereador": "A", "voto": "Sim"},
                        {"vereador": "B", "voto": "Sim"},
                        {"vereador": "C", "voto": "Não"},
                        {"vereador": "D", "voto": "Abstenção"},
                    ],
                },
                {
                    "app_id": "Simbolica-1", "date": "19/12/2026",
                    "title": "Votação Simbólica para PDL 2/2026",
                    "result": "Aprovado", "vote_type": "symbolic",
                    "summary": {}, "votes": [],
                },
                {
                    "app_id": "Nominal-procedural", "date": "19/12/2026",
                    "title": "Votação Nominal para adiamento",
                    "result": "Rejeitado", "vote_type": "nominal",
                    "summary": {"Sim": 1, "Não": 2},
                    "votes": [], "consistency_status": "match",
                },
            ]},
            "vote_alert_candidates": {"records": [{
                "app_id": "Nominal-1",
                "matter_identity": {"label": "PL 10/2026"},
                "ementa": "Trata de assunto municipal.",
                "promovente": "Vereador X",
            }]},
        }
        digest = build_daily_digest(report)
        day = digest["days"]["2026-12-19"]
        self.assertEqual(len(day["votes"]), 3)
        nominal = day["votes"][0]
        self.assertEqual(nominal["matter"], "PL 10/2026")
        self.assertEqual(nominal["ementa"], "Trata de assunto municipal.")
        self.assertEqual([x["vereador"] for x in nominal["votes"] if x["voto"] == "Não"], ["C"])
        self.assertEqual(day["votes"][1]["vote_type"], "symbolic")
        self.assertEqual(day["votes"][1]["votes"], [])

    def test_separates_deliberations_from_administrative_events(self):
        report = {
            "collected_at": "2026-12-19T09:00:00-03:00",
            "window_start": "2026-12-18",
            "deliberation_audit": {"records": [{
                "type": "PL", "number": "20", "year": "2026",
                "results": ["Aprovado em 1ª Discussão - Sessão Ordinária em 18/12/2026."]
            }]},
            "event_audits": {"2026-12-18": {"categories": {
                "deliberacao_comissao_registrada": [{
                    "type": "PL", "number": "30", "year": "2026",
                    "event_recorded_at": "2026-12-18T14:00:00",
                    "description": "Deliberação pelas Comissões"
                }]
            }}},
        }
        digest = build_daily_digest(report)
        day = digest["days"]["2026-12-18"]
        self.assertEqual(len(day["deliberations"]), 1)
        self.assertEqual(len(day["committee_events"]), 1)
        self.assertIn("não comprova", day["committee_events"][0]["date_semantics"])

    def test_simplifies_common_ementa_openings_without_dropping_scope(self):
        self.assertEqual(
            simplify_ementa("Institui o Sistema Municipal de Cultura de São Paulo e dá outras providências."),
            "Em linguagem simples: a proposta cria o Sistema Municipal de Cultura de São Paulo"
        )
        self.assertEqual(
            simplify_ementa("Altera a Lei nº 13.614, de 2 de julho de 2003."),
            "Em linguagem simples: a proposta muda a Lei nº 13.614, de 2 de julho de 2003."
        )
        self.assertIsNone(simplify_ementa(None))

    def test_markdown_does_not_invent_individual_votes_for_symbolic_vote(self):
        digest = {
            "generated_at": "2026-12-19",
            "days": {"2026-12-19": {
                "votes": [{
                    "matter": "PL 1/2026", "vote_type": "symbolic",
                    "result": "Aprovado", "summary": {}, "votes": [],
                }],
                "deliberations": [], "procedure_events": [],
                "committee_events": [], "published_opinions": [],
            }},
        }
        markdown = render_markdown(digest)
        self.assertIn("Simbólica", markdown)
        self.assertNotIn("**Sim:**", markdown)


if __name__ == "__main__":
    unittest.main()
