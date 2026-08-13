from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError

from newland_engine.cognition import (
    AttentionSchedule,
    CognitionContext,
    CognitionResult,
    CognitionUnavailable,
    ContextExpansionRequest,
    GenerativeCognitionPool,
    MentalUpdates,
    OllamaCognition,
)
from newland_engine.cognition.cloud_budget import (
    CloudBudgetExceeded,
    CloudUsageLedger,
)
from newland_engine.cognition.configuration import (
    LiveCloudConfigurationError,
    ModelSpec,
    validate_live_model_specs,
)
from newland_engine.cognition.dashscope_adapter import DashScopeCognition
from newland_engine.cognition.prompt_learning import PromptFailureLedger
from newland_engine.cognition.runtime import build_configured_cognition
from newland_engine.models import AgentMind, Intention, MaterialAgentState

ALIBABA_ENDPOINT = (
    "https://workspace.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1"
)
API_KEY = "test-secret-that-must-never-appear"


def cognition_context() -> CognitionContext:
    return CognitionContext(
        mind=AgentMind(
            agent_id="nwl-live-cloud",
            name="Live Cloud Newlander",
            values=["autonomia"],
            temperament=["vigile"],
        ),
        material_state=MaterialAgentState(
            agent_id="nwl-live-cloud",
            name="Live Cloud Newlander",
            location="cittadina_iniziale",
            native_language="it",
            language_proficiencies={"it": 1.0},
        ),
        observations=(),
        nearby_agents=(),
        activation_reason="test live cloud",
    )


def valid_response(*, include_usage: bool = True) -> dict[str, object]:
    content = {
        "intention": {
            "action_type": "rest",
            "target_id": None,
            "destination": None,
            "duration_minutes": 10,
            "spoken_content": None,
            "language": None,
            "resource_id": None,
            "quantity": None,
            "activity_id": None,
            "proposal_id": None,
            "dispute_id": None,
            "subject_event_id": None,
            "response": None,
            "node_id": None,
            "motivation_summary": "Scelgo autonomamente di ascoltare il corpo.",
            "confidence": 0.7,
        },
        "memory_appraisals": [],
        "mental_updates": {
            "beliefs": [],
            "relationships": [],
            "affect": None,
            "reflections": [],
            "goals": [],
            "plans": [],
            "commitments": [],
            "role_interpretations": [],
            "anamnesis_fragments": [],
            "resonance_orientation": None,
        },
        "attention_schedule": {
            "next_activation_in_ticks": 3,
            "reason": "Riascoltare il corpo.",
        },
    }
    response: dict[str, object] = {
        "choices": [
            {
                "message": {
                    "content": json.dumps(content),
                    "reasoning_content": "never persist this private reasoning",
                }
            }
        ]
    }
    if include_usage:
        response["usage"] = {
            "prompt_tokens": 50,
            "completion_tokens": 33,
            "total_tokens": 83,
            "completion_tokens_details": {"reasoning_tokens": 12},
        }
    return response


def prompt_registry_for(directory: str | Path):
    from newland_engine.cognition.prompt_registry import PromptRegistry

    from tests.test_prompt_registry import write_registry

    registry_path = Path(directory) / "prompt-registry"
    write_registry(registry_path)
    return PromptRegistry(registry_path)


