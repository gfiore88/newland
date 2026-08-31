"""Tests for language coherence and validation (ADR-0025)."""

import unittest
from unittest.mock import MagicMock

from newland_engine.arrival_factory import GenerativeArrivalFactory
from newland_engine.cognition.language_detector import (
    check_language_mismatch,
    is_arabic_script,
    is_latin_script,
)
from newland_engine.cognition.types import (
    AttentionSchedule,
    BeliefRevision,
    CognitionContext,
    CognitionResult,
    GoalRevision,
    MentalUpdates,
    PlanRevision,
    ReflectionDraft,
)
from newland_engine.cognition.validation import (
    validate_cognition_result,
    validate_language_coherence,
)
from newland_engine.models import (
    AgentMind,
    Intention,
    MaterialAgentState,
)


class TestLanguageDetector(unittest.TestCase):
    def test_script_detection(self) -> None:
        arabic_text = "مرحبا بك في أرض نيو لاند الجميلة"
        latin_text = "Benvenuto a Newland, un mondo tranquillo."
        self.assertTrue(is_arabic_script(arabic_text))
        self.assertFalse(is_arabic_script(latin_text))
        self.assertTrue(is_latin_script(latin_text))
        self.assertFalse(is_latin_script(arabic_text))

    def test_italian_text_coherence(self) -> None:
        it_text = "Credo che questo luogo sia pacifico e che possiamo coltivare la terra insieme."
        mismatch, detected = check_language_mismatch(it_text, "it")
        self.assertFalse(mismatch)
        self.assertIsNone(detected)

    def test_english_mismatch_for_italian_agent(self) -> None:
        en_text = "I believe that this place is peaceful and we should work together to build something."
        mismatch, detected = check_language_mismatch(en_text, "it")
        self.assertTrue(mismatch)
        self.assertEqual(detected, "en")

    def test_spanish_coherence_and_mismatch(self) -> None:
        es_text = "Creo que este lugar es tranquilo y que podemos trabajar juntos para construir una casa."
        # Coherent for Spanish
        mismatch_es, detected_es = check_language_mismatch(es_text, "es")
        self.assertFalse(mismatch_es)
        self.assertIsNone(detected_es)

        # Mismatch for Italian
        mismatch_it, detected_it = check_language_mismatch(es_text, "it")
        self.assertTrue(mismatch_it)
        self.assertEqual(detected_it, "es")

    def test_arabic_coherence_and_mismatch(self) -> None:
        ar_text = "أعتقد أن هذا المكان هادئ وأنه يمكننا بناء مجتمع جديد هنا."
        # Coherent for Arabic
        mismatch_ar, detected_ar = check_language_mismatch(ar_text, "ar")
        self.assertFalse(mismatch_ar)
        self.assertIsNone(detected_ar)

        # Mismatch for Italian
        mismatch_it, detected_it = check_language_mismatch(ar_text, "it")
        self.assertTrue(mismatch_it)
        self.assertEqual(detected_it, "ar")

        # English text for Arabic agent
        en_text = "I believe that we can build a new community together in peace."
        mismatch_ar_en, detected_ar_en = check_language_mismatch(en_text, "ar")
        self.assertTrue(mismatch_ar_en)

    def test_short_labels_and_proper_nouns_do_not_false_positive(self) -> None:
        for short in ["Pietra", "Water", "Wood", "nwl-001", "Elia Moretti", "cittadina_iniziale"]:
            mismatch, _ = check_language_mismatch(short, "it")
            self.assertFalse(mismatch)


