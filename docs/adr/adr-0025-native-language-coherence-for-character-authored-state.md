---
id: adr-0025
title: "Native-Language Coherence for Character-Authored State"
status: "Accepted"
date: "2026-08-13"
authors: ["Agent AI", "Giovanni Fiore"]
tags: ["cognition", "language", "identity", "validation"]
---

# ADR-0025: Native-Language Coherence for Character-Authored State

## Context & Problem Statement

Elia Moretti è registrato canonicamente con `native_language="it"` e
`language_proficiencies={"it": 1.0}`. Il suo stato mentale contiene tuttavia
`construire un legame...`, generato durante l'arrivo, e belief, goal,
motivazioni e interpretazioni in inglese, generati dalla cognition DashScope.

Il generatore d'arrivo chiede già italiano nel prompt ma non valida la lingua.
Il prompt cognitivo impone una lingua conosciuta soltanto a `spoken_content`:
gli altri campi testuali liberi non hanno un contratto linguistico. Parser e
validatori accettano quindi testo semanticamente valido in qualunque lingua.

La coerenza linguistica non deve essere ottenuta riscrivendo silenziosamente la
storia o traducendo deterministicamente il pensiero. Deve diventare un vincolo
del confine generativo, con repair o failover quando la violazione è evidente.

## Stakeholders

- [STK-001] **Elia e gli altri Newlander**: devono formulare identità e stato mentale in una lingua che possiedono.
- [STK-002] **Giovanni Fiore**: deve leggere una scheda coerente, senza alternanza casuale fra lingue.
- [STK-003] **Runtime**: deve respingere mismatch linguistici evidenti senza tradurre o inventare contenuto.
- [STK-004] **Provider generativi**: devono ricevere una lingua obiettivo esplicita per tutti i campi testuali, non soltanto per il dialogo.

## Decision Drivers

- [DRV-001] **Coerenza personale**: belief, goal, riflessioni, ruoli e motivazioni devono rispettare la lingua dell'abitante.
- [DRV-002] **Autorialità preservata**: il runtime può accettare o respingere, ma non tradurre o riscrivere il pensiero.
- [DRV-003] **Generalità**: il contratto deve derivare da `native_language`, non essere hardcoded sull'italiano.
- [DRV-004] **Falsi positivi limitati**: nomi propri, ID, etichette brevi e prestiti non devono causare differimenti indiscriminati.
- [DRV-005] **Costo controllato**: la verifica deve essere locale e non introdurre una chiamata LLM separata.
- [DRV-006] **Immutabilità storica**: gli eventi già committati non devono essere alterati retroattivamente.

## Considered Alternatives

### Alternative 1: Accettare il code-switching come tratto emergente

- **Description**: trattare qualunque lingua generata come scelta soggettiva implicita.
- **Rejection Rationale**: [REJ-001] Elia conosce canonicamente soltanto l'italiano; l'inglese accettato non è una scelta rappresentata né compatibile con le sue competenze.

### Alternative 2: Tradurre automaticamente in italiano dopo l'inferenza

- **Description**: trasformare ogni testo prima della persistenza o nella UI.
- **Rejection Rationale**: [REJ-002] Una traduzione automatica riscrive parole e sfumature generate dalla mente, nasconde la violazione del provider e può divergere fra stato canonico e presentazione.

### Alternative 3: Rafforzare soltanto il prompt

- **Description**: aggiungere un'istruzione linguistica senza validazione.
- **Rejection Rationale**: [REJ-003] Il generatore d'arrivo aveva già richiesto italiano e ha comunque prodotto `construire`; il prompt da solo non costituisce un gate verificabile.

### Alternative 4: Contratto dinamico e validazione locale conservativa

- **Description**: dichiarare la lingua obiettivo in arrivo e cognition, raccogliere i campi testuali character-authored e respingere soltanto mismatch rilevati con alta confidenza; repair e failover restano generativi.
- **Rejection Rationale**: N/A (Selected Option).

## Decision Outcome

Chosen Option: **Alternative 4: Contratto dinamico e validazione locale conservativa**.

### Detailed Decision Points

