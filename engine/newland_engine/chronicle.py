from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol, Self
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from .cognition.configuration import validate_alibaba_endpoint
from .event_store import EventStore
from .models import EventEnvelope
from .projections import world_projection
from .world import replay


_NON_NARRATABLE_EVENT_TYPES = frozenset(
    {
        "WorldInitialized",
        "TerritoryConfigured",
        "TerritoryActivitiesConfigured",
        "ResonanceNodesConfigured",
        "AgentRegistered",
        "ActionProposed",
        "ActionAccepted",
        "ActionStarted",
        "ActionCompleted",
        "AttentionScheduled",
        "CognitionDeferred",
    }
)
_FIRST_PERSON_PATTERN = re.compile(
    r"\b(?:io|me|mi|mio|mia|miei|mie|noi|nostro|nostra|nostri|nostre|"
    r"ho|abbiamo|siamo|vedo|vediamo|osservo|osserviamo|sento|sentiamo|"
    r"prendo|prendiamo|porto|portiamo|raccolgo|raccogliamo|mangio|mangiamo|"
    r"bevo|beviamo|condivido|condividiamo|ricordo|ricordiamo|noto|notiamo|"
    r"cammino|camminiamo|vado|andiamo|parlo|parliamo|ascolto|ascoltiamo)\b",
    flags=re.IGNORECASE,
)
_NARRATOR_SELF_REFERENCE_PATTERN = re.compile(
    r"\b(?:il\s+cronista|la\s+voce\s+narrante)\b", flags=re.IGNORECASE
)
_NON_PRESENT_ACTION_PATTERN = re.compile(
    r"\b(?:(?:ha|hanno)\s+(?:raccolto|preso|portato|bevuto|mangiato|"
    r"consumato|condiviso|offerto|raggiunto|camminato|detto|parlato|"
    r"risposto|riposato|osservato|ascoltato|esaminato|esplorato)|"
    r"(?:è|sono)\s+(?:arrivat[oaie]|spostat[oaie])|"
    r"raccolse|raccolsero|prese|presero|portò|portarono|arrivò|arrivarono|"
    r"giunse|giunsero|camminò|camminarono|disse|dissero|parlò|parlarono|"
    r"riposò|riposarono|osservò|osservarono|notò|notarono|"
    r"raccoglierà|raccoglieranno|"
    r"prenderà|prenderanno|porterà|porteranno|berrà|berranno|mangerà|"
    r"mangeranno|arriverà|arriveranno|andrà|andranno|parlerà|parleranno)\b",
    flags=re.IGNORECASE,
)
_SOCIAL_ENTITY_PATTERN = re.compile(
    r"\b(?:famigli[ae]|madre|madri|padre|padri|figli[oaie]?|fratell[oaie]?|"
    r"sorell[ae]|coniug[ei]|marito|moglie)\b",
    flags=re.IGNORECASE,
)
_SUBJECTIVE_STATE_PATTERN = re.compile(
    r"\b(?:sente|sentono|prova|provano|soddisfatt[oaie]|felic[ei]|trist[ei]|"
    r"angosciat[oaie]|preoccupat[oaie]|peso\s+sul\s+cuore)\b",
    flags=re.IGNORECASE,
)
_SUBJECTIVE_EVENT_TYPES = frozenset(
    {
        "AffectUpdated",
        "PrivateThoughtRecorded",
        "ReflectionCreated",
        "MemoryEncoded",
        "TransitionRemembered",
        "AnamnesisFragmentRevised",
    }
)
_EXPLICIT_FACT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:cesta|cestino|secchio|borraccia|sacco|sacchetto|carretto)\b",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:acqua|sorgente|fiume|ruscello)\b[^.!?]{0,60}"
        r"\b(?:scorre|gorgoglia|mormora|limpid[oa]|torbid[oa])\b",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:terreno|terra|campo)\b[^.!?]{0,60}"
        r"\b(?:arid[oa]|secc[oa]|fertil[ei]|umid[oa])\b",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:bosco|foresta|villaggio|cittadina|edifici?)\b[^.!?]{0,60}"
        r"\b(?:silenzio|silenzios[oaie]|quiet[oa]|desert[oa])\b",
        flags=re.IGNORECASE,
    ),
)
_ACTION_CLAIM_RULES: tuple[tuple[re.Pattern[str], frozenset[str], str], ...] = (
    (
        re.compile(
            r"\b(?:raccoglie|raccolgono|raccolse|raccolsero|prende|prendono|"
            r"prese|presero|ha\s+preso|hanno\s+preso)\b",
            flags=re.IGNORECASE,
        ),
        frozenset({"ResourceGathered"}),
        "ResourceGathered",
    ),
    (
        re.compile(
            r"\b(?:porta|portano|portò|portarono|ha\s+portato|hanno\s+portato)\b"
            r"[^.!?]{0,80}\b(?:acqua|bacche|legna|risors[ae])\b",
            flags=re.IGNORECASE,
        ),
        frozenset({"ResourceGathered", "CooperationPerformed"}),
        "ResourceGathered or CooperationPerformed",
    ),
    (
        re.compile(
            r"\b(?:beve|bevono|mangia|mangiano|consuma|consumano|si\s+disseta|"
            r"si\s+sfama|ha\s+bevuto|ha\s+mangiato|ha\s+consumato)\b",
            flags=re.IGNORECASE,
        ),
        frozenset({"ResourceConsumed"}),
        "ResourceConsumed",
    ),
    (
        re.compile(
            r"\b(?:condivide|condividono|offre|offrono|ha\s+condiviso|"
            r"hanno\s+condiviso)\b",
            flags=re.IGNORECASE,
        ),
        frozenset({"CooperationPerformed", "HelpOffered"}),
        "CooperationPerformed or HelpOffered",
    ),
    (
        re.compile(
            r"\b(?:arriva|arrivano|giunge|giungono|è\s+arrivato|sono\s+arrivati)\b",
            flags=re.IGNORECASE,
        ),
        frozenset({"AgentArrived"}),
        "AgentArrived",
    ),
    (
        re.compile(
            r"\b(?:si\s+sposta|si\s+spostano|cammina|camminano|raggiunge|"
            r"raggiungono|va|vanno)\b",
            flags=re.IGNORECASE,
        ),
        frozenset({"AgentMoved"}),
        "AgentMoved",
    ),
    (
        re.compile(
            r"\b(?:dice|dicono|parla|parlano|chiede|chiedono|risponde|"
            r"rispondono|pronuncia|pronunciano)\b",
            flags=re.IGNORECASE,
        ),
        frozenset(
            {"SpeechUttered", "CooperationResponded", "DisputeResponded"}
        ),
        "SpeechUttered, CooperationResponded or DisputeResponded",
    ),
    (
        re.compile(r"\b(?:riposa|riposano|si\s+riposa|si\s+riposano)\b", re.I),
        frozenset({"AgentRested"}),
        "AgentRested",
    ),
    (
        re.compile(
            r"\b(?:osserva|osservano|ascolta|ascoltano|esamina|esaminano|"
            r"esplora|esplorano)\b",
            flags=re.IGNORECASE,
        ),
        frozenset({"ActivityPerformed"}),
        "ActivityPerformed",
    ),
)


