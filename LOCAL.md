# Lokální srovnání čtyř modelů v Ollamě

Pokud Codex dokončí tah bez změny souboru, zjisti nejdřív, co agent udělal.
Nahraď cestu číslem konkrétního pokusu. Diagnostika nevykonává odpověď modelu.
Před sdílením zkontroluj příkazy a chybové zprávy kvůli citlivým údajům.

```bash
python3 diagnose.py runs/20261219-185922-9906c0/1-event-qwen
```

Značka PHP v odpovědi naznačuje, že agent mohl vrátit kód do chatu.
Když chybí, pořád mohl vypsat fragment bez značky. Pro posouzení otevři events.jsonl.
Zpráva o chybějících metadatech sama o sobě neurčuje příčinu.

## Proč samostatný test

local.py posílá přes /api/chat zadání, výchozí PHP a veřejný test. Model vrací celý soubor.
Program přijme čisté PHP nebo jeden blok Markdown s PHP a uloží ho. Neposílá modelu
hodnoticí testy ani opravy, neposkytuje shell a nepoužívá Codex či účet OpenAI.
Stejné testy jako v bench.py běží v omezeném Dockeru. Používej izolovaný vývojový stroj.
Pro srovnání agentů spusť původní bench.py zvlášť. Agent má jiné instrukce, nástroje
a možnost iterovat. Časy ani úspěšnost mezi režimy neslučuj do jednoho pořadí.

## Postup

Vyžaduje čistý checkout, Python 3.10+, Git, Docker a Ollamu na 127.0.0.1:11434.
Ve WSL ověř dostupnost přes curl. Spouštěč kontroluje lokální tagy, nic nestahuje.
Používej jen v době, kdy vybrané modely nepoužívá jiná aplikace. Po každé skupině
se pokusí načtený model uvolnit z paměti. Soubory modelů zůstávají na disku.

| Klíč | Přesný tag |
|---|---|
| 4b | qwen35-bench-8k:latest |
| 7b | qwen2.5-coder:7b |
| 14b | qwen2.5-coder:14b |
| 27b | hf.co/bottlecapai/ThinkingCap-Qwen3.6-27B-GGUF:Q4_K_M |

```bash
curl -fsS http://127.0.0.1:11434/api/version
docker pull php:8.3-cli
python3 bench.py verify
python3 local.py --tasks event
```

Pokud nemáš profil 4b, vyber např. --models 7b 14b 27b. Úplná série 20 pokusů:

```bash
python3 local.py --models 4b 7b 14b 27b --tasks event money retry report webhook --timeout 1200
```

Výchozí teplota je 0, kontext 8192, výstup nejvýše 3072 tokenů.
U modelů s deklarovanou schopností thinking žádá skript vypnutí přemýšlení.
Pro doplňkový pokus se standardním nastavením modelu použij --think default.
Volba --repeats 3 provede tři pokusy na úlohu, modely se zpracují postupně.
Opakování při teplotě 0 mohou být téměř totožná. Úlohy mají větší vypovídací hodnotu
než pouhé opakování stejného promptu.

## Interpretace

V runs/local-... najdeš report.md, results.json a settings.json. Jednotlivé složky
obsahují request.json, answer.txt a při platném formátu solution.php. Pro dokončené
hodnocení zkontroluj judge.log. Nepouštěj výstup modelu přímo na hostiteli.

- pass znamená průchod syntaxí, veřejným i dodatečnými testy. fail znamená selhání hodnotitele nebo testů, viz log.
- format znamená chybějící samostatný PHP soubor. length označuje limit výstupu.
- infra a timeout zastaví další běhy a zachovají dosavadní výsledky.
- Seconds měří čekání na odpověď včetně načtení, bez Dockeru. Load s pochází z Ollamy.
  První požadavek může zahrnovat start modelu. VRAM a kontext jsou snímky po odpovědi.
  Pomlčka znamená chybějící údaj. Timeout je síťový limit čekání, nezaručuje okamžité zastavení serveru.
- Porovnávej nejdřív počet úspěšných různých úloh, poté časy úspěšných pokusů a kvalitu kódu.

Kontrola bez modelů: `python3 test_local.py`. Používá simulované odpovědi a známé
referenční PHP soubory. Potřebuje PHP 8.3+ s PDO SQLite.

[Ollama Chat](https://docs.ollama.com/api/chat) · [Ollama PS](https://docs.ollama.com/api/ps) · [Aider benchmark](https://aider.chat/docs/leaderboards/notes.html)