- [DEC-001] Identità d'arrivo e stato mentale useranno `native_language` come lingua obiettivo predefinita per tutti i campi in linguaggio naturale.
- [DEC-002] `spoken_content` conserverà la regola esistente: può usare qualunque lingua presente in `language_proficiencies` e dichiara `language`.
- [DEC-003] Prompt d'arrivo e cognitivo nomineranno esplicitamente la lingua obiettivo e includeranno l'obbligo per belief, goal, piani, impegni, ruoli, riflessioni, affect, motivazioni e attention schedule.
- [DEC-004] Un validatore locale esaminerà soltanto prosa abbastanza lunga da produrre un verdetto ad alta confidenza; ID, chiavi tecniche, nomi propri, label brevi e testo citato da eventi saranno esclusi.
- [DEC-005] Un mismatch ad alta confidenza sarà un errore di contratto e attiverà repair/failover esistenti; il runtime non tradurrà, sostituirà o sceglierà contenuti.
- [DEC-006] Il repair dichiarerà lingua richiesta e campi in errore senza includere contenuti privati nel failure ledger persistente.
- [DEC-007] Il detector sarà locale, deterministico a parità di input e non richiederà rete; la scelta tecnica dovrà dimostrare supporto almeno per italiano, spagnolo, arabo e inglese nei test.
- [DEC-008] Eventi e snapshot esistenti resteranno immutati. Le stringhe miste di Elia scompariranno soltanto con un nuovo mondo o con future revisioni mentali generate validamente.

## Acceptance Criteria

- [ACC-001] Il prompt cognitivo per Elia dichiara italiano per tutti i campi character-authored, non soltanto `spoken_content`.
- [ACC-002] Il generatore d'arrivo deriva la lingua richiesta dal parametro `native_language` e non hardcoda italiano.
- [ACC-003] Un belief inglese sufficientemente lungo per un agente solo italiano viene respinto prima della persistenza.
- [ACC-004] Testi italiani validi, nomi propri, ID e label brevi non vengono respinti.
- [ACC-005] Fixture spagnola e araba provano che il gate non è specifico dell'italiano.
- [ACC-006] Un mismatch produce repair o failover generativo e, a esaurimento, `CognitionDeferred` senza traduzione statica.
- [ACC-007] Failure ledger e health non espongono il testo privato che ha causato il mismatch.
- [ACC-008] Replay ed eventi storici di Elia non vengono modificati.
- [ACC-009] Suite completa e canary locale finito restano verdi prima di qualunque ulteriore canary Alibaba.

## Consequences

### Positive Consequences

- [POS-001] Le schede dei personaggi diventano linguisticamente coerenti con le loro competenze canoniche.
- [POS-002] Le violazioni diventano evidenze di contratto misurabili invece di testo incoerente persistito.
- [POS-003] Nessun costo cloud aggiuntivo viene introdotto per rilevare la lingua.
- [POS-004] Dialogo multilingue intenzionale resta possibile attraverso il campo `language` esistente.

### Negative Consequences & Risks

- [NEG-001] **Rilevamento imperfetto sui testi brevi**: una singola parola straniera può non essere classificabile. - **Mitigation**: ignorare casi ambigui e privilegiare mismatch ad alta confidenza.
- [NEG-002] **Prestiti e code-switching legittimo**: un detector troppo aggressivo può respingere una voce plausibile. - **Mitigation**: soglia conservativa, esclusioni esplicite e test multilingue.
- [NEG-003] **Repair aggiuntivi**: provider che ignorano la lingua possono consumare più token. - **Mitigation**: istruzione preventiva forte, failure metrics e failover locale prima di nuovi aumenti di budget.
- [NEG-004] **Dati storici ancora misti**: la scheda attuale di Elia continuerà a mostrare gli eventi già accettati. - **Mitigation**: documentare l'immutabilità; usare un nuovo mondo per la verifica pulita.

## Compliance & RAG Impact

- [CMP-001] **ADR-0008 preservato**: la validazione linguistica non genera contenuto né seleziona azioni.
- [CMP-002] **ADR-0011 raffinato**: l'identità resta generativa ma la lingua promessa diventa verificabile.
- [CMP-003] **ADR-0020 preservato**: errori linguistici entrano nel ledger soltanto come codici e metadati redatti.
- [CMP-004] **ADR-0024 preservato**: il default attentivo non cambia.
- [CMP-005] **RAG files**: dopo approvazione aggiorneremo prompt registry, arrival factory, validazione, test, contratti e log.
- [CMP-006] **Approval gate**: l'implementazione richiede approvazione umana esplicita di ADR-0025.
