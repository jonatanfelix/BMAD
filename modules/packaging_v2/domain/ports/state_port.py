from abc import ABC, abstractmethod


class StatePort(ABC):
    """
    Port: defines how the domain updates job state.
    StateManagerAdapter wraps the existing StateManager.
    """

    @abstractmethod
    def mark_done(self, stage: str, result: dict) -> None:
        """
        Mark a stage as DONE with a result payload.

        Args:
            stage:  stage key (e.g. "START_POINT_OPT_1", "PACKAGING_V2_1")
            result: arbitrary dict payload stored in state.json
        """

    @abstractmethod
    def mark_failed(self, stage: str, error: str) -> None:
        """
        Mark a stage as FAILED with an error message.
        """