class TestCognitionLanguageValidation(unittest.TestCase):
    def setUp(self) -> None:
        self.mind = AgentMind(
            agent_id="nwl-elia",
            name="Elia Moretti",
            values=["solidarietà", "natura"],
            temperament=["calmo", "riflessivo"],
            goals=["esplorare"],
        )
        self.material = MaterialAgentState(
            agent_id="nwl-elia",
            name="Elia Moretti",
            location="cittadina_iniziale",
            native_language="it",
            language_proficiencies={"it": 1.0, "en": 0.8},
        )
        self.context = CognitionContext(
            mind=self.mind,
            material_state=self.material,
            observations=(),
            nearby_agents=(),
            activation_reason="tick",
        )

    def test_valid_italian_cognition_passes(self) -> None:
        result = CognitionResult(
            intention=Intention(
                action_type="rest",
                motivation_summary="Ho bisogno di riposare un momento per recuperare le energie.",
            ),
            memory_appraisals=(),
            mental_updates=MentalUpdates(
                beliefs=(
                    BeliefRevision(
                        key="natura_luogo",
                        statement="Questo ambiente è favorevole per la nostra comunità e per la vita.",
                        confidence=0.8,
                        source_event_ids=(),
                    ),
                ),
                reflections=(
                    ReflectionDraft(
                        statement="La tranquillità di questo posto mi permette di pensare con chiarezza.",
                        confidence=0.7,
                    ),
                ),
                goals=(
                    GoalRevision(
                        operation="add",
                        goal="Costruire un riparo con i rami raccolti",
                        reason="Per proteggermi dalla pioggia e dal freddo della notte",
                    ),
                ),
            ),
            attention_schedule=AttentionSchedule(
                next_activation_in_ticks=10,
                reason="Verificare se le energie sono state recuperate dopo il riposo.",
            ),
            provider="test",
            model="test",
            inference_id="inf-01",
            attempts=1,
        )
        # Should not raise
        validate_language_coherence(result, self.context)

    def test_english_belief_for_italian_agent_raises(self) -> None:
        result = CognitionResult(
            intention=Intention(
                action_type="rest",
                motivation_summary="Mi riposo un momento.",
            ),
            memory_appraisals=(),
            mental_updates=MentalUpdates(
                beliefs=(
                    BeliefRevision(
                        key="place_belief",
                        statement="I think this place is full of secrets that we must uncover together.",
                        confidence=0.8,
                    ),
                ),
            ),
            attention_schedule=AttentionSchedule(next_activation_in_ticks=5, reason="Check"),
            provider="test",
            model="test",
            inference_id="inf-02",
            attempts=1,
        )
        with self.assertRaises(ValueError) as ctx:
            validate_language_coherence(result, self.context)
        self.assertIn("character-authored belief violates native language 'it'", str(ctx.exception))

    def test_english_motivation_summary_for_italian_agent_raises(self) -> None:
        result = CognitionResult(
            intention=Intention(
                action_type="rest",
                motivation_summary="I want to take a quick rest because my energy level is very low.",
            ),
            memory_appraisals=(),
            mental_updates=MentalUpdates(),
            attention_schedule=AttentionSchedule(next_activation_in_ticks=5, reason="Check"),
            provider="test",
            model="test",
            inference_id="inf-03",
            attempts=1,
        )
        with self.assertRaises(ValueError) as ctx:
            validate_language_coherence(result, self.context)
        self.assertIn("character-authored motivation_summary violates native language 'it'", str(ctx.exception))

    def test_spoken_content_in_known_foreign_language_is_allowed(self) -> None:
        # Elia knows English with 0.8 proficiency; spoken_content="Hello my friend" is allowed
        result = CognitionResult(
            intention=Intention(
                action_type="speak",
                target_id="nwl-john",
                spoken_content="Hello my friend, welcome to our settlement.",
                language="en",
                motivation_summary="Voglio salutare il nuovo arrivato usando la sua lingua.",
            ),
            memory_appraisals=(),
            mental_updates=MentalUpdates(),
            attention_schedule=AttentionSchedule(next_activation_in_ticks=5, reason="Controllare la risposta."),
            provider="test",
            model="test",
            inference_id="inf-04",
            attempts=1,
        )
        # Spoken content is in English, but motivation and thoughts are in Italian -> valid!
        validate_language_coherence(result, self.context)

    def test_spanish_agent_valid_and_mismatch(self) -> None:
        es_mind = AgentMind(
            agent_id="nwl-carlos",
            name="Carlos Ruiz",
            values=["solidaridad"],
            temperament=["tranquilo"],
            goals=["explorar"],
        )
        es_material = MaterialAgentState(
            agent_id="nwl-carlos",
            name="Carlos Ruiz",
            location="cittadina_iniziale",
            native_language="es",
            language_proficiencies={"es": 1.0},
        )
        es_context = CognitionContext(
            mind=es_mind,
            material_state=es_material,
            observations=(),
            nearby_agents=(),
            activation_reason="tick",
        )
        # Valid Spanish result
        valid_res = CognitionResult(
            intention=Intention(
                action_type="rest",
                motivation_summary="Necesito descansar un poco para recuperar mi energía.",
            ),
            memory_appraisals=(),
            mental_updates=MentalUpdates(
                reflections=(
                    ReflectionDraft(
                        statement="Este lugar parece muy tranquilo y adecuado para vivir.",
                        confidence=0.8,
                    ),
                ),
            ),
            attention_schedule=AttentionSchedule(next_activation_in_ticks=5, reason="Revisar mi estado."),
            provider="test",
            model="test",
            inference_id="inf-es",
            attempts=1,
        )
        validate_language_coherence(valid_res, es_context)

        # Italian reflection for Spanish agent raises
        invalid_res = CognitionResult(
            intention=Intention(
                action_type="rest",
                motivation_summary="Necesito descansar un poco para recuperar mi energía.",
            ),
            memory_appraisals=(),
            mental_updates=MentalUpdates(
                reflections=(
                    ReflectionDraft(
                        statement="Questo luogo sembra molto tranquillo e adatto per vivere.",
                        confidence=0.8,
                    ),
                ),
            ),
            attention_schedule=AttentionSchedule(next_activation_in_ticks=5, reason="Revisar mi estado."),
            provider="test",
            model="test",
            inference_id="inf-es-inv",
            attempts=1,
        )
        with self.assertRaises(ValueError) as ctx:
            validate_language_coherence(invalid_res, es_context)
        self.assertIn("character-authored reflection violates native language 'es'", str(ctx.exception))

    def test_undefined_native_language_bypasses_validation(self) -> None:
        und_material = MaterialAgentState(
            agent_id="nwl-und",
            name="Unknown Entity",
            location="cittadina_iniziale",
            native_language="und",
        )
        und_context = CognitionContext(
            mind=self.mind,
            material_state=und_material,
            observations=(),
            nearby_agents=(),
            activation_reason="tick",
        )
        res = CognitionResult(
            intention=Intention(
                action_type="rest",
                motivation_summary="Whatever language is used here should pass without error.",
            ),
            memory_appraisals=(),
            mental_updates=MentalUpdates(),
            attention_schedule=AttentionSchedule(next_activation_in_ticks=5, reason="Check"),
            provider="test",
            model="test",
            inference_id="inf-und",
            attempts=1,
        )
        validate_language_coherence(res, und_context)


