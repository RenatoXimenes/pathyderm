"""Pipelines.errors tests — typed codes."""

from __future__ import annotations

from pathyderm.pipelines import errors as err_codes


def test_all_codes_are_strings():
    """Constants must be strings (see wire/audit as string)."""
    for code in err_codes.ALL_CODES:
        assert isinstance(code, str)


def test_all_codes_unique():
    """No duplicate codes — frozenset ensures uniqueness."""
    assert len(err_codes.ALL_CODES) == 12  # adjust if add


def test_naming_convention_prefixes():
    """Codes follow docstring prefix convention."""
    cancellation = {err_codes.CANCELLED, err_codes.TIMEOUT}
    config = {err_codes.CONFIG_ERROR, err_codes.CONFIG_MISSING_RESOURCE}
    provider = {
        err_codes.PROVIDER_ERROR,
        err_codes.PROVIDER_AUTH_ERROR,
        err_codes.PROVIDER_RATE_LIMIT,
        err_codes.PROVIDER_QUOTA_EXCEEDED,
    }
    parse = {err_codes.PARSE_ERROR}
    legacy = {err_codes.LEGACY_EXCEPTION}
    validation = {
        err_codes.VALIDATION_NO_EVIDENCE,
        err_codes.VALIDATION_NO_CITATIONS,
    }

    assert cancellation | config | provider | parse | legacy | validation == err_codes.ALL_CODES


def test_specific_codes_exist():
    """Smoke test: Common codes referenced in adapter/protocol."""
    assert err_codes.CANCELLED == "cancelled"
    assert err_codes.CONFIG_ERROR == "config_error"
    assert err_codes.LEGACY_EXCEPTION == "legacy_exception"
    assert err_codes.PROVIDER_ERROR == "provider_error"