@dataclass(frozen=True, slots=True)
class ChronicleEntry:
    from_sequence: int
    through_sequence: int
    world_tick: int
    world_time: str
    title: str
    prose: str
    source_event_ids: tuple[str, ...]
    provider: str
    model: str
    inference_id: str
    attempts: int
    prompt_version: str = "silent-chronicler-v3"
    entry_id: str = field(default_factory=lambda: str(uuid4()))
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    sequence: int | None = None

    def __post_init__(self) -> None:
        if self.from_sequence < 1 or self.through_sequence < self.from_sequence:
            raise ValueError("invalid chronicle source sequence range")
        if not self.title.strip() or not self.prose.strip():
            raise ValueError("chronicle title and prose are required")
        if not self.source_event_ids:
            raise ValueError("chronicle entry requires source events")
        if self.attempts < 1:
            raise ValueError("chronicle attempts must be positive")

    def to_dict(self) -> dict[str, Any]:
        return {
            "entry_id": self.entry_id,
            "sequence": self.sequence,
            "from_sequence": self.from_sequence,
            "through_sequence": self.through_sequence,
            "world_tick": self.world_tick,
            "world_time": self.world_time,
            "title": self.title,
            "prose": self.prose,
            "source_event_ids": self.source_event_ids,
            "provider": self.provider,
            "model": self.model,
            "inference_id": self.inference_id,
            "attempts": self.attempts,
            "prompt_version": self.prompt_version,
            "created_at": self.created_at,
        }


