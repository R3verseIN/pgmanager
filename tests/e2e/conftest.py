import os

import pytest
import requests


BASE_URL = os.environ["PGMANAGER_URL"]
USERNAME = os.environ["PGMANAGER_USERNAME"]
PASSWORD = os.environ["PGMANAGER_PASSWORD"]


class APIClient:
    def __init__(self, base_url: str, username: str, password: str):
        self.base_url = base_url.rstrip("/")
        # REQUESTS_CA_BUNDLE points at the generated cert, so TLS is verified.
        self.session = requests.Session()
        response = self.session.post(
            self.base_url + "/api/auth/login",
            json={"username": username, "password": password},
        )
        response.raise_for_status()

    def get(self, path: str):
        return self.session.get(self.base_url + path)

    def post(self, path: str, body: dict):
        return self.session.post(self.base_url + path, json=body)

    def patch(self, path: str, body: dict):
        return self.session.patch(self.base_url + path, json=body)

    def delete(self, path: str):
        return self.session.delete(self.base_url + path)


@pytest.fixture(scope="session")
def api() -> APIClient:
    return APIClient(BASE_URL, USERNAME, PASSWORD)


@pytest.fixture(scope="session")
def anonymous() -> requests.Session:
    return requests.Session()
