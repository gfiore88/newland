from __future__ import annotations

import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path

from newland_engine.cli import build_parser, run_continuously


class FakeContinuousSimulation:
    def __init__(self) -> None:
        self.activations = 0

    def run(self, *, max_activations: int = 8) -> list[object]:
        if max_activations != 1:
            raise AssertionError(
                "continuous runner must advance one activation at a time"
            )
        self.activations += 1
        return [{"activation": self.activations}]


class CliTests(unittest.TestCase):
    def test_launcher_defaults_to_approved_200k_cloud_cap(self) -> None:
        launcher = (
            Path(__file__).resolve().parents[1] / "scripts" / "start-live.sh"
        ).read_text(encoding="utf-8")

        self.assertIn('CLOUD_TOKEN_CAP="${CLOUD_TOKEN_CAP:-200000}"', launcher)

    def test_continuous_mode_is_explicit_and_preserves_finite_default(self) -> None:
        parser = build_parser()

        finite = parser.parse_args(["run"])
        continuous = parser.parse_args(["run", "--continuous"])

        self.assertEqual(8, finite.activations)
        self.assertFalse(finite.continuous)
        self.assertTrue(continuous.continuous)

    def test_live_mode_defaults_to_agent_first_supervision(self) -> None:
        args = build_parser().parse_args(["live"])

        self.assertEqual("live", args.command)
        self.assertEqual(8, args.agent_weight)
        self.assertEqual("127.0.0.1", args.host)
        self.assertEqual(8765, args.port)
        self.assertFalse(args.allow_cloud_live)
        self.assertIsNone(args.cloud_token_cap)
        self.assertIsNone(args.max_activations)
        self.assertTrue(args.selective_attention)

    def test_live_accepts_explicit_dashscope_gates_and_finite_canary(self) -> None:
        args = build_parser().parse_args(
            [
                "live",
                "--model",
                "dashscope:qwen-flash-character",
                "--allow-cloud-live",
                "--cloud-token-cap",
                "10000",
                "--max-activations",
                "1",
            ]
        )

        self.assertEqual(["dashscope:qwen-flash-character"], args.models)
        self.assertTrue(args.allow_cloud_live)
        self.assertEqual(10_000, args.cloud_token_cap)
        self.assertEqual(1, args.max_activations)

    def test_run_accepts_provider_qualified_models(self) -> None:
        args = build_parser().parse_args(
            [
                "run",
                "--model",
                "dashscope:qwen-flash-character",
                "--model",
                "ollama:qwen2.5:3b",
                "--allow-cloud-live",
                "--cloud-token-cap",
                "10000",
            ]
        )

        self.assertEqual(
            ["dashscope:qwen-flash-character", "ollama:qwen2.5:3b"],
            args.models,
        )

    def test_continuous_runner_stops_between_complete_activations(self) -> None:
        simulation = FakeContinuousSimulation()
        emitted: list[list[object]] = []

        count = run_continuously(
            simulation,
            emit=emitted.append,
            stop_requested=lambda: simulation.activations >= 3,
        )

        self.assertEqual(3, count)
        self.assertEqual(3, simulation.activations)
        self.assertEqual(
            [[{"activation": 1}], [{"activation": 2}], [{"activation": 3}]],
            emitted,
        )

    def test_live_prompt_annealing_requires_explicit_opt_in(self) -> None:
        args = build_parser().parse_args(
            ["live", "--allow-prompt-annealing", "--prompt-annealer-model", "qwen3:8b"]
        )

        self.assertTrue(args.allow_prompt_annealing)
        self.assertEqual("qwen3:8b", args.prompt_annealer_model)
        self.assertTrue(
            str(args.prompt_registry).endswith("docs/prompts/agent-cognition")
        )

    def test_selective_attention_is_default_with_explicit_full_context_opt_out(
        self,
    ) -> None:
        parser = build_parser()

        run = parser.parse_args(["run"])
        live = parser.parse_args(["live"])
        explicit = parser.parse_args(["live", "--selective-attention"])
        full_context = parser.parse_args(["live", "--full-context"])

        self.assertTrue(run.selective_attention)
        self.assertTrue(live.selective_attention)
        self.assertTrue(explicit.selective_attention)
        self.assertFalse(full_context.selective_attention)

    def test_attention_mode_flags_are_mutually_exclusive(self) -> None:
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            build_parser().parse_args(
                ["live", "--selective-attention", "--full-context"]
            )

    def test_prompt_commands_expose_status_run_and_rollback(self) -> None:
        parser = build_parser()

        status = parser.parse_args(["prompts", "status"])
        run = parser.parse_args(["prompts", "run", "--model", "qwen3:8b"])
        rollback = parser.parse_args(["prompts", "rollback"])

        self.assertEqual("status", status.prompt_command)
        self.assertEqual("qwen3:8b", run.model)
        self.assertEqual("rollback", rollback.prompt_command)


if __name__ == "__main__":
    unittest.main()
