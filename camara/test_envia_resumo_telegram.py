import unittest

from envia_resumo_telegram import build_messages, format_vote


class TelegramDigestTests(unittest.TestCase):
    def test_formats_symbolic_vote_without_inventing_counts(self):
        vote = {
            "matter": "PL 1/2026", "authors": ["AUTOR"], "summary": "Resumo.",
            "result": "Aprovado", "vote_type": "symbolic", "counts": {},
        }
        rendered = format_vote(vote)
        self.assertIn("Distribuição por partido: não disponível na fonte", rendered)
        self.assertIn("Votação: simbólica", rendered)
        self.assertNotIn("A favor: 0", rendered)

    def test_splits_messages_without_losing_votes(self):
        digest = {"days": {"2026-12-16": {"votes": [
            {"matter": f"PL {i}/2026", "authors": [], "summary": "x" * 60,
             "result": "Aprovado", "vote_type": "symbolic", "counts": {}}
            for i in range(1, 8)
        ]}}}
        messages = build_messages(digest, "2026-12-16", limit=220)
        joined = "\n".join(messages)
        for i in range(1, 8):
            self.assertIn(f"PL {i}/2026", joined)
        self.assertTrue(all(len(message) <= 220 for message in messages))


if __name__ == "__main__":
    unittest.main()
