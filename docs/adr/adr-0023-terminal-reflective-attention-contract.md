---
id: adr-0023
title: "Terminal Reflective Attention Contract and Bounded Canary Accounting"
status: "Accepted"
date: "2026-08-13"
authors: ["Agent AI", "Giovanni Fiore"]
tags: ["cognition", "attention", "canary", "budget", "contracts"]
---

# ADR-0023: Terminal Reflective Attention Contract and Bounded Canary Accounting

## Context & Problem Statement

Il primo canary live di ADR-0021 ha eseguito una deliberazione di John Flower
attraverso i livelli focal, contextual e reflective. Anche a L3 il wire contract
continuava però a offrire `context_expansion` come alternativa valida. Il modello
ha scelto nuovamente quella forma e il controller, correttamente, l'ha respinta
con `attention expansion ceiling reached`, producendo `CognitionDeferred`.

La seconda attivazione ha ripetuto il percorso e, insieme ai repair di contratto,
ha portato il ledger da 57.579 a 89.231 token addebitati, più una prenotazione
interrotta di 6.528 token. Nessuna intenzione è stata committata. Il limite
`--max-activations 3` conta già ogni ciclo terminale, compresi i differimenti;
il problema non è quindi un loop illimitato, ma il costo e la contraddizione di
un singolo ciclo che propone al modello un'operazione non più eseguibile.

Il failure ledger mostra inoltre risposte progressive con shape non canoniche
(`response`, `intention` o `memory_appraisals` mancanti). Il contratto compatto
riduce il payload, ma deve rendere inequivocabile quale forma è ammessa in ogni
livello e non può sacrificare il tasso di validità al risparmio nominale.

## Stakeholders

- [STK-001] **Newlander**: deve poter decidere autonomamente con tutto il contesto disponibile a L3, senza essere invitato a richiedere un'espansione impossibile.
- [STK-002] **Runtime**: deve differire soltanto quando nessun provider produce una decisione valida, non perché il proprio schema offre un ramo terminalmente vietato.
- [STK-003] **Giovanni Fiore**: deve poter eseguire canary finiti con consumo comprensibile e senza bruciare quota in transizioni contraddittorie.
- [STK-004] **Provider cloud e locali**: devono ricevere contratti coerenti con lo stato attentivo corrente.
- [STK-005] **Osservatore operativo**: deve distinguere cicli tentati, riusciti e differiti e mostrare prenotazioni interrotte riconciliate.

## Decision Drivers

- [DRV-001] **Contratto eseguibile**: ogni forma offerta al modello deve poter essere accettata dal runtime nello stato corrente.
- [DRV-002] **Autonomia preservata**: rimuovere un comando impossibile non significa selezionare un'azione; intenzione e mutazioni restano generative.
- [DRV-003] **Costo cumulativo limitato**: il canary deve misurare e fermare cicli completi, includendo espansioni, repair, fallback e differimenti.
- [DRV-004] **Fallback generativo**: un output invalido a L3 usa repair e provider successivi; nessuna azione statica sostituisce la mente.
- [DRV-005] **Compatibilità**: il percorso full-context e il progressive L1/L2 restano invariati salvo evidenza di regressione.
- [DRV-006] **Ledger conservativo**: una prenotazione rimasta aperta dopo arresto viene marcata `interrupted` prima di calcolare nuovo budget.
- [DRV-007] **Gate misurabile**: nessun nuovo canary cloud parte se il budget residuo non copre esplicitamente il worst case autorizzato.

## Considered Alternatives

### Alternative 1: Conservare `context_expansion` a L3 e accettare il differimento

- **Description**: mantenere ADR-0021 letterale e lasciare che la mente chieda ancora contesto.
- **Rejection Rationale**: [REJ-001] Offre intenzionalmente un output che il runtime respingerà sempre; il canary dimostra costo elevato e nessun valore cognitivo.

### Alternative 2: Convertire automaticamente la richiesta L3 in un'azione

- **Description**: scegliere una routine o un fallback deterministico quando la mente non conclude.
- **Rejection Rationale**: [REJ-002] Violerebbe ADR-0008 e la sovranità comportamentale dell'abitante.

### Alternative 3: Tornare sempre al full-context senza livelli

- **Description**: disabilitare ADR-0021 dopo il primo differimento.
- **Rejection Rationale**: [REJ-003] Rinuncia al risparmio strutturale già misurato e confonde un difetto del contratto terminale con un fallimento dell'attenzione selettiva.

### Alternative 4: Rendere L3 terminale e misurare ogni ciclo completo

- **Description**: L1/L2 conservano la union decisione/espansione; L3 espone soltanto la decisione canonica, con repair/fallback/defer e contatori espliciti.
- **Rejection Rationale**: N/A (Selected Option).

## Decision Outcome

Chosen Option: **Alternative 4: Rendere L3 terminale e misurare ogni ciclo completo**.

### Detailed Decision Points

