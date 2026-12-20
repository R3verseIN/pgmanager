import os

import pytest
import requests


BASE_URL = os.environ["PGMANAGER_URL"]
USERNAME = os.environ["PGMANAGER_USERNAME"]
PASSWORD = os.environ["PGMANAGER_PASSWORD"]


class APIClient:
    def __init__(self, base_url: str, username: str, password: str):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        self.session.auth = (username, password)

    def get(self, path: str):
        return self.session.get(self.base_url + path)

    def post(self, path: str, body: dict):
        return self.session.post(self.base_url + path, json=body)

    def delete(self, path: str):
        return self.session.delete(self.base_url + path)


@pytest.fixture(scope="session")
def api() -> APIClient:
    return APIClient(BASE_URL, USERNAME, PASSWORD)


@pytest.fixture(scope="session")
def anonymous() -> requests.Session:
    return requests.Session()
