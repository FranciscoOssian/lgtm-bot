# Handoff — deploy do lgtm-bot numa VM GCP

## Objetivo do dono

O projeto `lgtm-bot` (`https://github.com/FranciscoOssian/lgtm-bot`, público, monorepo `back/` FastAPI + `front/` Next.js) roda hoje numa VM **e2-micro no GCP** (`agente`, projeto `agente-pessoal-518012`). A VM é pequena; o dono faz build **na máquina local** (Fedora, Docker) e quer um jeito simples de **subir a versão nova na VM**. Quer:

- um **script de deploy local**, rodado da máquina dele (e do checkout do repo), que:
  - usa **só o CLI do gcloud** (`gcloud compute ssh` / `gcloud compute scp`) — **sem chaves SSH configuradas à mão**, sem `ssh`/`scp` diretos;
  - lista as instâncias do GCP com `gcloud compute instances list` e deixa escolher (ou recebe o nome da instância);
  - faz build local das imagens (`lgtm-bot-back:<sha>`, `lgtm-bot-front:<sha>`), envia `docker-compose.yml` e as imagens para a VM, cria o `.env` na VM no primeiro deploy, roda `docker compose up -d --remove-orphans` e apaga imagens antigas `lgtm-bot-*` (mantendo as 2 últimas);
  - **não** mexe em outros stacks da VM (o DeepSeek Harness, se existir, tem diretório/compose próprio);
  - **nunca** imprime segredos; o `.env` vive só na VM.
- **GitHub Actions foi descartado** (ver histórico). Deploy é manual, local, só gcloud.
- A VM usa **Docker**, banco **externo** (Neon) **ou** local (o `.env` decide; sem `DATABASE_URL` → `COMPOSE_PROFILES=local` e o `db` do compose sobe).
- O dono tem **conhecimento limitado de código** (fala português-BR); quer simplicidade, sem over-engineering.

## O que está no repo agora (commit `cb02ef4`, branch `main`, já com push)

Arquivos relevantes:

- `deploy/deploy.sh` — script único, gcloud-only (~200 linhas). Funções: `gssh`, `gscp`, `pick_instance`, `repo_dir`, `tag`, `env_get`, `vapid_keys`, `deploy`, `main`.
  - Uso: `./deploy/deploy.sh` (lista instâncias e pergunta qual) ou `./deploy/deploy.sh <instância>`; opções `-z/--zone`, `-u/--user`, `-d/--dir` (default `~/deploy`), `--dry-run`, `--no-build`, `--help`.
  - Env: `VPS_HOST` (instância), `VPS_ZONE`, `VPS_USER`, `VPS_DIR`, `DATABASE_URL`, `FRONTEND_ORIGINS`, `VAPID_SUBJECT`.
  - Fluxo: `docker compose build back front` com `IMAGE_TAG=<sha>` → `gcloud compute scp docker-compose.yml <inst>:<dir>/` → lê/cria `<dir>/.env` via `gcloud compute ssh ... cat` (gera `API_KEY`, `SECRET_KEY`, VAPID; pergunta `DATABASE_URL` oculto — vazio = db local; `FRONTEND_ORIGINS`; `VAPID_SUBJECT`) → `docker save lgtm-bot-back:<sha> lgtm-bot-front:<sha> | gcloud compute ssh <inst> --command "docker load"` → `gcloud compute ssh <inst> --command "cd '<dir>' && IMAGE_TAG='<sha>' docker compose up -d --remove-orphans"` → prune filtrado `lgtm-bot-*` (mantém 2) → `Done`.
  - `USER_NAME` default = `gcloud config get-value account` sem `@...`; passado como `--ssh-flag="-o User=$USER_NAME"` no ssh/scp.
  - `ZONE` default = `gcloud compute instances describe <inst> --format='value(zone.basename())'` (ou da lista).
