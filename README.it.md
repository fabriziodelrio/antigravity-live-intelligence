[English](README.md) | [Italiano](README.it.md)

# Antigravity Live Intelligence

![Anteprima dashboard (dati demo)](docs/screenshot.jpg)

Dashboard locale in tempo reale per monitorare l'uso di Google Antigravity (sessioni, token input/output/cache, tool, modelli) ed esportare le tue conversazioni in **Markdown pulito e portabile**.

## Funzionalità
- **Zero dipendenze:** server HTTP locale scritto in pura libreria standard Python.
- **Telemetria live (`/api/stats`):** aggiornamento automatico ogni 3 secondi, ripartizione per giorno/settimana/mese, progetti, modelli reali e contatore delta da reset.
- **Export Clean Markdown (`⬇ MD` — `/api/export-md`):** esporta in 1 click una **singola sessione**, un **periodo** (giorno/settimana/mese) o l'**intero storico di un progetto** in `.md` leggibile con frontmatter YAML.
  - Legge `transcript_full.jsonl` in modo deterministico a **0 token** (nessun troncamento).
  - Rimuove tutto il rumore tecnico (tool call, output terminale, thinking log) mantenendo integri al 100% i tuoi prompt e le risposte finali.
  - Portabile ovunque: Obsidian, Notion, documentazione/PR Git o come contesto pulito per altri LLM.
- **⚡ Live Flow (`/flow`):** vista Mission Control in tempo reale alimentata da Server-Sent Events (`/api/events`) con animazione Canvas 2D di turni modello e tool call.
- **Interfaccia bilingue IT / EN** e modalità `--demo` con dati fittizi.
- **100% locale:** legge `~/.gemini/antigravity` sul tuo PC, nessun dato esce dalla macchina.
- `antigravity_stats.py`: genera un report HTML statico standalone.

## Requisiti
Python 3.8+ e Google Antigravity già usato almeno una volta.

## Avvio
```bash
python antigravity_live_server.py
```
Apri il browser su http://localhost:4242 (Live Flow su http://localhost:4242/flow).

Opzioni utili:
```bash
python antigravity_live_server.py --port 8080   # porta personalizzata
python antigravity_live_server.py --demo        # avvio con dati finti
python antigravity_stats.py                     # genera report HTML statico
```

## Privacy
Tutto resta in locale. I file esportati (`.md` e report statico `antigravity_dashboard.html`) contengono i tuoi prompt e i nomi dei progetti: non pubblicarli.

## Changelog
Vedi [CHANGELOG.md](CHANGELOG.md).

## Licenza
MIT
