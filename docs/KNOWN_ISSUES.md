# Pendências conhecidas

Este registro reúne itens observados nas validações físicas recentes; não substitui os relatórios por job.

Versões para referência: a instalação limpa em Windows foi validada por um beta tester com a `v0.9.1-beta.18` (data não registrada). O build atual do código em desenvolvimento (`dev`) é o `0.0.2`, publicado como build de teste não validado em 2026-11-23. O status abaixo refere-se à `dev` em 2026-12-04 (base `d6f570b3`), salvo indicação contrária.

| Item | Evidência atual | Status na dev (2026-12-04) | Próximo passo |
| --- | --- | --- | --- |
| FLUX pode falhar por `device_memory` na página 23 | Intermitente mesmo quando a GPU está livre no início do job; observado em execução física | **Em aberto na dev.** A correção existe apenas na branch `fix/qualidade-jobs-20261128` (`c75202e1`, 2026-11-29: "a chapter no longer dies on a FLUX edit the GPU cannot hold"), ainda não integrada à `dev` | Integrar a branch `fix/qualidade-jobs-20261128` à `dev` e revalidar fisicamente; medir VRAM dedicada durante o job |
| Nome próprio “Seon-ho” pode sair como “Seen-ho” | Observado na validação física REF-B | **Em aberto.** Sem evidência de correção específica na `dev` até 2026-11-27 (há correções gerais de nomes em 2026-11-16 e 2026-11-27, mas nenhuma cita este caso) | Melhorar tratamento de nomes próprios na F3.2; revalidar com o REF-B |
| Varredura de resíduos tem custo próximo de 100 s por capítulo | Medido no REF-A com Paddle disponível | **Em aberto.** Sem evidência de correção na `dev` até 2026-11-27 | Avaliar varredura seletiva e estado `unavailable` na Fase 2 |
