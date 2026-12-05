"""Tests for entity noise filtering and type inference in parsing.py"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pathyderm.ingestion.parsing import _infer_entity_type, _is_noise_entity_name


class TestIsNoiseEntityName:
    """Tests for _is_noise_entity_name"""

    # --- Should be noise (True) ---

    def test_monetary_values(self):
        assert _is_noise_entity_name("R$ 600,00") is True
        assert _is_noise_entity_name("R$ 30.000,00") is True
        assert _is_noise_entity_name("R$ 209,00") is True
        assert _is_noise_entity_name("R$20.000,00") is True

    def test_process_numbers(self):
        assert _is_noise_entity_name("Nº 0000001-00.2025") is True
        assert _is_noise_entity_name("DOCUMENTO Nº 0000001-00.2025.0.00.0000") is True

    def test_generic_roles(self):
        assert _is_noise_entity_name("SOLICITANTE") is True
        assert _is_noise_entity_name("EMPRESA") is True
        assert _is_noise_entity_name("EMPRESA") is True
        assert _is_noise_entity_name("INSPETOR") is True
        assert _is_noise_entity_name("AUTOR") is True
        assert _is_noise_entity_name("RÉU") is True
        assert _is_noise_entity_name("PACIENTES") is True
        assert _is_noise_entity_name("TESTEMUNHA") is True

    def test_cbo_codes(self):
        assert _is_noise_entity_name("CBO 322205") is True
        assert _is_noise_entity_name("CBO322205") is True

    def test_bank_accounts(self):
        assert _is_noise_entity_name("CONTA: 215011052-5") is True
        assert _is_noise_entity_name("AGÊNCIA: 215") is True

    def test_generic_financial(self):
        assert _is_noise_entity_name("VALOR TOTAL PROVENTOS") is True
        assert _is_noise_entity_name("LÍQUIDO A PAGAR") is True
        assert _is_noise_entity_name("TOTAL DESCONTOS") is True

    def test_dates_and_urls(self):
        assert _is_noise_entity_name("10/10/2023") is True
        assert _is_noise_entity_name("https://example.com") is True

    def test_existing_filters(self):
        assert _is_noise_entity_name("ASSINADO ELETRONICAMENTE") is True
        assert _is_noise_entity_name("DOCUMENTO ASSINADO ELETRONICAMENTE") is True
        assert _is_noise_entity_name("ID ABC123") is True

    # --- Should NOT be noise (False) ---

    def test_person_names_not_noise(self):
        assert _is_noise_entity_name("LUIZA CARLA FERREIRA") is False
        assert _is_noise_entity_name("MARCOS ALBERTO") is False
        assert _is_noise_entity_name("BRENDA OLIVEIRA") is False

    def test_org_names_not_noise(self):
        assert _is_noise_entity_name("ACMEHI") is False
        assert _is_noise_entity_name("REGIONAL ADMINISTRATIVE OFFICE") is False
        assert _is_noise_entity_name("BRB - BANCO DE BRASÍLIA") is False

    def test_law_articles_not_noise(self):
        assert _is_noise_entity_name("ART. 195 DA CLT") is False
        assert _is_noise_entity_name("LEI 8177/91") is False
        assert _is_noise_entity_name("SÚMULA 331 DO TST") is False

    def test_locations_not_noise(self):
        assert _is_noise_entity_name("HOSPITAL REGIONAL DE TAGUATINGA") is False
        assert _is_noise_entity_name("BRASÍLIA/DF") is False

    def test_concepts_not_noise(self):
        assert _is_noise_entity_name("INSALUBRIDADE GRAU MÉDIO") is False
        assert _is_noise_entity_name("HABEAS CORPUS") is False


class TestInferEntityType:
    """Tests for _infer_entity_type"""

    def test_company_suffixes(self):
        assert _infer_entity_type("ACME NETWORKS LTDA", "OUTROS") == "ORGANIZACAO"
        assert _infer_entity_type("EMPRESA S.A", "CONCEITO_TECNICO") == "ORGANIZACAO"

    def test_law_articles(self):
        assert _infer_entity_type("ART. 195 DA CLT", "CONCEITO_TECNICO") == "DOCUMENTO"
        assert _infer_entity_type("ARTIGO 371 DO CPC", "OUTROS") == "DOCUMENTO"

    def test_laws(self):
        assert _infer_entity_type("LEI 8177/91", "CONCEITO_TECNICO") == "DOCUMENTO"
        assert _infer_entity_type("LEI Nº 13.467", "OUTROS") == "DOCUMENTO"

    def test_sumulas_and_decrees(self):
        assert _infer_entity_type("SÚMULA 331 DO TST", "CONCEITO_TECNICO") == "DOCUMENTO"
        assert _infer_entity_type("DECRETO 9571", "OUTROS") == "DOCUMENTO"
        assert _infer_entity_type("PORTARIA 123", "CONCEITO_TECNICO") == "DOCUMENTO"
        assert _infer_entity_type("RESOLUÇÃO 456", "OUTROS") == "DOCUMENTO"

    def test_clt_cpc_cpp(self):
        assert _infer_entity_type("CLT ART. 195", "CONCEITO_TECNICO") == "DOCUMENTO"
        assert _infer_entity_type("CPC ART. 371", "OUTROS") == "DOCUMENTO"

    def test_manuals_and_policies(self):
        assert _infer_entity_type("MANUAL DE INSTALAÇÃO", "OUTROS") == "DOCUMENTO"
        assert _infer_entity_type("POLÍTICA DE SEGURANÇA", "OUTROS") == "DOCUMENTO"

    def test_geographic_suffixes(self):
        assert _infer_entity_type("BRASÍLIA/DF", "ORGANIZACAO") == "LOCALIZACAO"
        assert _infer_entity_type("SÃO PAULO/SP", "OUTROS") == "LOCALIZACAO"

    def test_no_inference_needed(self):
        assert _infer_entity_type("HOSPITAL REGIONAL", "LOCALIZACAO") == "LOCALIZACAO"
        assert _infer_entity_type("ACMEHI", "ORGANIZACAO") == "ORGANIZACAO"

    def test_no_longer_returns_documento_processual(self):
        """Ensure DOCUMENTO_PROCESSUAL is never returned"""
        test_cases = [
            "MANUAL DE INSTALAÇÃO",
            "RELATÓRIO ANUAL",
            "POLÍTICA DE SEGURANÇA",
            "GUIA DO USUÁRIO",
        ]
        for name in test_cases:
            result = _infer_entity_type(name, "OUTROS")
            assert result != "DOCUMENTO_PROCESSUAL", f"{name} returned DOCUMENTO_PROCESSUAL"


if __name__ == "__main__":
    import pytest

    pytest.main([__file__, "-v"])
