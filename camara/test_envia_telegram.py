import unittest

from envia_telegram import build_messages


class TelegramDigestTests(unittest.TestCase):
    def test_message_contains_author_summary_result_and_vote_breakdown(self):
        digest = {
            "days": {"2026-12-16": {"votes": [{
                "matter": "PL 10/2026",
                "authors": ["Vereador A"],
                "summary": "Cria uma política municipal.",
                "result": "Aprovado",
                "vote_type": "nominal",
                "counts": {
                    "A favor": {"count": 2, "names": ["A", "B"]},
                    "Contra": {"count": 1, "names": ["C"]},
                    "Abstenções": {"count": 0, "names": []},
                },
            }]}}
        }
        messages = build_messages(digest, "2026-12-16")
        self.assertEqual(len(messages), 1)
        self.assertIn("PL 10/2026", messages[0])
        self.assertIn("Autor(es): Vereador A", messages[0])
        self.assertIn("Resumo: Cria uma política municipal.", messages[0])
        self.assertIn("Resultado: Aprovado", messages[0])
        self.assertIn("A favor: 2 — A, B", messages[0])
        self.assertIn("Contra: 1 — C", messages[0])
        self.assertIn("Abstenções: 0", messages[0])

    def test_symbolic_vote_discloses_unreported_counts(self):
        digest = {
            "days": {"2026-12-16": {"votes": [{
                "matter": "PL 20/2026",
                "authors": ["Vereador B"],
                "summary": "Institui uma medida.",
                "result": "Aprovado",
                "vote_type": "symbolic",
                "counts": {
                    "A favor": {"count": None, "names": []},
                    "Contra": {"count": None, "names": []},
                    "Abstenções": {"count": None, "names": []},
                },
            }]}}
        }
        message = build_messages(digest, "2026-12-16")[0]
        self.assertIn("Tipo: simbólica", message)
        self.assertIn("A favor: não informado", message)
        self.assertNotIn("A favor: 0", message)

    def test_splits_long_digest_without_exceeding_telegram_limit(self):
        votes = [{
            "matter": f"PL {number}/2026",
            "authors": ["Vereador A"],
            "summary": "Texto de resumo " * 35,
            "result": "Aprovado",
            "vote_type": "symbolic",
            "counts": {
                "A favor": {"count": None, "names": []},
                "Contra": {"count": None, "names": []},
                "Abstenções": {"count": None, "names": []},
            },
        } for number in range(1, 20)]
        messages = build_messages({"days": {"2026-12-16": {"votes": votes}}}, "2026-12-16")
        self.assertGreater(len(messages), 1)
        self.assertTrue(all(len(message) <= 3800 for message in messages))

    def test_missing_date_is_rejected(self):
        with self.assertRaises(ValueError):
            build_messages({"days": {}}, "2026-12-16")


if __name__ == "__main__":
    unittest.main()