class ChronicleStore:
    def __init__(self, path: str | Path, *, read_only: bool = False) -> None:
        self.path = Path(path)
        if read_only:
            database_uri = f"{self.path.resolve().as_uri()}?mode=ro"
            self.connection = sqlite3.connect(database_uri, uri=True)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.connection = sqlite3.connect(self.path)
            self.connection.execute("PRAGMA journal_mode = WAL")
            self._create_schema()
        self.connection.row_factory = sqlite3.Row

    def _create_schema(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS chronicle_entries (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_id TEXT NOT NULL UNIQUE,
                from_sequence INTEGER NOT NULL CHECK (from_sequence >= 1),
                through_sequence INTEGER NOT NULL CHECK (through_sequence >= from_sequence),
                world_tick INTEGER NOT NULL CHECK (world_tick >= 0),
                world_time TEXT NOT NULL,
                title TEXT NOT NULL,
                prose TEXT NOT NULL,
                source_event_ids TEXT NOT NULL,
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                inference_id TEXT NOT NULL,
                attempts INTEGER NOT NULL CHECK (attempts >= 1),
                prompt_version TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(from_sequence, through_sequence)
            );
            CREATE INDEX IF NOT EXISTS idx_chronicle_through_sequence
                ON chronicle_entries(through_sequence, sequence);
            CREATE TABLE IF NOT EXISTS chronicle_progress (
                singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                through_sequence INTEGER NOT NULL CHECK (through_sequence >= 0)
            );
            INSERT OR IGNORE INTO chronicle_progress (singleton, through_sequence)
            VALUES (1, 0);
            UPDATE chronicle_progress
            SET through_sequence = MAX(
                through_sequence,
                (SELECT COALESCE(MAX(through_sequence), 0) FROM chronicle_entries)
            )
            WHERE singleton = 1;
            """
        )
        self.connection.commit()

    def append(self, entry: ChronicleEntry) -> ChronicleEntry:
        with self.connection:
            cursor = self.connection.execute(
                """
                INSERT INTO chronicle_entries (
                    entry_id, from_sequence, through_sequence, world_tick,
                    world_time, title, prose, source_event_ids, provider, model,
                    inference_id, attempts, prompt_version, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.entry_id,
                    entry.from_sequence,
                    entry.through_sequence,
                    entry.world_tick,
                    entry.world_time,
                    entry.title,
                    entry.prose,
                    json.dumps(entry.source_event_ids),
                    entry.provider,
                    entry.model,
                    entry.inference_id,
                    entry.attempts,
                    entry.prompt_version,
                    entry.created_at,
                ),
            )
            self._advance_source_sequence(entry.through_sequence)
        return replace(entry, sequence=cursor.lastrowid)

    def advance_source_sequence(self, through_sequence: int) -> None:
        if through_sequence < 0:
            raise ValueError("chronicle source sequence must be non-negative")
        with self.connection:
            self._advance_source_sequence(through_sequence)

    def entries(self, *, after_sequence: int = 0) -> list[ChronicleEntry]:
        rows = self.connection.execute(
            "SELECT * FROM chronicle_entries WHERE sequence > ? ORDER BY sequence",
            (after_sequence,),
        ).fetchall()
        return [self._row_to_entry(row) for row in rows]

    def last_source_sequence(self) -> int:
        try:
            row = self.connection.execute(
                "SELECT through_sequence AS sequence FROM chronicle_progress "
                "WHERE singleton = 1"
            ).fetchone()
        except sqlite3.OperationalError:
            row = None
        if row is None:
            try:
                row = self.connection.execute(
                    "SELECT COALESCE(MAX(through_sequence), 0) AS sequence "
                    "FROM chronicle_entries"
                ).fetchone()
            except sqlite3.OperationalError:
                return 0
        return int(row["sequence"]) if row else 0

    def _advance_source_sequence(self, through_sequence: int) -> None:
        self.connection.execute(
            "UPDATE chronicle_progress "
            "SET through_sequence = MAX(through_sequence, ?) WHERE singleton = 1",
            (through_sequence,),
        )

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @staticmethod
    def _row_to_entry(row: sqlite3.Row) -> ChronicleEntry:
        return ChronicleEntry(
            entry_id=row["entry_id"],
            sequence=row["sequence"],
            from_sequence=row["from_sequence"],
            through_sequence=row["through_sequence"],
            world_tick=row["world_tick"],
            world_time=row["world_time"],
            title=row["title"],
            prose=row["prose"],
            source_event_ids=tuple(json.loads(row["source_event_ids"])),
            provider=row["provider"],
            model=row["model"],
            inference_id=row["inference_id"],
            attempts=row["attempts"],
            prompt_version=row["prompt_version"],
            created_at=row["created_at"],
        )


@dataclass(frozen=True, slots=True)
class ChronicleContext:
    events: tuple[EventEnvelope, ...]
    world: dict[str, Any]


class ChroniclerProvider(Protocol):
    def narrate(self, context: ChronicleContext) -> ChronicleEntry: ...


class ChronicleUnavailable(RuntimeError):
    def __init__(self, failures: list[dict[str, str]]) -> None:
        super().__init__("no generative chronicler returned a valid entry")
        self.failures = failures


