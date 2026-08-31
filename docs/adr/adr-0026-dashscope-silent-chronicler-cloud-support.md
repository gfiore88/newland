---
id: adr-0026
title: "DashScope Cloud Support for Silent Chronicler with Tiered Local Fallback"
status: "Accepted"
date: "2026-08-31"
authors: ["Agent AI", "Giovanni Fiore"]
tags: ["observer", "chronicler", "dashscope", "cloud", "grounding", "event-sourcing"]
---

# ADR-0026: DashScope Cloud Support for Silent Chronicler with Tiered Local Fallback

## Context & Problem Statement

ADR-0022 established strict factual grounding and non-interactive third-person narrative rules for the Silent Chronicler. However, the runtime implementation in `engine/newland_engine/live.py` and `engine/newland_engine/chronicle.py` only instantiated `OllamaChronicler`, restricting historical diarization to local LLMs (`qwen2.5:3b`, `qwen2.5:latest`, `qwen3:8b`).

During live simulation runs, this constraint caused two critical operational bottlenecks:
1. **Inference Admission Starvation**: `LiveSupervisor` manages a unified local `InferenceAdmission` semaphore. When local chronicler generations experience grounding retry loops on 7B/8B models (taking 60–80s per batch), agent cognitive activations are queued and starved of compute slots.
2. **Grounding Fragility on Small Local Models**: Local models frequently produce ungrounded environmental descriptions or non-present tense phrasing, triggering repeated `ChronicleUnavailable` rejections.

We must introduce `DashScopeChronicler` into the chronicler provider ecosystem, allowing the Silent Chronicler to use fast, compliant cloud models (e.g. `dashscope:qwen-flash-character`) governed by persistent token budget policies, while preserving automatic fallback to local Ollama models.

## Decision Drivers

- [DRV-001] **Runtime Concurrency**: Chronicler generation in the cloud must not block local agent inference slots or starve live cognitive cycles.
- [DRV-002] **Grounding Adherence**: High-capability instruction models drastically reduce grounding and tense violations under ADR-0022.
- [DRV-003] **Budget Protection**: Cloud chronicle requests must respect persistent token caps and budget tracking established in ADR-0019.
- [DRV-004] **Offline Resilience**: When cloud limits are reached or offline mode is requested, the chronicler must gracefully fall back to local `OllamaChronicler`.

## Considered Alternatives

### Alternative 1: Remove Grounding Checks to Speed Up Local Chronicler
- **Description**: Relax regex and factual review checks in `OllamaChronicler` so small models pass on the first attempt.
- **Rejection Rationale**: [REJ-001] Violates ADR-0022 core invariant; ungrounded assertions corrupt historical truth in the observer log.

### Alternative 2: Run Local Chronicler on a Dedicated Background Process
- **Description**: Remove inference admission limits and run multiple heavy local models simultaneously.
- **Rejection Rationale**: [REJ-002] Leads to severe CPU/GPU contention and thermal throttling on unified memory hardware.

### Alternative 3: Multi-Provider Chronicler Pool with DashScope and Ollama
- **Description**: Implement `DashScopeChronicler` compatible with `ChroniclerProvider` protocol and instantiate providers according to `--chronicle-model` specs (`dashscope:...` or `ollama:...`).
- **Rejection Rationale**: N/A (Selected Option).

## Decision Outcome

Chosen Option: **Alternative 3 (Multi-Provider Chronicler Pool with DashScope and Ollama)**.

### Detailed Decision Points

- [CHR-001] **DashScope Chronicler Implementation**: Create `DashScopeChronicler` implementing `ChroniclerProvider` using OpenAI-compatible schema endpoints, bounded repair, and JSON schema extraction.
- [CHR-002] **Model Spec Parsing**: Support `dashscope:model` and `ollama:model` prefixes in `--chronicle-model` CLI arguments.
- [CHR-003] **Token Budget Accounting**: Chronicle token consumption in DashScope will be recorded against the persistent cloud token budget or dedicated chronicler budget.
- [CHR-004] **Tiered Chronicler Pool**: When multiple `--chronicle-model` flags are supplied, `GenerativeChroniclerPool` attempts them sequentially (e.g. `dashscope:qwen-flash-character` -> `ollama:qwen2.5:latest`).
- [CHR-005] **Preserved Invariants**: All factual validation rules, regex constraints, and review steps from ADR-0022 remain 100% active and enforced.

## Consequences

### Positive Consequences
- [POS-001] Diary entries are generated in ~1-2 seconds with zero local GPU contention.
- [POS-002] Elimination of inference queue starvation for live agents.
- [POS-003] Rich, grounded, and fluent Italian prose in the observer history.

### Negative Consequences & Risks
- [NEG-001] Cloud token consumption increases proportionally to historical event batch rate.
- **Mitigation**: Chronicler operates on batches (default 20 events) and respects the global `CLOUD_TOKEN_CAP`.
