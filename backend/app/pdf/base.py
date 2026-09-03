from abc import ABC, abstractmethod


class ResumeTemplate(ABC):
    @abstractmethod
    def render(self, profile: dict) -> bytes:
        """Renders a structured_profile-shaped dict into PDF bytes."""
        raise NotImplementedError
