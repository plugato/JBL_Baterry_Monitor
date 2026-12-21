<div align="center">

# 🎧 JBL Quantum910 para Linux

**Bateria, microfone e configurações do seu JBL Quantum910 Wireless direto na bandeja do sistema.**
Sem o app oficial (só existe para Windows), sem `sudo` rodando o tempo todo.

[![CI](https://github.com/plugato/JBL_Baterry_Monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/plugato/JBL_Baterry_Monitor/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/plugato/JBL_Baterry_Monitor)](https://github.com/plugato/JBL_Baterry_Monitor/releases/latest)
![Python](https://img.shields.io/badge/python-3.9%2B-blue)
![Plataforma](https://img.shields.io/badge/plataforma-Linux-lightgrey)
![Headset](https://img.shields.io/badge/headset-JBL%20Quantum910%20(0ecb%3A2088)-orange)

<img src="docs/img/icones.png" alt="Ícones do tray: bateria alta, média, baixa, microfone mutado e sem comunicação" width="760">

</div>

---

## ✨ Recursos

| | Recurso | Detalhes |
|---|---|---|
| 🔋 | **Bateria no tray** | Ícone com um fone e a **% em número grande**, colorido pelo nível (verde, amarelo, vermelho). Funciona até em painéis que ignoram texto, como o COSMIC. |
| 🎤 | **Estado do microfone** | Selo no ícone: branco = ativo; fundo escuro com borda vermelha = **mutado**. |
| 🔔 | **Aviso de ligado/desligado** | Notificação na tela quando o fone **liga ou desliga**. Com o fone desligado, o ícone fica como "sem comunicação" e a bateria mostrada vira "desatualizada". |
| 🔇 | **Ruído (ANC)** | Desligado, Cancelamento de ruído ou Talk-through, direto no menu do tray. |
| 🗣️ | **Sidetone** | Ouvir a própria voz: desligado, baixo, médio, alto. |
| ⏻ | **Desligamento automático** | Nunca, 30 min, 1 h ou 2 h. |
| 💡 | **LED (logo, anel e entalhe)** | Liga/desliga, **cor** (predefinidas ou qualquer cor RGB), **efeito** (respirando, sólido, onda, glitch, giro, subida) e **velocidade**. |
| ⚙️ | **Janela de configurações** | Todas as opções e as informações do fone (conexão, firmware, hardware) em uma tela. |
| 🖥️ | **CLI** | Tudo acima também por linha de comando, para scripts. |
| 🚀 | **Inicia com o sistema** | Instala como serviço `systemd --user`. |

<div align="center">
<img src="docs/img/settings.png" alt="Janela de configurações" width="360">
</div>

> **Segurança:** reset de fábrica, atualização de firmware e dump de log **nunca** são enviados.
> Os IDs de escrita proibidos estão bloqueados no código e cobertos por testes.

---

## 🚀 Instalação

### 1. Dependências (Debian/Ubuntu/Pop!_OS)

```bash
sudo apt install -y python3-gi gir1.2-gtk-3.0 gir1.2-ayatanaappindicator3-0.1 python3-usb
# em algumas distros: gir1.2-appindicator3-0.1
```

O serviço usa o `/usr/bin/python3` do sistema, então o `pyusb` precisa estar nele (`python3-usb`), não em venv/pyenv.

### 2. Permissões USB (recomendado, evita `sudo`)

```bash
./check_permissions.sh
sudo ./setup_udev_rules.sh   # depois, desconecte e reconecte o fone
```

### 3. Instalar como serviço

```bash
git clone https://github.com/plugato/JBL_Baterry_Monitor.git
cd JBL_Baterry_Monitor
./install.sh
```

Pronto: o ícone aparece na bandeja e inicia sozinho a cada login. Para remover: `./uninstall.sh`.

<details>
<summary>Instalar a partir de um Release</summary>

Cada Release traz três formatos: `.deb` (Ubuntu/Debian), `.AppImage` (qualquer
distribuição) e o `.tar.gz` com o `install.sh`.

**.deb** (instala em `/opt`, cria o autostart e a unit systemd de usuário):

```bash
VERSION=1.7.0
curl -LO https://github.com/plugato/JBL_Baterry_Monitor/releases/download/v${VERSION}/jbl-quantum910-tray_${VERSION}_amd64.deb
sudo apt install ./jbl-quantum910-tray_${VERSION}_amd64.deb
```

**.AppImage** (não instala nada; roda direto):

```bash
VERSION=1.7.0
curl -LO https://github.com/plugato/JBL_Baterry_Monitor/releases/download/v${VERSION}/jbl-quantum910-tray-${VERSION}-x86_64.AppImage
chmod +x jbl-quantum910-tray-${VERSION}-x86_64.AppImage
./jbl-quantum910-tray-${VERSION}-x86_64.AppImage
```

.tar.gz:

```bash
VERSION=1.7.0
curl -LO https://github.com/plugato/JBL_Baterry_Monitor/releases/download/v${VERSION}/jbl-quantum910-tray-${VERSION}.tar.gz
tar xzf jbl-quantum910-tray-${VERSION}.tar.gz
cd jbl-quantum910-tray-${VERSION} && ./install.sh
```
</details>

<details>
<summary>Rodar sem instalar</summary>

```bash
/usr/bin/python3 ./jbl_quantum910_tray.py                 # opções: --refresh 1.0  --prefer-hidraw  --no-number-icon
```
</details>

---

## 🖱️ Como usar

Clique no ícone da bandeja:

- **Cabeçalho**: bateria e estado do microfone.
- **⚙ Configurações…**: abre a janela com todas as opções.
- **Atualizar agora**, **Ruído (ANC)** rápido e **Sair**.

Na janela de configurações, tudo é aplicado no fone na hora e a tela se atualiza sozinha.

### 💻 Linha de comando

```bash
python3 -m jbl_quantum910.cli list                          # propriedades conhecidas
python3 -m jbl_quantum910.cli --stop-tray status            # lê tudo (número de série oculto)
python3 -m jbl_quantum910.cli --stop-tray get anc
python3 -m jbl_quantum910.cli --stop-tray set anc talk_through      # off | anc | talk_through
python3 -m jbl_quantum910.cli --stop-tray set sidetone 2            # 0..3
python3 -m jbl_quantum910.cli --stop-tray set auto_power_off 1h     # off | 30min | 1h | 2h
```

LED (logo, anel e entalhe):

```bash
python3 -m jbl_quantum910.cli --stop-tray led roxo glitch                # roxo vermelho verde azul branco laranja ciano rosa
python3 -m jbl_quantum910.cli --stop-tray led "#00c83c" breathing        # qualquer cor #rrggbb
python3 -m jbl_quantum910.cli --stop-tray led roxo wave --speed 50       # velocidade: 100 (padrão), 75, 50 ou 25
# efeitos: breathing solid wave glitch spin_clockwise spin_counter_clockwise rise
```

`--stop-tray` para o serviço do tray durante o comando e sempre o reinicia (a interface HID só aceita um dono por vez).

---

## 🔬 Como funciona

O Quantum910 fala o protocolo **HIDV1** do app oficial (JBL QuantumENGINE): cada propriedade é um *Feature report* HID na interface 3 e a bateria/mute chegam também como *Input reports*.
Esse mapa foi obtido analisando o app oficial com engenharia reversa e **validado no headset real**, com leitura e escrita reversíveis.

| Propriedade | Feature (leitura / escrita) | Valores |
|---|---|---|
| ANC | `0x45` / `0x46` | 0 desligado, 1 ANC, 2 talk-through |
| Sidetone | `0x5c` / `0x5d` | 0 a 3 |
| Desligamento automático | `0x75` | unidades de 5 min: 0, 6, 12, 24 |
| LED liga/desliga | `0x4a` / `0x4b` | 0 / 1 |
| LED animação e cor | `0x4c`, `0x4d` | grupo, velocidade, R, G, B, efeito |
| Bateria | `0x49` ou report `0x08` | 0 a 100 |
| Microfone | `0x67` ou report `0x06` | `0x67`: 1 ativo, 0 mutado |

A documentação completa, com o nível de evidência de cada item (hardware, app, inferido), está em **[`docs/PROTOCOLO.md`](docs/PROTOCOLO.md)**.

### 🗂️ Estrutura

```
jbl_quantum910/
├── protocol/    constantes, parsing de pacotes e mapa HIDV1 (sem I/O)
├── transport/   hidraw e pyusb
├── device.py    API de alto nível (Quantum910)
├── cli.py       linha de comando
└── tray/        app do tray, ícones, cache e janela de configurações
tools/           scripts de análise e captura
tests/           testes (pytest)
docs/            documentação e imagens
```

---

## 🧪 Desenvolvimento

```bash
pip install pytest ruff
ruff check && pytest
```

- **CI** (`.github/workflows/ci.yml`): a cada push/PR roda `ruff`, `pytest` (Python 3.9 a 3.13), `shellcheck` e um smoke test.
- **Release** (`.github/workflows/release.yml`): quando o CI passa na `main` e a versão de `jbl_quantum910/__init__.py` ainda não tem tag, cria `vX.Y.Z` e publica o `.tar.gz` com `sha256`.
  Para publicar: aumente `__version__`, faça commit e `git push`.

---

## 🛠️ Solução de problemas

- **Ícone não aparece**: instale as dependências do AppIndicator (acima) e reinicie o serviço: `systemctl --user restart jbl-quantum910-tray.service`.
- **Logs**: `journalctl --user -u jbl-quantum910-tray.service -f`.
- **"Resource busy" na CLI**: o tray está com a interface; use `--stop-tray`.
- **Permissão negada**: rode `sudo ./setup_udev_rules.sh` e reconecte o fone.

Mais detalhes em [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md) e [`docs/INSTRUCOES.md`](docs/INSTRUCOES.md).

---

## 📄 Licença

Projeto pessoal/educacional, sem afiliação com a JBL ou a Harman. *JBL* e *Quantum* são marcas dos respectivos donos.
