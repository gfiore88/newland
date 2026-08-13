---
id: adr-0022
title: "Grounded Non-Interactive Silent Chronicler"
status: "Accepted"
date: "2026-08-13"
authors: ["Agent AI", "Giovanni Fiore"]
tags: ["observer", "chronicler", "grounding", "event-sourcing", "narrative"]
---

# ADR-0022: Grounded Non-Interactive Silent Chronicler

## Context & Problem Statement

Il Cronista Silenzioso deve essere una voce fuori campo extradiegetica: osserva
il presente di Newland, racconta fatti realmente accaduti nel mondo e fra i
personaggi e non può agire, percepire in prima persona o influenzare la
simulazione.

Nel primo avvio di un mondo vuoto il database canonico conteneva soltanto
`WorldInitialized`. Il payload descriveva risorse, luoghi e attività possibili;
il modello locale `qwen2.5:3b` li ha trasformati in azioni mai avvenute — prendere
bacche, portare acqua e condividerle con una famiglia inesistente — e ha scritto
in prima persona. La bozza ha citato l'unico event ID valido ed è stata approvata
dal revisore generativo basato sullo stesso modello. Il controllo corrente prova
quindi l'esistenza della citazione, ma non l'entailment fra evento e affermazione.

Il log canonico è rimasto corretto; l'errore risiede esclusivamente nel read
model derivato della cronaca. Tuttavia la UI presenta quel read model come
resoconto del mondo, quindi una frase non sostenuta è un difetto osservativo
materiale e non una libertà stilistica accettabile.

## Stakeholders

- [STK-001] **Abitanti**: nessuna azione, relazione o esperienza può essere attribuita loro senza un evento canonico corrispondente.
- [STK-002] **Osservatore umano**: deve poter distinguere con fiducia ciò che è avvenuto dalle possibilità configurate nel mondo.
- [STK-003] **Cronista Silenzioso**: resta una voce narrativa generativa, ma non diventa un personaggio, un attore o una fonte di fatti.
- [STK-004] **Runtime event-sourced**: il log canonico resta l'unica autorità fattuale e la cronaca rimane derivata e ricostruibile.

## Decision Drivers

- [DRV-001] **Grounding canonico**: ogni fatto narrato deve essere sostenuto da uno o più eventi canonici compatibili.
- [DRV-002] **Non interazione**: il Cronista non possiede corpo, inventario, bisogni, relazioni, memoria diegetica o capacità d'azione.
- [DRV-003] **Voce fuori campo**: la prosa usa una prospettiva extradiegetica in terza persona e osserva il batch corrente senza fingere presenza personale.
- [DRV-004] **Possibilità distinta dall'accadimento**: configurazioni, affordance, risorse disponibili e stato globale non costituiscono azioni avvenute.
- [DRV-005] **Gate deterministico**: un secondo giudizio dello stesso LLM non può essere l'unica barriera contro invenzioni fattuali.
- [DRV-006] **Non interferenza**: una cronaca rifiutata o assente non modifica, ritarda semanticamente o sostituisce eventi del mondo.
- [DRV-007] **Ricostruibilità**: il read model falso può essere scartato e rigenerato dal log canonico senza perdita di mondo.

## Considered Alternatives

### Alternative 1: Rafforzare soltanto il system prompt

- **Description**: aggiungere ulteriori divieti testuali contro prima persona e invenzioni.
- **Rejection Rationale**: [REJ-001] Il prompt già vieta esplicitamente entrambe; il modello lo ha ignorato e il revisore generativo ha approvato la violazione.

### Alternative 2: Usare un modello più grande come revisore

- **Description**: conservare input e validazione attuali, sostituendo soltanto `qwen2.5:3b`.
- **Rejection Rationale**: [REJ-002] Riduce probabilisticamente l'errore ma non stabilisce un confine architetturale; aumenterebbe inoltre costo e latenza per controllare un'invariante deterministica.

### Alternative 3: Narrazione interamente templata

- **Description**: eliminare il generatore e rendere ogni evento con una frase statica.
- **Rejection Rationale**: [REJ-003] Garantisce grounding ma perde la funzione letteraria e generativa decisa da ADR-0003; è più restrittiva del necessario.

### Alternative 4: Proiezione narrativa degli eventi con validazione deterministica

- **Description**: separare eventi narrabili da configurazione, fornire al modello soltanto fatti proiettati dal batch corrente e validare persona narrativa, entità e classi di azione prima della persistenza.
- **Rejection Rationale**: N/A (Selected Option).

## Decision Outcome

Chosen Option: **Alternative 4: Proiezione narrativa degli eventi con validazione deterministica**.

### Detailed Decision Points

