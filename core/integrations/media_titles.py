"""The newest films and series on a media server that have a backdrop, for the Cinema header.

One reader for both viewers: the caller chooses the credential in ``headers``, so a media account sees
only what its own token may see.
"""

from __future__ import annotations

import requests

_TIMEOUT = 5


def _get(url: str, headers: dict, **params):
    response = requests.get(url, headers=headers, params=params, timeout=_TIMEOUT, allow_redirects=False)
    if response.status_code != 200:
        raise ValueError(f"Media server answered {response.status_code}")
    return response.json()


def _number(value) -> int | None:
    text = str(value or "")
    return int(text) if text.isascii() and text.isdigit() else None


def jellyfin_titles(base: str, headers: dict, user_id: str | None, limit: int = 6) -> list[dict]:
    params = {
        "Recursive": "true",
        "IncludeItemTypes": "Movie,Series",
        "SortBy": "DateCreated,SortName",
        "SortOrder": "Descending",
        "Limit": 30,
        "Fields": "ProviderIds",
    }
    if user_id:
        params["UserId"] = user_id
    rows = [
        {
            "id": str(row["Id"]),
            "title": str(row["Name"]),
            "mediaType": "movie" if row.get("Type") == "Movie" else "tv",
            "year": row.get("ProductionYear"),
            "tmdbId": _number((row.get("ProviderIds") or {}).get("Tmdb")),
            "hasLogo": bool((row.get("ImageTags") or {}).get("Logo")),
        }
        for row in _get(f"{base}/Items", headers, **params)["Items"]
        if row.get("Id") and row.get("Name") and row.get("BackdropImageTags")
    ]
    return rows[:limit]


def plex_titles(base: str, headers: dict, sections: set[str], limit: int = 6) -> list[dict]:
    rows = []
    for section in sorted(sections):
        # A section's own type is what comes back: films for a film library, shows for a show library.
        payload = _get(
            f"{base}/library/sections/{section}/all",
            headers,
            sort="addedAt:desc",
            includeGuids=1,
            **{"X-Plex-Container-Start": 0, "X-Plex-Container-Size": 15},
        )
        for row in payload["MediaContainer"].get("Metadata", []):
            if not (row.get("ratingKey") and row.get("title") and row.get("art")):
                continue
            tmdb = next(
                (guid["id"][7:] for guid in row.get("Guid", []) if str(guid.get("id")).startswith("tmdb://")),
                None,
            )
            rows.append(
                (
                    int(row.get("addedAt") or 0),
                    {
                        "id": str(row["ratingKey"]),
                        "title": str(row["title"]),
                        "mediaType": "movie" if row.get("type") == "movie" else "tv",
                        "year": row.get("year"),
                        "tmdbId": _number(tmdb),
                        "hasLogo": any(image.get("type") == "clearLogo" for image in row.get("Image", [])),
                    },
                )
            )
    rows.sort(key=lambda pair: -pair[0])
    return [row for _, row in rows[:limit]]