class OllamaChronicler:
    def __init__(
        self,
        model: str = "qwen2.5:3b",
        endpoint: str = "http://127.0.0.1:11434/api/chat",
        timeout_seconds: float = 120.0,
        max_attempts: int = 3,
    ) -> None:
        self.model = model
        self.endpoint = endpoint
        self.timeout_seconds = timeout_seconds
        self.max_attempts = max_attempts

    def narrate(self, context: ChronicleContext) -> ChronicleEntry:
        if not context.events:
            raise ValueError("chronicler requires at least one event")
        inference_id = str(uuid4())
        messages = [
            {"role": "system", "content": self._system_prompt()},
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "events": [
                            narrative_event_projection(event, context.world)
                            for event in context.events
                        ],
                    },
                    ensure_ascii=False,
                ),
            },
        ]
        valid_event_ids = {event.event_id for event in context.events}
        failures: list[dict[str, str]] = []
        for attempt in range(1, self.max_attempts + 1):
            try:
                content = self._request(
                    messages,
                    schema=self._schema(),
                    temperature=0.45,
                )
                parsed = json.loads(content)
                self._validate_passage_claims(
                    str(parsed["title"]), list(context.events)
                )
                passages = tuple(parsed["passages"])
                passage_sources: set[str] = set()
                prose_parts: list[str] = []
                for passage in passages:
                    text = str(passage["text"]).strip()
                    source_ids = tuple(passage["source_event_ids"])
                    if not text or not source_ids:
                        raise ValueError(
                            "each chronicle passage requires text and source events"
                        )
                    unknown = set(source_ids) - valid_event_ids
                    if unknown:
                        raise ValueError(
                            f"chronicle references unknown events: {sorted(unknown)}"
                        )
                    cited_events = [
                        event
                        for event in context.events
                        if event.event_id in source_ids
                    ]
                    self._validate_passage_claims(text, cited_events)
                    prose_parts.append(text)
                    passage_sources.update(source_ids)
                source_event_ids = tuple(
                    event.event_id
                    for event in context.events
                    if event.event_id in passage_sources
                )
                first = context.events[0]
                last = context.events[-1]
                if first.sequence is None or last.sequence is None:
                    raise ValueError("chronicle requires persisted source events")
                self._review_grounding(context, str(parsed["title"]), passages)
                return ChronicleEntry(
                    from_sequence=first.sequence,
                    through_sequence=last.sequence,
                    world_tick=last.world_tick,
                    world_time=last.world_time,
                    title=str(parsed["title"]),
                    prose="\n\n".join(prose_parts),
                    source_event_ids=source_event_ids,
                    provider="ollama",
                    model=self.model,
                    inference_id=inference_id,
                    attempts=attempt,
                )
            except (
                RuntimeError,
                TypeError,
                ValueError,
                KeyError,
                json.JSONDecodeError,
            ) as error:
                failures.append({"model": self.model, "error": str(error)})
                messages.extend(
                    [
                        {"role": "assistant", "content": locals().get("content", "")},
                        {
                            "role": "user",
                            "content": (
                                "La voce precedente non era valida: "
                                f"{error}. Riscrivi usando soltanto gli eventi forniti "
                                "e restituisci esclusivamente il JSON richiesto."
                            ),
                        },
                    ]
                )
        raise ChronicleUnavailable(failures)

    def _review_grounding(
        self,
        context: ChronicleContext,
        title: str,
        passages: tuple[dict[str, Any], ...],
    ) -> None:
        review_messages = [
            {
                "role": "system",
                "content": (
                    "Sei il revisore fattuale del Diario di Newland. Verifica con severità "
                    "che ogni affermazione della bozza sia direttamente sostenuta dagli eventi "
                    "citati. Rifiuta inferenze su assenze, cause, possibilità future, conoscenza "
                    "o ignoranza, motivazioni e stati interiori non espliciti. Anche una sola "
                    "affermazione non sostenuta rende supported=false. Non riscrivere la bozza."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "events": [
                            narrative_event_projection(event, context.world)
                            for event in context.events
                        ],
                        "draft": {"title": title, "passages": passages},
                    },
                    ensure_ascii=False,
                ),
            },
        ]
        review = json.loads(
            self._request(
                review_messages,
                schema=self._review_schema(),
                temperature=0.05,
            )
        )
        if review["supported"] is not True:
            issues = review.get("issues", [])
            raise ValueError(f"chronicle grounding review failed: {issues}")

    def _request(
        self,
        messages: list[dict[str, str]],
        *,
        schema: dict[str, Any],
        temperature: float,
    ) -> str:
        payload = {
            "model": self.model,
            "stream": False,
            "think": False,
            "format": schema,
            "options": {
                "temperature": temperature,
                "num_ctx": 8192,
                "num_predict": 2048,
            },
            "messages": messages,
        }
        request = Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                body = json.loads(response.read().decode("utf-8"))
            return str(body["message"]["content"])
        except (
            OSError,
            URLError,
            TimeoutError,
            KeyError,
            TypeError,
            json.JSONDecodeError,
        ) as error:
            raise RuntimeError(f"Ollama chronicle inference failed: {error}") from error

    @staticmethod
    def _system_prompt() -> str:
        return (
            "Sei il Cronista Silenzioso di Newland: una voce fuori campo extradiegetica "
            "in terza persona. Non possiedi un corpo, un inventario, bisogni o capacità "
            "d'azione; non sei mai un abitante, un testimone diegetico o un decisore. "
            "Osserva l'accadere corrente e scrivi al presente narrativo in italiano. "
            "Usa forme come «arriva» e «raccoglie»; non usare passato prossimo, passato "
            "remoto o futuro. Scrivi una breve voce di diario "
            "sobria, concreta, rurale e malinconica. Puoi narrare esclusivamente fatti "
            "contenuti negli eventi forniti; non inventare azioni, parole, sentimenti, "
            "intenzioni, luoghi, cause o significati. Distingui un fatto materiale da "
            "un'esperienza privata registrata: non trasformare una percezione soggettiva "
            "in verità del mondo. Non predire il futuro e non suggerire comportamenti. "
            "L'elenco non è una storia completa: non affermare che "
            "qualcosa non sia accaduto soltanto perché non compare negli eventi. Gli eventi "
            "contengono già tutti i nomi e le entità accessibili: non ampliare il cast o "
            "il mondo. Dividi la voce in brevi passaggi. "
            "DIVIETO ASSOLUTO DI NEGAZIONI: Non usare mai parole come «non», «nessuno», «senza», «mai», "
            "«assenza», salvo quando un evento citato registra esplicitamente un'azione rifiutata. "
            "FORMATO DEI SOURCE_EVENT_IDS: In «source_event_ids» inserisci esclusivamente i valori "
            "del campo «event_id» degli eventi forniti. Non inserire mai nomi di attività, luoghi o identificatori di entità. "
            "Prima di rispondere, elimina autonomamente qualsiasi frase non sostenuta. "
            "Restituisci soltanto il JSON richiesto."
        )

    @staticmethod
    def _validate_passage_claims(text: str, cited_events: list[EventEnvelope]) -> None:
        OllamaChronicler._validate_offscreen_voice(text)
        if _NON_PRESENT_ACTION_PATTERN.search(text):
            raise ValueError(
                "tempo non valido: usa il presente indicativo, per esempio «arriva» "
                "o «raccoglie», e non forme come «ha raccolto» o «raccoglierà»"
            )
        contains_negation = re.search(
            r"\b(non|nessun[oaie]?|senza|mai|ignot[oaie]?|assenza|mancanza)\b",
            text,
            flags=re.IGNORECASE,
        )
        explicit_negative_outcome = any(
            "Rejected" in event.event_type
            or "Declined" in event.event_type
            or event.payload.get("response") == "decline"
            for event in cited_events
        )
        if contains_negation and not explicit_negative_outcome:
            raise ValueError(
                "chronicle passage infers an absence without an explicit negative event"
            )
        cited_event_types = {event.event_type for event in cited_events}
        cited_facts = " ".join(
            json.dumps(event.payload, ensure_ascii=False) for event in cited_events
        ).casefold()
        for pattern in _EXPLICIT_FACT_PATTERNS:
            match = pattern.search(text)
            if match and not all(
                token in cited_facts
                for token in re.findall(r"\w+", match.group(0).casefold())
            ):
                raise ValueError(
                    "chronicle object or environmental claim requires an explicit event fact"
                )
        social_entity = _SOCIAL_ENTITY_PATTERN.search(text)
        if (
            social_entity
            and social_entity.group(0).casefold() not in cited_facts
            and "FamilyGroupUpdated" not in cited_event_types
        ):
            raise ValueError(
                "chronicle social entity claim requires a cited FamilyGroupUpdated "
                "event or explicit event fact"
            )
        if (
            _SUBJECTIVE_STATE_PATTERN.search(text)
            and not cited_event_types & _SUBJECTIVE_EVENT_TYPES
        ):
            raise ValueError(
                "chronicle subjective claim requires a cited private or somatic event"
            )
        for pattern, compatible_event_types, label in _ACTION_CLAIM_RULES:
            if pattern.search(text) and not cited_event_types & compatible_event_types:
                raise ValueError(
                    f"chronicle action claim requires a cited {label} event"
                )

    @staticmethod
    def _validate_offscreen_voice(text: str) -> None:
        if _FIRST_PERSON_PATTERN.search(text):
            raise ValueError("chronicle must not use a first-person narrator")
        if _NARRATOR_SELF_REFERENCE_PATTERN.search(text):
            raise ValueError("chronicle must not represent the narrator as an actor")

    @staticmethod
    def _schema() -> dict[str, Any]:
        return {
            "type": "object",
            "additionalProperties": False,
            "required": ["title", "passages"],
            "properties": {
                "title": {"type": "string", "minLength": 1, "maxLength": 120},
                "passages": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 8,
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["text", "source_event_ids"],
                        "properties": {
                            "text": {
                                "type": "string",
                                "minLength": 1,
                                "maxLength": 1200,
                            },
                            "source_event_ids": {
                                "type": "array",
                                "minItems": 1,
                                "uniqueItems": True,
                                "items": {"type": "string"},
                            },
                        },
                    },
                },
            },
        }

    @staticmethod
    def _review_schema() -> dict[str, Any]:
        return {
            "type": "object",
            "additionalProperties": False,
            "required": ["supported", "issues"],
            "properties": {
                "supported": {"type": "boolean"},
                "issues": {
                    "type": "array",
                    "items": {"type": "string"},
                },
            },
        }