- [DEC-001] **Union soltanto a L1/L2**: `context_expansion` sarà presente nello schema e nel system prompt esclusivamente ai livelli `focal` e `contextual`.
- [DEC-002] **L3 decision-only**: `reflective` userà lo schema canonico di `CognitionResult` e un'istruzione esplicita che tutto il contesto disponibile è già presente.
- [DEC-003] **Nessuna coercizione**: se L3 non produce un risultato valido, adapter e pool eseguiranno repair e fallback esistenti; a esaurimento produrranno `CognitionDeferred`.
- [DEC-004] **Controller difensivo**: una `ContextExpansionRequest` restituita programmaticamente a L3 resterà invalida e verrà differita, proteggendo provider non conformi.
- [DEC-005] **Versione distinta**: prompt e schema progressive terminali useranno una nuova versione/hash, senza alterare `agent-cognition-v4` full-context.
- [DEC-006] **Contatori di ciclo**: health esporrà `attempted_activations`, `successful_activations` e `cognition_deferrals`; `max_activations` continuerà a fermare i cicli terminali, non soltanto i successi.
- [DEC-007] **Test del limite**: una fixture con tre differimenti deve arrestare il supervisor dopo tre cicli e non avviarne un quarto.
- [DEC-008] **Riconciliazione startup**: il ledger marcherà ogni prenotazione `reserved` preesistente come `interrupted` prima di ammettere nuove richieste.
- [DEC-009] **Canary residuo**: prima di un'altra chiamata Alibaba verranno eseguiti replay offline con le risposte osservate e un canary locale; il cloud verrà usato soltanto con cap addizionale esplicitamente approvato e sufficiente al worst case.
- [DEC-010] **Metriche come evidenza**: le metriche generate dal run resteranno separate dal commit di codice fino alla decisione intenzionale di registrarle nel prompt registry.

## Acceptance Criteria

- [ACC-001] Test provano che focal e contextual accettano decisione o espansione, mentre reflective accetta soltanto la decisione canonica.
- [ACC-002] Il prompt L3 non contiene istruzioni, esempi o schema `context_expansion`.
- [ACC-003] Una decisione valida a L3 conserva provenance attentiva e non viene differita.
- [ACC-004] Una richiesta L3 da un provider non conforme produce `CognitionDeferred` senza azione sostitutiva.
- [ACC-005] Tre differimenti con `max_activations=3` arrestano il live supervisor dopo tre cicli esatti.
- [ACC-006] Health distingue tentativi, successi e differimenti senza esporre contenuto mentale.
- [ACC-007] Il ledger reale riconcilia la prenotazione aperta come `interrupted` e non la considera nuovamente spendibile senza riapertura controllata.
- [ACC-008] Replay offline del caso John Flower non termina più con `attention expansion ceiling reached` quando il provider rispetta il contratto L3.
- [ACC-009] Suite, build e review restano verdi; il percorso full-context mantiene versione, hash e comportamento precedenti.
- [ACC-010] Un eventuale canary online parte soltanto dopo dichiarazione del cap addizionale e si arresta automaticamente entro i cicli autorizzati.

## Consequences

### Positive Consequences

- [POS-001] Il modello non vede più un'operazione impossibile nel livello terminale.
- [POS-002] Una deliberazione complessa ha maggiori probabilità di concludersi con una scelta generativa invece di consumare quota per un differimento prevedibile.
- [POS-003] Canary e health diventano interpretabili in termini di cicli tentati, riusciti e differiti.
- [POS-004] Il full-context rimane un rollback indipendente e immutato.

### Negative Consequences & Risks

- [NEG-001] **L3 può ancora fallire**: rimuovere l'espansione non garantisce un output valido. - **Mitigation**: repair, fallback locale, failure ledger e `CognitionDeferred` restano attivi.
- [NEG-002] **Possibile aumento completion**: una decisione completa costa più di una richiesta breve di espansione. - **Mitigation**: è costo utile di una forma accettabile; misurare il ciclo cumulativo, non la singola risposta.
- [NEG-003] **Nuova variante di prompt**: aumenta la matrice di test. - **Mitigation**: derivazione deterministica per livello e hash/versione espliciti.
- [NEG-004] **Quota corrente quasi esaurita**: il ledger esistente non basta per un canary significativo. - **Mitigation**: nessun aumento implicito del cap; richiedere approvazione quantitativa separata.

## Compliance & RAG Impact

- [CMP-001] **ADR-0021 raffinato**: L3 resta il ceiling; la richiesta ulteriore non viene più pubblicizzata come output valido, ma provider non conformi continuano a essere differiti.
- [CMP-002] **ADR-0008 preservato**: nessun guardrail seleziona o sostituisce un'azione.
- [CMP-003] **ADR-0019 preservato**: budget persistente, opt-in cloud e arresto conservativo restano obbligatori.
- [CMP-004] **ADR-0020 preservato**: versioni, hash, metriche e rollback restano governati dal registry.
- [CMP-005] **RAG files**: aggiorneremo contratti runtime, log ed esperimenti con replay e risultati del canary.
- [CMP-006] **Approval gate**: l'implementazione richiede approvazione umana esplicita di ADR-0023; un aumento del cap cloud richiederà inoltre un importo esplicito separato.
