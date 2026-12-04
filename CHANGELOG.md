# Changelog

All notable changes to Komyst are recorded here. Dates are ISO-8601.
This file records source-level changes; it is not a release/tag log.

## [Unreleased] — dev — 2026-12-04 (base `d6f570b3`)

> Versão: o build atual do código em `dev` é o `0.0.2` (`komyst/runtime/version.py`).
> A `v0.9.1-beta.18` continua sendo a única versão validada por um beta tester.

### Added — 2026-10-25 – 2026-11-27 (dev)

- OCR multilíngue: perfis RapidOCR por idioma, leitura vertical de CJK, espanhol com
  PP-OCRv6 tiny (acentos e marcas invertidas), gates de fidelidade multilíngue e contexto
  de cena DeepL com retry de reserva (2026-11-01 – 2026-11-18).
- Glossário de nomes definido pelo usuário (GLOSSARY-01); o contexto registra nomes
  confirmados com pontuação (2026-11-02, 2026-11-27).
- Perfis de hardware (leve/equilibrado/qualidade) como defaults de ambiente, reportados no
  relatório de tempo e no log do job; guarda de memória antes de LaMa e FLUX; monitor de
  recursos ligado por padrão (2026-11-11 – 2026-11-13).
- Entrega enxuta por modo, com `KEEP_WORK_FILES` e `traducao.txt`; arquivos de saída
  documentados por modo (2026-11-13).
- Segunda chance generativa de inpainting (FLUX.2 klein via sd.cpp) para SFX grandes sobre
  a arte; rota direta para LaMa em máscaras grandes de SFX sobre arte (2026-11-06 – 2026-11-07).
- Quebra de linha semântica em pt-BR, sem palavras funcionais órfãs (2026-11-06).

### Fixed — 2026-10-25 – 2026-11-27 (dev)

- Fidelidade de tipografia: tamanho do letreiro a partir da altura real da letra, o letreiro
  de origem define o espaço da tradução, cor da tinta a partir do preenchimento, tinta escura
  fina e ideogramas de censura normalizados (2026-11-14, 2026-11-22).
- Agrupamento e validação: uma linha impressa continua sendo uma região; palavra acentuada não
  é resíduo de inglês; cartões de comentário mantêm o estilo de diálogo; reparo de cirílico
  (2026-11-22).
- OCR: limpeza de contorno de balão, limites de tinta justos, agrupamento CJK vertical de
  várias colunas, heurísticas de reparo com escopo por idioma e exigência de evidência direta
  para fronteiras de palavras (2026-11-18, 2026-11-27).
- Clean/render: reuso de máscara e de OCR residual por grupo, tom da tinta cinza preservado,
  halo escuro, divisão de balão em "8", caches de fonte/ROI (2026-11-22).
- Build/empacotamento: o build recusa um ambiente que geraria um pacote incompleto (pywebview
  ausente, variantes conflitantes de OpenCV, versão fixada divergente); identidade de build
  0.0.1 e depois 0.0.2, deliberadamente abaixo da validada 0.9.1-beta.18 (2026-11-23).
- Cache de OCR: a chave do cache não precisa mais de um `.py` em disco — builds empacotados
  morriam com `FileNotFoundError` em `ocr_engine.py` (2026-11-23).
- Desempenho: preflight paralelo, workers de página automáticos, RapidOCR e LaMa em DirectML
  com um único lock de GPU, PDF em streaming, limites de ROI (2026-10-25 – 2026-11-18).
- Segurança/LGPD: hashes CSP, escaping, hardening de migrações Supabase, proteção DPAPI para
  tokens do Drive, consentimento no cadastro, exportação e exclusão de dados (2026-11-14,
  2026-11-22).
- Pipeline: jobs do worker terminam em vez de falhar; capítulos não falham mais por desenho;
  roteamento de diálogo de mangá, gênero de nomes e palavras censuradas preservadas
  (2026-10-26 – 2026-11-16).
- Validação de qualidade do Murim 201 registrada (2026-11-27).

### Changed — 2026-10-25 – 2026-11-27 (dev)

- Layout do repositório: scripts sob `tools/`, fixtures sob `tests/fixtures`, relatórios sob
  `docs/`, experimentos sob `research/`; `CONTRIBUTING.md` sob `.github` (2026-11-14).
- Renomeação: identificadores internos Yomu/Tradutor IA → Komyst; pacote `yomu` → `komyst`
  (2026-11-12 – 2026-11-13).
- UI: tema de login Lua Rubra, ações de privacidade com o tamanho do rótulo, pastas de saída
  abertas em janela visível do Explorer (2026-10-27, 2026-11-05, 2026-11-22).