def _clean_json_text(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _open_json(request: Request, timeout: float) -> dict[str, Any]:
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


class DashScopeChronicler:
    def __init__(
        self,
        model: str = "qwen-flash-character",
        api_key: str = "",
        base_url: str = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        timeout_seconds: float = 60.0,
        max_attempts: int = 2,
        ledger: Any = None,
        requester: Any = None,
    ) -> None:
        validate_alibaba_endpoint(base_url)
        if not api_key.strip():
            raise ValueError("DashScope chronicler requires an API key")
        self.model = model
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_attempts = max_attempts
        self.ledger = ledger
        self.requester = requester or _open_json

    def narrate(self, context: ChronicleContext) -> ChronicleEntry:
        if not context.events:
            raise ValueError("chronicler requires at least one event")
        inference_id = str(uuid4())
        contract_example = (
            '{\n'
            '  "title": "Titolo breve del capitolo",\n'
            '  "passages": [\n'
            '    {\n'
            '      "text": "Frase descrittiva del fatto al presente indicativo.",\n'
            '      "source_event_ids": ["uuid-event-id"]\n'
            '    }\n'
            '  ]\n'
            '}'
        )
        rule_instructions = (
            "REGOLE CRUCIALI:\n"
            "1. Usa esclusivamente il presente indicativo (es. arriva, si sposta, raccoglie).\n"
            "2. Non usare mai parole di negazione o assenza (non, senza, nessuno, mai).\n"
            "3. Non aggiungere aggettivi ambientali inventati (come silenzioso, calmo, deserto) a meno che non siano scritti letteralmente nel payload dell'evento citato.\n"
            "4. Se citi un passaggio, inserisci in source_event_ids solo gli event_id che contengono letteralmente quelle informazioni nel loro payload.\n\n"
            f"STRUTTURA JSON OBBLIGATORIA (restituisci SOLO questo JSON):\n{contract_example}"
        )
        messages = [
            {
                "role": "system",
                "content": (
                    f"{OllamaChronicler._system_prompt()}\n\n{rule_instructions}"
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "events": [
                            narrative_event_projection(event, context.world)
                            for event in context.events
                        ],
                    },
                    ensure_ascii=False,
                ),
            },
        ]
        valid_event_ids = {event.event_id for event in context.events}
        failures: list[dict[str, str]] = []
        for attempt in range(1, self.max_attempts + 1):
            try:
                raw_content = self._request(
                    messages,
                    schema=OllamaChronicler._schema(),
                    temperature=0.35,
                )
                parsed = json.loads(_clean_json_text(raw_content))
                OllamaChronicler._validate_passage_claims(
                    str(parsed["title"]), list(context.events)
                )
                passages = tuple(parsed["passages"])
                passage_sources: set[str] = set()
                prose_parts: list[str] = []
                for passage in passages:
                    text = str(passage["text"]).strip()
                    source_ids = tuple(passage["source_event_ids"])
                    if not text or not source_ids:
                        raise ValueError(
                            "each chronicle passage requires text and source events"
                        )
                    unknown = set(source_ids) - valid_event_ids
                    if unknown:
                        raise ValueError(
                            f"chronicle references unknown events: {sorted(unknown)}"
                        )
                    cited_events = [
                        event
                        for event in context.events
                        if event.event_id in source_ids
                    ]
                    OllamaChronicler._validate_passage_claims(text, cited_events)
                    prose_parts.append(text)
                    passage_sources.update(source_ids)
                source_event_ids = tuple(
                    event.event_id
                    for event in context.events
                    if event.event_id in passage_sources
                )
                first = context.events[0]
                last = context.events[-1]
                if first.sequence is None or last.sequence is None:
                    raise ValueError("chronicle requires persisted source events")
                self._review_grounding(context, str(parsed["title"]), passages)
                return ChronicleEntry(
                    from_sequence=first.sequence,
                    through_sequence=last.sequence,
                    world_tick=last.world_tick,
                    world_time=last.world_time,
                    title=str(parsed["title"]),
                    prose="\n\n".join(prose_parts),
                    source_event_ids=source_event_ids,
                    provider="dashscope",
                    model=self.model,
                    inference_id=inference_id,
                    attempts=attempt,
                )
            except (
                RuntimeError,
                TypeError,
                ValueError,
                KeyError,
                json.JSONDecodeError,
            ) as error:
                failures.append({"model": self.model, "error": str(error)})
                messages.extend(
                    [
                        {"role": "assistant", "content": locals().get("content", "")},
                        {
                            "role": "user",
                            "content": (
                                "La voce precedente non era valida: "
                                f"{error}. Riscrivi usando soltanto gli eventi forniti "
                                "e restituisci esclusivamente il JSON richiesto."
                            ),
                        },
                    ]
                )
        raise ChronicleUnavailable(failures)

    def _review_grounding(
        self,
        context: ChronicleContext,
        title: str,
        passages: tuple[dict[str, Any], ...],
    ) -> None:
        review_schema_json = json.dumps(
            OllamaChronicler._review_schema(), ensure_ascii=False
        )
        review_messages = [
            {
                "role": "system",
                "content": (
                    "Sei il revisore fattuale del Diario di Newland. Verifica con severità "
                    "che ogni affermazione della bozza sia direttamente sostenuta dagli eventi "
                    "citati. Rifiuta inferenze su assenze, cause, possibilità future, conoscenza "
                    "o ignoranza, motivazioni e stati interiori non espliciti. Anche una sola "
                    "affermazione non sostenuta rende supported=false. Non riscrivere la bozza.\n\n"
                    f"STRUTTURA JSON OBBLIGATORIA:\n{review_schema_json}"
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "events": [
                            narrative_event_projection(event, context.world)
                            for event in context.events
                        ],
                        "draft": {"title": title, "passages": passages},
                    },
                    ensure_ascii=False,
                ),
            },
        ]
        review = json.loads(
            self._request(
                review_messages,
                schema=OllamaChronicler._review_schema(),
                temperature=0.05,
            )
        )
        if review["supported"] is not True:
            issues = review.get("issues", [])
            raise ValueError(f"chronicle grounding review failed: {issues}")

    def _request(
        self,
        messages: list[dict[str, str]],
        *,
        schema: dict[str, Any],
        temperature: float,
    ) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "response_format": {
                "type": "json_object",
            },
        }
        req = Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            body = self.requester(req, timeout=self.timeout_seconds)
            choices = body.get("choices", [])
            if not choices:
                raise RuntimeError("DashScope chronicle returned no choices")
            return str(choices[0]["message"]["content"])
        except (
            OSError,
            URLError,
            TimeoutError,
            KeyError,
            TypeError,
            json.JSONDecodeError,
        ) as error:
            raise RuntimeError(
                f"DashScope chronicle inference failed: {error}"
            ) from error


