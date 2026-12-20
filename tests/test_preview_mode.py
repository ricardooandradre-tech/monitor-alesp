import unittest
from coletor import build_preview_message

class PreviewModeTests(unittest.TestCase):
    def test_preview_says_it_does_not_send(self):
        run = {"summary": {"ok": 7, "total": 7}, "capital_filter_summary": {"capital_propositura_candidates": []}}
        message = build_preview_message(run, [], None)
        self.assertIn("PRÉVIA — Monitor ALESP", message)
        self.assertIn("Fontes oficiais: 7/7 OK", message)
        self.assertIn("nenhuma mensagem foi enviada ao Telegram", message)

    def test_preview_includes_pending_event(self):
        run = {"summary": {"ok": 7, "total": 7}, "capital_filter_summary": {"capital_propositura_candidates": []}}
        pending = [{"kind": "Parecer", "date": "20/12/2026", "text": "Parecer favorável.", "key": "parecer:1:2"}]
        message = build_preview_message(run, pending, None)
        self.assertIn("[PARECER RELEVANTE] 20/12/2026", message)
        self.assertIn("nenhuma mensagem foi enviada ao Telegram", message)

if __name__ == "__main__":
    unittest.main()
