import unittest

import coletor


class CapitalFilterTests(unittest.TestCase):
    def test_links_committee_event_to_capital_bill_by_document_id(self):
        events = [
            {
                "key": "propositura:123456",
                "kind": "Nova propositura",
                "text": "PL 100/2026 — Reforma de equipamento público no Município de São Paulo [documento 123456]",
            },
            {
                "key": "deliberacao:10:123456:1",
                "kind": "Deliberação em comissão",
                "text": "Processo 123456: aprovado (reunião 10)",
            },
        ]

        filtered, summary = coletor.filter_capital_events(events)

        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0]["key"], "deliberacao:10:123456:1")
        self.assertEqual(filtered[0]["capital_classification"], "direto_capital")
        self.assertEqual(summary["capital_direct"], 1)

    def test_links_committee_vote_to_capital_bill_by_process_id(self):
        events = [
            {
                "key": "propositura:987",
                "kind": "Nova propositura",
                "text": "PL 101/2026 — intervenção na capital paulista [documento 987]",
            },
            {
                "key": "votacao:20:987",
                "kind": "Votação em comissão",
                "text": "Processo 987; reunião 20. Sim: 5; Não: 2.",
            },
        ]

        filtered, _ = coletor.filter_capital_events(events)

        self.assertEqual([item["key"] for item in filtered], ["votacao:20:987"])

    def test_does_not_link_unrelated_process(self):
        events = [
            {
                "key": "propositura:123",
                "kind": "Nova propositura",
                "text": "PL 100/2026 — obra no Município de São Paulo [documento 123]",
            },
            {
                "key": "parecer:1:999",
                "kind": "Parecer",
                "text": "Processo 999: parecer favorável; comissão CCJR.",
            },
        ]

        filtered, _ = coletor.filter_capital_events(events)

        self.assertEqual(filtered, [])


    def test_reports_capital_propositura_without_sending_it_as_alert(self):
        events = [
            {
                "key": "propositura:1100007447",
                "date": "18/12/2026",
                "kind": "Nova propositura",
                "text": "16737/2026 — Indica providências para sanar infiltrações no Hospital Universitário da USP (HU-USP) [documento 1100007447]",
            }
        ]

        filtered, summary = coletor.filter_capital_events(events)

        self.assertEqual(filtered, [])
        self.assertEqual(summary["capital_proposituras_detected"], 1)
        self.assertEqual(summary["capital_propositura_candidates"][0]["classification"], "direto_capital")
        self.assertEqual(summary["excluded_from_telegram"], 1)

    def test_keeps_explicit_capital_reference_without_link(self):
        events = [
            {
                "key": "parecer:2:3",
                "kind": "Parecer",
                "text": "Processo 3: parecer sobre serviço na cidade de São Paulo; comissão CCJR.",
            }
        ]

        filtered, _ = coletor.filter_capital_events(events)

        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0]["capital_classification"], "direto_capital")


    def test_alert_sort_key_handles_invalid_date(self):
        from datetime import date

        fallback = date(2026, 12, 19)
        event = {"date": "data inválida", "kind": "Parecer"}

        self.assertEqual(coletor.event_sort_key(event, fallback), (0, fallback))

    def test_pending_alerts_are_sorted_by_kind_then_date(self):
        from datetime import date

        fallback = date(2026, 12, 19)
        events = [
            {"key": "vote", "kind": "Votação em comissão", "date": "18/12/2026"},
            {"key": "late_opinion", "kind": "Parecer", "date": "19/12/2026"},
            {"key": "early_opinion", "kind": "Parecer", "date": "17/12/2026"},
            {"key": "decision", "kind": "Deliberação em comissão", "date": "18/12/2026"},
        ]

        ordered = coletor.sort_pending_events(events, fallback)

        self.assertEqual(
            [event["key"] for event in ordered],
            ["early_opinion", "late_opinion", "decision", "vote"],
        )


if __name__ == "__main__":
    unittest.main()