- [DEC-001] **Nessuna cronaca del bootstrap**: `WorldInitialized` e altri eventi puramente configurativi avanzano il cursore derivato ma non producono una voce di diario e non causano inferenza.
- [DEC-002] **Input event-first**: il generatore riceverà soltanto proiezioni narrative degli eventi narrabili del batch. Il catalogo globale di risorse, attività e affordance non entrerà nel prompt come fonte narrativa.
- [DEC-003] **Presente osservato**: il prompt chiederà una voce fuori campo in terza persona che racconta il batch corrente; non autobiografia, ricordo personale del Cronista o previsione.
- [DEC-004] **Cronista senza agency**: il contratto non attribuirà mai al Cronista un agent ID e il runtime non accetterà prima persona, possesso, percezione o azione riferiti alla voce narrante.
- [DEC-005] **Classi di fatto compatibili**: raccolta, consumo, movimento, parola, cooperazione, disputa e mutazione materiale potranno essere narrati soltanto se i source event citati appartengono alla classe canonica corrispondente.
- [DEC-006] **Entità chiuse**: nomi di agenti, luoghi, risorse, attività e oggetti presenti nella prosa dovranno provenire dalle proiezioni degli eventi citati; il modello non potrà ampliare il cast o il mondo.
- [DEC-007] **Validazione prima della review**: i controlli deterministici di prospettiva e compatibilità evento-claim verranno eseguiti prima dell'eventuale revisione generativa. La review resterà una difesa aggiuntiva, non l'autorità finale.
- [DEC-008] **Passaggi atomici**: ogni passaggio citerà tutti e soli gli eventi che ne sostengono i fatti; una violazione farà rigenerare l'intera entry entro il limite esistente.
- [DEC-009] **Fallimento non narrativo**: a esaurimento tentativi il worker produrrà `ChronicleUnavailable`, non una cronaca statica inventata e non un effetto canonico.
- [DEC-010] **Cursore indipendente**: il Chronicle Store registrerà separatamente l'ultimo evento esaminato, così i batch non narrabili non vengono rielaborati all'infinito e non richiedono entry fittizie.
- [DEC-011] **Read model rigenerabile**: la voce falsa corrente verrà rimossa dal database derivato e il cursore verrà ricostruito dal log canonico; il database del mondo non verrà modificato.
- [DEC-012] **Separazione dall'attenzione selettiva**: ADR-0021 resta confinato alle menti degli abitanti; il Cronista usa il proprio contratto event-first e non possiede memoria o attenzione diegetica.

## Acceptance Criteria

- [ACC-001] Con il solo `WorldInitialized`, il worker non chiama alcun modello, non crea entry e avanza il cursore derivato oltre l'evento.
- [ACC-002] Un batch con risorse disponibili ma senza `ResourceGathered` o `ResourceConsumed` non può produrre frasi che affermano raccolta, possesso o consumo.
- [ACC-003] Prosa contenente «io», «ho preso», «ho osservato», «sento» o equivalenti di prima persona viene rifiutata deterministicamente.
- [ACC-004] Il Cronista non compare mai in `actor_ids`, affordance, scheduler cognitivo o log canonico.
- [ACC-005] Un passaggio che narra acqua raccolta senza un evento `ResourceGathered` compatibile viene rifiutato anche se cita un event ID esistente.
- [ACC-006] Un passaggio in terza persona sostenuto da un evento canonico compatibile viene accettato e mantiene la provenienza completa.
- [ACC-007] La rimozione e rigenerazione della cronaca derivata non modifica hash, sequenze o contenuto degli eventi canonici.
- [ACC-008] UI e health mostrano zero voci, zero backlog e zero chiamate al Cronista in un mondo vergine.
- [ACC-009] La suite completa resta verde e include una regressione con il testo falso osservato nel run del 2026-08-13.

## Consequences

### Positive Consequences

- [POS-001] La cronaca torna a essere una finestra affidabile sugli eventi invece di una seconda simulazione incontrollata.
- [POS-002] Un mondo vuoto appare realmente vuoto e non consuma inferenze narrative.
- [POS-003] Il tono resta generativo entro fatti chiusi e verificabili.
- [POS-004] Errori di un modello piccolo vengono intercettati prima della persistenza e senza ricorrere necessariamente a un modello più costoso.

### Negative Consequences & Risks

- [NEG-001] **Falsi positivi linguistici**: un filtro italiano di persona o verbo può respingere prosa valida. - **Mitigation**: pattern limitati alle forme inequivocabili, test di frasi valide e repair generativo.
- [NEG-002] **Copertura incompleta dei verbi**: sinonimi nuovi possono eludere la classificazione azione-evento. - **Mitigation**: proiezioni con lessico d'azione ammesso per event type, regressioni dal ledger e default deny per azioni materiali non classificabili.
- [NEG-003] **Minore libertà poetica**: il generatore avrà meno contesto globale. - **Mitigation**: consentire stile, ritmo e selezione dei dettagli senza consentire nuovi fatti.
- [NEG-004] **Migrazione del read model**: serve un cursore separato e la cronaca derivata corrente deve essere rigenerata. - **Mitigation**: migrazione idempotente e verifica del log canonico prima/dopo.

## Compliance & RAG Impact

- [CMP-001] **ADR-0003 rafforzato**: preserviamo il Diario generativo ma rendiamo verificabile la sua natura di osservatore silenzioso in terza persona.
- [CMP-002] **Event sourcing preservato**: soltanto `events` autoritativi possono sostenere fatti; il Chronicle Store resta derivato e non interferente.
- [CMP-003] **ADR-0021 separato**: nessun meccanismo cognitivo degli abitanti viene applicato al Cronista.
- [CMP-004] **RAG files**: aggiorneremo `docs/architecture/observer-api-contract.md`, `docs/log.md` e gli indici dopo l'implementazione approvata.
- [CMP-005] **Prospective code files**: `engine/newland_engine/chronicle.py`, test del Cronista, health/live e migrazione del database derivato.
- [CMP-006] **Approval**: Giovanni Fiore ha approvato esplicitamente ADR-0022 il 2026-08-13.