def build_chronicler_pool(
    model_specs: Iterable[str],
    *,
    api_key: str = "",
    base_url: str = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
    dashscope_requester: Any = None,
    ollama_endpoint: str = "http://127.0.0.1:11434/api/chat",
    timeout_seconds: float = 120.0,
) -> ChroniclerProvider:
    providers: list[ChroniclerProvider] = []
    for spec_str in model_specs:
        normalized = spec_str.strip()
        if not normalized:
            continue
        if normalized.startswith("dashscope:"):
            model = normalized[len("dashscope:") :].strip()
            if api_key:
                providers.append(
                    DashScopeChronicler(
                        model=model,
                        api_key=api_key,
                        base_url=base_url,
                        timeout_seconds=min(timeout_seconds, 60.0),
                        requester=dashscope_requester,
                    )
                )
        elif normalized.startswith("ollama:"):
            model = normalized[len("ollama:") :].strip()
            providers.append(
                OllamaChronicler(
                    model=model,
                    endpoint=ollama_endpoint,
                    timeout_seconds=timeout_seconds,
                )
            )
        else:
            providers.append(
                OllamaChronicler(
                    model=normalized,
                    endpoint=ollama_endpoint,
                    timeout_seconds=timeout_seconds,
                )
            )
    if not providers:
        providers.append(OllamaChronicler(model="qwen2.5:latest"))
    return GenerativeChroniclerPool(providers)


