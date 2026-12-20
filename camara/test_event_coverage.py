import json
import unittest

from coletor_camara import audit_events


class EventCoverageTests(unittest.TestCase):
    def test_preserves_unclassified_matter_events(self):
        payload = json.dumps([{
            "Sigla": "REQ",
            "Numero": "123",
            "Ano": "2026",
            "Ementa": "Requer informações sobre serviço municipal.",
            "Eventos": [{
                "Data": "2026-12-19T10:00:00",
                "Descricao": "Matéria encaminhada para providências administrativas."
            }]
        }]).encode("utf-8")

        result = audit_events(payload)
        self.assertEqual(result["classified_events"], 1)
        self.assertEqual(result["counts"]["outro"], 1)
        record = result["categories"]["outro"][0]
        self.assertEqual(record["type"], "REQ")
        self.assertEqual(record["number"], "123")
        self.assertEqual(record["description"], "Matéria encaminhada para providências administrativas.")


if __name__ == "__main__":
    unittest.main()
