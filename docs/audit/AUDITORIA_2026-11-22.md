# Auditoria Komyst — segurança, LGPD e pipeline (2026-11-22)

Base auditada: `dev @ 8980181`. Só leitura: nada foi alterado no código, no banco ou no Supabase.
A parte de LGPD é análise técnica de lacunas, **não é parecer jurídico**.

Legenda: **CONFIRMADO** = caminho lido no código · **SUSPEITO** = precisa de verificação.

---

## 1. Resumo

| Área | Situação |
|---|---|
| Segurança | Nenhuma falha crítica ou alta. 3 médias, 6 baixas. Base defensiva boa. |
| LGPD | **4 lacunas altas**: sem política/aceite, sem exclusão/exportação de conta, dados que sobram após exclusão, transferência internacional não informada. |
| Pipeline | 59 % do tempo de limpeza vai para 25 grupos (de 224) que entram em cascata de tentativas. 15 melhorias priorizadas. |

---

## 2. LGPD — o que falta, por quê e como resolver

### ALTA

**L1. Sem política de privacidade, termos e aceite no cadastro** (Arts. 7, 8, 9) — CONFIRMADO
- O quê: não existe política nem termo no app ou no repositório; o cadastro não tem caixa de aceite nem registro de consentimento. `docs/PRIVACY_AND_DATA.md` diz que retenção e consentimento estão em `PENDING POLICY DECISION`.
- Por quê: sem base legal demonstrável e sem a informação obrigatória ao titular. O app envia o texto das páginas ao DeepL e não informa isso.
- Como resolver:
  1. Escrever a política: quem é o controlador, finalidades, base legal de cada uma, com quem compartilha (Supabase, DeepL, Resend, GitHub, páginas de anúncio) e os países.
  2. Mostrar no cadastro com aceite obrigatório.
  3. Criar a tabela `user_consents(user_id, documento, versão, aceito_em)` gravada por RPC.

**L2. Sem exclusão de conta nem exportação de dados** (Art. 18, II, V, VI) — CONFIRMADO
- O quê: não há botão nem função de "excluir minha conta" ou "baixar meus dados". Só existe uma migration que prepara as chaves para exclusão feita por admin.
- Por quê: o titular não consegue exercer os direitos dentro do produto.
- Como resolver: Edge Function `account-delete` (exclusão verificada no Supabase Auth) e `data-export` (JSON com perfil, carteira, histórico); botões em Configurações; e-mail de contato de privacidade.

**L3. A exclusão deixa dado pessoal para trás** (Arts. 16, 18 VI) — CONFIRMADO
- O quê: `translation_requests` e `admin_audit_log` usam `ON DELETE SET NULL` (`prepare_safe_user_deletion_v2.sql:5-14`): as linhas ficam. O texto traduzido (`translation_requests.result`) e a mensagem do formulário de contato permanecem; perfis da comunidade só recebem `deleted_at`.
- Como resolver: apagar/anular `result`, `message` e `url` na exclusão; apagar o perfil de verdade; documentar o que fica por obrigação legal e por quanto tempo.

**L4. Transferência internacional não informada** (Art. 33) — CONFIRMADO
- O quê: texto vai ao DeepL (Alemanha), e-mail vai ao Resend, dados ficam no Supabase (região não consta no repositório), checagem de atualização vai ao GitHub.
- Como resolver: listar cada destinatário e país na política; registrar a base do Art. 33 (cláusulas contratuais ou consentimento); guardar os contratos de tratamento (DPA) de cada fornecedor. Conferir o plano do DeepL: o gratuito pode usar o texto enviado.

### MÉDIA

| # | Problema | Artigo | Como resolver |
|---|---|---|---|
| L5 | Anúncios carregam sem tela de consentimento (o padrão no servidor já é desligado, o que é bom) | 8, 9 | Aviso + opt-in antes do primeiro anúncio, gravado na tabela de consentimentos; verificar o que as páginas de anúncio gravam (cookies) |
| L6 | Sem política de retenção nem limpeza automática (resultados de tradução, contatos, logs de auditoria, eventos de anúncio ficam para sempre) | 15, 16 | Definir prazos (ex.: resultado de tradução 30–90 dias) e criar função agendada de limpeza |
| L7 | Sem controle de idade (público de quadrinhos, há perfil público e comunidade) | 14 | Declaração de idade mínima no cadastro; definir regra para 12–17 anos (consentimento dos pais ou análise de melhor interesse) |
| L8 | Sem encarregado (DPO), plano de incidente e registro de operações | 37, 41, 48 | Nomear encarregado e publicar o contato; roteiro de comunicação à ANPD; registro de tratamento (o mapa abaixo é o começo) |