class GenerativeChroniclerPool:
    def __init__(self, providers: Iterable[ChroniclerProvider]) -> None:
        self.providers = tuple(providers)
        if not self.providers:
            raise ValueError("at least one generative chronicler is required")

    def narrate(self, context: ChronicleContext) -> ChronicleEntry:
        failures: list[dict[str, str]] = []
        for provider in self.providers:
            try:
                return provider.narrate(context)
            except ChronicleUnavailable as error:
                failures.extend(error.failures)
            except (RuntimeError, TypeError, ValueError) as error:
                failures.append({"model": type(provider).__name__, "error": str(error)})
        raise ChronicleUnavailable(failures)


class ChronicleWorker:
    def __init__(
        self,
        event_database_path: str | Path,
        chronicle_database_path: str | Path,
        chronicler: ChroniclerProvider,
        *,
        batch_size: int = 20,
    ) -> None:
        if not 1 <= batch_size <= 200:
            raise ValueError("batch_size must be between 1 and 200")
        self.event_database_path = Path(event_database_path)
        self.chronicle_database_path = Path(chronicle_database_path)
        self.chronicler = chronicler
        self.batch_size = batch_size

    def run_once(self) -> ChronicleEntry | None:
        with ChronicleStore(self.chronicle_database_path) as chronicle_store:
            after_sequence = chronicle_store.last_source_sequence()
            with EventStore(self.event_database_path, read_only=True) as event_store:
                all_events = event_store.events()
            pending = [
                event for event in all_events if (event.sequence or 0) > after_sequence
            ][: self.batch_size]
            if not pending:
                return None
            through_sequence = pending[-1].sequence or 0
            narratable = tuple(
                event
                for event in pending
                if event.event_type not in _NON_NARRATABLE_EVENT_TYPES
            )
            if not narratable:
                chronicle_store.advance_source_sequence(through_sequence)
                return None
            context = ChronicleContext(
                events=narratable,
                world=world_projection(
                    replay(
                        [
                            event
                            for event in all_events
                            if (event.sequence or 0) <= through_sequence
                        ]
                    )
                ),
            )
            entry = self.chronicler.narrate(context)
            persisted = chronicle_store.append(entry)
            chronicle_store.advance_source_sequence(through_sequence)
            return persisted


