# mic-skill

Fale com o Claude Code em vez de digitar. O `/mic` grava o seu microfone, transcreve a fala **na sua máquina** com o [faster-whisper](https://github.com/SYSTRAN/faster-whisper) e entrega o texto ao Claude como se você tivesse digitado.

## Instalação

```bash
npx skills add Davizuks/mic-skill -g
```

No primeiro `/mic` o Claude instala o motor de transcrição sozinho: um download único de cerca de 900 MB, guardado em `~/.local/share/mic-skill`. Sem o `-g`, a instalação vale só para o projeto atual.

Você precisa de:

- Python 3.9 ou mais novo com `venv` (Debian e Ubuntu: `sudo apt install python3-venv`; Windows: [python.org](https://www.python.org/downloads/), marcando "Add python.exe to PATH").
- No Windows, o [Git for Windows](https://git-scm.com/download/win): a skill roda pelo Git Bash.
- No macOS e no Windows, permissão de microfone para o terminal nas configurações de privacidade do sistema.

| Sistema | Situação |
| --- | --- |
| Linux (PipeWire ou ALSA) | Testado |
| macOS | Implementado, ainda não executado num Mac |
| Windows | Implementado, ainda não executado no Windows |

## Uso

| Comando | O que faz |
| --- | --- |
| `/mic` | Toca um sinal, grava até você ficar 1,5 s em silêncio e envia o que você disse |
| `/mic src/auth/login.ts` | O mesmo; o texto digitado vale como grafia exata de nomes e caminhos |
| `/mic conversa` | Conversa contínua: o microfone reabre sozinho depois de cada resposta |
| `/mic-config` | Escolhe o microfone, testa o nível e muda as configurações |

Assim que a fala é transcrita, um aviso na área de trabalho mostra o que foi ouvido, e o Claude começa a resposta citando o que entendeu.

A conversa contínua termina com 30 s de silêncio, com "pode parar" ou com Esc. Para deixá-la sempre ligada: `/mic-config liga o modo contínuo`.

## Configurações

Peça ao `/mic-config` em linguagem natural ("usa o microfone da webcam", "desliga o sinal sonoro") ou use `~/.claude/skills/mic/mic.sh set <opção> <valor>`.

| Opção | Padrão | O que faz |
| --- | --- | --- |
| `device` | padrão do sistema | Microfone usado |
| `model` | `small` | Modelo do Whisper: `base`, `small`, `large-v3-turbo`… |
| `language` | `auto` | Idioma da fala; `auto` segue o idioma do sistema |
| `silence` | `1.5` | Segundos de silêncio que encerram a gravação |
| `max` | `75` | Duração máxima de uma gravação, em segundos (até 90) |
| `wait` | `10` | Segundos de espera pela primeira palavra |
| `sound` | `on` | Sinal sonoro ao abrir e ao fechar o microfone |
| `notify` | `on` | Avisos na área de trabalho |
| `prompt` | vazio | Palavras que o Whisper deve esperar, como nomes e jargão |
| `continuous` | `off` | Conversa contínua |
| `reply_wait` | `30` | Na conversa contínua, segundos de espera pela próxima fala (até 120) |

`mic.sh config` mostra tudo, com as variáveis de ambiente equivalentes.

## Velocidade

A transcrição roda enquanto você fala, então a espera depois da última palavra não cresce com o tamanho da fala. Medido num notebook i7 de quatro núcleos, sem placa de vídeo:

| Modelo | Espera depois de falar | Qualidade em português |
| --- | --- | --- |
| `base` com `silence 1` | 0,9 s | Erra palavras comuns |
| `small` (padrão) | 1,7 s | Boa; erra nomes próprios e termos técnicos |
| `large-v3-turbo` | 8,5 s | A melhor |

Se a demora vier depois disso, é a resposta do modelo: `/clear`, `/effort low`, `/fast` ou `/model sonnet` resolvem, nessa ordem de efeito.

## Privacidade

- O áudio é transcrito na sua máquina e não vai para servidor algum. Só o texto entra na conversa.
- A gravação fica na memória. Ela só vai para o disco durante a transcrição e é apagada em seguida.
- A internet é usada uma vez, na instalação.
- O microfone ouve o ambiente inteiro; na conversa contínua ele reabre depois de cada resposta. O Claude ignora o que claramente não é com ele e pede confirmação digitada antes de qualquer ação destrutiva.

## Problemas

`~/.claude/skills/mic/mic.sh doctor` mostra o microfone em uso, o nível medido e o estado da instalação. O tempo de cada etapa da última gravação fica em `~/.local/share/mic-skill/mic.log`. No Windows, rode esses comandos no Git Bash.

Para desinstalar, apague `~/.claude/skills/mic`, `~/.claude/skills/mic-config` e `~/.local/share/mic-skill`.

## English

`/mic` records your microphone until you stop talking, transcribes the speech locally with faster-whisper and gives the text to Claude Code as your prompt. `/mic-config` picks the microphone and adjusts model, language and timings. Install with `npx skills add Davizuks/mic-skill -g`. Tested on Linux; macOS and Windows (through Git Bash) are implemented but not yet run on those systems.

[MIT](LICENSE)
