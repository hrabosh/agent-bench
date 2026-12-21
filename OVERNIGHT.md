# Noční běh v Debianu pod WSL

Spusť Docker Desktop s Linux enginem a integrací Debianu. Kvůli paměti nejdřív
ukonči starý llama-server a uvolni modely v Ollamě. V kořeni čistého repozitáře
s Pythonem 3.10+, Git, curl a Docker CLI spusť

```bash
python3 -m unittest -v test_llama test_overnight &&
python3 -u overnight.py --awake
```

Skript očekává Linuxový llama-server v
`~/.local/opt/llama.cpp-b13504/llama-b13504/llama-server` a cílový adresář
`/mnt/c/LLM-models`. Lze je změnit pomocí `--server` a `--models-dir`.
Nech terminál otevřený. Volba `--awake` požádá Windows přes PowerShell o
pozastavení automatického usínání při nečinnosti jen po dobu běhu.
Nemění plán napájení, nebrání ručnímu uspání ani restartu Windows.
Pokud Windows tuto funkci nepovolí, dočasně vypni automatický spánek ručně
a spusť příkaz bez `--awake`.

Před stažením modelů proběhne zkušební hodnocení referenčního řešení event
v Dockeru. Chybějící obraz php:8.3-cli se stáhne. Skript postupně stáhne
a otestuje GPT-OSS 20B MXFP4 (ggml-org) a Qwen3-Coder-30B-A3B-Instruct Q4_K_M
(Unsloth). Vyžadují dohromady 30 666 256 192 bajtů a skript ponechává rezervu
10 GiB před každým stažením. Přerušené soubory .bench.part naváže, ověřuje
velikosti a SHA-256. Existující cílové soubory nepřepisuje. Nové spuštění vytvoří
novou sérii všech testů. Volné místo na disku nezaručuje dostupnou RAM.
Při limitu WSL 20 GiB je především Qwen těsný. Model se mapuje do paměti,
při jejím nedostatku se může výrazně zpomalit.

Každý model má svůj vlastní lokální server na dočasném portu se soukromým
klíčem, jeden slot, CPU se šesti vlákny, kontext 8192, výstup včetně uvažování
maximálně 4096 tokenů, seed 42. GPT používá medium a sampling 1/1/0/1,
Qwen bez uvažování 0.7/0.8/20/1.05 (temperature/top_p/top_k/repeat_penalty).
Pět úloh na první pokus se stejnými prompty a Docker testy jako v llama.py.
Časový limit HTTP požadavku je standardně 1800 s na úlohu, start modelu
má 900 s, stahování a Docker mají vlastní limity. Po chybě serveru se
spouštěč pokusí pokračovat. Při chybě načtení modelu přejde na další model.
Návratový kód 1 signalizuje také timeout nebo neúplné měření.

Výsledky jsou v runs/night-*/report.md a results.json. Čas úlohy zahrnuje
HTTP požadavek bez načtení modelu a testů. Startup je v server.json.
Při porušení formátu se samostatně hodnotí kód po odstranění úvodu,
pokud je jediná značka PHP a stop. Tento výsledek nemění původní skóre.
Logy a plné odpovědi včetně případného reasoning zůstávají v ignorovaném runs/.
Při srovnání s Codex CLI odděl měření agentů s nástroji od jednorázových odpovědí.

## Volitelný návrh směrování

```bash
python3 route_task.py 'Prověř souběh webhooků ve fakturaci.'
python3 route_task.py --agent codex --model gpt-6.2-sol --effort high 'Prověř souběh webhooků.'
python3 route_task.py --agent claude --model sonnet --effort medium 'Zkontroluj změny v API.'
```

Pouze první varianta potřebuje lokální Ollamu na 127.0.0.1:11434
s qwen2.5-coder:7b. Po požadavku požádá o uvolnění modelu z paměti.
Při ruční volbě agenta i effort se Ollama vynechá. Router posílá pouze
popis úlohy a pravidla klasifikace. Defaultní rozdělení implementace na Codex
a revizí na Claude je pracovní preference. Úroveň je záměrně omezená na
low/medium/high. Podporu modelu a effort ověř u své verze CLI a účtu.
Router pouze vypíše příkaz. Zkontroluj ho a spusť v příslušném projektu,
pokud chceš zadání odeslat poskytovateli. Nevkládej do něj přístupové údaje.
