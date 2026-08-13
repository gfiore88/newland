# ENTITÀ: IL CRONISTA SILENZIOSO ED IL DIARIO DEL MONDO

- **Categoria**: Sistema derivato di osservazione narrativa
- **Stato**: Attivo (ADR-0003, ADR-0022)

## Descrizione
*Il Cronista Silenzioso* è una voce fuori campo extradiegetica attraverso cui gli eventi presenti di Newland vengono raccontati. Non è un agente, non abita il mondo e non possiede alcun canale d'interazione con esso.

## Caratteristiche
- **Flusso Narrativo Continuo**: Produce voci di diario in terza persona che catturano l'atmosfera rurale, gli arrivi melanconici, la vita quotidiana e gli incontri con "Il Modo".
- **Grounding event-first**: Racconta soltanto fatti sostenuti da eventi canonici narrabili; configurazioni, risorse disponibili e affordance non diventano azioni.
- **Non-Interferenza**: Non possiede actor ID, corpo, inventario, memoria diegetica o capacità decisionale; una sua entry non entra mai nel log canonico o nelle percezioni degli abitanti.
- **Mondo vuoto, diario vuoto**: Gli eventi tecnici avanzano il cursore derivato senza generare prosa o chiamate al modello.

## Riferimenti
- ADR: [adr-0003-silent-chronicler-observer-architecture.md](file:///Users/giovannifiore/Desktop/newland/docs/adr/adr-0003-silent-chronicler-observer-architecture.md)
- Grounding: [adr-0022-grounded-non-interactive-silent-chronicler.md](../../adr/adr-0022-grounded-non-interactive-silent-chronicler.md)
- Concetto correlato: [cnc-console-dell-architetto.md](file:///Users/giovannifiore/Desktop/newland/docs/wiki/concepts/cnc-console-dell-architetto.md)
- Concetto candidato: [Economia cognitiva multi-modello](../concepts/cnc-economia-cognitiva-multi-modello.md) — corsia d'inferenza o provider prospetticamente indipendente dalla classe logica già prevista da ADR-0009, soggetta a nuovo ADR.
- Proposta UI: [src-newland-ui-proposal.md](../sources/src-newland-ui-proposal.md)
