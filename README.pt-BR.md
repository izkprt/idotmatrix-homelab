# Telas de homelab para iDotMatrix

[English](README.md)

O estado do seu servidor caseiro numa tela Bluetooth iDotMatrix 32x32. É um plugin para o [DeskDot](https://github.com/shivpatel2468/idotmatrix).

![Relógio, serviços, internet, duas máquinas, uma máquina, clima, downloads, assistindo, internet lenta, servidor quente, um serviço fora, dois serviços fora](docs/screens.png)

| Tela | Mostra |
| --- | --- |
| Homelab Clock | data, hora, temperatura de fora e um ponto por serviço |
| Homelab Status | serviços no ar / total, do Uptime Kuma, com um ponto por serviço |
| Homelab Internet | ping de um monitor do Kuma e o histórico recente |
| Homelab Host | CPU, RAM, disco e temperatura de um servidor |
| Homelab Two Hosts | os mesmos números de dois servidores lado a lado |
| Homelab Weather | o clima do DeskDot com a condição no seu idioma |
| Homelab Anomaly | uso, temperatura ou ping alto ou fora do comum, só enquanto durar |
| Homelab Downloads | o que o qBittorrent está baixando, velocidade e progresso |
| Homelab Watching | quem está assistindo no Jellyfin, e o quê |

Quando um serviço cai, a tela de status assume o painel até ele voltar (a playlist precisa estar rodando).
Se os dados param de chegar, as telas avisam em até dois minutos, em vez de mostrar números velhos.

Downloads, Watching e Anomaly são puladas na playlist quando não há nada para mostrar. Textos em português ou inglês.
Só Downloads e Watching precisam de chave de API.

## Você precisa de

- uma tela iDotMatrix 32x32 (o nome Bluetooth começa com `IDM-`)
- uma máquina Linux com Bluetooth perto dela, rodando o DeskDot (testado com a 3.10.3 no Debian 13)
- Uptime Kuma com uma página de status pública

Feche o app do celular: quem precisa ficar conectado à tela é o DeskDot.

## Instalar

1. Instale o DeskDot seguindo [as instruções dele](https://github.com/shivpatel2468/idotmatrix#readme).
2. Baixe o [`homelab.py`](https://raw.githubusercontent.com/izkprt/idotmatrix-homelab/main/plugins/homelab.py) e copie para a pasta `plugins/` do DeskDot e reinicie.
3. No painel do DeskDot, abra **Homelab Status**, **Homelab Internet** e **Homelab Clock** e preencha o endereço do Uptime Kuma
   (`http://kuma.local:3001`), o slug da página (a parte depois de `/status/`) e o idioma.
4. Coloque as telas na playlist e dê play.

Um monitor novo aparece sozinho quando você o coloca nessa página de status do Uptime Kuma. Cabem 48 pontinhos; acima
disso, a contagem e os alertas continuam funcionando.

Para atualizar, troque o `plugins/homelab.py` pela versão nova e reinicie o DeskDot. Suas configurações ficam.

### Downloads e Watching (opcional)

Preencha no painel o endereço e a chave de API de cada uma:

- **Homelab Downloads**: precisa do qBittorrent 5.2 ou mais novo, que tem chave de API nas opções da interface web.
- **Homelab Watching**: crie a chave no Jellyfin, em Painel > Chaves de API.

O DeskDot guarda as chaves em texto puro no `data/state.json` e as esconde no painel. As duas dão controle total do
serviço, então deixe a máquina do DeskDot protegida.

### Tela da máquina (opcional)

Ela lê um JSON como `{"cpu":12,"ram":40,"disk":55,"temp":48}`, que qualquer programa pode escrever.
Para enviar de outro servidor Linux por SSH:

1. Na máquina do DeskDot, crie `/var/lib/homelab` com permissão de escrita para o usuário do SSH.
2. No servidor, copie `scripts/host-metrics.sh` para `/usr/local/bin/`, torne executável e crie uma chave:
   `ssh-keygen -t ed25519 -N '' -f /root/.ssh/homelab-metrics`
3. Na máquina do DeskDot, coloque a chave pública em `~/.ssh/authorized_keys` assim, para ela só conseguir enviar os
   números:

   ```text
   restrict,command="cat > /var/lib/homelab/.host.tmp && mv /var/lib/homelab/.host.tmp /var/lib/homelab/host.json" ssh-ed25519 AAAA... homelab-metrics
   ```

4. No servidor, conecte uma vez para aceitar a identidade da máquina:
   `host-metrics.sh | ssh -i /root/.ssh/homelab-metrics user@panel-host`
5. Ajuste o disco e o destino SSH em `systemd/homelab-metrics.service`, copie os dois arquivos para
   `/etc/systemd/system/` e rode `systemctl enable --now homelab-metrics.timer`.
6. No painel, aponte o arquivo da **Homelab Host** para `/var/lib/homelab/host.json`.

Para mais servidores, use uma chave e um JSON para cada um. A **Homelab Two Hosts** mostra dois lado a lado. Também dá
para colocar a **Homelab Host** na playlist uma vez por servidor, com o arquivo e o nome (**Server name**) dele.

### Anomaly (opcional)

Usa os mesmos dois JSON da **Homelab Two Hosts** e um monitor do Uptime Kuma. Entra na playlist quando:

- CPU, RAM ou temperatura fica acima do limite por 3 minutos, ou o disco passa do limite
- CPU, RAM ou temperatura fica bem acima da própria última hora por 3 minutos, mesmo abaixo do limite
- as últimas 3 medições de ping estão pelo menos 3 vezes, e 50 ms, mais lentas que o normal

Temperatura ou disco críticos ficam em vermelho e tomam a tela. O tracinho cinza embaixo da barra é o valor normal.
O histórico fica na memória, então "acima da última hora" precisa de 20 minutos de dados depois de reiniciar.

## DeskDot numa VM do Proxmox

- Passe para a VM só o dispositivo USB do Bluetooth da placa.
- Use a imagem Debian `generic`. A `genericcloud` não tem os módulos de Bluetooth.
- Se o Bluetooth fica desconectando, o host está disputando a placa. Coloque `blacklist btusb` num arquivo em
  `/etc/modprobe.d/` do host, rode `modprobe -r btusb` e reinicie a VM. O host fica sem Bluetooth USB.

## Segurança

O painel do DeskDot não tem login. Deixe em `127.0.0.1` ou numa rede em que você confia.

## Contribuir

Não precisa ter o painel: o DeskDot tem um simulador. Veja o [CONTRIBUTING.md](CONTRIBUTING.md) (em inglês) ou
[abra uma issue](https://github.com/izkprt/idotmatrix-homelab/issues/new/choose), em português se preferir.

## Créditos

O motor da tela é o [DeskDot](https://github.com/shivpatel2468/idotmatrix) (MIT). Este projeto é independente, sem
vínculo com iDotMatrix, DeskDot ou Uptime Kuma.

## Licença

[MIT](LICENSE)