class LiveModelConfigurationTests(unittest.TestCase):
    def test_model_specs_preserve_bare_ollama_tags_and_accept_qualified_models(
        self,
    ) -> None:
        self.assertEqual(
            ModelSpec("ollama", "qwen2.5:3b"),
            ModelSpec.parse("qwen2.5:3b"),
        )
        self.assertEqual(
            ModelSpec("ollama", "qwen2.5:7b"),
            ModelSpec.parse("ollama:qwen2.5:7b"),
        )
        self.assertEqual(
            ModelSpec("dashscope", "qwen-flash-character"),
            ModelSpec.parse("dashscope:qwen-flash-character"),
        )

    def test_cloud_specs_require_all_live_gates(self) -> None:
        ordinary = (ModelSpec.parse("dashscope:qwen-flash-character"),)
        valid = {
            "ordinary": ordinary,
            "reflective": ordinary,
            "allow_cloud_live": True,
            "api_key": "test-key",
            "base_url": ALIBABA_ENDPOINT,
            "cloud_token_cap": 100_000,
        }
        for missing, replacement in (
            ("allow_cloud_live", False),
            ("api_key", ""),
            ("base_url", ""),
            ("cloud_token_cap", None),
        ):
            values = {**valid, missing: replacement}
            with self.subTest(missing=missing):
                with self.assertRaises(LiveCloudConfigurationError):
                    validate_live_model_specs(**values)

    def test_ollama_only_specs_do_not_require_cloud_configuration(self) -> None:
        validate_live_model_specs(
            ordinary=(ModelSpec.parse("qwen2.5:3b"),),
            reflective=(ModelSpec.parse("ollama:qwen2.5:7b"),),
            allow_cloud_live=False,
            api_key="",
            base_url="",
            cloud_token_cap=None,
        )

    def test_expensive_models_are_refused_and_medium_models_are_reflective_only(
        self,
    ) -> None:
        for model in (
            "qwen3-next-80b-a3b-thinking",
            "qwen3-235b-a22b-thinking-2507",
        ):
            with self.subTest(model=model):
                with self.assertRaises(LiveCloudConfigurationError):
                    validate_live_model_specs(
                        ordinary=(ModelSpec("dashscope", model),),
                        reflective=(ModelSpec("dashscope", model),),
                        allow_cloud_live=True,
                        api_key="test-key",
                        base_url=ALIBABA_ENDPOINT,
                        cloud_token_cap=50_000,
                    )

        for model in ("qwen-plus-character", "qwen3-32b"):
            with self.subTest(model=model):
                with self.assertRaises(LiveCloudConfigurationError):
                    validate_live_model_specs(
                        ordinary=(ModelSpec("dashscope", model),),
                        reflective=(ModelSpec("dashscope", model),),
                        allow_cloud_live=True,
                        api_key="test-key",
                        base_url=ALIBABA_ENDPOINT,
                        cloud_token_cap=50_000,
                    )

    def test_cloud_cap_cannot_exceed_the_smallest_selected_model_policy(self) -> None:
        with self.assertRaises(LiveCloudConfigurationError):
            validate_live_model_specs(
                ordinary=(ModelSpec.parse("dashscope:qwen-flash-character"),),
                reflective=(ModelSpec.parse("dashscope:qwen-plus-character"),),
                allow_cloud_live=True,
                api_key="test-key",
                base_url=ALIBABA_ENDPOINT,
                cloud_token_cap=200_001,
            )