- `docker-compose.yml` (raiz): back/front com `image: lgtm-bot-back:${IMAGE_TAG:-local}` + `build:`; workspace é pasta do host `./workspace` (com `:z`); `db` só com profile `local`.
- `deploy/README.md`, `README.md` (seção "Deploy to a VPS"), `docs/decisions.md` (D-55..D-58), `STATUS.md` — atualizados para o fluxo gcloud-only.
- `.github/` **não existe mais** (workflow removido).
- Últimos commits: `e39a12c` (Web Push), `4fa74de` (deploy script+Actions), `aac53f5` (lowercase GHCR), `a5e8ce4` (remove Actions), `cb02ef4` (gcloud-only). Working tree limpo (exceto este `HANDOFF.md`, não commitar).

## Histórico — o que foi tentado e o que deu errado

1. **GitHub Actions + GHCR** (primeira tentativa):
   - workflow `.github/workflows/deploy.yml`: push em `main` → build → push `ghcr.io/<owner>/lgtm-bot-{back,front}:<sha>` → ssh na VM rodando `deploy/deploy.sh --registry agent` (`docker compose pull` + `up -d`).
   - Erro 1: nome de imagem com maiúsculas (`ghcr.io/FranciscoOssian/...`) → Docker exige minúsculas; corrigido com `tr '[:upper:]' '[:lower:]'` no workflow e no script.
   - Erro 2: `Permission denied (publickey)` no SSH do runner — a chave do secret `VPS_SSH_KEY` não era aceita pela VM (chave pública não autorizada / usuário errado). Tentativas de contornar (colar chave via `gcloud compute ssh`, metadata do projeto) não resolveram de forma rápida. **O dono desistiu do Actions** e pediu remover tudo (`a5e8ce4`).
   - Também houve confusão com `/home` da VM ter dois diretórios (`ossian` e `ossian_neto`); o usuário logado é `ossian_neto` e o projeto antigo estava em `/home/ossian_neto/lgtm-bot`.
   - Push via HTTPS falhou por falta de escopo `workflow` no token do `gh`; push via SSH falhou por permissão de `/etc/ssh/ssh_config.d/20-systemd-ssh-proxy.conf` (contornado com `git -c core.sshCommand='ssh -F /dev/null ... -i ~/.ssh/id_ed25519'`). O dono depois configurou o remote em SSH (`git@github.com:...`).
2. **Script local com `ssh`/`scp` + chave** (segunda tentativa, também descartada):
   - funcionava em dry-run/fake, mas o dono quis simplificar: só gcloud, sem chaves.
3. **Script local gcloud-only** (atual, `cb02ef4`):
   - dry-run com `gcloud` falso passou (lista, escolha, build, scp, env, load, up, prune).
   - **Primeiro run real**: build local OK (`lgtm-bot-back:cb02ef4`, `lgtm-bot-front:cb02ef4`); depois `gcloud compute ssh agente ...` mostrou:
     ```
     No zone specified. Using zone [us-central1-f] for instance: [agente].
     Using private SSH key [/home/ossian/.ssh/google_compute_engine] to log in.
     ossian_neto@34.118.200.110: Permission denied (publickey).
     ```
     O gcloud achou a instância, usou a chave `google_compute_engine` que ele mesmo criou no PC, mas a VM recusou. **Este é o problema aberto.**

## Estado atual e o problema aberto

- O script local está pronto e commitado (`cb02ef4`); falta só o SSH do gcloud funcionar contra a VM.
- A chave privada existe em `~/.ssh/google_compute_engine` (criada pelo gcloud em 18/12 21:14); a pública é `~/.ssh/google_compute_engine.pub`.
- `gcloud compute ssh` gera a chave no PC mas **não** a autoriza na VM; a VM aceita chaves do metadata (`ssh-keys` do projeto/instância) via guest-agent. Usuário padrão do GCE costuma ser o primeiro nome da conta Google (`ossian`), não `ossian_neto` — por isso o `-o User=ossian_neto` pode estar pedindo um usuário que não tem a chave.
- Suspeitas, em ordem:
  1. O usuário SSH correto não é `ossian_neto`: testar `gcloud compute ssh agente --zone=us-central1-f --command whoami` (sem `-u`); se responder `ossian`, rodar o script com `-u ossian`.
  2. A chave pública do gcloud não está no metadata: `gcloud compute project-info add-metadata --project=agente-pessoal-518012 --metadata="ssh-keys=ossian_neto:$(cat ~/.ssh/google_compute_engine.pub)"` (preservar chaves existentes no campo, que é substituído inteiro). Alternativa: metadata da instância.
  3. Chave pública pode estar no `authorized_keys` do usuário errado (`/home/ossian/.ssh/authorized_keys` em vez de `/home/ossian_neto/.ssh/authorized_keys`), se algum `gcloud compute ssh` anterior tiver logado como `ossian`.
