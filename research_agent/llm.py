"""Talks to Ollama on this computer."""

import httpx
import ollama

from . import config


class ModelProblem(Exception):
    """Something the user can fix. The message says how."""


class OllamaModel:
    def __init__(self, name: str = config.DEFAULT_MODEL):
        if name.lower().endswith("cloud"):
            raise ModelProblem(
                f"'{name}' runs on Ollama's servers, not on this computer. Please pick a local model."
            )
        self.name = name
        # Ignoring proxy settings makes sure these requests stay on this machine.
        self.client = ollama.Client(
            host=config.OLLAMA_URL, timeout=config.MODEL_TIMEOUT, trust_env=False
        )

    def check(self) -> None:
        """Raise ModelProblem unless Ollama is running and has the model."""
        try:
            names = {m.model for m in self.client.list().models}
        except (ConnectionError, httpx.HTTPError, ollama.ResponseError):
            raise ModelProblem(
                "Ollama isn't running. Open the Ollama app (or run 'ollama serve') and try again."
            ) from None
        full_name = self.name if ":" in self.name else f"{self.name}:latest"
        if full_name not in names:
            have = ", ".join(sorted(names)) or "none yet"
            raise ModelProblem(
                f"The model '{self.name}' isn't installed. Get it with:\n"
                f"  ollama pull {self.name}\nModels you have: {have}"
            )

    def chat(self, messages: list[dict], temperature: float = 0.1) -> str:
        try:
            reply = self.client.chat(
                model=self.name,
                messages=messages,
                options={
                    "temperature": temperature,
                    "num_ctx": config.CONTEXT_TOKENS,
                    "num_predict": config.ANSWER_TOKENS,
                },
            )
            return reply.message.content or ""
        except httpx.TimeoutException:
            raise ModelProblem("The model took too long to reply. A smaller model may help.") from None
        except (ConnectionError, httpx.HTTPError):
            raise ModelProblem("Lost contact with Ollama. Check it is still running.") from None
        except ollama.ResponseError as exc:
            raise ModelProblem(f"Ollama reported a problem: {exc.error}") from None
