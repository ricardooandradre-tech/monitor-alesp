import unittest

from scripts.classificador_territorial import classify_territorial_impact


class TerritorialClassifierTests(unittest.TestCase):
    def classify(self, summary):
        return classify_territorial_impact({
            "description": "",
            "proposals": [{"official_metadata": {"summary": summary, "indexers": []}}],
        })

    def test_state_of_sao_paulo_is_not_direct(self):
        result = self.classify("Institui política pública no Estado de São Paulo.")
        self.assertEqual(result["classification"], "indirect")

    def test_municipality_of_sao_paulo_is_direct(self):
        result = self.classify("Institui programa no Município de São Paulo.")
        self.assertEqual(result["classification"], "direct")
        self.assertEqual(result["confidence"], "high")

    def test_city_of_sao_paulo_is_direct(self):
        result = self.classify("Cria serviço para a cidade de São Paulo.")
        self.assertEqual(result["classification"], "direct")

    def test_ambiguous_sao_paulo_requires_review(self):
        result = self.classify("Cria programa em São Paulo.")
        self.assertEqual(result["classification"], "needs_review")

    def test_generic_statewide_policy_is_not_direct(self):
        result = self.classify("Institui diretrizes para a rede pública estadual de ensino.")
        self.assertEqual(result["classification"], "indirect")

    def test_alesp_name_does_not_trigger_direct(self):
        result = self.classify("Regulamenta atividade no âmbito da Assembleia Legislativa do Estado de São Paulo.")
        self.assertEqual(result["classification"], "indirect")


if __name__ == "__main__":
    unittest.main()
