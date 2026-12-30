#!/usr/bin/env python3
"""Small server-side CLI agent that uses the Cloudflare Worker Gemini client.

The session history is held only in memory and is not written to disk. The
GEMINI_PROXY_SECRET must be configured in the server-side environment.
"""

from __future__ import annotations

import argparse
import sys

from cloudflare_worker_client import CloudflareWorkerClient, CloudflareWorkerError

MAX_CONTEXT_CHARS = 9_500
MAX_USER_TURN_CHARS = 9_000


class GeminiWorkerAgent:
    """A lightweight conversational wrapper around the Worker client."""

    def __init__(self, client: CloudflareWorkerClient | None = None) -> None:
        self.client = client or CloudflareWorkerClient()
        self.history: list[tuple[str, str]] = []

    def reset(self) -> None:
        """Clear this process's in-memory conversation history."""
        self.history.clear()

    def reply(self, user_text: str) -> str:
        text = user_text.strip()
        if not text:
            raise ValueError("Въведи текст преди изпращане.")
        if len(text) > MAX_USER_TURN_CHARS:
            raise ValueError(f"Едно съобщение не може да надвишава {MAX_USER_TURN_CHARS} знака.")

        prompt = self._build_prompt(text)
        response = self.client.ask_gemini(prompt)
        answer = response.get("text")
        if not isinstance(answer, str) or not answer.strip():
            raise CloudflareWorkerError("Worker-ът върна празен или невалиден текстов отговор")

        answer = answer.strip()
        self.history.append((text, answer))
        return answer

    def _build_prompt(self, current_text: str) -> str:
        prefix = (
            "Ти си полезен AI асистент. Отговаряй ясно и на езика на потребителя. "
            "Използвай предишните реплики само като контекст за текущия разговор.\n\n"
        )

        while True:
            transcript = "".join(
                f"Потребител: {user}\nАсистент: {assistant}\n"
                for user, assistant in self.history
            )
            prompt = f"{prefix}{transcript}Потребител: {current_text}\nАсистент:"
            if len(prompt) <= MAX_CONTEXT_CHARS or not self.history:
                return prompt
            # Drop the oldest complete turn so the Worker prompt stays bounded.
            self.history.pop(0)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Интерактивна терминална агентура през Cloudflare Worker /gemini."
    )
    parser.add_argument(
        "prompt",
        nargs="*",
        help="Еднократна заявка; ако липсва, стартира интерактивен чат.",
    )
    args = parser.parse_args(argv)

    agent = GeminiWorkerAgent()
    if args.prompt:
        try:
            print(agent.reply(" ".join(args.prompt)))
            return 0
        except (CloudflareWorkerError, ValueError) as error:
            print(f"Грешка: {error}", file=sys.stderr)
            return 1

    print("Gemini Worker Agent — въведи /exit за изход, /reset за нов разговор.")
    while True:
        try:
            user_text = input("Ти> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nКрай.")
            return 0

        if not user_text:
            continue
        command = user_text.lower()
        if command in {"/exit", "/quit"}:
            print("Край.")
            return 0
        if command == "/reset":
            agent.reset()
            print("Историята на текущата сесия е изчистена.")
            continue

        try:
            print(f"Агент> {agent.reply(user_text)}")
        except (CloudflareWorkerError, ValueError) as error:
            print(f"Грешка: {error}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
