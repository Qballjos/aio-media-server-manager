"""Grimmory HTTP client: first admin, libraries and the settings that govern bookdrop imports."""

from __future__ import annotations

from typing import Any

import requests

from core.shared_credentials import admin_email, shared_admin_credentials

MIN_PASSWORD = 8  # InitialUserRequest accepts 8 to 72 characters


class GrimmoryError(RuntimeError):
    pass


class GrimmoryLoginDiffers(GrimmoryError):
    """The AIO login does not open this Grimmory, so its admin is the operator's own."""


class GrimmoryClient:
    def __init__(self, port: int = 6060, http: requests.Session | None = None):
        self.base_url = f"http://127.0.0.1:{int(port)}/api/v1"
        self.http = http or requests.Session()
        self._token = ""

    def _call(
        self, method: str, path: str, body: Any = None, *, auth: bool = True
    ) -> Any:
        headers = {"Content-Type": "application/json"}
        if auth:
            headers["Authorization"] = f"Bearer {self._login()}"
        try:
            resp = self.http.request(
                method, f"{self.base_url}{path}", json=body, headers=headers, timeout=15
            )
        except requests.RequestException:
            raise GrimmoryError(f"Grimmory could not {method} {path}") from None
        if resp.status_code >= 400:
            # Error bodies can echo input, so only the status is reported.
            raise GrimmoryError(f"Grimmory {method} {path} failed ({resp.status_code})")
        if not resp.content:
            return None
        try:
            return resp.json()
        except ValueError:
            return None

    def _login(self) -> str:
        if self._token:
            return self._token
        creds = shared_admin_credentials()
        if not creds:
            raise GrimmoryLoginDiffers(
                "Save the AIO administrator login before setting up Grimmory"
            )
        resp = self.http.post(
            f"{self.base_url}/auth/login",
            json={"username": creds[0], "password": creds[1]},
            timeout=15,
        )
        if resp.status_code in (400, 401, 403):
            raise GrimmoryLoginDiffers("The AIO login does not open Grimmory")
        resp.raise_for_status()
        self._token = str(resp.json().get("accessToken") or "")
        if not self._token:
            raise GrimmoryError("Grimmory did not return a token")
        return self._token

    def setup_completed(self) -> bool:
        return bool((self._call("GET", "/setup/status", auth=False) or {}).get("data"))

    def create_admin(self) -> None:
        creds = shared_admin_credentials()
        if not creds or len(creds[1]) < MIN_PASSWORD:
            raise GrimmoryLoginDiffers(
                "Grimmory needs the AIO login with a password of at least 8 characters"
            )
        user, password = creds
        self._call(
            "POST",
            "/setup",
            {
                "username": user,
                "name": user,
                "password": password,
                "email": admin_email() or f"{user}@aio.local",
            },
            auth=False,
        )

    def libraries(self) -> list[dict[str, Any]]:
        data = self._call("GET", "/libraries")
        return (
            [lib for lib in data if isinstance(lib, dict)]
            if isinstance(data, list)
            else []
        )

    def create_library(self, body: dict[str, Any]) -> None:
        self._call("POST", "/libraries", body)

    def settings(self) -> dict[str, Any]:
        data = self._call("GET", "/settings")
        return data if isinstance(data, dict) else {}

    def put_settings(self, values: dict[str, Any]) -> None:
        self._call(
            "PUT",
            "/settings",
            [{"name": name, "value": value} for name, value in values.items()],
        )