### BAIXA
- **L9.** Qualquer usuário logado lê todos os perfis, inclusive a bio (`social_rls.sql:29-31`) → opção de visibilidade.
- **L10.** Perfil do navegador interno persiste em disco (SUSPEITO: tokens em localStorage) → limpar no logout e botão "apagar dados locais".
- **L11.** Log de auditoria de admin sem prazo de retenção.

### Mapa de dados (resumo)

| Dado | Onde fica | Vai para |
|---|---|---|
| E-mail e senha | Supabase Auth | Supabase |
| Nome de usuário, bio | `profiles` (legível por qualquer logado) | Supabase |
| Identidade do dispositivo | chave local protegida (DPAPI) + `license_devices` | Supabase |
| Texto das páginas e tradução | `translation_requests.result` (sem prazo) | DeepL |
| Carteira e transações | tabelas `yk_*` | Supabase |
| Formulário de contato | `contact_requests` | Resend (com o e-mail) |
| Anúncios | preferência do usuário | páginas próprias de anúncio |
| Pagamento | **não processa ainda** (stub) | — |
| IP | não coletado pelo app | logs do Supabase/GitHub (fora do repositório) |

### Já está bom
- Identidade do dispositivo é hash de chave pública, não número de série de hardware.
- Logs removem e-mail, token e cookie.
- RLS ligado nas tabelas; anon revogado.
- Sem rastreadores de terceiros (sem analytics).
- Ações de admin são auditadas.

### Não dá para verificar pelo repositório
Região e contrato do Supabase; se existe política publicada no site; o que as páginas de anúncio gravam; plano do DeepL; estado real do schema em produção.

---

## 3. Segurança — achados

### MÉDIA

**S1. `pickle.loads` no resultado do processo que navega em sites** — SUSPEITO
- Onde: `komyst/download/readers/scrapling_reader_resolver.py:2795`.
- Por quê: o processo filho abre sites não confiáveis e grava `result.pkl`; o hash que o valida é gravado pelo mesmo filho. Se uma página comprometer o filho, ganha execução no worker.
- Como resolver: trocar por JSON, ou `Unpickler` com lista de classes permitidas.

**S2. Dependências sem versão travada nem hash** — CONFIRMADO
- Onde: `requirements.txt` (30 de 37 linhas sem `==`).
- Por quê: uma versão comprometida ou trocada de um pacote entra no instalador.
- Como resolver: `pip-compile --generate-hashes` e instalar com `--require-hashes` no build.

**S3. Download de modelo de OCR sem verificação** — CONFIRMADO
- Onde: `komyst/ocr/ocr_models.py` (15 entradas com `"sha256": ""`).
- Por quê: hash vazio desliga a checagem; espelho comprometido serviria um modelo malicioso. Exposição limitada (só com `FORCE_MODEL_DOWNLOAD=1`).
- Como resolver: preencher os SHA-256 reais e tratar hash vazio como erro.

### BAIXA

| # | Problema | Onde | Como resolver |
|---|---|---|---|
| S4 | Checagem de zip-slip por prefixo de texto (`dest` casa com `dest-evil`) | `update_manifest.py:532` | `target.resolve().is_relative_to(resolved_root)` |
| S5 | Pesos do LaMa carregados sem hash fixo (SUSPEITO) | `lama_onnx.py:138` | Verificar contra hash fixo antes de carregar |
| S6 | Anti-downgrade do atualizador não confirmado (SUSPEITO) | `update_manifest.py:449` | Guardar a maior versão aceita e recusar manifest assinado mais antigo |
| S7 | Tabelas de configuração legíveis por anônimo (intencional) | migration `20261113103000` | Confirmar que nada sensível está nelas e que a migration foi aplicada em produção |
| S8 | Uma função `SECURITY DEFINER` possivelmente sem `search_path` | migration `20260811130000` | Achar e adicionar `set search_path = ''` |
| S9 | `update-manifest` com CORS `*` | `update-manifest/index.ts` | Aceitável (dado público e assinado) |

### Verificado e OK
Sem segredos no repositório nem no histórico · servidor local só em 127.0.0.1, com proteção de Host/Origin e CSRF · arquivos servidos por id, sem path traversal · JWT verificado nas Edge Functions · webhooks de cobrança e admin fechados (stubs) · CORS fixo no app · idempotência na tradução · tokens locais com DPAPI · atualizador com Ed25519 + SHA-256 + HTTPS · downloader com bloqueio de IP interno e limite de 50 MP · nenhum `shell=True`.

