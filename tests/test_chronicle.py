from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from newland_engine.chronicle import (
    ChronicleContext,
    ChronicleEntry,
    ChronicleStore,
    ChronicleUnavailable,
    ChronicleWorker,
    GenerativeChroniclerPool,
    OllamaChronicler,
)
from newland_engine.cli import build_parser
from newland_engine.event_store import EventStore
from newland_engine.models import EventEnvelope, world_time_for_tick


class RecordingChronicler:
    def __init__(self) -> None:
        self.contexts: list[ChronicleContext] = []

    def narrate(self, context: ChronicleContext) -> ChronicleEntry:
        self.contexts.append(context)
        first = context.events[0]
        last = context.events[-1]
        assert first.sequence is not None
        assert last.sequence is not None
        return ChronicleEntry(
            from_sequence=first.sequence,
            through_sequence=last.sequence,
            world_tick=last.world_tick,
            world_time=last.world_time,
            title="Una soglia quieta",
            prose="Elia giunse nel villaggio, mentre il mattino restava immobile.",
            source_event_ids=tuple(event.event_id for event in context.events),
            provider="test-double",
            model="generated",
            inference_id="inference-test",
            attempts=1,
        )


class FailingChronicler:
    def narrate(self, context: ChronicleContext) -> ChronicleEntry:
        raise ChronicleUnavailable([{"model": "failed", "error": "offline"}])


