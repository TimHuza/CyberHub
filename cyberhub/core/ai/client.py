from httpx import RequestError, TimeoutException
from ollama import Client, ResponseError

from django.conf import settings


class OllamaError(Exception):
    """A local model request failed with a message safe to show the user."""


def chat(model: str, messages: list[dict[str, str]], *, response_schema: dict) -> str:
    """Request one structured reply from local Ollama."""
    try:
        with Client(
            host=settings.OLLAMA_HOST,
            timeout=settings.OLLAMA_TIMEOUT,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            response = client.chat(
                model=model,
                messages=messages,
                format=response_schema,
                think=False,
                keep_alive=settings.OLLAMA_KEEP_ALIVE,
                options={"num_ctx": settings.OLLAMA_CONTEXT_SIZE, "temperature": 0},
            )
    except TimeoutException as exc:
        raise OllamaError("Ollama took too long to answer. Please try again.") from exc
    except (ConnectionError, RequestError) as exc:
        raise OllamaError("Could not reach Ollama. Start Ollama and try again.") from exc
    except ResponseError as exc:
        if exc.status_code == 404:
            raise OllamaError(f"The model {model} was not found in Ollama.") from exc
        raise OllamaError("Ollama could not answer right now. Please try again.") from exc
    except ValueError as exc:
        raise OllamaError("Ollama returned an invalid reply. Please try again.") from exc

    return response.message.content or ""
