from abc import ABC, abstractmethod


class ArtifactPort(ABC):
    """
    Port: defines how the domain persists audit artifacts.
    FileArtifactAdapter writes to job_dir/.
    """

    @abstractmethod
    def save(self, job_id: str, name: str, data: dict) -> None:
        """
        Persist artifact to storage.

        Args:
            job_id: job identifier (used for path resolution)
            name:   artifact filename without extension (e.g. "start_point_optimizer_1")
            data:   dict to serialize as JSON

        Raises:
            ArtifactSaveError: if write fails
        """


class ArtifactSaveError(Exception):
    """Raised by artifact adapters on write failure."""
