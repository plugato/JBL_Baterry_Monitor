# Protocolo HID do JBL Quantum910 Wireless (0ecb:2088)

Evidência: **[hardware]** confirmado no headset real · **[app]** extraído do app oficial
(JBL QuantumENGINE 2.9.4, `JBLQuantumControl.dll`) · **[inferido]** · **[desconhecido]**.
Nenhum número de série ou endereço Bluetooth é registrado aqui.

## 1. Família de protocolo

O app oficial tem três famílias (HIDV1, HIDV2, HIDV3). O **Q910 usa HIDV1** [app]
(`Q910Series`: VID `0xecb`, PID `0x2088`, base `RawHIDV1Product`).
Os report IDs `0x86/0x87/0x88` do HIDV3 **não existem** no Q910 [hardware].

## 2. Transporte (interface 3, UsagePage `0xff13`)

- Cada propriedade é um **Feature report**: `GET_REPORT`/`SET_REPORT` (tipo 3) no endpoint de controle,
  com o report ID como primeiro byte e os dados em seguida [hardware].
- Notificações chegam como Input reports no endpoint IN `0x83` (64 B): `[id, dados]`
  (bateria `0x08`, mute `0x2f`) [hardware].
- A interface não tem endpoint OUT nem nó hidraw próprio para escrita: usa-se pyusb
  (o kernel é desanexado e reanexado) [hardware].
- Escritas passam por valores transitórios (ex.: ANC `1→0→1`); a biblioteca espera estabilizar
  antes de ler de volta [hardware].

## 3. Propriedades

| Nome | GET | SET | Valores | Evidência |
|---|---|---|---|---|
| anc | `0x45` | `0x46` | 0 desligado, 1 ANC, 2 talk-through (3 volta para 2) | hardware |
| battery | `0x49` / input `0x08` | — | 0..100 | hardware |
| sidetone | `0x5c` | `0x5d` | 0..3 | hardware |
| auto_power_off | `0x75` | `0x75` | unidades de 5 min: 0, 6 (30 min), 12 (1 h), 24 (2 h) | hardware |
| lighting | `0x4a` | `0x4b` | 0/1 | hardware |
| firmware | `0x51` (12 B) | — | 4×(Build, Minor, Major); ordem inferida | hardware / inferido |
| lighting_animation | `0x4c` | `0x4c` | 3 B: grupo, velocidade (padrão 100), nº de quadros | hardware |
| lighting_keyframe | `0x4d` | `0x4d` | 7 B: grupo, id, R, G, B, efeito, segmento; o GET devolve o quadro do grupo 0 | hardware |
| hardware_version | `0x50` | — | 2 B | hardware |
| serial | `0x61` | — | 16 B ASCII (nunca registrado) | hardware |
| game_chat_balance | `0x62` | — | somente leitura | hardware |
| wireless_connection | `0x68` | — | **1 = fone ligado e com link no dongle, 0 = desligado.** Confirmado ligando e desligando o fone (0 → 1 em ~3 s). Com 0, o dongle devolve a bateria e o mic em cache (valores velhos); logo após virar 1 a bateria pode ler 255 por instantes. O app oficial usa a mesma feature (`HIDV1WirelessConnectionStateProp`, relatório passivo `0x09`, inferido) para ressincronizar ao reconectar. | hardware |
| bluetooth_state | `0x47` | — | 0 ocioso, 1 conectado, 2 pareando | app |
| mic_state | `0x67` | — | **1 = mic ativo, 0 = mutado** (confirmado pelo usuário no headset); SET dá STALL | hardware |
| mic_noise_reduction | `0x63`/`0x64` | — | SET aceito sem efeito: tratado como leitura | hardware |
| mic_agc | `0x65`/`0x66` | — | SET aceito sem efeito: tratado como leitura | hardware |
| gesture_control | `0x29` (63 B) | — | não decodificado | desconhecido |

IDs de dongle `0xf0..0xfb` e `0x5a`, `0x5b`, `0x69`, `0x6f`, `0x72` são lidos crus; significado **[desconhecido]**.

### LED (cor e efeito)

Sequência do app oficial (`HIDV1LightingFeature.SetLightingToDevice`), reproduzida em `Quantum910.set_led()`
[hardware]: `0x4b=1` (iluminação ligada), e para cada grupo: SET `0x4c` (animação) e SET `0x4d` (quadro de cor),
com ~100 ms entre os envios. Grupos: 0 logo, 1 anel, 2 entalhe (o app ainda tem grupos `0x10..0x1b` de
indicadores de mute/volume/VU, não usados aqui). Efeitos: 0 respirando, 1 sólido, 2 onda, 3 glitch,
4 giro horário, 5 giro anti-horário, 6 subida. Velocidade (`0x4c`, byte 1): o app tem 4 níveis, **100, 75, 50 e 25** [app] (extraídos de
`LIGHTING_SPEED_RANGE`); o headset aceita e devolve os quatro [hardware]. Se o valor menor é mais
rápido ou mais lento é [desconhecido] (sem rótulo no código do app).

### IDs proibidos

`0x53, 0x54, 0x55, 0x57, 0x58, 0x59, 0x60` (firmware/DFU, reinício, reset de fábrica) nunca são
enviados: `check_settable` os recusa. Reset de fábrica, atualização de firmware e dump de log
foram excluídos do escopo.

## 4. Recursos do app oficial ausentes no Q910

Não existem no descritor HID da interface 3 (portanto não são implementados): EQ/PEQ
(`0x48` e afins; os IDs de EQ da Airoha são do perfil de outros produtos), prompts de voz,
passthrough separado do talk-through, auto play/pause, detecção de uso e teclas/touch
configuráveis. Parte desses recursos é só de software do app.

## 5. RACE (Airoha) — não é o caminho do Q910

`AirohaHidCoreLib.dll` implementa o RACE (cabeçalho `5A`, `GetBatteryInfoCmd` = `0x0cd6`).
Testado no Q910 em três variantes (Output `0x06` com e sem `05`, Output `0x29`): o dongle
aceita o write e **nunca responde** [hardware]. `protocol/race.py` fica apenas como referência.

## 6. Descritor HID (interface 3, 743 B)

- Output: `0x06` (61 B), `0x23` (1 B, heartbeat, uso desconhecido), `0x29` (63 B), `0x72` (2 B).
- Input: `0x02..0x10`, `0x05` (20 B), `0x08` (bateria), `0x2f` (mute), `0x29`, `0x4c`, `0x4d`, `0x5c`, `0x72`, `0x75`.
- Feature: vários IDs entre `0x45` e `0xfb`.
