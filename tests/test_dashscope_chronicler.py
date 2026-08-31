import json
import unittest

from newland_engine.chronicle import (
    ChronicleContext,
    ChronicleUnavailable,
    DashScopeChronicler,
    OllamaChronicler,
    build_chronicler_pool,
)
from newland_engine.models import EventEnvelope


def _sample_events() -> list[EventEnvelope]:
    return [
        EventEnvelope(
            sequence=1,
            world_tick=1,
            world_time="0001-01-01T06:00:00+00:00",
            event_type="AgentArrived",
            actor_ids=("nwl-001",),
            location="cittadina_iniziale",
            payload={"name": "Elia", "location": "cittadina_iniziale"},
            visibility="public",
            event_id="e001",
        ),
        EventEnvelope(
            sequence=2,
            world_tick=2,
            world_time="0001-01-01T06:10:00+00:00",
            event_type="AgentMoved",
            actor_ids=("nwl-001",),
            location="bosco_est",
            payload={"origin": "cittadina_iniziale", "destination": "bosco_est"},
            visibility="public",
            event_id="e002",
        ),
    ]


class TestDashScopeChronicler(unittest.TestCase):
    def test_dashscope_chronicler_requires_api_key(self):
        with self.assertRaises(ValueError) as ctx:
            DashScopeChronicler(api_key="")
        self.assertIn("requires an API key", str(ctx.exception))

    def test_dashscope_chronicler_successful_narration(self):
        events = _sample_events()
        world = {
            "agents": {"nwl-001": {"name": "Elia", "location": "bosco_est"}},
            "locations": {"cittadina_iniziale": {}, "bosco_est": {}},
        }
        context = ChronicleContext(events=tuple(events), world=world)

        draft_response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "title": "L'arrivo di Elia a bosco est",
                                "passages": [
                                    {
                                        "text": "Elia arriva nella cittadina iniziale.",
                                        "source_event_ids": ["e001"],
                                    },
                                    {
                                        "text": "Elia si sposta verso bosco est.",
                                        "source_event_ids": ["e002"],
                                    },
                                ],
                            }
                        )
                    }
                }
            ]
        }
        review_response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps({"supported": True, "issues": []})
                    }
                }
            ]
        }

        call_count = 0

        def mock_requester(request, timeout):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return draft_response
            return review_response

        chronicler = DashScopeChronicler(
            api_key="sk-test-key",
            requester=mock_requester,
        )
        entry = chronicler.narrate(context)
        self.assertEqual(entry.title, "L'arrivo di Elia a bosco est")
        self.assertEqual(entry.provider, "dashscope")
        self.assertEqual(entry.from_sequence, 1)
        self.assertEqual(entry.through_sequence, 2)
        self.assertIn("Elia arriva", entry.prose)

    def test_build_chronicler_pool_instantiates_dashscope_and_ollama(self):
        pool = build_chronicler_pool(
            ["dashscope:qwen-flash-character", "ollama:qwen2.5:latest"],
            api_key="sk-test",
        )
        self.assertEqual(len(pool.providers), 2)
        self.assertIsInstance(pool.providers[0], DashScopeChronicler)
        self.assertIsInstance(pool.providers[1], OllamaChronicler)


if __name__ == "__main__":
    unittest.main()

