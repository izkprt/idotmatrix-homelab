# Telas de homelab para iDotMatrix

[English](README.md)

O estado do seu servidor caseiro numa tela Bluetooth iDotMatrix 32x32. É um plugin para o [DeskDot](https://github.com/shivpatel2468/idotmatrix).

![Fotos da tela mostrando serviços, relógio, duas máquinas, discos, backups, AdGuard, novidades e clima](docs/panel.jpg)

![Relógio, serviços, internet com teste de velocidade, duas máquinas, uma máquina, discos, backups, clima, downloads, assistindo, novidades, AdGuard, internet lenta, servidor quente, discos com defeito novo, backups atrasados, um serviço fora há 58 minutos, um certificado perto de vencer](docs/screens.pt-BR.png)

| Tela | Mostra | De onde vem |
| --- | --- | --- |
| Homelab Clock | data, hora, temperatura de fora e um ponto por serviço | Uptime Kuma, Open-Meteo |
| Homelab Status | serviços no ar / total, do Uptime Kuma, com um ponto por serviço; há quanto tempo um está fora | Uptime Kuma |
| Homelab Internet | ping de um monitor do Kuma e o histórico recente; se quiser, o último download e upload | Uptime Kuma, Speedtest Tracker |
| Homelab Host | CPU, RAM, disco e temperatura de um servidor | seu servidor |
| Homelab Two Hosts | os mesmos números de todos os seus servidores, dois lado a lado | seus servidores |
| Homelab Disks | saúde de cada disco em %, por servidor; toma a tela quando um está falhando | seus servidores |
| Homelab Backups | há quanto tempo cada servidor fez o último backup; vermelho quando atrasa | seus servidores |
| Homelab Weather | o clima do DeskDot com a condição no seu idioma | Open-Meteo |
| Homelab Anomaly | uso, temperatura ou ping alto ou fora do comum, só enquanto durar | seus servidores, Uptime Kuma |
| Homelab Downloads | o que o qBittorrent está baixando, velocidade e progresso | qBittorrent |
| Homelab Watching | quem está assistindo no Jellyfin, e o quê | Jellyfin |
| Homelab New Media | filmes e episódios que acabaram de chegar no Jellyfin | Jellyfin |
| Homelab AdGuard | quanto o AdGuard Home bloqueou nas últimas 24 horas | AdGuard Home |

Quer ver outra coisa? Você pode [criar a sua própria tela](#sua-própria-tela), programando ou não.

Quando um serviço cai, a tela de status assume o painel por 10 minutos e depois continua vermelha na vez dela (a playlist
precisa estar rodando). **Hold the panel for** muda esse tempo na Status, Disks, Backups e Anomaly; 0 segura até
resolver. Alertas ao mesmo tempo se revezam, e um novo, ou um disco que piorou, assume o painel de novo.

Se os dados param de chegar, as telas avisam em vez de mostrar números velhos: em até três minutos, ou meia hora na New
Media. Para saber o motivo, use o [`check`](#se-algo-estiver-errado), ou abra a tela no painel do DeskDot: ele aparece
abaixo da prévia, em inglês.

Downloads, Watching, New Media e Anomaly são puladas na playlist quando não há nada para mostrar.
Só Downloads, Watching, New Media e o teste de velocidade precisam de chave de API, e AdGuard de senha.

Seu celular também pode ser avisado [quando um disco piora](#aviso-no-celular-opcional).

## De onde vêm os dados

| Fonte | O que as telas leem | De quanto em quanto tempo |
| --- | --- | --- |
| Uptime Kuma | a página de status pública: estado, ping e certificado de cada serviço | 20 s |
| Seus servidores | um JSON pequeno que cada um envia por SSH a cada 30 s: CPU, RAM, disco, temperatura, saúde SMART dos discos e data do último backup | 5 s |
| qBittorrent | os downloads em andamento | 5 s |
| Jellyfin | quem está assistindo; os filmes e episódios mais novos | 15 s; 10 min |
| AdGuard Home | total de consultas e quantas bloqueou nas últimas 24 horas | 1 min |
| Speedtest Tracker | o último resultado; a tela não inicia um teste | 5 min |
| Open-Meteo | o clima, que o DeskDot consulta | 10 min |
| GitHub | o número da versão mais nova destas telas | 24 h |

As telas só leem, e só enquanto uma que precisa daquela fonte está em uso. Nada muda nos seus serviços. Só o clima e a
versão nova vêm de fora da sua rede. Para o clima, escolha a cidade no DeskDot, ou ele descobre o lugar pelo seu endereço
IP, com o ip-api.com. A versão nova dá para [desligar](#instalar).

## Você precisa de

- uma tela iDotMatrix 32x32 (o nome Bluetooth começa com `IDM-`)
- uma máquina Linux com Bluetooth perto dela, rodando o DeskDot (testado com a 3.10.3 no Debian 13)
- Uptime Kuma com uma página de status pública

Feche o app do celular: quem precisa ficar conectado à tela é o DeskDot.

## Instalar

1. Instale o DeskDot numa máquina Linux com Bluetooth, perto da tela, seguindo [o guia dele para ficar sempre
   ligado](https://github.com/shivpatel2468/idotmatrix/blob/main/docs/DEPLOY.md).
2. Nessa máquina, rode:

   ```bash
   curl -fsSL https://github.com/izkprt/idotmatrix-homelab/releases/latest/download/install.sh | sudo sh
   ```

3. No painel do DeskDot, coloque na playlist as telas que quiser e dê play.

Ele pergunta o idioma e a sua página de status do Uptime Kuma, instala as telas e reinicia o DeskDot. Se elas não
funcionarem ali, ele devolve o que você tinha. Como root, numa máquina sem `sudo`, use só `| sh`.

**Para atualizar**, rode a mesma linha de novo. Suas configurações ficam. **Para remover** as telas, termine a linha com
`| sudo sh -s remove`.

**Versões novas**: quando está tudo bem, a Homelab Status mostra `NOVA` e o número da versão. Ela nunca atualiza sozinha.
Para não consultar o GitHub, desligue **Tell when these screens have a new version** nos ajustes dela.

**Para ler antes de rodar**: `curl -fsSLO https://github.com/izkprt/idotmatrix-homelab/releases/latest/download/install.sh`, depois
`less install.sh` e `sudo sh install.sh`.

**Para voltar** às telas de antes da última atualização, termine a linha com `| sudo sh -s undo`. Mais uma vez, e as novas
voltam.

O painel do DeskDot pode não abrir em outro computador: veja [Segurança](#segurança).

Um monitor novo aparece sozinho quando você o coloca nessa página de status do Uptime Kuma. Cabem 48 pontinhos; acima
disso, a contagem e os alertas continuam funcionando.

<details>
<summary>Sem o instalador, ou com o DeskDot no Windows ou no macOS</summary>

1. Baixe o [`homelab.zip`](https://github.com/izkprt/idotmatrix-homelab/releases/latest/download/homelab.zip), descompacte na
   pasta `plugins/` do DeskDot e reinicie o DeskDot. A pasta precisa ter `homelab.py` e `homelab_screens` lado a lado.
2. No painel do DeskDot, abra **Homelab Status**, **Homelab Internet** e **Homelab Clock** e preencha o endereço do Uptime Kuma
   (`http://kuma.local:3001`) e o slug da página (a parte depois de `/status/`). Na **Homelab Internet**, ponha também o
   nome do monitor que ela deve seguir. O idioma que você escolher na **Homelab Status**, português ou inglês, vale para
   todas as telas; cada uma também pode ter o seu.

Para atualizar, descompacte a versão nova por cima da antiga e reinicie o DeskDot. Suas configurações ficam.

</details>

### Se algo estiver errado

Na máquina do DeskDot, ou num servidor que envia os números, rode:

```bash
curl -fsSL https://github.com/izkprt/idotmatrix-homelab/releases/latest/download/install.sh | sudo sh -s check
```

Ele testa o DeskDot, o Uptime Kuma, cada servidor e cada serviço que você configurou, e marca com `!` o que está errado. Não
muda nada e não mostra endereço, chave nem senha, então dá para colar o que ele disser num
[relato de bug](https://github.com/izkprt/idotmatrix-homelab/issues/new/choose).

### Certificados (opcional)

A Homelab Status pode avisar 7 dias antes de um certificado HTTPS vencer, para você perceber uma renovação que falhou. No
Uptime Kuma, edite a página de status e ligue **Mostrar expiração do certificado** (*Show Certificate Expiry*). A
quantidade de dias fica nas opções da Homelab Status.

### Velocidade de download e upload (opcional)

Na **Homelab Internet**, preencha o endereço do seu [Speedtest Tracker](https://github.com/alexjustesen/speedtest-tracker)
(`http://speedtest.local`) e uma chave, criada lá por um administrador em **API Tokens** só com **Ler resultados**. Ela
mostra o último resultado em Mbps (`1.2` quer dizer 1,2 Gbps). Um resultado com mais de 26 horas não aparece.

Versões anteriores à 1.17 também funcionam sem a chave.

### Downloads, Watching, New Media e AdGuard (opcional)

Preencha no painel o endereço e a chave de cada uma:

- **Homelab Downloads**: precisa do qBittorrent 5.2 ou mais novo, que tem chave de API nas opções da interface web.
- **Homelab Watching** e **Homelab New Media**: crie a chave no Jellyfin, em Painel > Chaves de API. A mesma serve nas
  duas.
- **Homelab AdGuard**: seu usuário e senha do AdGuard Home, porque ele não tem chave de API. As estatísticas dele precisam
  ser guardadas por 24 horas ou mais.

O DeskDot guarda as chaves em texto puro no `data/state.json` e as esconde no painel. Menos a do teste de velocidade, cada
uma dá controle total do serviço, então deixe a máquina do DeskDot protegida.

### Seus servidores (opcional)

**Homelab Host**, **Two Hosts**, **Disks**, **Backups** e **Anomaly** mostram os números dos seus servidores Linux. Em cada
servidor, como root, rode:

```bash
curl -fsSL https://github.com/izkprt/idotmatrix-homelab/releases/latest/download/install.sh | sudo sh -s server
```

Ele pergunta o endereço da máquina do DeskDot, um nome curto e onde ficam os backups. Depois mostra uma linha para colar
na máquina do DeskDot, que autoriza esse servidor. Nenhuma senha é pedida. Daí em diante ele envia os números a cada 30
segundos por SSH.

Coloque quantos servidores quiser: eles aparecem sozinhos. Quando não cabem juntos, as telas mostram uma página a cada 5
segundos, com discos falhando e backups atrasados primeiro, e na próxima vez continuam de onde pararam.

A **Homelab Host** mostra só o primeiro. Para os outros, coloque ela na playlist uma vez por servidor, cada uma com o seu
arquivo, `/var/lib/homelab-screens/numbers/NOME.json`, e o seu nome (**Server name**).

Para mudar o disco ou os backups, edite `/etc/homelab-screens/server.conf`. Para atualizar, rode a mesma linha de novo.
Para parar, rode com `remove` no lugar de `server`, e `remove NOME` na máquina do DeskDot. Só ficam o que ele lembra de
cada disco, em `/var/lib/homelab-disks`, e o `smartmontools`, se você deixou instalar.

A temperatura funciona em Intel, AMD e Raspberry Pi. Em outra máquina aparece `--`:
[conte qual é o sensor dela](https://github.com/izkprt/idotmatrix-homelab/issues/3).

<details>
<summary>Sem o instalador</summary>

As telas leem um JSON como `{"cpu":12,"ram":40,"disk":55,"temp":48}`, que qualquer programa pode escrever. Para enviar de
outro servidor Linux por SSH, baixe [o projeto
inteiro](https://github.com/izkprt/idotmatrix-homelab/archive/refs/heads/main.zip), porque o `homelab.zip` não traz as
pastas `scripts` e `systemd`:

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

Para mais servidores, use uma chave e um JSON para cada um. As outras telas têm dois campos para eles, e o **More servers**
para o resto: um por linha, como em `NAS=/var/lib/homelab/nas.json`.

</details>

### Saúde dos discos (opcional)

O instalador oferece o `smartmontools`, que lê os discos, num servidor que não seja máquina virtual. Sem o instalador,
instale esse programa, copie o `scripts/disk-health.sh` para a pasta do `host-metrics.sh`, torne executável e aponte a
**Homelab Disks** para os mesmos JSON da **Homelab Two Hosts**.

- **SSD**: a vida que resta, informada pelo próprio disco.
- **HD**: ele não informa, então é calculada pelos defeitos com a
  [tabela publicada pelo Hard Disk Sentinel](https://www.hdsentinel.com/help/en/52_cond.html).
- **Amarelo**: HD abaixo de 80%, SSD com 20% ou menos ou com defeito novo, ou disco que não responde.
- **Vermelho**, e toma a tela: reprovado no SMART, disco que sumiu, HD abaixo de 50% ou com setor ruim novo ou pendente,
  ou SSD com 10% ou menos.

Tirou um disco, ou aceita os setores ruins novos? Apague o arquivo dele em `/var/lib/homelab-disks` no servidor. Discos
USB são ignorados. É uma estimativa: tenha backup.

### Aviso no celular (opcional)

O Uptime Kuma pode avisar seu celular quando um disco fica vermelho, ou para de responder, mesmo com a tela desligada.

No Uptime Kuma, crie um monitor **Push** com intervalo de 7200 segundos e a notificação que você usa. Depois rode no
servidor a linha de [Seus servidores](#seus-servidores-opcional), de novo se já rodou: se ele tiver discos próprios, ela
pergunta o endereço desse monitor. O que você digita não aparece, e o endereço fica num arquivo que só o root lê. Os discos
são conferidos de hora em hora.

Para ver o aviso no celular, rode `/usr/local/lib/homelab-screens/disk-alert.sh test`, e sem o `test` para limpar. Para
parar, apague `/etc/homelab-screens/disk-alert` e rode `systemctl disable --now homelab-screens-alert.timer`.

<details>
<summary>Sem o instalador</summary>

1. No Uptime Kuma, crie esse monitor **Push**.
2. No servidor, copie `disk-alert.sh` e `disk-health.sh`, da pasta `scripts`, para `/usr/local/bin/` e torne os dois
   executáveis. Eles precisam do `curl` e do `smartmontools`.
3. Salve o endereço push desse monitor num arquivo que só o root lê:
   `install -m 600 /dev/null /etc/homelab-disk-alert && nano /etc/homelab-disk-alert`
4. Rode `disk-alert.sh`, que mostra `up` e a saúde de cada disco, e `disk-alert.sh test`, que manda uma falha de mentira
   para o celular. Rode mais uma vez para limpar.
5. Copie os dois arquivos `systemd/homelab-disk-alert` para `/etc/systemd/system/` e rode
   `systemctl enable --now homelab-disk-alert.timer`.

</details>

### Backups (opcional)

O instalador pergunta onde ficam os backups, como `/var/lib/vz/dump/*.zst` no Proxmox, e envia a data do arquivo mais
novo. Se o backup vai para outro lugar, termine sua rotina com `touch /var/lib/last-backup` e use esse caminho. Sem o
instalador, ponha o caminho depois do disco no `homelab-metrics.service`, como em
`host-metrics.sh / "/var/lib/vz/dump/*.zst"`, rode `systemctl daemon-reload` e aponte a **Homelab Backups** para os mesmos
JSON.

Na **Homelab Backups**, escolha depois de quantos dias o backup está atrasado. Um backup atrasado só toma a tela se você ligar
isso lá.

### Anomaly (opcional)

Usa os mesmos servidores da **Homelab Two Hosts** e um monitor do Uptime Kuma. Entra na playlist quando:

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

O painel do DeskDot não tem login. Com `lan_studio = true` no `deskdot.toml`, qualquer pessoa da sua rede consegue abrir, e
o script do guia do DeskDot liga isso: use só numa rede em que você confia. Com `false`, ele só abre na própria máquina do
DeskDot.

A chave de cada servidor só consegue gravar o arquivinho dele na máquina do DeskDot, com o usuário `homelab-screens`, que
não tem senha e existe só para isso. O instalador nunca lê o arquivo onde o DeskDot guarda suas chaves.

## Sua própria tela

Você pode criar uma tela com o que importa para você e usar junto com estas:

- **Sem programar**: no painel do DeskDot, abra o **Text Studio** e coloque textos, hora e clima clicando na prévia.
- **De um script**: ponha a tela **Custom** na playlist e mande um texto para ela, na máquina do DeskDot:
  `curl -H 'Content-Type: application/json' -d '{"text":"OLA"}' http://127.0.0.1:8765/api/custom/ola`
- **Com qualquer fonte acima, ou um arquivo seu**: um arquivo Python pequeno. Tem um
  [exemplo pronto](CONTRIBUTING.md#your-own-screen) (em inglês) para copiar e mudar.

## Contribuir

Não precisa ter o painel: o DeskDot tem um simulador. Veja o [CONTRIBUTING.md](CONTRIBUTING.md) (em inglês) ou
[abra uma issue](https://github.com/izkprt/idotmatrix-homelab/issues/new/choose), em português se preferir.

## Créditos

O motor da tela é o [DeskDot](https://github.com/shivpatel2468/idotmatrix) (MIT). Este projeto é independente, sem
vínculo com iDotMatrix, DeskDot ou Uptime Kuma.

Agradecimento a [@august124august](https://github.com/august124august) pela temperatura do Raspberry Pi
([#9](https://github.com/izkprt/idotmatrix-homelab/pull/9)).

## Licença

[MIT](LICENSE)
