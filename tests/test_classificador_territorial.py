import unittest

from scripts.classificador_territorial import classify_territorial_impact, classify_session_decisions


class TerritorialClassifierTests(unittest.TestCase):
    def classify(self, summary):
        return classify_territorial_impact({
            "description": "",
            "proposals": [{"official_metadata": {"summary": summary, "indexers": []}}],
        })

    def test_explicit_statewide_scope_is_indirect(self):
        result = self.classify("A política será aplicada em todo o Estado de São Paulo.")
        self.assertEqual(result["classification"], "indirect")
        self.assertEqual(result["basis"], "proposal.summary")
        self.assertEqual(result["evidence"], "em todo o estado de sao paulo")

    def test_municipality_of_sao_paulo_is_direct(self):
        result = self.classify("Institui programa no Município de São Paulo.")
        self.assertEqual(result["classification"], "direct")
        self.assertEqual(result["confidence"], "high")
        self.assertEqual(result["evidence"], "municipio de sao paulo")

    def test_city_of_sao_paulo_is_direct(self):
        result = self.classify("Cria serviço para a cidade de São Paulo.")
        self.assertEqual(result["classification"], "direct")

    def test_ambiguous_sao_paulo_requires_review(self):
        result = self.classify("Cria programa em São Paulo.")
        self.assertEqual(result["classification"], "needs_review")

    def test_generic_policy_without_geographic_evidence_is_no_evidence(self):
        result = self.classify("Institui diretrizes para a rede pública estadual de ensino.")
        self.assertEqual(result["classification"], "no_evidence")

    def test_alesp_institutional_name_is_not_statewide_scope(self):
        result = self.classify("Regulamenta atividade no âmbito da Assembleia Legislativa do Estado de São Paulo.")
        self.assertEqual(result["classification"], "needs_review")

    def test_capital_alone_is_not_enough(self):
        result = self.classify("Cria programa para atendimento na capital.")
        self.assertEqual(result["classification"], "no_evidence")

    def test_other_municipality_in_state_is_not_sao_paulo_capital(self):
        result = self.classify("Institui serviço no Município de Campinas, Estado de São Paulo.")
        self.assertEqual(result["classification"], "needs_review")


    def test_englobed_decision_does_not_transfer_capital_reference(self):
        decisions = [{
            "description": "Coloca em votação matérias relativas ao Município de São Paulo.",
            "proposals": [
                {"proposal_id": "1", "official_metadata": {"summary": "Programa de saúde municipal."}},
                {"proposal_id": "2", "official_metadata": {"summary": "Política nacional de educação."}},
            ],
        }]
        rows = classify_session_decisions(decisions)[0]["proposals"]
        self.assertEqual(rows[0]["territorial_impact"]["classification"], "no_evidence")
        self.assertEqual(rows[1]["territorial_impact"]["classification"], "no_evidence")

    def test_proposal_classification_does_not_borrow_other_proposal_location(self):
        decisions = [{
            "description": "Coloca em votação duas matérias.",
            "proposals": [
                {"proposal_id": "1", "official_metadata": {"summary": "Programa no Município de São Paulo."}},
                {"proposal_id": "2", "official_metadata": {"summary": "Política nacional de educação."}},
            ],
        }]
        rows = classify_session_decisions(decisions)[0]["proposals"]
        self.assertEqual(rows[0]["territorial_impact"]["classification"], "direct")
        self.assertEqual(rows[1]["territorial_impact"]["classification"], "no_evidence")


if __name__ == "__main__":
    unittest.main()
