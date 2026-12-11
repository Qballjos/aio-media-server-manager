from unittest.mock import MagicMock, patch

import pytest

from applications.plex import plex_linux_download

PAYLOAD = {
    "computer": {
        "Linux": {
            "version": "1.42.0.1-abc",
            "releases": [
                {"build": "linux-x86_64", "distro": "debian", "url": "https://x/p.deb"}
            ],
        }
    }
}


def _resp():
    r = MagicMock()
    r.json.return_value = PAYLOAD
    return r


def test_stable_needs_no_token():
    with patch("applications.plex.requests.get", return_value=_resp()) as get:
        _, version = plex_linux_download("linux-x86_64", beta=False)
    assert version == "1.42.0.1-abc"
    assert get.call_args.kwargs["params"] == {}


def test_beta_sends_plexpass_channel_and_token():
    with patch("applications.plex.requests.get", return_value=_resp()) as get:
        plex_linux_download("linux-x86_64", beta=True, token="t")
    assert get.call_args.kwargs["params"] == {"channel": "plexpass"}
    assert get.call_args.kwargs["headers"] == {"X-Plex-Token": "t"}


def test_beta_without_token_fails():
    with pytest.raises(RuntimeError, match="Plex Pass"):
        plex_linux_download("linux-x86_64", beta=True)
