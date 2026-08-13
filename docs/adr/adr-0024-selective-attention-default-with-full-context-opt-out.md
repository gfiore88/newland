---
id: adr-0024
title: "Selective Attention by Default with Full-Context Opt-Out"
status: "Accepted"
date: "2026-08-13"
authors: ["Agent AI", "Giovanni Fiore"]
tags: ["cognition", "attention", "defaults", "operations"]
---

# ADR-0024: Selective Attention by Default with Full-Context Opt-Out

## Context & Problem Statement

ADR-0021 ha introdotto l'attenzione selettiva dietro il flag
`--selective-attention`; ADR-0023 ne ha reso coerente il livello terminale e i
replay hanno verificato il nuovo contratto. Il launcher operativo continua però
a omettere il flag, quindi un normale `./newland.sh start` usa ancora il vecchio
full-context e non beneficia della riduzione misurata del payload.

Il percorso full-context resta utile come rollback diagnostico, ma dopo la suite
verde e i canary locali non deve più essere il comportamento accidentale più
facile da avviare.

## Stakeholders

- [STK-001] **Giovanni Fiore**: deve poter avviare il mondo col percorso ottimizzato senza ricordare flag aggiuntivi.
- [STK-002] **Newlander**: deve conservare autonomia e accesso progressivo al contesto pertinente.
- [STK-003] **Operatore**: deve poter effettuare rollback diagnostico esplicito e auditabile al full-context.
- [STK-004] **Provider locali e Alibaba**: devono ricevere il contratto coerente col default dichiarato.

## Decision Drivers

- [DRV-001] **Default sicuro ed economico**: il percorso ordinario deve usare il minimo contesto sufficiente.
- [DRV-002] **Rollback disponibile**: il full-context deve restare selezionabile senza modifiche al codice.
- [DRV-003] **CLI non ambigua**: run e live devono condividere la stessa semantica dei flag.
- [DRV-004] **Compatibilità operativa**: gli script esistenti con `--selective-attention` devono continuare a funzionare.
- [DRV-005] **Nessuna scelta comportamentale**: il cambio di default riguarda soltanto composizione e recupero del contesto.

## Considered Alternatives

### Alternative 1: Conservare il full-context come default

- **Description**: richiedere ancora `--selective-attention` a ogni avvio.
- **Rejection Rationale**: [REJ-001] Mantiene come percorso più facile quello più costoso e rende probabile una regressione operativa involontaria.

### Alternative 2: Aggiungere il flag soltanto a `scripts/start-live.sh`

- **Description**: lasciare invariata la CLI e ottimizzare soltanto il launcher interattivo.
- **Rejection Rationale**: [REJ-002] `newland run`, invocazioni dirette e integrazioni avrebbero un default diverso e sorprendente.

### Alternative 3: Default selettivo nella CLI con opt-out full-context

- **Description**: rendere selettiva l'attenzione in `run` e `live`, conservare il vecchio flag come alias compatibile e introdurre `--full-context` come rollback esplicito.
- **Rejection Rationale**: N/A (Selected Option).

## Decision Outcome

Chosen Option: **Alternative 3: Default selettivo nella CLI con opt-out full-context**.

### Detailed Decision Points

- [DEC-001] `newland run` e `newland live` imposteranno `selective_attention=True` in assenza di flag.
- [DEC-002] `--full-context` imposterà `selective_attention=False` ed espliciterà il rollback diagnostico.
- [DEC-003] `--selective-attention` resterà accettato come alias idempotente per compatibilità con comandi e automazioni esistenti.
- [DEC-004] I due flag saranno mutuamente esclusivi; una combinazione contraddittoria fallirà nel parser prima di avviare runtime o provider.
- [DEC-005] Il launcher non dovrà duplicare la policy: erediterà il default dalla CLI e potrà ricevere `--full-context` soltanto tramite un futuro input esplicito.
- [DEC-006] Prompt version, hash, progressive controller e guardrail introdotti da ADR-0021/0023 resteranno invariati.
- [DEC-007] Documentazione e help distingueranno default selettivo e rollback full-context.

## Acceptance Criteria

- [ACC-001] Parser test prova che `run` e `live` hanno attenzione selettiva attiva senza flag.
- [ACC-002] Parser test prova che `--full-context` disabilita il controller progressivo.
- [ACC-003] Parser test prova che `--selective-attention --full-context` viene rifiutato.
- [ACC-004] Il flag storico `--selective-attention` resta valido e produce lo stesso default selettivo.
- [ACC-005] Test runtime provano che il default costruisce `ProgressiveCognition`, mentre l'opt-out conserva il percorso precedente.
- [ACC-006] Suite completa e canary locale finito restano verdi; nessuna chiamata cloud è necessaria per verificare il wiring del default.
- [ACC-007] README e launcher documentano il nuovo default e il comando di rollback.

## Consequences

### Positive Consequences

- [POS-001] Gli avvii ordinari beneficiano automaticamente del risparmio di contesto misurato.
- [POS-002] CLI, launcher e comandi manuali condividono la stessa semantica.
- [POS-003] Il full-context resta disponibile per confronto e rollback senza cambiare configurazioni persistenti.

### Negative Consequences & Risks

- [NEG-001] **Cambio del default**: automazioni che assumevano full-context senza dichiararlo cambieranno comportamento. - **Mitigation**: fornire `--full-context`, mantenere il vecchio flag e documentare il cambio.
- [NEG-002] **Modelli piccoli ancora fragili**: il 3B locale può differire su provenance anche con il nuovo contratto. - **Mitigation**: conservare failover generativo, guardrail, contatori health e raccomandare il 7.6B locale per canary.
- [NEG-003] **Rollback meno implicito**: diagnosticare il percorso storico richiede un flag. - **Mitigation**: rendere il flag visibile nell'help e negli esempi operativi.

## Compliance & RAG Impact

- [CMP-001] **ADR-0021 raffinato**: l'architettura selettiva non cambia; cambia soltanto il suo stato predefinito.
- [CMP-002] **ADR-0023 preservato**: L3 resta terminale e decision-only.
- [CMP-003] **ADR-0008 preservato**: nessun livello attentivo sceglie intenzioni o azioni.
- [CMP-004] **RAG files**: dopo approvazione aggiorneremo CLI, launcher, README, contratti runtime, test e log.
- [CMP-005] **Approval gate**: l'implementazione richiede approvazione umana esplicita di ADR-0024.
