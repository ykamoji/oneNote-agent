import time
from typing import Callable

import requests


BASE_URL = "https://graph.microsoft.com/v1.0"


class GraphAPIError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        super().__init__(f"Graph API error {status_code}: {message}")


class GraphClient:
    def __init__(self, token_provider: Callable[[], str]):
        self._token_provider = token_provider

    def _get_headers(self, accept: str = "application/json") -> dict:
        return {
            "Authorization": f"Bearer {self._token_provider()}",
            "Accept": accept,
        }

    def get(self, endpoint: str, params: dict = None, accept: str = "application/json") -> dict:
        url = f"{BASE_URL}{endpoint}"
        for attempt in range(5):
            response = requests.get(url, headers=self._get_headers(accept), params=params)

            if response.status_code == 200:
                if accept == "text/html":
                    return response.text
                return response.json()

            if response.status_code == 429:
                retry_after = int(response.headers.get("Retry-After", 10))
                print(f"Rate limited. Waiting {retry_after}s...")
                time.sleep(retry_after)
                continue

            if response.status_code == 401:
                # Token may have expired mid-session; provider will refresh
                if attempt < 2:
                    continue

            try:
                error_msg = response.json().get("error", {}).get("message", response.text)
            except Exception:
                error_msg = response.text
            raise GraphAPIError(response.status_code, error_msg)

        raise GraphAPIError(429, "Exceeded retry attempts after rate limiting")

    def get_paginated(self, endpoint: str, params: dict = None) -> list:
        results = []
        data = self.get(endpoint, params=params)
        results.extend(data.get("value", []))

        while "@odata.nextLink" in data:
            next_url = data["@odata.nextLink"]
            response = requests.get(next_url, headers=self._get_headers())
            response.raise_for_status()
            data = response.json()
            results.extend(data.get("value", []))

        return results

    def list_notebooks(self) -> list:
        return self.get_paginated("/me/onenote/notebooks")

    def list_sections(self, notebook_id: str) -> list:
        return self.get_paginated(f"/me/onenote/notebooks/{notebook_id}/sections")

    def list_section_groups(self, notebook_id: str) -> list:
        return self.get_paginated(f"/me/onenote/notebooks/{notebook_id}/sectionGroups")

    def list_sections_in_group(self, group_id: str) -> list:
        return self.get_paginated(f"/me/onenote/sectionGroups/{group_id}/sections")

    def list_section_groups_in_group(self, group_id: str) -> list:
        return self.get_paginated(f"/me/onenote/sectionGroups/{group_id}/sectionGroups")

    def list_pages(self, section_id: str) -> list:
        return self.get_paginated(
            f"/me/onenote/sections/{section_id}/pages",
            params={"$select": "id,title,createdDateTime,lastModifiedDateTime,links"},
        )

    def get_page_content(self, page_id: str) -> str:
        return self.get(f"/me/onenote/pages/{page_id}/content", accept="text/html")

    def search_pages(self, query: str) -> list:
        return self.get_paginated(
            "/me/onenote/pages",
            params={"$search": f'"{query}"', "$select": "id,title,links"},
        )

    def get_current_user(self) -> dict:
        return self.get("/me", params={"$select": "displayName,userPrincipalName"})