class ChronicleTests(unittest.TestCase):
    def test_cli_defaults_to_a_continuous_generative_chronicler(self) -> None:
        args = build_parser().parse_args(["chronicle"])

        self.assertEqual("chronicle", args.command)
        self.assertFalse(args.once)
        self.assertEqual(20, args.batch_size)
        self.assertIsNone(args.models)

    def test_worker_writes_derived_entry_without_touching_canonical_log(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            event_path = Path(directory) / "newland.db"
            chronicle_path = Path(directory) / "newland.chronicle.db"
            original_events = self._seed(event_path)
            chronicler = RecordingChronicler()
            worker = ChronicleWorker(
                event_path,
                chronicle_path,
                chronicler,
                batch_size=1,
            )

            bootstrap = worker.run_once()
            registration = worker.run_once()
            arrival = worker.run_once()
            exhausted = worker.run_once()

            self.assertIsNone(bootstrap)
            self.assertIsNone(registration)
            self.assertEqual((3, 3), (arrival.from_sequence, arrival.through_sequence))
            self.assertIsNone(exhausted)
            with ChronicleStore(chronicle_path, read_only=True) as store:
                self.assertEqual([1], [entry.sequence for entry in store.entries()])
                self.assertEqual(3, store.last_source_sequence())
            with EventStore(event_path, read_only=True) as store:
                self.assertEqual(
                    [event.event_id for event in original_events],
                    [event.event_id for event in store.events()],
                )
            self.assertEqual(
                "Elia", chronicler.contexts[-1].world["agents"]["elia"]["name"]
            )

    def test_empty_world_advances_without_calling_the_chronicler(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            event_path = Path(directory) / "newland.db"
            chronicle_path = Path(directory) / "newland.chronicle.db"
            with EventStore(event_path) as store:
                initialized = store.append(self._events()[0])
            chronicler = RecordingChronicler()

            entry = ChronicleWorker(event_path, chronicle_path, chronicler).run_once()

            self.assertIsNone(entry)
            self.assertEqual([], chronicler.contexts)
            with ChronicleStore(chronicle_path, read_only=True) as store:
                self.assertEqual([], store.entries())
                self.assertEqual(initialized.sequence, store.last_source_sequence())

    def test_ollama_prompt_contains_only_narratable_event_facts(self) -> None:
        event = replace(self._events()[2], sequence=3)
        chronicler = OllamaChronicler(max_attempts=1)
        requests: list[dict[str, object]] = []
        responses = iter(
            [
                (
                    '{"title":"Un arrivo","passages":['
                    f'{{"text":"Elia arriva nel villaggio.",'
                    f'"source_event_ids":["{event.event_id}"]}}]}}'
                ),
                '{"supported":true,"issues":[]}',
            ]
        )

        def request(messages, **kwargs):
            requests.append({"messages": messages, **kwargs})
            return next(responses)

        chronicler._request = request  # type: ignore[method-assign]
        chronicler.narrate(
            ChronicleContext(
                (event,),
                {
                    "agents": {
                        "elia": {"name": "Elia", "inventory": {"acqua": 10}}
                    },
                    "resources": {"berries": {"label": "bacche"}},
                },
            )
        )

        generation_payload = requests[0]["messages"][1]["content"]
        review_payload = requests[1]["messages"][1]["content"]
        self.assertNotIn('"world"', generation_payload)
        self.assertNotIn('"world"', review_payload)
        self.assertNotIn("berries", generation_payload)
        self.assertNotIn("inventory", generation_payload)
        self.assertEqual(0.45, requests[0]["temperature"])

    def test_store_migrates_entry_cursor_and_keeps_progress_monotonic(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "chronicle.db"
            with ChronicleStore(path) as store:
                stored = store.append(
                    ChronicleEntry(
                        from_sequence=2,
                        through_sequence=4,
                        world_tick=1,
                        world_time=world_time_for_tick(1),
                        title="Un fatto",
                        prose="Elia arriva.",
                        source_event_ids=("event-4",),
                        provider="test",
                        model="test",
                        inference_id="test-inference",
                        attempts=1,
                    )
                )
                self.assertEqual(1, stored.sequence)
                store.connection.execute("DROP TABLE chronicle_progress")
                store.connection.commit()

            with ChronicleStore(path) as migrated:
                self.assertEqual(4, migrated.last_source_sequence())
                migrated.advance_source_sequence(3)
                self.assertEqual(4, migrated.last_source_sequence())
                migrated.advance_source_sequence(6)
                self.assertEqual(6, migrated.last_source_sequence())

    def test_chronicler_rejects_first_person_regression_deterministically(self) -> None:
        event = replace(self._events()[0], sequence=1)
        false_chronicle = (
            "Ho osservato la sorgente. Ho preso le bacche. "
            "Ho portato acqua e sento un peso sul cuore."
        )

        with self.assertRaisesRegex(ValueError, "first-person"):
            OllamaChronicler._validate_passage_claims(false_chronicle, [event])

    def test_chronicler_rejects_material_action_without_compatible_event(self) -> None:
        event = replace(self._events()[2], sequence=3)

        unsupported_claims = (
            "Elia raccoglie le bacche selvatiche.",
            "Elia porta acqua dalla sorgente.",
        )
        for claim in unsupported_claims:
            with self.subTest(claim=claim):
                with self.assertRaisesRegex(ValueError, "ResourceGathered"):
                    OllamaChronicler._validate_passage_claims(claim, [event])

    def test_chronicler_rejects_invented_social_entities(self) -> None:
        event = replace(self._events()[2], sequence=3)

        with self.assertRaisesRegex(ValueError, "FamilyGroupUpdated"):
            OllamaChronicler._validate_passage_claims(
                "La famiglia è soddisfatta.", [event]
            )

    def test_chronicler_rejects_invented_objects_and_environmental_state(self) -> None:
        arrival = replace(self._events()[2], sequence=3)
        gathered = EventEnvelope(
            event_type="ResourceGathered",
            world_tick=1,
            world_time=world_time_for_tick(1),
            actor_ids=("elia",),
            location="bosco",
            payload={"resource_id": "bacche", "kind": "bacche", "quantity": 1.0},
            sequence=4,
        )
        unsupported_claims = (
            ("Elia raccoglie una cesta di bacche.", [gathered]),
            ("L'acqua scorre dolcemente.", [arrival]),
            ("Il terreno è arido.", [arrival]),
            ("Il bosco è avvolto dal silenzio.", [arrival]),
        )

        for claim, events in unsupported_claims:
            with self.subTest(claim=claim):
                with self.assertRaisesRegex(ValueError, "explicit event fact"):
                    OllamaChronicler._validate_passage_claims(claim, events)

    def test_chronicler_rejects_narrator_as_an_observing_actor(self) -> None:
        event = replace(self._events()[2], sequence=3)

        with self.assertRaisesRegex(ValueError, "narrator as an actor"):
            OllamaChronicler._validate_passage_claims(
                "Il Cronista osserva Elia arrivare.", [event]
            )

    def test_chronicler_rejects_inferred_environmental_absence(self) -> None:
        event = replace(self._events()[2], sequence=3)

        with self.assertRaisesRegex(ValueError, "infers an absence"):
            OllamaChronicler._validate_passage_claims(
                "Nel villaggio si nota un'assenza di pioggia.", [event]
            )

    def test_chronicler_accepts_observed_action_with_compatible_event(self) -> None:
        event = EventEnvelope(
            event_type="ResourceGathered",
            world_tick=1,
            world_time=world_time_for_tick(1),
            actor_ids=("elia",),
            location="bosco",
            payload={"resource_id": "bacche", "quantity": 1.0},
            sequence=4,
        )

        OllamaChronicler._validate_passage_claims(
            "Elia raccoglie le bacche selvatiche.", [event]
        )

    def test_third_person_plural_is_not_mistaken_for_narrator_voice(self) -> None:
        event = replace(
            self._events()[2],
            sequence=3,
            actor_ids=("elia", "ada"),
            payload={"name": "Elia e Ada", "arrival_companion_ids": ("ada",)},
        )

        OllamaChronicler._validate_passage_claims(
            "Elia e Ada arrivano nel villaggio e sono presenti.", [event]
        )

    def test_chronicler_rejects_past_or_future_action_as_non_present(self) -> None:
        event = EventEnvelope(
            event_type="ResourceGathered",
            world_tick=1,
            world_time=world_time_for_tick(1),
            actor_ids=("elia",),
            location="bosco",
            payload={"resource_id": "bacche", "quantity": 1.0},
            sequence=4,
        )

        for claim in (
            "Elia ha raccolto le bacche.",
            "Elia notò il sentiero.",
            "Elia raccoglierà le bacche.",
        ):
            with self.subTest(claim=claim):
                with self.assertRaisesRegex(ValueError, "tempo non valido"):
                    OllamaChronicler._validate_passage_claims(claim, [event])

    def test_chronicler_prompt_requires_present_offscreen_voice(self) -> None:
        prompt = OllamaChronicler._system_prompt().casefold()

        self.assertIn("voce fuori campo", prompt)
        self.assertIn("presente narrativo", prompt)
        self.assertIn("non usare passato prossimo", prompt)
        self.assertIn("non possiedi un corpo", prompt)

    def test_failed_generation_leaves_no_entry_and_can_be_retried(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            event_path = Path(directory) / "newland.db"
            chronicle_path = Path(directory) / "newland.chronicle.db"
            self._seed(event_path)
            worker = ChronicleWorker(event_path, chronicle_path, FailingChronicler())

            with self.assertRaises(ChronicleUnavailable):
                worker.run_once()

            with ChronicleStore(chronicle_path, read_only=True) as store:
                self.assertEqual([], store.entries())
                self.assertEqual(0, store.last_source_sequence())

    def test_pool_fails_over_only_to_another_generative_provider(self) -> None:
        events = [
            replace(event, sequence=index)
            for index, event in enumerate(self._events(), start=1)
        ]
        successful = RecordingChronicler()
        pool = GenerativeChroniclerPool([FailingChronicler(), successful])

        entry = pool.narrate(ChronicleContext(tuple(events), {"agents": {}}))

        self.assertEqual("generated", entry.model)
        self.assertEqual(1, len(successful.contexts))

    def test_ollama_rejects_prose_with_invented_provenance(self) -> None:
        events = [
            replace(event, sequence=index)
            for index, event in enumerate(self._events(), start=1)
        ]
        chronicler = OllamaChronicler(max_attempts=1)
        chronicler._request = lambda messages, **kwargs: (  # type: ignore[method-assign]
            '{"title":"Titolo","passages":['
            '{"text":"Testo","source_event_ids":["invented"]}]}'
        )

        with self.assertRaises(ChronicleUnavailable) as raised:
            chronicler.narrate(ChronicleContext(tuple(events), {"agents": {}}))

        self.assertIn("unknown events", raised.exception.failures[0]["error"])

    def test_ollama_retries_instead_of_accepting_unsupported_prose(self) -> None:
        events = [
            replace(event, sequence=index)
            for index, event in enumerate(self._events(), start=1)
        ]
        chronicler = OllamaChronicler(max_attempts=1)
        responses = iter(
            [
                json_for_passage(events[0].event_id),
                '{"supported":false,"issues":["future claim"]}',
            ]
        )
        chronicler._request = lambda messages, **kwargs: next(responses)  # type: ignore[method-assign]

        with self.assertRaises(ChronicleUnavailable) as raised:
            chronicler.narrate(ChronicleContext(tuple(events), {"agents": {}}))

        self.assertIn("grounding review failed", raised.exception.failures[0]["error"])

    def test_ollama_rejects_inferred_absence_without_a_negative_event(self) -> None:
        events = [replace(self._events()[0], sequence=1)]
        chronicler = OllamaChronicler(max_attempts=1)
        responses = iter(
            [
                (
                    '{"title":"Titolo","passages":['
                    f'{{"text":"Non vi erano altri luoghi.",'
                    f'"source_event_ids":["{events[0].event_id}"]}}]}}'
                ),
            ]
        )
        chronicler._request = lambda messages, **kwargs: next(responses)  # type: ignore[method-assign]

        with self.assertRaises(ChronicleUnavailable) as raised:
            chronicler.narrate(ChronicleContext(tuple(events), {"agents": {}}))

        self.assertIn("infers an absence", raised.exception.failures[0]["error"])

    @staticmethod
    def _seed(path: Path) -> list[EventEnvelope]:
        events = ChronicleTests._events()
        with EventStore(path) as store:
            return store.append_many(events)

    @staticmethod
    def _events() -> list[EventEnvelope]:
        return [
            EventEnvelope(
                event_type="WorldInitialized",
                world_tick=0,
                world_time=world_time_for_tick(0),
                payload={"locations": {"village": []}},
            ),
            EventEnvelope(
                event_type="AgentRegistered",
                world_tick=0,
                world_time=world_time_for_tick(0),
                actor_ids=("elia",),
                location="village",
                payload={"name": "Elia", "location": "village"},
                visibility="private",
                recipient_ids=("elia",),
            ),
            EventEnvelope(
                event_type="AgentArrived",
                world_tick=0,
                world_time=world_time_for_tick(0),
                actor_ids=("elia",),
                location="village",
                payload={"name": "Elia", "arrival_companion_ids": ()},
                visibility="local",
                recipient_ids=("elia",),
            ),
        ]


def json_for_passage(event_id: str) -> str:
    return (
        '{"title":"Titolo","passages":['
        f'{{"text":"Testo","source_event_ids":["{event_id}"]}}]}}'
    )


if __name__ == "__main__":
    unittest.main()