def narrative_event_projection(
    event: EventEnvelope, world: dict[str, Any]
) -> dict[str, Any]:
    """Project one occurred event without exposing unrelated world possibilities."""
    actors = []
    world_agents = world.get("agents", {})
    for agent_id in event.actor_ids:
        agent = world_agents.get(agent_id, {})
        actors.append({"agent_id": agent_id, "name": agent.get("name", agent_id)})
    entities: dict[str, dict[str, Any]] = {}
    entity_collections = (
        "agents",
        "resources",
        "activities",
        "resonance_nodes",
        "cooperations",
        "disputes",
        "family_groups",
    )
    for identifier in _payload_identifiers(event.payload):
        for collection_name in entity_collections:
            entity = world.get(collection_name, {}).get(identifier)
            if entity is not None:
                entities[identifier] = _narrative_entity_projection(
                    identifier, collection_name, entity
                )
                break
    return {
        "event_id": event.event_id,
        "sequence": event.sequence,
        "world_tick": event.world_tick,
        "world_time": event.world_time,
        "event_type": event.event_type,
        "actors": actors,
        "location": event.location,
        "facts": event.payload,
        "referenced_entities": entities,
    }


def _payload_identifiers(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set().union(*(_payload_identifiers(item) for item in value.values()))
    if isinstance(value, (list, tuple)):
        return set().union(*(_payload_identifiers(item) for item in value))
    return {value} if isinstance(value, str) else set()


def _narrative_entity_projection(
    identifier: str, collection_name: str, value: Any
) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {"kind": collection_name, "id": identifier}
    safe_fields = {
        "agents": ("agent_id", "name"),
        "resources": ("resource_id", "kind", "label"),
        "activities": ("activity_id", "label"),
        "resonance_nodes": ("node_id", "label"),
        "cooperations": ("proposal_id", "proposer_id", "target_id", "activity_id"),
        "disputes": ("dispute_id", "opener_id", "target_id", "subject_event_id"),
        "family_groups": (),
    }[collection_name]
    projected = {key: value[key] for key in safe_fields if key in value}
    return {"kind": collection_name, "id": identifier, **projected}


def default_chronicle_path(event_database_path: str | Path) -> Path:
    path = Path(event_database_path)
    return path.with_name(f"{path.stem}.chronicle.db")
