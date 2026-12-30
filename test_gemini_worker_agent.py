from __future__ import annotations

import unittest

from gemini_worker_agent import GeminiWorkerAgent


class FakeClient:
    def __init__(self) -> None:
        self.prompts: list[str] = []

    def ask_gemini(self, prompt: str) -> dict[str, str]:
        self.prompts.append(prompt)
        return {"text": f"Тестов отговор {len(self.prompts)}"}


class GeminiWorkerAgentTests(unittest.TestCase):
    def test_reply_sends_prompt_and_returns_text(self) -> None:
        client = FakeClient()
        agent = GeminiWorkerAgent(client=client)  # type: ignore[arg-type]

        answer = agent.reply("Здравей")

        self.assertEqual(answer, "Тестов отговор 1")
        self.assertIn("Потребител: Здравей", client.prompts[0])
        self.assertEqual(len(agent.history), 1)

    def test_follow_up_includes_previous_exchange(self) -> None:
        client = FakeClient()
        agent = GeminiWorkerAgent(client=client)  # type: ignore[arg-type]

        agent.reply("Първо съобщение")
        agent.reply("Продължи оттам")

        self.assertIn("Потребител: Първо съобщение", client.prompts[1])
        self.assertIn("Асистент: Тестов отговор 1", client.prompts[1])
        self.assertIn("Потребител: Продължи оттам", client.prompts[1])

    def test_reset_clears_history(self) -> None:
        client = FakeClient()
        agent = GeminiWorkerAgent(client=client)  # type: ignore[arg-type]

        agent.reply("Съобщение")
        agent.reset()
        agent.reply("Нов разговор")

        self.assertNotIn("Съобщение", client.prompts[1])
        self.assertEqual(len(agent.history), 1)

    def test_empty_message_is_rejected_without_network_call(self) -> None:
        client = FakeClient()
        agent = GeminiWorkerAgent(client=client)  # type: ignore[arg-type]

        with self.assertRaises(ValueError):
            agent.reply("   ")

        self.assertEqual(client.prompts, [])


if __name__ == "__main__":
    unittest.main()
