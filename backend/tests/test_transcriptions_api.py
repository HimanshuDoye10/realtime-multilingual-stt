"""Integration tests for Transcription CRUD REST API and input validation."""

import uuid

from httpx import AsyncClient


class TestTranscriptionCRUD:
    """End-to-end CRUD tests against the database-backed API."""

    async def test_create_multilingual_transcription_and_infer_metadata(
        self, api_client: AsyncClient
    ) -> None:
        payload = {
            "full_text": "नमस्ते team, today we are testing real-time हिंदी और English speech.",
            "detected_languages": ["hi", "en", "HI"],
            "segments": [
                {
                    "start": 0.0,
                    "end": 2.4,
                    "text": "नमस्ते team,",
                    "language": "hi",
                    "confidence": 0.94,
                },
                {
                    "start": 2.4,
                    "end": 6.1,
                    "text": "today we are testing real-time हिंदी और English speech.",
                    "language": "en",
                    "confidence": 0.91,
                },
            ],
            "duration_seconds": 6.1,
        }
        res = await api_client.post("/api/v1/transcriptions", json=payload)

        assert res.status_code == 201
        data = res.json()
        assert uuid.UUID(data["id"])
        assert data["title"] == "नमस्ते team, today we are testing..."
        assert data["primary_language"] == "mixed"
        assert data["detected_languages"] == ["hi", "en"]
        assert data["word_count"] == 11
        assert data["duration_seconds"] == 6.1
        assert data["status"] == "completed"
        assert len(data["segments"]) == 2

    async def test_get_and_list_search_filter_pagination(
        self, api_client: AsyncClient
    ) -> None:
        records = [
            {
                "title": "Morning Standup Hinglish",
                "full_text": "आज का sprint review अच्छा रहा",
                "primary_language": "hi",
                "detected_languages": ["hi", "en"],
                "duration_seconds": 12.5,
                "status": "completed",
            },
            {
                "title": "100% Architecture Sync",
                "full_text": "PostgreSQL schema and FastAPI WebSockets are ready.",
                "primary_language": "en",
                "detected_languages": ["en"],
                "duration_seconds": 25.0,
                "status": "completed",
            },
            {
                "title": "Draft Session",
                "full_text": "Partial capture",
                "primary_language": "en",
                "detected_languages": ["en"],
                "duration_seconds": 3.0,
                "status": "in_progress",
            },
        ]
        created_ids: list[str] = []
        for item in records:
            r = await api_client.post("/api/v1/transcriptions", json=item)
            assert r.status_code == 201
            created_ids.append(r.json()["id"])

        # Fetch single record
        single = await api_client.get(f"/api/v1/transcriptions/{created_ids[0]}")
        assert single.status_code == 200
        assert single.json()["title"] == "Morning Standup Hinglish"

        # Pagination page_size=2
        page1 = await api_client.get("/api/v1/transcriptions?page=1&page_size=2")
        assert page1.status_code == 200
        p1_data = page1.json()
        assert len(p1_data["items"]) == 2
        assert p1_data["pagination"] == {
            "total": 3,
            "page": 1,
            "page_size": 2,
            "total_pages": 2,
        }

        # Wildcard '%' literal search must only match '100% Architecture Sync'
        wildcard_res = await api_client.get("/api/v1/transcriptions?search=100%25")
        assert wildcard_res.status_code == 200
        wildcard_items = wildcard_res.json()["items"]
        assert len(wildcard_items) == 1
        assert wildcard_items[0]["title"] == "100% Architecture Sync"

        # Filter by language and status + sort
        filtered = await api_client.get(
            "/api/v1/transcriptions?language=en&status=completed&sort_by=duration_seconds"
        )
        assert filtered.status_code == 200
        assert len(filtered.json()["items"]) == 1
        assert filtered.json()["items"][0]["title"] == "100% Architecture Sync"

    async def test_patch_updates_fields_and_recalculates_word_count(
        self, api_client: AsyncClient
    ) -> None:
        create_res = await api_client.post(
            "/api/v1/transcriptions",
            json={"title": "Initial Title", "full_text": "One two three"},
        )
        record_id = create_res.json()["id"]

        patch_res = await api_client.patch(
            f"/api/v1/transcriptions/{record_id}",
            json={
                "title": "Updated Title",
                "full_text": "नमस्ते दुनिया hello world from fastAPI",
                "detected_languages": ["hi", "en"],
            },
        )
        assert patch_res.status_code == 200
        updated = patch_res.json()
        assert updated["title"] == "Updated Title"
        assert updated["word_count"] == 6
        assert updated["primary_language"] == "mixed"

    async def test_delete_removes_record_and_subsequent_get_returns_404(
        self, api_client: AsyncClient
    ) -> None:
        create_res = await api_client.post(
            "/api/v1/transcriptions",
            json={"full_text": "Temporary note to delete"},
        )
        record_id = create_res.json()["id"]

        del_res = await api_client.delete(f"/api/v1/transcriptions/{record_id}")
        assert del_res.status_code == 204
        assert del_res.content == b""

        get_after = await api_client.get(f"/api/v1/transcriptions/{record_id}")
        assert get_after.status_code == 404
        assert get_after.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

        del_again = await api_client.delete(f"/api/v1/transcriptions/{record_id}")
        assert del_again.status_code == 404


class TestTranscriptionValidationErrors:
    """Verify strict schema validation and error envelopes on bad requests."""

    async def test_rejects_empty_text_for_completed_record(
        self, api_client: AsyncClient
    ) -> None:
        res = await api_client.post(
            "/api/v1/transcriptions",
            json={"full_text": "   ", "status": "completed"},
        )
        assert res.status_code == 422
        assert res.json()["error"]["code"] == "VALIDATION_ERROR"

    async def test_rejects_extra_unknown_fields(self, api_client: AsyncClient) -> None:
        res = await api_client.post(
            "/api/v1/transcriptions",
            json={"full_text": "Valid text", "unexpected_field": "hack"},
        )
        assert res.status_code == 422
        assert res.json()["error"]["code"] == "VALIDATION_ERROR"

    async def test_rejects_segment_where_end_before_start(
        self, api_client: AsyncClient
    ) -> None:
        res = await api_client.post(
            "/api/v1/transcriptions",
            json={
                "full_text": "Segment timing test",
                "segments": [{"start": 5.0, "end": 2.0, "text": "Bad timing"}],
            },
        )
        assert res.status_code == 422
        assert res.json()["error"]["code"] == "VALIDATION_ERROR"

    async def test_rejects_empty_patch_payload(self, api_client: AsyncClient) -> None:
        create_res = await api_client.post(
            "/api/v1/transcriptions",
            json={"full_text": "Valid record"},
        )
        record_id = create_res.json()["id"]

        res = await api_client.patch(f"/api/v1/transcriptions/{record_id}", json={})
        assert res.status_code == 422
        assert res.json()["error"]["code"] == "VALIDATION_ERROR"

    async def test_rejects_invalid_uuid_path_parameter(self, api_client: AsyncClient) -> None:
        res = await api_client.get("/api/v1/transcriptions/not-a-valid-uuid")
        assert res.status_code == 422
        assert res.json()["error"]["code"] == "VALIDATION_ERROR"

    async def test_missing_record_returns_404_envelope(self, api_client: AsyncClient) -> None:
        missing_id = uuid.uuid4()
        res = await api_client.get(f"/api/v1/transcriptions/{missing_id}")
        assert res.status_code == 404
        assert res.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