### Docs — 2026-10-25 – 2026-11-27 (dev)

- Documentação atualizada para a renomeação, benchmarks de hardware (7 fontes), diagramas
  Mermaid, regras de fidelidade de tipografia, estado de segurança e o handoff de OCR
  multilíngue de 2026-11-17; diários de sessão removidos de `docs/reports` (2026-11-11 –
  2026-11-18).

### Notes

- A correção de FLUX da branch `fix/qualidade-jobs-20261128` (`c75202e1`, 2026-11-29) ainda
  não está na `dev`; ver [Known issues](docs/KNOWN_ISSUES.md).
- Relatórios de sessão do board (`chore(board)`) são rotina e não estão listados aqui.

### 2026-10-24 — base `5f482ce1` (main)

#### Changed — clean, render & SFX
- Sound effects are **not** translated by default (`TRANSLATE_SFX=False` in
  `komyst/config/settings.py`); setting `TRANSLATE_SFX=True` — or the **Traduzir SFX** option
  in the UI — enables translation using a pt-BR onomatopoeia glossary
  (`assets/lexicon/sfx_en_pt.json`); unknown sounds keep their original lettering.
- New render flags (default `True`, code-only in `komyst/config/settings.py`):
  `RENDER_FIT_BALLOON_SHAPE` (wrap to the balloon shape) and `RENDER_MATCH_SOURCE_SLANT`
  (match measured source slant).
- Evidence-based cleanup/reconstruction gates; `tests/test_cleanup_fixed_mask_reconstruction_red.py`
  now passes and is a regular contract.

#### Changed — repository
- Requirement profiles moved to `requirements/` (`requirements.txt` stays at the root;
  `requirements/requirements-beta.txt` includes it via `-r ../requirements.txt`).
- Root pointer stubs `PRODUCTION_SECRETS_REQUIRED.md` and `SEMANTIC_CLASSIFICATION_AUDIT.md`
  removed; canonical copies live in `docs/operations/` and `docs/architecture/`.

#### Notes
- Enabled translation jobs always go through the authenticated `komyst_backend` provider; the
  CLI never calls DeepL directly (`--translation-provider` is metadata/guard).
- Hermetic suite: ~6160 passed, 0 failed (`python -m pytest -q`).

## 0.9.1 quality-freeze consolidation — 2026-09-25 (source-level, untagged)

Consolidation of the Beta 0.9.1 quality-freeze work. No pinned image/CV dependency changed;
the production behavior contract of the freeze is preserved.

### Fixed — pipeline & source
- Comix dynamic materialization: bounded resolver retry (3 passes, per-page budget 25s) for
  the intermittently-flaky canonical materialization; full 105/105 download proven.
- Partial page scope: the download gate is graded against the **selected** pages, not the
  whole canonical chapter, so any `1 ≤ N ≤ total` completes (proven physically at N=5).
- Runtime root resolution: a job's trusted state (auth envelope, queue DB, diagnostics)
  follows the explicit `KOMYST_RUNTIME_ROOT` / DB parent and is never relocated by
  `output_dir`; fixes `auth_context_missing_or_corrupt` in the translation runner.

### Fixed — output contract
- `output_format` now propagates end to end (UI → config → `command_json` → post-analysis
  rebuild → runner argv → manifest → history) for PDF/PNG/PSD; a fail-closed invariant
  (`assert_command_output_format`) rejects any config/command divergence before processing.
- PSD export: one two-layer PSD per page (`Original` base, `Translated` top); PNG export:
  final reconstructed pages. Neither is overridden by the internal canonical PDF.

### Fixed — UI & history
- Start button re-enables after a pre-job start failure without a reload; active-job
  concurrency block preserved.
- History and result cards are format-aware ("Tradução/Download · PDF|PNG|PSD"), derived
  from the canonical `output_format`, never from `pdf_path`; the internal PDF is no longer
  offered as a user artifact for PNG/PSD jobs.
- Processing modes reduced to Quality and Download-only ("Rápido" hidden); primary button
  label follows the mode.

### Fixed — profile media & OAuth
- Profile-media upstream failures use a bounded exponential backoff (30s → 60s → 120s cap)
  that clears immediately on success; the optional remote-profile enrichment logs a
  sanitized breadcrumb on failure while staying fail-open.

### Packaging
- Canonical Komyst ICO applied to the EXE, installer, shortcuts and the uninstall entry.

### Tests
- Added hermetic regression coverage: output-format propagation, partial-scope download
  gate, PSD/PNG exporters, runtime-root resolution, secure auth-context runtime, profile
  backoff, format-aware history labels, start-retry, Comix resolver retry, and more.
