"""A signed-in student who uploads and deletes as the browser does."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi.testclient import TestClient
from supa import Session

from litlens_worker.store import Row


@dataclass
class Student:
    session: Session
    api: TestClient

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.session.access_token}"}

    def upload(self, data: bytes, name: str = "paper.pdf") -> str:
        """The whole upload as the browser does it: intent, signed PUT, complete (which queues)."""
        body = {"file_name": name, "size": len(data), "content_type": "application/pdf"}
        intent = self.api.post("/api/v1/uploads/intent", json=body, headers=self._headers())
        assert intent.status_code == 201, intent.text
        paper = str(intent.json()["paper_id"])
        assert self.session.put_signed(intent.json()["upload_url"], data) == 200
        done = self.api.post(f"/api/v1/uploads/{paper}/complete", headers=self._headers())
        assert done.status_code == 200, done.text
        return paper

    def delete(self, paper: str) -> None:
        response = self.api.delete(f"/api/v1/papers/{paper}", headers=self._headers())
        assert response.status_code == 200, response.text

    def paper(self, paper: str) -> Row:
        (row,) = self.session.select("papers", {"id": paper}).rows
        return row
