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
                "promovente": ["Vereador X"],
                "autores": ["Vereador X", "Vereadora Y"],
                "subscritores": ["Vereador Z"],
            }]},
        }
        digest = build_daily_digest(report)
        day = digest["days"]["2026-12-19"]
        self.assertEqual(len(day["votes"]), 3)
        nominal = day["votes"][0]
        self.assertEqual(nominal["matter"], "PL 10/2026")
        self.assertEqual(nominal["ementa"], "Trata de assunto municipal.")
        self.assertEqual(nominal["authors"], ["Vereador X", "Vereadora Y"])
        self.assertEqual(nominal["subscribers"], ["Vereador Z"])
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

    def test_reports_missing_daily_vote_file_without_claiming_no_vote(self):
        report = {
            "collected_at": "2026-12-19T09:00:00-03:00",
            "window_start": "2026-12-19",
            "voting_audit": {"daily_status": [{
                "date": "19_12_2026", "status": "not_found",
                "http_status": 404, "entries": 0,
            }]},
            "sources": {
                "eventos_2026-12-19": {
                    "status": "ok", "item_count": 0,
                }
            },
        }
        digest = build_daily_digest(report, transcript_audit={"records": []})
        day = digest["days"]["2026-12-19"]
        self.assertEqual(day["vote_source_status"]["status"], "not_found")
        markdown = render_markdown(digest)
        self.assertIn("HTTP 404", markdown)
        self.assertIn("não comprova, isoladamente", markdown)

    def test_includes_committee_routings_and_opinion_metadata(self):
        report = {
            "collected_at": "2026-12-19T09:00:00-03:00",
            "window_start": "2026-12-19",
            "committee_activity_records": [{
                "type": "PL", "number": "595", "year": "2023",
                "ementa": "Institui política municipal.",
                "authors": ["Vereador A"],
                "committee_assignments": [{
                    "forwarding_date": "2026-12-16T10:00:00",
                    "commission_code": "FIN",
                    "commission": "Comissão de Finanças",
                    "rapporteur": "Vereadora A",
                    "opinion_date_metadata": "2026-12-16T10:30:00",
                    "conclusion_metadata": "FAVORÁVEL",
                    "report_number": "2458", "report_year": "2026",
                }],
                "committee_deliberations": ["Favorável em reunião da comissão."],
                "source_url": "https://example.test/committee",
            }],
        }
        digest = build_daily_digest(report, transcript_audit={"records": []})
        day = digest["days"]["2026-12-16"]
        self.assertEqual(len(day["committee_routings"]), 1)
        self.assertEqual(len(day["committee_opinions"]), 1)
        self.assertEqual(len(digest["undated_committee_deliberations"]), 1)
        markdown = render_markdown(digest)
        self.assertIn("Encaminhamentos às comissões", markdown)
        self.assertIn("Pareceres registrados no cadastro", markdown)
        self.assertIn("FAVORÁVEL", markdown)
        self.assertIn("não comprovam, isoladamente", markdown)
        self.assertIn("Deliberações de comissão sem data explícita", markdown)

    def test_includes_unclassified_events_and_published_transcripts(self):
        report = {
            "collected_at": "2026-12-19T09:00:00-03:00",
            "window_start": "2026-12-19",
            "event_audits": {"2026-12-19": {"categories": {
                "outro": [{
                    "type": "REQ", "number": "10", "year": "2026",
                    "summary": "Requer informações.",
                    "description": "Encaminhado para providências.",
                    "event_recorded_at": "2026-12-19T10:00:00",
                }]
            }}},
        }
        transcript_audit = {"records": [{
            "date": "2026-12-19",
            "session": "195ª Sessão Ordinária",
            "transcript_status": "ok",
            "speakers": ["Vereador A"],
            "excerpt": "Trecho da sessão.",
            "transcript_url": "https://example.test/transcript",
        }]}
        digest = build_daily_digest(report, transcript_audit=transcript_audit)
        day = digest["days"]["2026-12-19"]
        self.assertEqual(len(day["other_events"]), 1)
        self.assertEqual(len(day["transcripts"]), 1)
        markdown = render_markdown(digest)
        self.assertIn("Registro taquigráfico", markdown)
        self.assertIn("Transcrição integral", markdown)
        self.assertIn("Encaminhado para providências", markdown)

    def test_includes_session_schedule_and_agenda_as_distinct_from_votes(self):
        report = {
            "collected_at": "2026-12-19T09:00:00-03:00",
            "window_start": "2026-12-17",
            "voting_audit": {"records": [{
                "app_id": "symbolic-test", "date": "18/12/2026",
                "title": "Votação simbólica PL 10/2026", "result": "Aprovado",
                "vote_type": "symbolic", "summary": {}, "votes": [],
            }]},
            "recent_sessions": [{
                "key": "123", "session": "194ª Sessão Ordinária",
                "date": "2026-12-18", "status": "Prevista",
                "speakers": "Vereadora A",
                "agenda": [{
                    "type": "PL", "number": "10", "year": "2026",
                    "ementa": "Institui política municipal."
                }],
                "extended_agenda": {
                    "status": "ok",
                    "source_url": "https://example.test/agenda",
                    "data": {
                        "sessao": "194ª Sessão Ordinária",
                        "status": "Prevista",
                        "oradores": "Vereadora A",
                        "projetos": [{
                            "tipo": "PL", "numero": 10, "ano": 2026,
                            "ementa": "Institui política municipal.",
                            "autores": [{"nome": "Vereador A"}],
                            "fase": "Aprovado em 1ª Discussão",
                            "faseNaData": "FASE DA DISCUSSÃO E VOTAÇÃO: 1ª",
                        }]
                    }
                }
            }]
        }
        digest = build_daily_digest(report)
        session = digest["days"]["2026-12-18"]["sessions"][0]
        self.assertEqual(session["status"], "Prevista")
        self.assertTrue(digest["days"]["2026-12-18"]["source_observations"])
        self.assertEqual(session["agenda"][0]["type"], "PL")
        self.assertEqual(session["agenda"][0]["ementa"], "Institui política municipal.")
        self.assertEqual(session["agenda"][0]["authors"], ["Vereador A"])
        self.assertEqual(session["agenda"][0]["plain_language_summary"], "Em linguagem simples: a proposta cria política municipal.")
        markdown = render_markdown(digest)
        self.assertIn("pauta oficial da sessão", markdown)
        self.assertIn("PL 10/2026", markdown)
        self.assertIn("Em linguagem simples: a proposta cria política municipal.", markdown)
        self.assertIn("Autoria: Vereador A", markdown)
        self.assertIn("Observação de consistência entre fontes", markdown)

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
