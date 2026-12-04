# Manifesto — adaptação Linux do Komyst-core, branch `muse`

> Estado atual (2026-12-04): os 6 commits de documentação da `dev` foram
> incorporados na `muse` por merge do PR #1 (`154469e`), e os arquivos abaixo
> foram enviados para a `muse` em commits próprios. Nada foi enviado para a
> `main` e nenhum arquivo de código Windows foi alterado fora do opt-in Linux.

Arquivos preparados nesta passada. Caminhos abaixo são os caminhos no
repositório; a cópia preparada está neste diretório, espelhando a árvore.

## Branch

- Branch criada: `muse`, a partir da `dev`
- Ponto de partida verificado: `33233c8bbd9653b16d4729e5845964eada65bc89`
  (`docs: fix clone URL to Komyst-core and separate validated vs current build`,
  2026-12-04T17:05:29Z, autor HenriquePvAr)
- `dev` na criação: `d6f570b3` (27 nov). A `dev` avançou depois, com o trabalho
  de documentação em paralelo (ver "Divergência").

## Arquivos preparados (para enviar à `muse` num próximo passo)

| Arquivo no repo | O que muda | Verificação |
|---|---|---|
| `komyst/auth/desktop_identity.py` | Backend Linux opt-in (`YSID2`, `0600`, `$XDG_DATA_HOME/Komyst`); Windows/DPAPI intacto | 4 testes novos passam; sem opt-in continua `dpapi_unavailable` |
| `tests/test_linux_desktop_identity.py` | 4 testes herméticos do backend Linux | `pytest -q` → 4 passed em 0,04 s (com `--noconftest`, ver nota) |
| `requirements-linux.txt` | Núcleo Linux sem pywebview/torch/GPU | `opencv-python==5.0.0.93` instala em ~14 s e `cv2` importa; núcleo instala em ~34 s |
| `docs/LINUX.md` | Guia de execução no Linux + o que não funciona | Revisado contra o código lido |

## Arquivos enviados para a `muse` (2026-12-04)

| Arquivo no repo | Commit | Verificação |
|---|---|---|
| `komyst/auth/desktop_identity.py` | `9176bc7` | Lido de volta na `muse`: começa com o docstring do opt-in Linux |
| `tests/test_linux_desktop_identity.py` | `d033a02` | Enviado e confirmado no histórico da `muse` |
| `requirements-linux.txt` | `e24d2e6` | Enviado e confirmado no histórico da `muse` |
| `docs/LINUX.md` | `02e1285` | Enviado e confirmado no histórico da `muse` |
| `MANIFEST.md` | (este arquivo) | Manifesto da adaptação |

## Divergência com a `dev` (resolvida)

A branch `muse` incluía o commit de docs `33233c8`, mas a `dev` avançou com
mais 6 commits de documentação do trabalho paralelo (em 2026-12-04):

- `d751c88`, `2b81161`, `a660706`, `4a495cd`, `0d64373`, `df1c734`

Todos foram incorporados na `muse` pelo merge do PR #1 (`154469e`,
"Merge dev docs into muse"), sem sobrescrever o trabalho de documentação.
Arquivos de documentação pendentes que ainda estão só no espelho local
(`DOCUMENTATION_POLICY.md` etc.) continuam fora da `dev` e da `muse` —
dependem de aprovação do Henrique.

## Limites conhecidos desta adaptação (histórico)

1. **Clone por git impossível nesta VM:** HTTPS pede usuário/senha
   (`terminal prompts disabled`), `gh` não está logado, SSH é resetado pelo
   proxy (`Connection reset by 198.19.0.1 port 3128`).
2. **Cópia local parcial na primeira passada:** a árvore foi buscada pela API
   do GitHub (`get_file_contents`); com 8 workers em paralelo o MCP respondeu
   `HTTP 429: too many requests`. O script de busca foi encerrado. Por regra,
   429 é parada total para o provedor GitHub naquela tentativa. Nesta retomada
   (2026-12-04) os pedidos foram feitos um por vez, com pausa, e não houve
   429 — os arquivos acima foram enviados e o merge do PR #1 foi feito.
3. Com a árvore parcial (32 de 932 arquivos), não deu para rodar a suite
   completa nem `start_tradutor.py` (faltam `komyst/commands`,
   `komyst/runtime`, `komyst/ui`, `komyst/config`, `komyst/ocr`,
   `komyst/translation`, `test_support/` e `tests/`).

## Como enviar depois (quando o limite de taxa liberar)

```text
/opt/hatch/bin/github call-tool --name push_files --arguments-json '{
  "owner": "HenriquePvAr", "repo": "Komyst-core", "branch": "muse",
  "message": "linux(muse): identidade por arquivo (opt-in), requirements Linux e guia",
  "files": [
    {"path": "komyst/auth/desktop_identity.py", "content": "<conteúdo de komyst/auth/desktop_identity.py>"},
    {"path": "tests/test_linux_desktop_identity.py", "content": "<conteúdo de tests/test_linux_desktop_identity.py>"},
    {"path": "requirements-linux.txt", "content": "<conteúdo de requirements-linux.txt>"},
    {"path": "docs/LINUX.md", "content": "<conteúdo de docs/LINUX.md>"}
  ]
}'
```

Antes disso, incorporar os 3 commits da `dev` listados acima e ler de volta
cada arquivo enviado para confirmar.

## Medições desta passada (Ubuntu 24.04, Python 3.12.3, 4 CPUs, ~8 GB RAM, sem GPU)

- venv + núcleo leve (`cryptography`, `pytest`, `numpy`, `Pillow`,
  `python-dotenv`, `requests`, `psutil`, `PyJWT`): ~34 s
- `opencv-python==5.0.0.93`: ~14 s; `import cv2` OK (5.0.0), `libGL.so.1` presente
- `py_compile` nos 32 arquivos baixados: OK
- `komyst.auth` (5 módulos) importa limpo no Linux
- Reproduzido: `InstallIdentity.ensure()` no Linux original →
  `RuntimeError: dpapi_unavailable`
- Adaptado: com `KOMYST_LINUX_IDENTITY_BACKEND=file` → `device_id` estável
  entre recargas, envelope `YSID2`, arquivo `0600`, assinatura verifica
- 4 testes novos: passed em 0,04 s (rodados com `--noconftest` porque o
  `conftest.py` do repo exige `test_support/`, que não estava na cópia parcial)

## O que ainda falta

- Conta de teste: **não usada nesta passada** (não havia app rodando para
  logar). Será preciso para: login Supabase em `127.0.0.1:8080`, checagem da
  licença Beta, e tradução autenticada num capítulo de teste. Uso só
  transitório no login; nunca em arquivo, log, código, commit ou relatório.
- Completar a cópia local (árvore inteira) com pedidos espaçados à API, fora
  do pico de taxa, ou por um clone com credencial adequada.
- Rodar `pytest` completo, subir `start_tradutor.py` e abrir a UI no navegador.
- Validar OCR (RapidOCR/ONNX) em CPU e medir tempo por página.
- Testar o instalador `.exe` 0.0.2: só num Windows real (não roda aqui).
