import logging

from evatar_framework.core.logging import RedactingFormatter, log_fields


def test_log_formatter_redacts_sensitive_fields(caplog) -> None:
    logger = logging.getLogger("test")
    with caplog.at_level(logging.INFO):
        log_fields(logger, logging.INFO, "handled", transcript="secret", duration_ms=4)
    output = RedactingFormatter().format(caplog.records[0])
    assert "secret" not in output
    assert "[REDACTED]" in output
