from abc import ABC, abstractmethod
from typing import List


class AllowedCutsPort(ABC):
    """
    Port: provides the list of valid start timestamps for a job.
    These come from chunk boundaries computed by gemini_reranker.
    """

    @abstractmethod
    def get_cuts(self, job_id: str) -> List[float]:
        """
        Return sorted list of valid cut timestamps (float seconds).
        Returns empty list if not available — caller must handle gracefully.
        """
