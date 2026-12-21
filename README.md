# Agent Bench · PHP pilot

[Lokální test 4B, 7B, 14B a 27B bez agenta a diagnostika běhu](LOCAL.md)

Porovnání lokálního Qwenu přes Ollamu a zvoleného modelu OpenAI ve stejném Codex CLI.
Pět syntetických úloh, tři nezávislé pokusy na každou stranu, celkem 30 běhů.
Cílem je odhadnout, které malé změny oba agenti zvládnou bez lidské opravy.
Pilot neměří schopnost upravovat velký Symfony projekt.

| Úloha | Co kontrolujeme |
|---|---|
| event | Neměnný DTO, typy, zachování hodnot, validace |
| money | Přesný převod částky na centy včetně přetečení |
| retry | Oprava existující retry policy, HTTP stavy a limity |
| report | Jediný SQL dotaz, izolace tenantů, agregace a řazení |
| webhook | Atomický zápis, rollback a dva souběžní klienti SQLite |

## První spuštění v Linuxu nebo WSL2

Použij čisté prostředí bez přístupu k produkci a soukromým projektům.
Potřebuješ Python 3.10+, Git, PHP 8.3+ CLI s PDO SQLite, Docker s linuxovými kontejnery,
aktuální Codex CLI přihlášené k OpenAI a lokální Ollamu. Python nemá další závislosti.
Na Ubuntu 24.04 lze základ doplnit příkazem `sudo apt install git python3 php-cli php-sqlite3`.
Ve WSL povol integraci Docker Desktop pro používanou distribuci.
Pokud Ollama běží ve Windows, ověř ve WSL dostupnost stejného serveru na localhost:11434
(např. přes zrcadlenou síť WSL). Samotná dostupnost ollama.exe toto spojení nedokazuje.
Spouštěč rozpozná také ollama.exe na PATH. Nevystavuj port do internetu.

```bash
git clone https://github.com/hrabosh/agent-bench.git
cd agent-bench
codex --version
codex login status
curl -fsS http://localhost:11434/api/version
ollama pull qwen3.5:4b-q4_K_M
docker pull php:8.3-cli
python3 bench.py verify
```

Ověření nic neposílá modelům. Každé vzorové řešení musí projít, startovní stav
i záměrně poškozené řešení musí selhat. Pro samotné důvěryhodné lokální podklady
bez Dockeru existuje `python3 bench.py verify --native`. Příkaz `python3 test_runner.py`
simuluje 30 odpovědí a kontroluje také timeout a chybu CLI bez čerpání kvóty.

## Nejdřív jeden pár

V interaktivním Codexu zjisti přes /model přesné ID dostupného modelu OpenAI.
Oba běhy níže jsou ostré. OpenAI část spotřebovává kvótu nebo API kredit.
Pokusy spouštěj ze stejné distribuce. Každý agent potřebuje místní příkaz php.

```bash
printf 'ID modelu OpenAI: ' && IFS= read -r MODEL &&
  python3 bench.py run --openai "${MODEL:?Chybí ID modelu}" --tasks event --repeats 1 --timeout 300
```

Zkontroluj v novém adresáři runs výsledky, stderr.log, events.jsonl a u Qwenu ollama.txt.
Při problému s nástroji nebo kontextem nejdřív vyřeš kompatibilitu. Pro GTX 1060 6 GB
je 16384 jen výchozí pokus. Ollama doporučuje pro Codex nejméně 64k.
Nastav kontext také na serveru v Ollama Settings. Volba --context nastavuje odhad
pro Codex, sama negarantuje alokaci serveru. Ověř CONTEXT a PROCESSOR přes ollama ps
za běhu. Při vyšším kontextu se část výpočtu může přesunout na CPU.
Pokud se model do prostředí nevejde, výsledek vypovídá o sestavě jako celku.

## Měřená série

```bash
python3 bench.py run --openai "$MODEL" --repeats 3 --timeout 1200 --context 16384
```

