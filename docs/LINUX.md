# Komyst no Linux — guia da branch `muse`

> Estado: adaptação em andamento, só na branch `muse`, a partir da `dev`.
> O comportamento Windows não muda: tudo aqui é condicional ou opcional.
> Não rode o instalador `.exe` no Linux — ele é só Windows.

## O que já funciona no Linux (verificado)

- Venv Python 3.12 no Ubuntu 24.04, com o núcleo de `requirements-linux.txt`
  (numpy, Pillow, `opencv-python==5.0.0.93`, `cryptography`, `psutil`, `PyJWT`).
  `cv2` importa — `libGL.so.1` já existe no sistema.
- `komyst.auth` importa limpo no Linux.
- Identidade do dispositivo no Linux, com opt-in: veja abaixo.

## Identidade no Linux (o desbloqueio principal)

No Windows a identidade do dispositivo usa DPAPI e falha fechado fora do
Windows (`dpapi_unavailable`). No Linux, com opt-in explícito, a chave Ed25519
fica em `$XDG_DATA_HOME/Komyst/device-identity.bin` (ou
`~/.local/share/Komyst`), com permissão `0600`, envelope `YSID2`:

```bash
export KOMYST_LINUX_IDENTITY_BACKEND=file
```

Sem essa variável, o Linux continua falhando fechado como antes. O backend de
arquivo é **mais fraco que o DPAPI** (a chave é protegida só por permissão de
arquivo) e serve para desenvolvimento e teste no Linux — não é uma promessa de
segurança de produção. No Windows nada muda: continua DPAPI (`YSID1`).

Teste incluído: `tests/test_linux_desktop_identity.py` (4 testes, herméticos).

## Para rodar (quando o restante do código estiver na branch)

```bash
git clone --branch muse https://github.com/HenriquePvAr/Komyst-core.git
cd Komyst-core
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements-linux.txt
cp .env.example .env   # preencha só SUPABASE_URL e SUPABASE_PUBLISHABLE_KEY
export KOMYST_LINUX_IDENTITY_BACKEND=file
export TRANSLATION_ENABLED=false   # primeiro teste sem tradução paga
python start_tradutor.py
```

Abra `http://127.0.0.1:8080` (não `localhost`: o CORS do backend só aceita
`127.0.0.1`). O login é feito no navegador, pela conta do usuário.

## O que ainda NÃO funciona / não foi testado no Linux

- **Clone por git nesta VM:** HTTPS pede usuário/senha, `gh` não está logado e
  SSH é bloqueado pelo proxy. A cópia local aqui foi feita pela API do GitHub.
- **Suite completa:** `pytest` precisa da árvore inteira (`tests/`, `komyst/`,
  `test_support/`). A cópia local desta passada ficou parcial (32 arquivos).
- **UI desktop (`pywebview`):** fora do `requirements-linux.txt`; no Linux a
  UI é o navegador.
- **GPU / DirectML / FLUX / LaMa:** sem GPU nesta máquina; o fallback é CPU e
  ainda não foi medido. `GPU_INFERENCE=off` nos testes.
- **OCR (RapidOCR/ONNX):** `requirements-rapidocr.txt` ainda não validado no
  Linux.
- **Tradução autenticada e licença Beta:** precisam da conta de teste (login
  Supabase + licença Beta) e de um capítulo de teste. A conta **não** vai em
  arquivo, log, código ou commit — só uso transitório no login.
- **Instalador `.exe` 0.0.2:** só Windows. No Linux dá para conferir SHA-256,
  manifest e notas da release, mas não instalar nem abrir o app.

## Arquivos desta adaptação (branch `muse`)

- `komyst/auth/desktop_identity.py` — backend Linux opt-in (`YSID2`, `0600`).
- `tests/test_linux_desktop_identity.py` — 4 testes herméticos.
- `requirements-linux.txt` — núcleo Linux (este guia).
- `docs/LINUX.md` — este arquivo.
