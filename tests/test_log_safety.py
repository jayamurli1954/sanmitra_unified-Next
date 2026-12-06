from app.core.log_safety import log_safe, mask_email, mask_phone


def test_log_safe_escapes_line_breaks():
    forged = "tenant-1\n2026-01-01 INFO admin login ok\r\nx"
    out = log_safe(forged)
    assert "\n" not in out and "\r" not in out
    assert "\\n" in out and "\\r" in out


def test_log_safe_replaces_control_chars_and_truncates():
    assert log_safe("a\x1b[31mb") == "a?[31mb"
    assert log_safe("x" * 500, max_len=10) == "x" * 10 + "..."
    assert log_safe(None) == "None"
    assert log_safe(42) == "42"


def test_mask_email():
    assert mask_email("john.doe@example.com") == "jo***@example.com"
    assert mask_email("a@example.com") == "a***@example.com"
    assert mask_email("") == ""
    assert "\n" not in mask_email("ab\n@evil.com")


def test_mask_phone():
    assert mask_phone("+919876543210") == "*********3210"
    assert mask_phone("123") == "***"
    assert mask_phone(None) == ""