Volitelně změň --qwen na jiný nainstalovaný lokální tag. Nepoužívej cloudové tagy.
Limit 1200 sekund platí pro každý pokus, tedy až 10 hodin celkem plus režie.
Nezahrnuj první zkušební pár do měřené série. Během série neměň konfiguraci.
Pořadí se střídá po úlohách a opakováních. Každý pokus začíná v novém dočasném
Git repozitáři s vlastním počátečním commitem, shodným stromem dané úlohy a bez historie řešení.
Agent dostává jen AGENTS.md, task.md, solution.php a smoke.php.
Hodnotitel přenáší pouze solution.php do nového adresáře s původními testy.
Při změně dalších sledovaných souborů nebo přidání neignorovaných souborů pokus neprojde.

## Čtení výsledků

- runs/.../report.md uvádí počet úspěchů ze všech pokusů, selhání, timeouty, chyby prostředí a celkový čas agenta v sekundách. Čas zahrnuje načítání modelu i práci s nástroji, bez následného hodnocení.
- settings.json zachycuje revizi, modely, verze a ID obrazu. result.json obsahuje příkaz, Git tree, dobu, stav a dostupné údaje o tokenech. Náklady z počtu tokenů neodvozujeme.
- Prohlédni change.diff, solution.php a judge.log. Pass vyžaduje dokončený tah, povolenou změnu, syntaxi, smoke i dodatečné testy. Jde o nezávislé pokusy bez výběru nejlepšího řešení. Timeout se počítá jako neúspěch. Při infra chybě se série zastaví a neúplný přehled nepoužívej k porovnání.
- Zkontroluj ručně zejména čitelnost, obcházení testů, použití floatů a transakční hranice. Dva současně spuštěné procesy nezaručí všechny možné interleavingy. Pět úloh je malý vzorek. Nelze z něj dělat obecný žebříček modelů.
- Testy jsou veřejné, oddělené od pracovního adresáře agenta. Nejde o ochranu před úmyslným podváděním. Codex workspace-write může číst i mimo projekt a agent může spustit PHP přímo v pracovním prostředí. Používej izolovaný vývojový účet nebo jednorázovou VM. Docker omezuje dodatečné hodnocení, ne celý běh agenta. Logy mohou obsahovat citlivé údaje, proto je nesdílej bez kontroly.

[Codex CLI](https://developers.openai.com/codex/cli/reference/) · [Ollama a Codex](https://docs.ollama.com/integrations/codex)

## Přímé měření GGUF přes llama.cpp

Spusť lokální `llama-server` s modelem GGUF, jedním slotem (`-np 1`),
aliasem `--alias ornith9b`, kontextem `-c 8192`, hostem `127.0.0.1` a portem `8080`.
Pro Ornith 1.5 9B lze použít `--reasoning on --reasoning-budget 2048`.
Nastavení thinking a GPU offload se řídí příkazem serveru, ne spouštěčem benchmarku.

```bash
python3 -m unittest -v test_llama
python3 llama.py --model ornith9b --context 8192 --tokens 4096 --timeout 1200
```

Příkaz používá stejné zadání a izolovaný Docker hodnotitel jako `local.py`,
výchozí sampling pro programování Ornithu (temperature 0.6, top_p 0.95,
top_k 20, min_p 0, presence_penalty 0, repeat_penalty 1), seed 42
a vypnuté opakované využití prompt cache. Při opakování se seed postupně zvyšuje.
Pro jednotlivé úlohy nastav `--tasks event retry`, pro jiné modely `--model ALIAS`
a případně další sampling podle jejich model card (`python3 llama.py --help`).
Výsledky v `runs/llama-*` zahrnují nezkrácené API odpovědi včetně dostupného
reasoning, request, řešení, výsledek hodnotitele, usage, timing a metadata serveru.
`--note` slouží k zaznamenání runtime, kvantizace a hardwarové konfigurace.
Časy nezahrnují předchozí načtení GGUF serverem; VRAM zde neměříme.
Jde o one-shot generování bez nástrojů a následné opravy, nikoli test agenta.
Porovnávej odděleně od Codex CLI a zohledni odlišný thinking a sampling.

Oficiální dokumentace: [llama-server](https://github.com/ggml-org/llama.cpp/tree/master/tools/server) · [Ornith 1.5 9B](https://huggingface.co/ornith-ai/Ornith-1.5-9B).