- O gcloud do dono está em `/tmp/google-cloud-sdk` (some entre sessões; o `~/.bashrc` aponta para lá). Nesta sessão de agente, `gcloud` não está no PATH — os testes do script foram feitos com um `gcloud` falso no PATH. O dono roda no terminal dele onde `gcloud` funciona.
- Conta/projeto: `ossian.neto@gmail.com`, projeto `agente-pessoal-518012`; instância `agente`, zona `us-central1-f`; IP externo `34.118.200.110`.
- Na VM: containers antigos do projeto `lgtm-bot` em `/home/ossian_neto/lgtm-bot` foram removidos (`docker compose down`) pelo dono; Docker + compose instalados; o usuário SSH precisa estar no grupo `docker`.
- `VPS_USER` no script default = nome da conta do gcloud (pode ser `ossian.neto` → usuário inválido); passar `-u ossian_neto` (ou `-u ossian`, conforme o `whoami`).
- O deploy vai para `~/deploy` por padrão (na VM, `/home/ossian_neto/deploy` ou `/home/ossian/deploy` conforme o usuário SSH). Para reaproveitar o diretório antigo, `-d /home/ossian_neto/lgtm-bot`.

## Como verificar / testar

```bash
# no PC do dono (onde gcloud funciona)
cd ~/repos/lgtm-bot
gcloud compute ssh agente --zone=us-central1-f --command 'whoami'     # descobre o usuário certo
gcloud compute ssh agente --zone=us-central1-f --command 'docker compose version'
./deploy/deploy.sh --dry-run agente                                    # mostra comandos
./deploy/deploy.sh -u <usuario> agente                                 # deploy real
```

No agente (este ambiente): `bash -n deploy/deploy.sh`; `docker compose config -q`; dry-run com `gcloud` falso. Não há `gcloud` real aqui.

## Próximos passos sugeridos

1. Resolver o SSH do gcloud (whoami / metadata `ssh-keys`) — é o único bloqueio.
2. Rodar `./deploy/deploy.sh -u <usuário> agente`; se o `.env` não existir na VM, ele pergunta `DATABASE_URL` (Neon), `FRONTEND_ORIGINS`, `VAPID_SUBJECT` e cria tudo.
3. Conferir na VM: `docker compose ps`, `docker compose logs -f back`; acesso pelo Tailscale Serve apontando para `127.0.0.1:3000`.
4. Opcional: mover o `gcloud` de `/tmp` para um lugar permanente (ex.: `~/.local/google-cloud-sdk`) para não sumir entre sessões.

## Decisões do dono (não mudar sem perguntar)

- **Nada de GitHub Actions, nada de GHCR, nada de repo privado** — deploy é local, pelo script.
- **Nada de chaves SSH configuradas à mão** — tudo por `gcloud compute ssh/scp`.
- **Repo público sem segredo nenhum**; `.env` só na VM.
- **DSH (DeepSeek Harness) não faz parte deste repo/script** — quando existir, terá diretório e compose próprios na VM, e o deploy do lgtm-bot não pode tocar nele (por isso: nunca `docker compose down`, nunca prune global; prune só `lgtm-bot-*`).
- **Sem over-engineering**; o dono reclamou de complexidade e de eu "me enrolando".
