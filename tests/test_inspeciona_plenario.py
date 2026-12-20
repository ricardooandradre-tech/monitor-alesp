import unittest
from unittest.mock import patch

from scripts.inspeciona_plenario import (extract_bundle_routes, parse_page, parse_voting_report_text, parse_individual_voting_records, validate_individual_voting_records, build_normalized_voting_records, fetch_recent_session_pages, summarize_session_vote_coverage, extract_session_decisions, collect_proposal_ids, attach_proposal_metadata)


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


    def test_normalizes_vote_with_official_session_and_proposal_metadata(self):
        sessions = [{
            "payload": {
                "id": 24240, "titulo": "46ª Sessão Extraordinária",
                "numero": 46, "tipo": {"nome": "Sessão Extraordinária"},
                "situacao": {"nome": "Encerrada"},
                "dtInicio": "2026-12-15T16:50", "dtFim": "2026-12-15T20:00",
                "legislatura": {"nuLegislatura": 20},
            }
        }]
        documents = [{
            "session_id": 24240, "proposal_id": 1000688666,
            "proposal_type": "Projeto de Lei", "proposal_number": 413,
            "proposal_year": 2026, "proposal_ementa": "Projeto de exemplo",
            "vote_description": "REQ. MÉTODO DE VOTAÇÃO PL 413/26",
            "url": "https://www.al.sp.gov.br/legis/docs/exemplo.pdf",
            "parsed_report": {
                "votes_yes": 45, "votes_no": 0, "abstentions": 0,
                "blank_votes": 0, "total_votes": 46, "result": "Aprovado",
                "individual_voting": {"individual_count": 94, "scoreboard_consistent": True},
                "individual_records": [{"name": "Deputado Exemplo", "vote": "Sim"}],
            },
        }]
        records = build_normalized_voting_records(sessions, documents)
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record["session_title"], "46ª Sessão Extraordinária")
        self.assertEqual(record["session_start"], "2026-12-15T16:50")
        self.assertEqual(record["proposal_number"], 413)
        self.assertEqual(record["vote_category"], "procedural_request")
        self.assertEqual(record["scoreboard"]["votes_yes"], 45)
        self.assertTrue(record["individual_voting"]["scoreboard_consistent"])
        self.assertEqual(record["individual_records"][0]["name"], "Deputado Exemplo")


    def test_amendment_vote_mentioning_method_is_not_procedural_request(self):
        sessions = [{
            "payload": {
                "id": 24246, "titulo": "48ª Sessão Extraordinária",
                "numero": 48, "tipo": {"nome": "Sessão Extraordinária"},
                "situacao": {"nome": "Encerrada"},
                "dtInicio": "2026-12-16T16:38",
                "ementa": "A sessão deliberou sobre matérias.",
            }
        }]
        documents = [{
            "session_id": 24246, "proposal_id": 1100004484,
            "proposal_type": "Projeto de Lei", "proposal_number": 863,
            "proposal_year": 2026, "proposal_ementa": "Orça a Receita e fixa a Despesa.",
            "vote_description": "PL 863/26 Emendas e subemendas especificadas no Item 2 do método de votação",
            "parsed_report": {"individual_records": []},
        }]
        record = build_normalized_voting_records(sessions, documents)[0]
        self.assertEqual(record["vote_category"], "substantive_or_amendment_vote")
        self.assertEqual(record["session_summary"], "A sessão deliberou sobre matérias.")


    def test_extracts_multiple_decisions_from_session_ementa_rows(self):
        session_ementas = [{
            "payload": [{
                "idSessao": 42, "data": "2026-12-19 10:00:00",
                "nomeOrador": "Presidente", "expediente": "ORDEM DO DIA",
                "ementa": 'Coloca em votação e declara aprovado o <a href="/propositura/123">PL 10/26</a>. Coloca em votação e declara rejeitada a emenda ao <a href="/propositura/124">PL 11/26</a>.',
            }]
        }]
        details = [{"payload": {"id": 42, "titulo": "Sessão Extraordinária"}}]
        decisions = extract_session_decisions(session_ementas, details)
        self.assertEqual(len(decisions), 2)
        self.assertEqual([item["outcome"] for item in decisions], ["aprovado", "rejeitada"])
        self.assertEqual(decisions[0]["proposals"][0]["proposal_id"], 123)
        self.assertEqual(decisions[0]["session_title"], "Sessão Extraordinária")
        self.assertFalse(decisions[0]["nominal_individual_votes_available"])

    def test_method_of_voting_request_is_separately_classified(self):
        rows = [{"payload": [{
            "idSessao": 7,
            "ementa": 'Coloca em votação e declara aprovado o requerimento de método de votação ao <a href="/propositura/123">PL 10/26</a>. Coloca em votação e declara aprovado o <a href="/propositura/123">PL 10/26</a>, salvo emendas.',
        }]}]
        decisions = extract_session_decisions(rows)
        self.assertEqual(len(decisions), 2)
        self.assertEqual(decisions[0]["decision_type"], "procedural")
        self.assertEqual(decisions[1]["decision_type"], "substantive_or_amendment")


    def test_limits_proposals_to_the_voted_sentence(self):
        rows = [{"payload": [{
            "idSessao": 9, "data": "2026-12-17 17:17:25",
            "nomeOrador": "Presidente",
            "ementa": 'Encerra a discussão, coloca em votação e declara aprovada a Redação Final do <a href="/propositura/1100004484">PL 863/2026</a>. Informa que também foi aprovada a Redação Final do <a href="/propositura/1100006963">PDL 25/26</a>.',
        }]}]
        decisions = extract_session_decisions(rows)
        self.assertEqual(len(decisions), 1)
        self.assertEqual([p["proposal_id"] for p in decisions[0]["proposals"]], [1100004484])

    def test_does_not_split_on_abbreviation_inside_voting_sentence(self):
        rows = [{"payload": [{
            "idSessao": 11,
            "ementa": 'Coloca em votação e declara rejeitada a parte destacada constante do art. 3º do <a href="/propositura/1000540714">PL 1728/23</a>. Encerra a discussão.',
        }]}]
        decisions = extract_session_decisions(rows)
        self.assertEqual(len(decisions), 1)
        self.assertEqual(decisions[0]["proposals"][0]["proposal_id"], 1000540714)


    def test_excludes_proposals_declared_prejudiced(self):
        rows = [{"payload": [{
            "idSessao": 10,
            "ementa": 'Coloca em votação e declara aprovado o <a href="/propositura/1000625966">PL 900/25</a>, restando prejudicado o <a href="/propositura/1000373959">PL 358/21</a>.',
        }]}]
        decisions = extract_session_decisions(rows)
        self.assertEqual(len(decisions), 1)
        self.assertEqual([p["proposal_id"] for p in decisions[0]["proposals"]], [1000625966])


    def test_attaches_official_proposal_metadata_to_session_decisions(self):
        decisions = [{"proposals": [
            {"proposal_id": 123, "reference": "PL 10/26"},
            {"proposal_id": 456, "reference": "PL 11/26"},
        ]}]
        details = [{
            "proposal_id": 123,
            "detail_endpoint": {"http_status": 200, "payload": {
                "idProcesso": 123, "descricao": "Projeto de Lei 10/2026",
                "resumo": "Cria equipamento público municipal.",
                "tipoProcesso": "Projeto de Lei", "numeroProcesso": 10,
                "anoProcesso": 2026, "autores": [{"nome": "Deputada X", "partido": "PT"}],
                "indexadores": [{"txTesauro": "SAÚDE"}],
                "flPropositura": True, "etapa": "Comissão",
                "ultimaTramitacao": "Distribuído à comissão.",
                "transformadoNorma": False, "descricaoNorma": None,
                "flPossuiVotacaoPlenario": True,
                "flPossuiVotacaoComissao": False,
            }},
        }]
        enriched = attach_proposal_metadata(decisions, details)
        metadata = enriched[0]["proposals"][0]["official_metadata"]
        self.assertEqual(metadata["summary"], "Cria equipamento público municipal.")
        self.assertEqual(metadata["authors"], [{"name": "Deputada X", "party": "PT"}])
        self.assertEqual(metadata["indexers"], ["SAÚDE"])
        self.assertIsNone(enriched[0]["proposals"][1].get("official_metadata"))

    def test_collects_unique_proposal_ids_with_limit(self):
        decisions = [{"proposals": [
            {"proposal_id": "101"}, {"proposal_id": 102},
        ]}, {"proposals": [{"proposal_id": 101}, {"proposal_id": "bad"}]}]
        votes = [{"proposal_id": 103}, {"proposal_id": 104}]
        self.assertEqual(collect_proposal_ids(decisions, votes, limit=3), [101, 102, 103])


    def test_fetches_all_pages_for_recent_session_window(self):
        responses = [
            {"http_status": 200, "payload": {
                "content": [{"id": 10}, {"id": 9}],
                "totalPages": 2, "last": False,
            }},
            {"http_status": 200, "payload": {
                "content": [{"id": 8}],
                "totalPages": 2, "last": True,
            }},
        ]
        with patch("scripts.inspeciona_plenario.fetch_json_probe",
                   side_effect=responses) as fetch:
            result = fetch_recent_session_pages(
                "https://api.example", "2026-12-15", "2026-12-19",
                page_size=2, max_pages=5,
            )
        self.assertEqual(result["pages_requested"], 2)
        self.assertEqual([item["id"] for item in result["records"]], [10, 9, 8])
        self.assertFalse(result["page_limit_reached"])
        self.assertIn("page=0", fetch.call_args_list[0].args[0])
        self.assertIn("dataInicial=2026-12-15", fetch.call_args_list[0].args[0])
        self.assertIn("page=1", fetch.call_args_list[1].args[0])

    def test_recent_session_pagination_deduplicates_records(self):
        responses = [
            {"payload": {"content": [{"id": 10}], "totalPages": 2, "last": False}},
            {"payload": {"content": [{"id": 10}, {"id": 9}],
                         "totalPages": 2, "last": True}},
        ]
        with patch("scripts.inspeciona_plenario.fetch_json_probe",
                   side_effect=responses):
            result = fetch_recent_session_pages(
                "https://api.example", "2026-12-15", "2026-12-19",
                page_size=2, max_pages=5,
            )
        self.assertEqual([item["id"] for item in result["records"]], [10, 9])



    def test_summarizes_nominal_vote_coverage_without_claiming_symbolic_absence(self):
        sessions = [
            {"payload": {"id": 1, "titulo": "Sessão A", "dtInicio": "2026-12-18",
                         "situacao": "Encerrada"}},
            {"payload": {"id": 2, "titulo": "Sessão B", "dtInicio": "2026-12-19",
                         "situacao": "Levantada"}},
        ]
        votes = [
            {"payload": [{"idSessao": 1, "urlArquivoPrincipal": "a.pdf"}]},
            {"payload": []},
        ]
        documents = [{
            "session_id": 1,
            "parsed_report": {"individual_voting": {"scoreboard_consistent": True}},
        }]
        summary = summarize_session_vote_coverage(sessions, votes, documents)
        self.assertEqual(summary["sessions_checked"], 2)
        self.assertEqual(summary["sessions_with_nominal_vote_records"], 1)
        self.assertEqual(summary["nominal_vote_records"], 1)
        self.assertEqual(summary["pdfs_downloaded"], 1)
        self.assertIn("does_not_prove_no_symbolic_vote",
                      summary["by_session"][1]["coverage_note"])



if __name__ == "__main__":
    unittest.main()
