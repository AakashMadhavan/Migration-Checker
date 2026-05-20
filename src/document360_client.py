from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Tuple

import requests


class Document360Client:
    """Small Document360 API client used for connection/demo and optional migration wiring.

    The app can work with only an API token for demo purposes. It fetches project
    versions, team accounts, and categories so you do not have to manually know IDs
    before the showcase.
    """

    def __init__(self, api_token: Optional[str] = None, base_url: Optional[str] = None, timeout: int = 30):
        self.api_token = (api_token or os.getenv("D360_API_TOKEN") or "").strip()
        self.base_url = (base_url or os.getenv("D360_BASE_URL") or "https://apihub.document360.io").rstrip("/")
        self.timeout = timeout
        if not self.api_token:
            raise ValueError("Document360 API token is missing.")

    def _headers_api_token(self) -> Dict[str, str]:
        return {
            "api_token": self.api_token,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def _headers_bearer(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def _request(self, method: str, path: str, **kwargs: Any) -> Dict[str, Any]:
        """Request with api_token header first, then Bearer fallback for compatibility."""
        url = f"{self.base_url}{path}"
        response = requests.request(
            method,
            url,
            headers=self._headers_api_token(),
            timeout=self.timeout,
            **kwargs,
        )
        if response.status_code in (401, 403):
            fallback = requests.request(
                method,
                url,
                headers=self._headers_bearer(),
                timeout=self.timeout,
                **kwargs,
            )
            if fallback.status_code < 400:
                return _safe_json(fallback)
            response = fallback
        response.raise_for_status()
        return _safe_json(response)

    def get_project_versions(self) -> Dict[str, Any]:
        return self._request("GET", "/v2/ProjectVersions")

    def get_team_accounts(self) -> Dict[str, Any]:
        return self._request("GET", "/v2/Teams")

    def get_categories(self, project_version_id: str) -> Dict[str, Any]:
        if not project_version_id:
            raise ValueError("project_version_id is required to fetch categories.")
        return self._request("GET", f"/v2/ProjectVersions/{project_version_id}/categories")

    def build_article_payload(
        self,
        title: str,
        content: str,
        project_version_id: str,
        category_id: str,
        user_id: str,
        slug: Optional[str] = None,
        content_type: str = "markdown",
    ) -> Dict[str, Any]:
        """Build a safe preview payload for a future create-article call."""
        return {
            "title": title,
            "content": content,
            "project_version_id": project_version_id,
            "category_id": category_id,
            "user_id": user_id,
            "slug": slug,
            "content_type": content_type,
        }


def _safe_json(response: requests.Response) -> Dict[str, Any]:
    try:
        payload = response.json()
        if isinstance(payload, dict):
            return payload
        return {"data": payload}
    except ValueError:
        return {"status_code": response.status_code, "text": response.text}


def extract_records(payload: Any) -> List[Dict[str, Any]]:
    """Extract a likely list of records from common API response shapes."""
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if not isinstance(payload, dict):
        return []

    for key in ("data", "items", "result", "results", "value"):
        value = payload.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
        if isinstance(value, dict):
            nested = extract_records(value)
            if nested:
                return nested

    # Some APIs return one record as the top-level response.
    if any(k in payload for k in ("id", "user_id", "name", "title", "version_name")):
        return [payload]
    return []


def best_id(record: Dict[str, Any]) -> str:
    for key in ("id", "user_id", "project_version_id", "category_id", "team_account_id"):
        value = record.get(key)
        if value:
            return str(value)
    return ""


def best_label(record: Dict[str, Any]) -> str:
    for key in ("name", "title", "version_name", "display_name", "email", "language_name"):
        value = record.get(key)
        if value:
            rid = best_id(record)
            return f"{value} — {rid}" if rid else str(value)
    rid = best_id(record)
    return rid or str(record)[:80]