class TestArrivalFactoryLanguageValidation(unittest.TestCase):
    def test_parse_profile_validates_native_language(self) -> None:
        valid_italian = {
            "values": ["collaborazione", "armonia con la natura"],
            "temperament": ["paziente", "curioso"],
            "goals": ["Costruire un rifugio accogliente"],
            "skills": {"agricoltura": 0.7, "artigianato": 0.5},
            "arrival_memory": "Stavo guidando lungo una vecchia strada provinciale quando la nebbia si è alzata improvvisamente.",
        }
        profile = GenerativeArrivalFactory._parse_profile(
            valid_italian, "nwl-test", "Marco Rossi", "it", "cittadina_iniziale"
        )
        self.assertEqual(profile.native_language, "it")
        self.assertEqual(profile.language_proficiencies, {"it": 1.0})

    def test_parse_profile_rejects_english_arrival_memory_for_italian_native(self) -> None:
        invalid_english = {
            "values": ["collaborazione", "natura"],
            "temperament": ["paziente", "curioso"],
            "goals": ["Costruire un rifugio"],
            "skills": {"artigianato": 0.5},
            "arrival_memory": "I was driving down a dark country road when the GPS lost signal and everything turned quiet.",
        }
        with self.assertRaises(ValueError) as ctx:
            GenerativeArrivalFactory._parse_profile(
                invalid_english, "nwl-test", "Marco Rossi", "it", "cittadina_iniziale"
            )
        self.assertIn("arrival_memory violates native language 'it'", str(ctx.exception))

    def test_parse_profile_spanish_native(self) -> None:
        valid_spanish = {
            "values": ["solidaridad", "respeto por la tierra"],
            "temperament": ["amable", "trabajador"],
            "goals": ["Encontrar un lugar seguro para descansar"],
            "skills": {"carpinteria": 0.6},
            "arrival_memory": "Estaba caminando por un sendero en las montañas cuando el camino desaparecio entre los arboles.",
        }
        profile = GenerativeArrivalFactory._parse_profile(
            valid_spanish, "nwl-test-es", "Carlos Ruiz", "es", "cittadina_iniziale"
        )
        self.assertEqual(profile.native_language, "es")
        self.assertEqual(profile.language_proficiencies, {"es": 1.0})


if __name__ == "__main__":
    unittest.main()
