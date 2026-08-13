# Terminal reflective attention — replay e canary locali (2026-08-13)

## Scope

Verifica di ADR-0023 sul caso John Flower che aveva terminato due deliberazioni
con `attention expansion ceiling reached`. I replay deterministici non usano
rete; i canary Ollama operano su backup SQLite e copie del prompt registry, senza
modificare il mondo canonico o le metriche versionate.

## Contract checks

- [CHK-001] `focal` e `contextual` espongono la union fra decisione canonica e richiesta di espansione.
- [CHK-002] `reflective` espone soltanto la decisione canonica e dichiara che tutto il contesto disponibile è già presente.
- [CHK-003] Il prompt L3 non contiene `context_expansion`; provider non conformi restano differiti dal controller.
- [CHK-004] La variante selettiva usa `agent-cognition-v4+selective-attention-v2`; il full-context conserva `agent-cognition-v4`.
- [CHK-005] Un replay con due espansioni termina a L3 con una decisione valida quando il provider rispetta il contratto.
- [CHK-006] Tre `CognitionDeferred` con `max_activations=3` producono esattamente tre tentativi e arrestano il supervisor.

## Ledger reconciliation

All'apertura controllata di `data/newland.cloud-runtime.db`, la prenotazione
rimasta `reserved` dopo l'interruzione è stata marcata `interrupted` e addebitata
per tutti i 6.528 token prenotati.

| Voce | Valore |
|---|---:|
| Token consumati | 95.759 |
| Token prenotati | 0 |
| Token residui sul cap 100.000 | 4.241 |
| Prenotazioni interrotte | 1 |

Non è stato eseguito un nuovo canary Alibaba: il residuo non copre il worst
case di una nuova richiesta e ADR-0023 vieta di aumentare implicitamente il cap.

## Local canaries

| Modello | Esito cognitivo | Evidenza |
|---|---|---|
| `qwen2.5:3b` | Differito in due run | Nessun nuovo errore di ceiling; output non validi su provenance (`source_ids` inventati e risonanza senza fonte) anche dopo repair. |
| `qwen2.5:latest` (7.6B) | Decisione valida al primo tentativo | Livello `contextual`, una espansione, prompt v2; proposta `gather` poi correttamente respinta dal mondo perché la risorsa inventata non esiste. |

Il confronto isola due aspetti: il contratto terminale non propone più
un'operazione impossibile, ma il 3B locale non è abbastanza affidabile per il
contratto semantico completo. Il 7.6B rispetta meglio forma e provenance, senza
eliminare la necessità dell'arbitraggio materiale.

## Verification

- Compilazione Python completata.
- 212 test repository: tutti verdi.
- Nessuna dipendenza aggiunta e nessun contenuto mentale o segreto persistito nel report.
