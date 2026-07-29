import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np
from numpy.typing import NDArray

from ...core.errors import DependencyUnavailable

Embedding = NDArray[np.float32]


class EmbeddingProvider(Protocol):
    dimension: int

    def embed(self, pcm16: bytes, sample_rate: int = 16000) -> Embedding: ...


@dataclass(frozen=True, slots=True)
class SpeakerMatch:
    user_id: str | None
    score: float
    anonymous_id: str | None = None


class SpeakerStore:
    """FAISS-backed store with a deterministic numpy fallback for CPU-only tests."""

    def __init__(self, directory: Path, dimension: int = 192) -> None:
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)
        self.dimension = dimension
        self.index_path = directory / "speakers.faiss"
        self.mapping_path = directory / "speakers.json"
        self.db_path = directory / "speakers.sqlite3"
        self._vectors: dict[str, Embedding] = {}
        self._user_ids: list[str] = []
        self._faiss: Any | None = None
        self._index: Any | None = None
        self._load()

    def _load(self) -> None:
        with sqlite3.connect(self.db_path) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS speakers("
                "user_id TEXT PRIMARY KEY, created_at TEXT DEFAULT CURRENT_TIMESTAMP)"
            )
            database_ids = {row[0] for row in db.execute("SELECT user_id FROM speakers")}

        if self.mapping_path.exists():
            raw = json.loads(self.mapping_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("speaker mapping must be a JSON object")
            if "vectors" in raw:
                if raw.get("dimension") != self.dimension:
                    raise ValueError("speaker mapping dimension does not match configuration")
                user_ids = raw.get("user_ids")
                vectors = raw.get("vectors")
                if not isinstance(user_ids, list) or not isinstance(vectors, dict):
                    raise ValueError("speaker mapping is malformed")
                self._user_ids = [str(value) for value in user_ids]
                self._vectors = {
                    str(key): self._validated_stored_vector(value)
                    for key, value in vectors.items()
                }
            else:
                # Read the original mapping format so existing local data can migrate.
                self._user_ids = [str(key) for key in raw]
                self._vectors = {
                    str(key): self._validated_stored_vector(value)
                    for key, value in raw.items()
                }

        if len(self._user_ids) != len(set(self._user_ids)):
            raise ValueError("speaker mapping contains duplicate user IDs")
        if set(self._user_ids) != set(self._vectors):
            raise ValueError("speaker mapping IDs do not match stored vectors")
        if database_ids != set(self._user_ids):
            raise ValueError("SQLite speaker metadata does not match vector mapping")

        try:
            import faiss  # type: ignore[import-not-found]
        except ImportError:
            return
        self._faiss = faiss
        if self.index_path.exists():
            index = faiss.read_index(str(self.index_path))
            self._validate_index(index)
            self._index = index
        else:
            self._index = self._build_index()
            if self._user_ids:
                self._write_index()

    def _validated_stored_vector(self, value: object) -> Embedding:
        vector = np.asarray(value, dtype=np.float32).reshape(-1)
        if vector.size != self.dimension or not np.isfinite(vector).all():
            raise ValueError("stored speaker embedding is invalid")
        norm = float(np.linalg.norm(vector))
        if not np.isclose(norm, 1.0, atol=1e-4):
            raise ValueError("stored speaker embedding is not normalized")
        return vector

    def _validate_index(self, index: Any) -> None:
        if int(index.d) != self.dimension:
            raise ValueError("FAISS speaker index dimension does not match configuration")
        if int(index.ntotal) != len(self._user_ids):
            raise ValueError("FAISS speaker index cardinality does not match mapping")

    def _build_index(self) -> Any:
        if self._faiss is None:
            return None
        index = self._faiss.IndexFlatIP(self.dimension)
        if self._user_ids:
            matrix = np.vstack([self._vectors[user_id] for user_id in self._user_ids])
            index.add(np.ascontiguousarray(matrix, dtype=np.float32))
        return index

    @staticmethod
    def _normalize(vector: np.ndarray[Any, Any]) -> Embedding:
        vector = np.asarray(vector, dtype=np.float32).reshape(-1)
        if not np.isfinite(vector).all():
            raise ValueError("embedding must contain finite values")
        norm = float(np.linalg.norm(vector))
        if norm == 0:
            raise ValueError("embedding must not be zero")
        return vector / norm

    def register(self, user_id: str, embeddings: list[np.ndarray[Any, Any]]) -> None:
        if not embeddings:
            raise ValueError("at least one embedding is required")
        vectors = [self._normalize(item) for item in embeddings]
        if any(item.size != self.dimension for item in vectors):
            raise ValueError(f"embedding dimension must be {self.dimension}")
        merged = self._normalize(np.mean(vectors, axis=0))
        self._vectors[user_id] = merged
        if user_id not in self._user_ids:
            self._user_ids.append(user_id)
        self._persist()

    def match(self, embedding: np.ndarray[Any, Any], threshold: float = 0.65) -> SpeakerMatch:
        candidate = self._normalize(embedding)
        if candidate.size != self.dimension:
            raise ValueError(f"embedding dimension must be {self.dimension}")
        if not self._vectors:
            return SpeakerMatch(None, 0.0)
        if self._index is not None:
            scores, positions = self._index.search(candidate.reshape(1, -1), 1)
            position = int(positions[0, 0])
            if position < 0 or position >= len(self._user_ids):
                return SpeakerMatch(None, 0.0)
            user_id = self._user_ids[position]
            score = float(scores[0, 0])
        else:
            scores_by_user = {
                user_id: float(np.dot(candidate, self._vectors[user_id]))
                for user_id in self._user_ids
            }
            user_id, score = max(scores_by_user.items(), key=lambda item: item[1])
        return SpeakerMatch(user_id if score >= threshold else None, score)

    def delete(self, user_id: str) -> None:
        self._vectors.pop(user_id, None)
        if user_id in self._user_ids:
            self._user_ids.remove(user_id)
        self._persist()

    def _persist(self) -> None:
        temporary = self.mapping_path.with_suffix(".tmp")
        payload = {
            "dimension": self.dimension,
            "user_ids": self._user_ids,
            "vectors": {key: self._vectors[key].tolist() for key in self._user_ids},
        }
        temporary.write_text(json.dumps(payload), encoding="utf-8")
        temporary.replace(self.mapping_path)
        with sqlite3.connect(self.db_path) as db:
            db.execute("DELETE FROM speakers")
            db.executemany(
                "INSERT INTO speakers(user_id) VALUES (?)",
                [(user_id,) for user_id in self._user_ids],
            )
        if self._faiss is not None:
            self._index = self._build_index()
            self._write_index()

    def _write_index(self) -> None:
        if self._faiss is None or self._index is None:
            return
        temporary = self.index_path.with_suffix(".faiss.tmp")
        self._faiss.write_index(self._index, str(temporary))
        temporary.replace(self.index_path)


class RegistrationSession:
    """Collect and validate several utterance embeddings before committing one user."""

    def __init__(self, user_id: str, required_utterances: int = 3) -> None:
        if required_utterances < 2:
            raise ValueError("registration requires at least two utterances")
        self.user_id = user_id
        self.required_utterances = required_utterances
        self.embeddings: list[Embedding] = []

    @property
    def complete(self) -> bool:
        return len(self.embeddings) >= self.required_utterances

    def add(self, embedding: np.ndarray[Any, Any] | list[float]) -> int:
        vector = np.asarray(embedding, dtype=np.float32).reshape(-1)
        if vector.size == 0 or not np.isfinite(vector).all():
            raise ValueError("embedding must contain finite values")
        self.embeddings.append(vector)
        return len(self.embeddings)

    def commit(self, store: SpeakerStore) -> None:
        if not self.complete:
            raise ValueError(f"need {self.required_utterances} utterances, got {len(self.embeddings)}")
        store.register(self.user_id, self.embeddings)


class SessionSpeakerTracker:
    """Session-only centroid clustering for anonymous speaker labels."""

    def __init__(self, threshold: float = 0.65) -> None:
        self.threshold = threshold
        self._centroids: dict[str, Embedding] = {}
        self._counts: dict[str, int] = {}

    def identify(self, embedding: np.ndarray[Any, Any]) -> SpeakerMatch:
        candidate = SpeakerStore._normalize(embedding)
        if self._centroids:
            label, score = max(
                ((key, float(np.dot(candidate, value))) for key, value in self._centroids.items()),
                key=lambda item: item[1],
            )
            if score >= self.threshold:
                count = self._counts[label]
                self._centroids[label] = SpeakerStore._normalize((self._centroids[label] * count + candidate) / (count + 1))
                self._counts[label] = count + 1
                return SpeakerMatch(None, score, label)
        label = f"guest-{len(self._centroids) + 1}"
        self._centroids[label] = candidate
        self._counts[label] = 1
        return SpeakerMatch(None, 1.0, label)

    def clear(self) -> None:
        self._centroids.clear()
        self._counts.clear()


class EcapaTDNNProvider:
    """Lazy SpeechBrain ECAPA provider; model loading is explicit and local."""

    dimension = 192

    def __init__(self, model_source: str = "speechbrain/spkrec-ecapa-voxceleb") -> None:
        self.model_source = model_source
        self._encoder: Any = None

    def load(self) -> None:
        try:
            from speechbrain.inference.speaker import (  # type: ignore[import-not-found]
                EncoderClassifier,
            )
        except ImportError as exc:
            raise DependencyUnavailable("speechbrain is not installed") from exc
        self._encoder = EncoderClassifier.from_hparams(source=self.model_source)

    def embed(self, pcm16: bytes, sample_rate: int = 16000) -> Embedding:
        if self._encoder is None:
            self.load()
        import torch  # type: ignore[import-not-found]

        audio = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768.0
        tensor = torch.from_numpy(audio).unsqueeze(0)
        result = self._encoder.encode_batch(tensor)
        return np.asarray(result.squeeze().detach().cpu(), dtype=np.float32)
