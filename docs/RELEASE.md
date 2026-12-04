# Release

O fluxo abaixo descreve os componentes de release. A versão Beta validada é `v0.9.1-beta.18`. A instalação limpa em Windows foi validada por um beta tester com a `v0.9.1-beta.18` (data não registrada).
Este documento não autoriza criar ou publicar outra versão.

**Versões — não confunda:** a `v0.9.1-beta.18` é a única versão validada por um beta tester.
O build atual do código em `dev` é o **`0.0.2`**, publicado em 2026-11-23 como release de teste
**não validada** em `HenriquePvAr/YomuSekai-Releases` (`Komyst-0.0.2-Setup-x64.exe`); ela substitui
a `v0.0.1` do mesmo dia, marcada como defeituosa. O manifesto do canal Beta
(`updates/beta/latest.json`) continua apontando para a `0.9.1-beta.18`, então a aba
**Atualizações** oferece a beta.18 — clicar nela substitui o build 0.0.2 pelo antigo.

- `PRODUCT_VERSION` e `BUILD_VERSION` são definidos em `komyst/runtime/version.py`; não mantenha
  uma cópia manual de versões neste documento. O `BUILD_VERSION` atual do código em `dev` é `0.0.2`.

Peças existentes no repositório (estado: código presente; build, assinatura e publicação são
gates externos não executados aqui):

| Etapa | Onde |
| --- | --- |
| Bundle PyInstaller | `packaging/komyst.spec` (validação: `packaging/komyst_validation.spec`) |
| Instalador Inno Setup | `packaging/Komyst.iss`, invocado por `tools/build_installer.py` com `/DProductVersion=<BUILD_VERSION>`; saída `Komyst-<versão>-Setup-x64.exe` |
| Manifest | `tools/release/build_update_manifest.py` monta o payload **não assinado**; `tools/scripts/sign_release.py sign` (chave Ed25519 privada externa, nunca no repositório) produz o manifest assinado; `tools/scripts/sign_release.py pubkey` imprime a chave pública para `TRUSTED_PUBLIC_KEYS` |
| Consumo no cliente | `komyst/runtime/update_manifest.py`, `update_transport.py`, `installer_update.py`, aba **Atualizações** — ver [Update e signing](UPDATE_AND_SIGNING.md) |

```mermaid
flowchart LR
    V["komyst/runtime/version.py<br/>BUILD_VERSION"] --> P["PyInstaller<br/>packaging/komyst.spec"]
    P --> I["Inno Setup<br/>tools/build_installer.py + Komyst.iss"]
    V --> I
    I --> S["Komyst-versão-Setup-x64.exe"]
    S --> M0["Payload não assinado<br/>tools/release/build_update_manifest.py"]
    M0 --> M["Assinatura Ed25519<br/>tools/scripts/sign_release.py sign"]
    M --> C["Canal beta<br/>DEFAULT_MANIFEST_URL"]
    C --> U["Cliente: aba Atualizações"]
```

A validação por beta tester não comprova assinatura Authenticode, publicação de manifesto
novo, nem o E2E completo do updater. Consulte [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md) para os
gates separados.

Para a primeira closed beta, o cliente usa a configuração pública do Supabase e a autoridade
de licença/ tradução configurada no backend. A chave `service_role` nunca pertence ao cliente.
Cloudflare permanece opcional nesta etapa; qualquer proteção de borda futura deve ser configurada
sem alterar o contrato do cliente.
