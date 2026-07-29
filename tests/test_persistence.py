from pathlib import Path
from types import SimpleNamespace

import numpy as np

from evatar_framework.providers.memory.store import MemoryStore, UserProfile
from evatar_framework.providers.speaker.store import (
    RegistrationSession,
    SessionSpeakerTracker,
    SpeakerStore,
)


class _FakeFaissIndex:
    def __init__(self, dimension: int) -> None:
        self.d = dimension
        self.vectors = np.empty((0, dimension), dtype=np.float32)
        self.search_calls = 0

    @property
    def ntotal(self) -> int:
        return len(self.vectors)

    def add(self, vectors: np.ndarray) -> None:
        self.vectors = np.asarray(vectors, dtype=np.float32).copy()

    def search(self, candidate: np.ndarray, count: int) -> tuple[np.ndarray, np.ndarray]:
        assert count == 1
        self.search_calls += 1
        scores = candidate @ self.vectors.T
        position = int(np.argmax(scores[0]))
        return scores[:, position : position + 1], np.asarray([[position]])


class _FakeFaiss(SimpleNamespace):
    def __init__(self) -> None:
        super().__init__()
        self.persisted: _FakeFaissIndex | None = None
        self.read_calls = 0

    @staticmethod
    def IndexFlatIP(dimension: int) -> _FakeFaissIndex:
        return _FakeFaissIndex(dimension)

    def write_index(self, index: _FakeFaissIndex, path: str) -> None:
        persisted = _FakeFaissIndex(index.d)
        persisted.add(index.vectors)
        self.persisted = persisted
        Path(path).write_bytes(b"fake-faiss-index")

    def read_index(self, path: str) -> _FakeFaissIndex:
        assert Path(path).exists()
        assert self.persisted is not None
        self.read_calls += 1
        return self.persisted


def test_memory_profile_summary_and_delete(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "memory.sqlite3")
    store.upsert_user(UserProfile("u1", "Alice", {"lang": "zh"}))
    store.write_summary("u1", "User prefers concise answers", {"tone": "concise"})
    assert store.get_user("u1").display_name == "Alice"
    assert store.load_summaries("u1")[0]["summary"].startswith("User")
    store.delete_user("u1")
    assert store.get_user("u1") is None


def test_speaker_store_register_match_delete(tmp_path: Path) -> None:
    store = SpeakerStore(tmp_path / "speakers", dimension=3)
    store.register("u1", [np.array([1, 0, 0]), np.array([0.9, 0.1, 0])])
    match = store.match(np.array([1, 0, 0]), threshold=0.8)
    assert match.user_id == "u1"
    store.delete("u1")
    assert store.match(np.array([1, 0, 0])).user_id is None


def test_empty_speaker_store_is_guest(tmp_path: Path) -> None:
    assert SpeakerStore(tmp_path / "speakers", dimension=3).match(np.ones(3)).user_id is None


def test_speaker_store_rejects_non_finite_embeddings(tmp_path: Path) -> None:
    store = SpeakerStore(tmp_path / "speakers", dimension=3)
    with np.testing.assert_raises_regex(ValueError, "finite"):
        store.register("bad", [np.array([np.nan, 0, 0])])
    with np.testing.assert_raises_regex(ValueError, "finite"):
        store.match(np.array([np.inf, 0, 0]))


def test_speaker_store_loads_and_searches_faiss_when_installed(
    tmp_path: Path, monkeypatch
) -> None:
    fake_faiss = _FakeFaiss()
    monkeypatch.setitem(__import__("sys").modules, "faiss", fake_faiss)
    directory = tmp_path / "speakers"

    store = SpeakerStore(directory, dimension=3)
    store.register("u1", [np.array([1, 0, 0])])
    store.register("u2", [np.array([0, 1, 0])])

    reloaded = SpeakerStore(directory, dimension=3)
    assert fake_faiss.read_calls == 1
    assert reloaded.match(np.array([0, 1, 0]), threshold=0.8).user_id == "u2"
    assert reloaded._index.search_calls == 1


def test_speaker_store_rejects_faiss_mapping_cardinality_mismatch(
    tmp_path: Path, monkeypatch
) -> None:
    fake_faiss = _FakeFaiss()
    monkeypatch.setitem(__import__("sys").modules, "faiss", fake_faiss)
    directory = tmp_path / "speakers"
    store = SpeakerStore(directory, dimension=3)
    store.register("u1", [np.array([1, 0, 0])])
    assert fake_faiss.persisted is not None
    fake_faiss.persisted.vectors = np.vstack(
        [fake_faiss.persisted.vectors, np.array([[0, 1, 0]], dtype=np.float32)]
    )

    with np.testing.assert_raises_regex(ValueError, "cardinality"):
        SpeakerStore(directory, dimension=3)


def test_registration_requires_all_utterances(tmp_path: Path) -> None:
    store = SpeakerStore(tmp_path / "speakers", dimension=3)
    registration = RegistrationSession("u1", 2)
    registration.add(np.array([1, 0, 0]))
    assert not registration.complete
    registration.add(np.array([1, 0.1, 0]))
    registration.commit(store)
    assert store.match(np.array([1, 0, 0])).user_id == "u1"


def test_anonymous_speakers_are_session_scoped() -> None:
    tracker = SessionSpeakerTracker(threshold=0.8)
    assert tracker.identify(np.array([1, 0, 0])).anonymous_id == "guest-1"
    assert tracker.identify(np.array([0.99, 0.01, 0])).anonymous_id == "guest-1"
    assert tracker.identify(np.array([0, 1, 0])).anonymous_id == "guest-2"
    tracker.clear()
    assert tracker.identify(np.array([0, 1, 0])).anonymous_id == "guest-1"
