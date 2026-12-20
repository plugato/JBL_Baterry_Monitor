# Roteiro de Vídeo (Tutorial de Desenvolvimento) — JBL Quantum910 Monitor

Este roteiro foi montado a partir do código e da documentação do projeto, com foco em explicar **cada etapa da criação**: do problema → descoberta do padrão → protótipo → app final no tray → empacotamento (udev + systemd).

---

## 0) Abertura (0:00–0:30)

- **Gancho**: “O Linux não mostra a bateria real do JBL Quantum910… então eu fiz um monitor que coloca a % direto no tray.”
- **Demo rápida**: mostrar o ícone no tray mudando para “30%”, abrir menu “Atualizar agora”.
- **Promessa**: “Vou mostrar desde a descoberta do padrão HID até empacotar com udev + systemd no login.”

---

## 1) Problema + visão geral do projeto (0:30–2:00)

- **Problema**: headset tem bateria, mas o desktop não exibe de forma confiável.
- **Objetivo**: ler bateria **passivamente** do dispositivo e exibir no tray.
- **Arquivos-chave** (mostrar a árvore do projeto):
  - **`jbl_quantum910_tray.py`**: app principal (tray)
  - **`jbl_battery_simple.py`**: leitor CLI (prova de conceito)
  - **`tools/`**: scripts de captura/análise (principalmente `tools/jbl_battery_hidraw.py`)
  - **`setup_udev_rules.sh`** + **`check_permissions.sh`**: permissões
  - **`install.sh`** + **`systemd/jbl-quantum910-tray.service`**: iniciar no login
  - **`docs/`**: documentação do padrão e troubleshooting

---

## 2) Pré-requisitos e o “porquê” das permissões (2:00–4:30)

- **Explicar o que é `hidraw`**: acesso direto ao fluxo HID do kernel (`/dev/hidrawX`).
- **Mostrar o `check_permissions.sh`**:
  - detecta o dispositivo `0ecb:2088`
  - alerta sobre grupo `plugdev`
  - sugere instalação de libs Python
- **Instalar deps**
  - Python libs do projeto: `requirements.txt` (`pyusb`, `hidapi`)
  - Dependências do tray **via pacotes do sistema** (explicar por que não é pip): `python3-gi`, `gir...AppIndicator`
- **Permissão “do jeito certo”**: mostrar `setup_udev_rules.sh` criando `/etc/udev/rules.d/99-jbl-quantum910.rules`

**Fala sugerida**:
> “Sem udev, eu teria que rodar com `sudo`, o que é ruim pra um app de tray. Então eu resolvi isso com regra udev.”

---

## 3) Descoberta do padrão de bateria (4:30–9:00)

- **Objetivo do capítulo**: encontrar onde está a bateria no fluxo de dados.
- **Usar o script de análise**: `tools/jbl_battery_hidraw.py`
  - mostrar que ele detecta automaticamente o hidraw via `/sys/bus/hid/devices`
  - ele imprime pacotes em hex/dec e marca candidatos 0–100%
- **Momento “achado”** (use print/log real no vídeo):
  - padrão confirmado nos docs: **`[Report ID, Battery%]`**
  - exemplo: `08 1e => 30%`
- **Referenciar documentação**: `docs/PADRAO_BATERIA.md` e `docs/RESUMO_FINAL.md`
  - “atualiza a cada ~7–11s e ao apertar botões”

**Fala sugerida**:
> “O detalhe mais importante foi perceber que o **byte 0 é o Report ID** e o **byte 1 vira a porcentagem** quando o report é `0x08`.”

---

## 4) Prova de conceito simples (9:00–12:00)

- **Arquivo**: `jbl_battery_simple.py`
- **Mostrar a lógica mínima**:
  - encontra dispositivo por VID/PID (`0x0ecb:0x2088`)
  - tenta `detach` do kernel na interface 3 (best-effort)
  - `claim_interface(3)`
  - lê endpoint e filtra: `report_id == 0x08` e `0 <= battery <= 100`
- **Demonstração**:
  - “só imprime quando muda” (anti-spam)
  - barra visual e status

**Fala sugerida**:
> “Antes do tray, eu crio um ‘sensor’ confiável em CLI. Quando isso funciona, o resto é UI/empacotamento.”

---

## 5) Arquitetura do tray (12:00–18:00)

- **Arquivo**: `jbl_quantum910_tray.py`

### Ponto 1 — UI (Gtk/AppIndicator)
- `_import_appindicator()` lidando com variações: `AppIndicator3` vs `AyatanaAppIndicator3`
- menu: “Atualizar agora” e “Sair”

### Ponto 2 — Leitura robusta
- `parse_battery_from_packet()` (regra do `0x08`)
- `HidrawBatteryReader`: leitura **não-bloqueante** e “drain” de pacotes para pegar o mais recente
- `PyUsbBatteryReader`: fallback quando hidraw não funciona

### Ponto 3 — Loop
- `GLib.timeout_add(refresh_ms, _tick)` para atualizar sem travar UI
- `_render()` define ícone, label (`"30%"`, `"ERR"`, `"--%"`) e tooltip com fonte/idade

**Fala sugerida**:
> “Aqui eu separo em três camadas: **captura** (hidraw/pyusb), **regra** (parse do report `0x08`) e **apresentação** (indicator + timer).”

---

## 6) Empacotamento para uso “de verdade” (18:00–22:00)

- **Objetivo**: rodar no login sem depender do terminal.
- **Instalação**: `install.sh`
  - copia o app para `~/.local/share/jbl-quantum910-tray/`
  - cria wrapper em `~/.local/bin/jbl-quantum910-tray` forçando `/usr/bin/python3` (evita venv/pyenv quebrando o tray)
  - instala unit `systemd --user` de `systemd/jbl-quantum910-tray.service`
- **Serviço**: `systemd/jbl-quantum910-tray.service`
  - `ExecStart=%h/.local/bin/jbl-quantum910-tray`
  - logs no `journalctl --user -u ... -f`
- **Alternativa**: `autostart/jbl-quantum910-tray.desktop` (GNOME autostart)
- **Desinstalação**: `uninstall.sh`

**Fala sugerida**:
> “O salto de ‘script legal’ pra ‘produto usável’ é: **instalador, serviço e logs**.”

---

## 7) Troubleshooting (22:00–24:00)

- **Arquivo**: `docs/TROUBLESHOOTING.md`
- **Erros comuns para mostrar**:
  - `Permission denied` → udev
  - `Input/output error` → conflito de acesso / reconectar / não rodar 2 scripts ao mesmo tempo
  - “não chega dado” → usar o fone (botões/volume) e esperar os ~7–11s

---

## 8) Encerramento (24:00–25:00)

- **Recap**:
  - captura hidraw → identifica padrão `0x08` → protótipo CLI → tray app → udev → systemd
- **Call to action**:
  - “Se quiser evoluir: alertas de bateria baixa, histórico, e detecção automática mais inteligente.”

---

## Checklist rápido (pra gravar sem se perder)

- **Mostrar**:
  - `README.md` (o que faz)
  - `tools/jbl_battery_hidraw.py` (descoberta)
  - `docs/PADRAO_BATERIA.md` (confirmação)
  - `jbl_battery_simple.py` (PoC)
  - `jbl_quantum910_tray.py` (arquitetura)
  - `setup_udev_rules.sh` + `install.sh` + `systemd/jbl-quantum910-tray.service` (produto final)
  - `journalctl --user -u jbl-quantum910-tray.service -f` (logs)
- **Demonstrar ao vivo**:
  - bateria aparecendo no tray
  - atualização ao apertar botão do headset