### Não verificado
Onde ficam os tokens de sessão do navegador interno; corpo das funções SQL (matemática da carteira, dono do dispositivo); cookies do Cloudflare; assinatura do instalador; `npm audit` do `apps/auth-service`.

---

## 4. Pipeline — OCR, limpeza, reconstrução, gargalos

Medido no capítulo russo (57 páginas, 501 s; limpeza 390 s). Tempos por grupo são estimados (±30 %): não existe cronômetro por grupo.

**Para onde vai o tempo de limpeza**
- 199 de 224 grupos limpam na primeira tentativa (~0,45 s cada).
- **25 grupos** entram em cascata (até 7 tentativas): ~230 s, **59 % da limpeza**.
- ~65 s vão para grupos que nunca resolvem.
- Páginas 1 e 2 gastam ~20 s a mais só carregando modelos.

### Prioridades

| # | Área | Problema | Correção | Ganho | Esforço |
|---|---|---|---|---|---|
| P1 | Tempo | LaMa e OCR de verificação carregam só quando o primeiro grupo precisa | Pré-carregar em segundo plano durante OCR/tradução (65 s de GPU ociosa) | 25–40 s | P |
| P2 | Tempo | Os 2 workers constroem o mesmo motor de OCR ao mesmo tempo (`ocr_balloon.py:10652`) | Trava por chave, construir uma vez | parte do P1 + 0,7 GB de VRAM | P |
| P3 | Tempo | A cascata ignora o motivo da 1ª falha; `conservative` repete o motivo em 11/11 casos e nunca vence | Pular estratégia com taxa de resgate medida = 0 para aquele motivo | 17–20 s | M |
| P4 | Tempo | Classificação de fundo recalculada a cada estratégia | Calcular uma vez por grupo | pequeno | P |
| P5 | Qualidade | Limpeza aceita como "segura" com 89–97 % de cobertura (7 grupos): pode sobrar texto sem aviso | Uma regra única de cobertura; abaixo dela vai para revisão | elimina resíduo silencioso | P |
| P6 | Qualidade | Efeitos sonoros só são limpos em inglês | Decidir remoção por geometria/OCR, sem depender do léxico inglês | SFX limpos em qualquer idioma | M |
| P7 | Qualidade | Letra fundida com arte: o detector de borda reprova todas as estratégias iguais | Trocar a família de máscara quando disparar | menos texto original na página | G |
| P8 | Tipografia | Peso sempre "negrito" (211 de 211), mesmo com medição "médio" | Derivar o peso da medição do traço | corrige o negrito do `**aka00` | M |
| P9 | Tipografia | Fonte do papel vence a fonte medida (0,956 perde para 0,536) | Melhor candidato acima de um piso de confiança vence | fonte mais fiel | P |
| P10 | Tradução | Falsos alarmes em texto misto legítimo (manchetes em inglês, título de música, verbo "come") | Token que existe na origem não é resíduo; conferir homógrafos no léxico de destino | menos revisão manual | M |
| P11 | OCR | Cirílico lido como latino em algumas linhas | Reler a linha com o reconhecedor do idioma esperado | menos falas perdidas | M |
| P12 | OCR | Linhas curtas descartadas sem checar se estão dentro de balão | Contar por página e escalar quando dentro de fala | medir primeiro | P |
| P13 | OCR | Idiomas sem perfil caem no modelo padrão sem aviso | Mostrar o fallback no relatório de qualidade | transparência | P |
| P14 | Saúde | Caches globais sem trava com 2 workers; chave por `id()` do motor | LRU com trava e chave estável | evita leitura trocada | P |
| P15 | Saúde | Arquivo de 26.869 linhas, limiares duplicados | Extrair validação da limpeza para um módulo com uma tabela de limiares | manutenção | G |

Esforço: P = pequeno, M = médio, G = grande.

**Não verificado:** tempos reais por grupo; os capítulos em inglês, coreano e japonês (só o russo foi analisado); quais testes prendem valores de uma página específica.

---

## 5. Ordem sugerida

1. **LGPD L1–L4** antes de abrir o beta para mais gente (política, aceite, exclusão/exportação, transferência).
2. **Segurança S2, S3, S4** (travar dependências, hashes dos modelos, zip-slip): rápidos.
3. **Pipeline P1, P2, P5, P14** (rápidos e seguros), depois P3, P8, P9, P6.
4. **S1** (pickle) e **L5–L8**.
