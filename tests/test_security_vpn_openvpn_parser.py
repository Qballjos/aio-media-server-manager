"""The OpenVPN sanitizer must read lines the way OpenVPN's parse_line does."""

from __future__ import annotations

import pytest

from core.vpn_config import _openvpn_tokens, sanitize_openvpn_profile

BASE = "client\ndev tun\nremote vpn.example.net 1194\n"


def _clean(extra: str) -> tuple[str, list[str]]:
    return sanitize_openvpn_profile(BASE + extra + "auth-user-pass creds.txt\n")


@pytest.mark.parametrize(
    "line",
    [
        "plu\\gin /tmp/evil.so",
        "\\up /bin/sh",
        '"up" /tmp/evil.sh',
        "'plugin' /tmp/evil.so",
        "--plugin /tmp/evil.so",
        "PLUGIN /tmp/evil.so",
        "  \tcon\\fig /tmp/evil.ovpn",
        "setenv opt plugin /tmp/evil.so",
        "setenv opt setenv opt up /tmp/evil.sh",
        'up "/tmp/unterminated.sh',
        "x" * 251 + " plugin /tmp/evil.so",
    ],
)
def test_escaped_quoted_and_hidden_directives_are_dropped(line: str):
    cleaned, dropped = _clean(line + "\n")
    assert "evil" not in cleaned and "unterminated" not in cleaned
    assert dropped
    assert "remote vpn.example.net 1194" in cleaned
    assert "auth-user-pass creds.txt" in cleaned


def test_tokenizer_matches_parse_line():
    assert _openvpn_tokens("plu\\gin a\\ b") == ["plugin", "a b"]
    assert _openvpn_tokens("'pl'ugin x") == ["pl", "ugin", "x"]
    assert _openvpn_tokens("up 'C:\\path' # comment") == ["up", "C:\\path"]
    assert _openvpn_tokens("  ; comment") == []
    assert _openvpn_tokens('up "open') is None
    assert _openvpn_tokens("up trailing\\") is None


def test_close_tag_prefix_ends_inline_block():
    profile = "<ca>\nMIIB\n</ca>#\nplugin /tmp/evil.so\n"
    cleaned, dropped = _clean(profile)
    assert "evil" not in cleaned
    assert "plugin" in dropped
    assert "MIIB" in cleaned


def test_unknown_inline_block_is_dropped_whole():
    cleaned, dropped = _clean("<up>\n/tmp/evil.sh\n</up>\n<plugin>\nx\n</plugin>\n")
    assert "evil" not in cleaned
    assert "<up>" not in cleaned and "<plugin>" not in cleaned
    assert "<up>" in dropped and "<plugin>" in dropped


def test_inline_tag_with_extra_tokens_is_dropped():
    cleaned, dropped = _clean("<ca> extra\nplugin /tmp/evil.so\n")
    assert "evil" not in cleaned
    assert "malformed inline tag" in dropped


def test_connection_block_contents_are_sanitized():
    profile = (
        "<connection>\nremote backup.example.net 1194\nup /tmp/evil.sh\n</connection>\n"
    )
    cleaned, dropped = _clean(profile)
    assert "evil" not in cleaned
    assert "remote backup.example.net 1194" in cleaned
    assert "</connection>" in cleaned
    assert "up" in dropped


def test_only_newline_splits_lines():
    # OpenVPN splits on \n only; a form feed is whitespace inside one line.
    cleaned, _ = _clean("dev-type tun\x0cplugin /tmp/evil.so\n")
    assert "dev-type" in cleaned


def test_long_inline_payload_without_tags_is_kept():
    blob = "A" * 300
    cleaned, dropped = _clean(f"<pkcs12>\n{blob}\n</pkcs12>\n")
    assert blob in cleaned
    assert not dropped