class CloudUsageLedgerTests(unittest.TestCase):
    def test_consumption_survives_restart_and_reduces_remaining_budget(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "runtime.db"
            with CloudUsageLedger(path, global_cap=100) as first:
                reservation = first.reserve(
                    provider="dashscope",
                    model="qwen-flash-character",
                    estimated_input_tokens=20,
                    max_output_tokens=30,
                    model_cap=100,
                )
                first.settle(
                    reservation,
                    prompt_tokens=15,
                    completion_tokens=10,
                    reasoning_tokens=0,
                    total_tokens=25,
                )

            with CloudUsageLedger(path, global_cap=100) as reopened:
                snapshot = reopened.snapshot()
                self.assertEqual(25, snapshot.consumed_tokens)
                self.assertEqual(75, snapshot.remaining_tokens)
                with self.assertRaises(CloudBudgetExceeded):
                    reopened.reserve(
                        provider="dashscope",
                        model="qwen-flash-character",
                        estimated_input_tokens=46,
                        max_output_tokens=30,
                        model_cap=100,
                    )

    def test_interrupted_reservation_is_charged_conservatively_after_restart(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "runtime.db"
            with CloudUsageLedger(path, global_cap=100) as first:
                first.reserve(
                    provider="dashscope",
                    model="qwen-flash-character",
                    estimated_input_tokens=20,
                    max_output_tokens=30,
                    model_cap=100,
                )

            with CloudUsageLedger(path, global_cap=100) as reopened:
                snapshot = reopened.snapshot()
                self.assertEqual(50, snapshot.consumed_tokens)
                self.assertEqual(0, snapshot.reserved_tokens)
                self.assertEqual(1, snapshot.interrupted_reservations)

    def test_missing_provider_usage_charges_the_full_reservation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with CloudUsageLedger(
                Path(directory) / "runtime.db", global_cap=100
            ) as ledger:
                reservation = ledger.reserve(
                    provider="dashscope",
                    model="qwen-flash-character",
                    estimated_input_tokens=20,
                    max_output_tokens=30,
                    model_cap=100,
                )
                ledger.settle(
                    reservation,
                    prompt_tokens=0,
                    completion_tokens=0,
                    reasoning_tokens=0,
                    total_tokens=None,
                )

                snapshot = ledger.snapshot()
                self.assertEqual(50, snapshot.consumed_tokens)
                self.assertEqual(0, snapshot.reserved_tokens)


class DashScopeLiveCognitionTests(unittest.TestCase):
    def test_progressive_failure_records_the_effective_prompt_version(self) -> None:
        invalid = {
            "choices": [{"message": {"content": json.dumps({"unexpected": True})}}],
            "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (
                CloudUsageLedger(root / "cloud.db", global_cap=20_000) as cloud,
                PromptFailureLedger(root / "prompt.db") as failures,
            ):
                provider = DashScopeCognition(
                    model="qwen-flash-character",
                    api_key=API_KEY,
                    base_url=ALIBABA_ENDPOINT,
                    ledger=cloud,
                    model_token_cap=20_000,
                    max_attempts=1,
                    requester=lambda request, timeout: invalid,
                    prompt_registry=prompt_registry_for(directory),
                    failure_ledger=failures,
                )
                with self.assertRaises(CognitionUnavailable):
                    provider.decide(
                        replace(cognition_context(), attention_level="focal")
                    )
                evidence = failures.pending(minimum_count=1)

        self.assertEqual(
            "agent-cognition-v4+selective-attention-v2",
            evidence[0]["prompt_version"],
        )

    def test_full_context_provider_rejects_unsolicited_expansion(self) -> None:
        expansion_response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "context_expansion": {
                                    "domains": ["memories"],
                                    "anchor_ids": [],
                                    "reason": "Richiesta non abilitata.",
                                }
                            }
                        )
                    }
                }
            ],
            "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
        }
        with tempfile.TemporaryDirectory() as directory:
            with CloudUsageLedger(Path(directory) / "cloud.db", global_cap=20_000) as ledger:
                provider = DashScopeCognition(
                    model="qwen-flash-character",
                    api_key=API_KEY,
                    base_url=ALIBABA_ENDPOINT,
                    ledger=ledger,
                    model_token_cap=20_000,
                    max_attempts=1,
                    requester=lambda request, timeout: expansion_response,
                    prompt_registry=prompt_registry_for(directory),
                )

                with self.assertRaises(CognitionUnavailable):
                    provider.decide(cognition_context())

    def test_focal_provider_can_return_a_context_expansion_request(self) -> None:
        requests: list[dict[str, object]] = []
        expansion_response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "context_expansion": {
                                    "domains": ["memories"],
                                    "anchor_ids": [],
                                    "reason": "Serve un ricordo pertinente.",
                                }
                            }
                        )
                    }
                }
            ],
            "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
        }

        def requester(request, timeout):
            requests.append(json.loads(request.data))
            return expansion_response

        with tempfile.TemporaryDirectory() as directory:
            with CloudUsageLedger(Path(directory) / "cloud.db", global_cap=20_000) as ledger:
                provider = DashScopeCognition(
                    model="qwen-flash-character",
                    api_key=API_KEY,
                    base_url=ALIBABA_ENDPOINT,
                    ledger=ledger,
                    model_token_cap=20_000,
                    requester=requester,
                    prompt_registry=prompt_registry_for(directory),
                )

                output = provider.decide(
                    replace(cognition_context(), attention_level="focal")
                )

        self.assertIsInstance(output, ContextExpansionRequest)
        self.assertEqual(("memories",), output.domains)
        system_prompt = requests[0]["messages"][0]["content"]
        self.assertIn("context_expansion", system_prompt)
        self.assertIn("oneof(", system_prompt)
        self.assertIn("obj!{", system_prompt)
        self.assertIn("field! obbligatorio", system_prompt)
        self.assertNotIn('"properties"', system_prompt)

    def test_contextual_provider_can_return_a_context_expansion_request(self) -> None:
        expansion_response = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "context_expansion": {
                                    "domains": ["beliefs"],
                                    "anchor_ids": [],
                                    "reason": "Serve una convinzione pertinente.",
                                }
                            }
                        )
                    }
                }
            ],
            "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
        }
        with tempfile.TemporaryDirectory() as directory:
            with CloudUsageLedger(Path(directory) / "cloud.db", global_cap=20_000) as ledger:
                provider = DashScopeCognition(
                    model="qwen-flash-character",
                    api_key=API_KEY,
                    base_url=ALIBABA_ENDPOINT,
                    ledger=ledger,
                    model_token_cap=20_000,
                    requester=lambda request, timeout: expansion_response,
                    prompt_registry=prompt_registry_for(directory),
                )
                output = provider.decide(
                    replace(cognition_context(), attention_level="contextual")
                )

        self.assertIsInstance(output, ContextExpansionRequest)
        self.assertEqual(("beliefs",), output.domains)

    def test_reflective_dashscope_contract_is_terminal_and_decision_only(self) -> None:
        requests: list[dict[str, object]] = []

        def requester(request, timeout):
            requests.append(json.loads(request.data))
            return valid_response()

        with tempfile.TemporaryDirectory() as directory:
            with CloudUsageLedger(Path(directory) / "cloud.db", global_cap=20_000) as ledger:
                provider = DashScopeCognition(
                    model="qwen-flash-character",
                    api_key=API_KEY,
                    base_url=ALIBABA_ENDPOINT,
                    ledger=ledger,
                    model_token_cap=20_000,
                    requester=requester,
                    prompt_registry=prompt_registry_for(directory),
                )
                result = provider.decide(
                    replace(cognition_context(), attention_level="reflective")
                )

        system_prompt = requests[0]["messages"][0]["content"]
        self.assertIsInstance(result, CognitionResult)
        self.assertEqual(
            "agent-cognition-v4+selective-attention-v2", result.prompt_version
        )
        self.assertIn("tutto il contesto disponibile", system_prompt.lower())
        self.assertIn("source_ids", system_prompt)
        self.assertIn("array vuoto", system_prompt)
        self.assertNotIn("context_expansion", system_prompt)
        response_contract = system_prompt.split("risposta finale: ", 1)[1]
        self.assertNotIn("oneof(", response_contract)

    def test_reflective_ollama_contract_is_terminal_and_decision_only(self) -> None:
        captured: dict[str, object] = {}

        class RecordingOllama(OllamaCognition):
            def _request(self, messages, schema):
                captured["messages"] = messages
                captured["schema"] = schema
                return valid_response()["choices"][0]["message"]["content"]

        with tempfile.TemporaryDirectory() as directory:
            provider = RecordingOllama(
                prompt_registry=prompt_registry_for(directory), max_attempts=1
            )
            result = provider.decide(
                replace(cognition_context(), attention_level="reflective")
            )

        serialized_schema = json.dumps(captured["schema"])
        system_prompt = captured["messages"][0]["content"]
        self.assertEqual(
            "agent-cognition-v4+selective-attention-v2", result.prompt_version
        )
        self.assertIn("tutto il contesto disponibile", system_prompt.lower())
        self.assertNotIn("context_expansion", system_prompt)
        self.assertNotIn("context_expansion", serialized_schema)
        self.assertNotIn("oneOf", captured["schema"])

    def test_reflective_ollama_repair_whitelists_visible_source_ids(self) -> None:
        invalid = json.loads(
            valid_response()["choices"][0]["message"]["content"]
        )
        invalid["mental_updates"]["reflections"] = [
            {
                "statement": "Esaminare gli edifici.",
                "confidence": 0.6,
                "source_ids": ["esaminare edifici"],
            }
        ]
        responses = [
            json.dumps(invalid),
            valid_response()["choices"][0]["message"]["content"],
        ]
        captured_messages: list[list[dict[str, str]]] = []

        class RepairingOllama(OllamaCognition):
            def _request(self, messages, schema):
                captured_messages.append(list(messages))
                return responses.pop(0)

        with tempfile.TemporaryDirectory() as directory:
            provider = RepairingOllama(
                prompt_registry=prompt_registry_for(directory), max_attempts=2
            )
            result = provider.decide(
                replace(cognition_context(), attention_level="reflective")
            )

        repair = captured_messages[1][-1]["content"]
        self.assertEqual(2, result.attempts)
        self.assertIn("ID ammessi: []", repair)
        self.assertNotIn("nwl-live-cloud", repair)
        self.assertIn("risultato cognitivo JSON", repair)

    def test_valid_cloud_result_has_canonical_live_provenance_and_usage(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with CloudUsageLedger(
                Path(directory) / "runtime.db", global_cap=20_000
            ) as ledger:
                provider = DashScopeCognition(
                    model="qwen-flash-character",
                    api_key=API_KEY,
                    base_url=ALIBABA_ENDPOINT,
                    ledger=ledger,
                    model_token_cap=20_000,
                    requester=lambda request, timeout: valid_response(),
                    prompt_registry=prompt_registry_for(directory),
                )

                result = provider.decide(cognition_context())

                self.assertEqual("dashscope", result.provider)
                self.assertEqual("qwen-flash-character", result.model)
                self.assertEqual("rest", result.intention.action_type)
                self.assertEqual("agent-cognition-v4", result.prompt_version)
                self.assertEqual(64, len(result.prompt_hash))
                self.assertEqual(64, len(result.schema_hash))
                self.assertEqual(83, ledger.snapshot().consumed_tokens)
                health = json.dumps(provider.health())
                self.assertNotIn("never persist this private reasoning", health)
                self.assertNotIn(API_KEY, health)

    def test_provider_hot_reloads_candidate_between_complete_inferences(self) -> None:
        from newland_engine.cognition.prompt_registry import PromptRegistry

        from tests.test_prompt_registry import write_registry

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registry_path = root / "registry"
            write_registry(registry_path)
            registry = PromptRegistry(registry_path)
            with CloudUsageLedger(
                root / "cloud.db", global_cap=20_000
            ) as ledger:
                provider = DashScopeCognition(
                    model="qwen-flash-character",
                    api_key=API_KEY,
                    base_url=ALIBABA_ENDPOINT,
                    ledger=ledger,
                    model_token_cap=20_000,
                    requester=lambda request, timeout: valid_response(),
                    prompt_registry=registry,
                )
                baseline = provider.decide(cognition_context())
                candidate = registry.stage_candidate(
                    lessons=[
                        {
                            "lesson_id": "les-shape",
                            "violation_codes": ["response.shape"],
                            "text": "Restituisci tutti i campi richiesti.",
                            "rationale": "Mantiene il contratto.",
                            "risks": [],
                        }
                    ]
                )
                canary = provider.decide(cognition_context())

            self.assertEqual("agent-cognition-v4", baseline.prompt_version)
            self.assertEqual(candidate.version, canary.prompt_version)
            self.assertNotEqual(baseline.prompt_hash, canary.prompt_hash)

    def test_missing_usage_charges_full_request_reservation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            with CloudUsageLedger(
                Path(directory) / "runtime.db", global_cap=20_000
            ) as ledger:
                provider = DashScopeCognition(
                    model="qwen-flash-character",
                    api_key=API_KEY,
                    base_url=ALIBABA_ENDPOINT,
                    ledger=ledger,
                    model_token_cap=20_000,
                    max_output_tokens=128,
                    requester=lambda request, timeout: valid_response(
                        include_usage=False
                    ),
                    prompt_registry=prompt_registry_for(directory),
                )

                provider.decide(cognition_context())

                self.assertGreater(ledger.snapshot().consumed_tokens, 128)

    def test_free_tier_403_is_terminal_for_cloud_family_without_retry(self) -> None:
        calls = 0

        def quota_exhausted(request: object, timeout: float) -> dict[str, object]:
            nonlocal calls
            calls += 1
            body = json.dumps(
                {
                    "code": "AllocationQuota.FreeTierOnly",
                    "message": f"quota stopped for {API_KEY}",
                }
            ).encode()
            raise HTTPError(
                url=ALIBABA_ENDPOINT,
                code=403,
                msg="Forbidden",
                hdrs=None,
                fp=BytesIO(body),
            )

        with tempfile.TemporaryDirectory() as directory:
            with CloudUsageLedger(
                Path(directory) / "runtime.db", global_cap=20_000
            ) as ledger:
                provider = DashScopeCognition(
                    model="qwen-flash-character",
                    api_key=API_KEY,
                    base_url=ALIBABA_ENDPOINT,
                    ledger=ledger,
                    model_token_cap=20_000,
                    requester=quota_exhausted,
                )

                with self.assertRaises(CognitionUnavailable) as raised:
                    provider.decide(cognition_context())

                self.assertEqual("dashscope", raised.exception.stop_provider_family)
                self.assertEqual(1, calls)
                self.assertNotIn(API_KEY, str(raised.exception.failures))
                self.assertGreater(ledger.snapshot().consumed_tokens, 0)

    def test_circuit_opens_after_consecutive_transport_failures(self) -> None:
        calls = 0

        def unavailable(request: object, timeout: float) -> dict[str, object]:
            nonlocal calls
            calls += 1
            raise OSError("network unavailable")

        with tempfile.TemporaryDirectory() as directory:
            with CloudUsageLedger(
                Path(directory) / "runtime.db", global_cap=20_000
            ) as ledger:
                provider = DashScopeCognition(
                    model="qwen-flash-character",
                    api_key=API_KEY,
                    base_url=ALIBABA_ENDPOINT,
                    ledger=ledger,
                    model_token_cap=20_000,
                    requester=unavailable,
                    max_attempts=1,
                    circuit_failure_threshold=2,
                    circuit_cooldown_seconds=60,
                    clock=lambda: 10.0,
                )
                for _ in range(3):
                    with self.assertRaises(CognitionUnavailable):
                        provider.decide(cognition_context())

                self.assertEqual(2, calls)
                self.assertEqual("open", provider.health()["circuit_state"])

    def test_repair_explains_empty_inventory_without_choosing_an_action(self) -> None:
        requests: list[dict[str, object]] = []
        invalid = valid_response()
        invalid_content = json.loads(
            invalid["choices"][0]["message"]["content"]
        )
        invalid_content["intention"]["action_type"] = "consume"
        invalid_content["intention"]["resource_id"] = None
        invalid["choices"][0]["message"]["content"] = json.dumps(
            invalid_content
        )
        responses = [invalid, valid_response()]

        def requester(request: object, timeout: float) -> dict[str, object]:
            requests.append(json.loads(request.data.decode("utf-8")))
            return responses.pop(0)

        with tempfile.TemporaryDirectory() as directory:
            with CloudUsageLedger(
                Path(directory) / "runtime.db", global_cap=20_000
            ) as ledger:
                provider = DashScopeCognition(
                    model="qwen-flash-character",
                    api_key=API_KEY,
                    base_url=ALIBABA_ENDPOINT,
                    ledger=ledger,
                    model_token_cap=20_000,
                    requester=requester,
                    prompt_registry=prompt_registry_for(directory),
                )
                result = provider.decide(cognition_context())

        repair = requests[1]["messages"][-1]["content"]
        previous = requests[1]["messages"][-2]
        self.assertEqual(2, result.attempts)
        self.assertEqual("assistant", previous["role"])
        self.assertIn('"action_type": "consume"', previous["content"])
        self.assertIn("carried è vuoto", repair)
        self.assertIn("non inventare resource_id", repair)
        self.assertNotIn("scegli move", repair)

    def test_exhausted_candidate_contract_failure_rolls_back_registry(self) -> None:
        from newland_engine.cognition.prompt_registry import PromptRegistry

        from tests.test_prompt_registry import write_registry

        invalid = valid_response()
        invalid["choices"][0]["message"]["content"] = json.dumps(
            {
                "intention": "rest",
                "memory_appraisals": [],
                "mental_updates": {},
                "attention_schedule": {},
            }
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registry_path = root / "registry"
            write_registry(registry_path)
            registry = PromptRegistry(registry_path)
            candidate = registry.stage_candidate(
                lessons=[
                    {
                        "lesson_id": "les-shape",
                        "violation_codes": ["response.shape"],
                        "text": "Restituisci la forma JSON richiesta.",
                        "rationale": "Chiarisce la forma.",
                        "risks": [],
                    }
                ]
            )
            with CloudUsageLedger(
                root / "cloud.db", global_cap=20_000
            ) as cloud_ledger:
                provider = DashScopeCognition(
                    model="qwen-flash-character",
                    api_key=API_KEY,
                    base_url=ALIBABA_ENDPOINT,
                    ledger=cloud_ledger,
                    model_token_cap=20_000,
                    requester=lambda request, timeout: invalid,
                    prompt_registry=registry,
                )
                with self.assertRaises(CognitionUnavailable):
                    provider.decide(cognition_context())

            self.assertEqual(
                "agent-cognition-v4", registry.health()["active_version"]
            )
            self.assertIsNone(registry.health()["candidate_version"])

    def test_terminal_cloud_failure_skips_other_cloud_and_uses_local_generator(
        self,
    ) -> None:
        class TerminalCloud:
            provider_family = "dashscope"

            def decide(self, context: CognitionContext) -> CognitionResult:
                raise CognitionUnavailable(
                    [{"model": "cloud-primary", "error": "quota"}],
                    stop_provider_family="dashscope",
                )

        class ForbiddenCloud:
            provider_family = "dashscope"

            def decide(self, context: CognitionContext) -> CognitionResult:
                raise AssertionError("second cloud provider must be skipped")

        class LocalGenerator:
            provider_family = "ollama"

            def decide(self, context: CognitionContext) -> CognitionResult:
                return CognitionResult(
                    intention=Intention(
                        action_type="rest",
                        motivation_summary="Decisione generata localmente.",
                    ),
                    memory_appraisals=(),
                    mental_updates=MentalUpdates(),
                    attention_schedule=AttentionSchedule(
                        3, "Riconsiderare la situazione."
                    ),
                    provider="ollama",
                    model="local-generator",
                    inference_id="local-inference",
                    attempts=1,
                )

        result = GenerativeCognitionPool(
            [TerminalCloud(), ForbiddenCloud(), LocalGenerator()]
        ).decide(cognition_context())

        self.assertEqual("ollama", result.provider)


class ConfiguredCognitionRuntimeTests(unittest.TestCase):
    def test_reflective_replay_ends_in_decision_after_two_expansions(self) -> None:
        expansion = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "context_expansion": {
                                    "domains": ["memories"],
                                    "anchor_ids": [],
                                    "reason": "Serve altro contesto pertinente.",
                                }
                            }
                        )
                    }
                }
            ],
            "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
        }
        responses = [expansion, expansion, valid_response()]
        requests: list[dict[str, object]] = []

        def requester(request, timeout):
            requests.append(json.loads(request.data))
            return responses.pop(0)

        with tempfile.TemporaryDirectory() as directory:
            from tests.test_prompt_registry import write_registry

            prompt_registry_path = Path(directory) / "prompt-registry"
            write_registry(prompt_registry_path)
            configured = build_configured_cognition(
                ordinary_models=("dashscope:qwen-flash-character",),
                reflective_models=(),
                allow_cloud_live=True,
                api_key=API_KEY,
                base_url=ALIBABA_ENDPOINT,
                cloud_token_cap=20_000,
                ledger_path=Path(directory) / "cloud.db",
                prompt_registry_path=prompt_registry_path,
                selective_attention=True,
                dashscope_requester=requester,
            )
            try:
                result = configured.cognition.decide(cognition_context())
            finally:
                configured.close()

        terminal_prompt = requests[2]["messages"][0]["content"]
        self.assertEqual("reflective", result.attention_level)
        self.assertEqual(2, result.attention_expansions)
        self.assertEqual("rest", result.intention.action_type)
        self.assertNotIn("context_expansion", terminal_prompt)

    def test_factory_runs_progressive_expansion_before_returning_intention(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            from tests.test_prompt_registry import write_registry

            prompt_registry_path = Path(directory) / "prompt-registry"
            write_registry(prompt_registry_path)
            responses = [
                {
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "context_expansion": {
                                            "domains": ["memories"],
                                            "anchor_ids": [],
                                            "reason": "Cerco un precedente pertinente.",
                                        }
                                    }
                                )
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
                },
                valid_response(),
            ]
            configured = build_configured_cognition(
                ordinary_models=("dashscope:qwen-flash-character",),
                reflective_models=(),
                allow_cloud_live=True,
                api_key=API_KEY,
                base_url=ALIBABA_ENDPOINT,
                cloud_token_cap=10_000,
                ledger_path=Path(directory) / "cloud.db",
                prompt_registry_path=prompt_registry_path,
                selective_attention=True,
                dashscope_requester=lambda request, timeout: responses.pop(0),
            )
            try:
                result = configured.cognition.decide(cognition_context())
            finally:
                configured.close()

        self.assertEqual("rest", result.intention.action_type)
        self.assertEqual("contextual", result.attention_level)
        self.assertEqual(1, result.attention_expansions)
        self.assertEqual(("memories",), result.attention_domains)
        self.assertEqual(
            "agent-cognition-v4+selective-attention-v2", result.prompt_version
        )
        self.assertEqual(64, len(result.prompt_hash))
        self.assertEqual(64, len(result.schema_hash))
        self.assertEqual(
            1, configured.health()["selective_attention"]["decisions"]
        )

    def test_factory_builds_mixed_pool_and_exposes_safe_cloud_health(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            from tests.test_prompt_registry import write_registry

            prompt_registry_path = Path(directory) / "prompt-registry"
            write_registry(prompt_registry_path)
            configured = build_configured_cognition(
                ordinary_models=(
                    "dashscope:qwen-flash-character",
                    "ollama:qwen2.5:3b",
                ),
                reflective_models=("ollama:qwen2.5:7b",),
                allow_cloud_live=True,
                api_key=API_KEY,
                base_url=ALIBABA_ENDPOINT,
                cloud_token_cap=10_000,
                ledger_path=Path(directory) / "cloud.db",
                prompt_registry_path=prompt_registry_path,
                dashscope_requester=lambda request, timeout: valid_response(),
            )
            try:
                result = configured.cognition.decide(cognition_context())
                health = configured.health()
            finally:
                configured.close()
            closed_health = configured.health()

        self.assertEqual("dashscope", result.provider)
        self.assertEqual(
            ["dashscope:qwen-flash-character", "ollama:qwen2.5:3b"],
            health["configured_models"]["ordinary"],
        )
        rendered = json.dumps(health)
        self.assertNotIn(API_KEY, rendered)
        self.assertEqual(83, health["cloud_budget"]["consumed_tokens"])
        self.assertEqual(health, closed_health)

    def test_factory_rejects_missing_cloud_gate_before_creating_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            ledger_path = Path(directory) / "cloud.db"
            with self.assertRaises(LiveCloudConfigurationError):
                build_configured_cognition(
                    ordinary_models=("dashscope:qwen-flash-character",),
                    reflective_models=(),
                    allow_cloud_live=False,
                    api_key=API_KEY,
                    base_url=ALIBABA_ENDPOINT,
                    cloud_token_cap=10_000,
                    ledger_path=ledger_path,
                )
            self.assertFalse(ledger_path.exists())


if __name__ == "__main__":
    unittest.main()
