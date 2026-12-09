# mic-skill

Fale com o Claude Code em vez de digitar. O comando `/mic` grava o seu microfone, transcreve a fala **na sua máquina** com o Whisper e entrega o texto ao Claude como se você tivesse digitado.

```
> /mic
  🔔 Gravando. Pode falar.
  "cria um teste para a função de login e roda a suíte"
  🔔 Transcrevendo…

● Entendi: "cria um teste para a função de login e roda a suíte"
  …
```

## Como funciona

1. Você digita `/mic`.
2. Toca um sinal e aparece a notificação "Gravando. Pode falar." A gravação começa na hora, antes de o Claude ser chamado.
3. Você fala. Depois de 2,5 s de silêncio a gravação para sozinha.
4. O áudio é transcrito localmente pelo [faster-whisper](https://github.com/SYSTRAN/faster-whisper).
5. O Claude repete em uma linha o que entendeu e segue com o pedido.

Dá para completar a fala com texto: em `/mic o arquivo é src/auth/login.ts`, o que foi digitado vale como grafia exata de nomes e caminhos.

## Instalação

Com o [instalador de skills](https://skills.sh):

```bash
npx skills add Davizuks/mic-skill -g
```

O `-g` instala para o seu usuário, em `~/.claude/skills`, e as skills valem em qualquer projeto. Sem ele, a instalação fica só no projeto atual, em `.claude/skills`; nesse caso troque `~/.claude/skills` por `.claude/skills` nos comandos desta página.

Ou manualmente:

```bash
git clone https://github.com/Davizuks/mic-skill.git
mkdir -p ~/.claude/skills
cp -r mic-skill/skills/mic mic-skill/skills/mic-config ~/.claude/skills/
```

Instale as duas pastas juntas: `mic-config` usa o script que fica em `mic`.

No primeiro `/mic` o Claude avisa e instala o motor de transcrição sozinho. É um download único de cerca de 900 MB (pacotes Python e o modelo `small`), guardado em `~/.local/share/mic-skill` e no cache do Hugging Face. Se preferir instalar antes:

```bash
~/.claude/skills/mic/mic.sh setup
```

### Requisitos

- Claude Code.
- `python3` com o módulo `venv` (no Debian e no Ubuntu: `sudo apt install python3-venv`).
- Linux com PipeWire (`pw-record`) ou ALSA (`arecord`).

| Sistema | Situação |
| --- | --- |
| Linux com PipeWire | Testado (Ubuntu, Python 3.14) |
| Linux só com ALSA | Implementado, pouco testado |
| macOS | Implementado com `sounddevice`, **ainda não testado** |
| Windows | Não suportado |

Relatos de uso no macOS são bem-vindos nas issues.

## Escolher o microfone

Por padrão a skill grava do microfone padrão do sistema. Para usar outro:

```
> /mic-config
```

O Claude lista os microfones, pergunta qual você quer e mede o nível do escolhido com uma gravação de dois segundos, que não é transcrita nem guardada. Também dá para pedir direto: `/mic-config usa o microfone da webcam`.

Se o microfone escolhido estiver desconectado, o `/mic` avisa em vez de gravar de outro.

## Configurações

Peça ao `/mic-config` em linguagem natural ("usa o modelo turbo", "espera 4 segundos de silêncio", "desliga o sinal sonoro") ou use o script:

```bash
~/.claude/skills/mic/mic.sh config              # mostra tudo
~/.claude/skills/mic/mic.sh set silence 4       # muda um valor
~/.claude/skills/mic/mic.sh set silence default # volta ao padrão
```

| Opção | Padrão | O que faz |
| --- | --- | --- |
| `device` | padrão do sistema | Microfone usado; escolha pelo número em `mic.sh devices` |
| `model` | `small` | Modelo do Whisper: `tiny`, `base`, `small`, `medium`, `large-v3-turbo` |
| `language` | `auto` | Código do idioma (`pt`, `en`…). `auto` segue o idioma do sistema; se ele for inglês, o Whisper detecta a cada gravação. `detect` sempre detecta |
| `silence` | `2.5` | Segundos de silêncio que encerram a gravação |
| `max` | `75` | Duração máxima de uma gravação, em segundos (até 90) |
| `wait` | `10` | Segundos de espera pela primeira palavra |
| `sound` | `on` | Sinal sonoro no início e no fim |
| `prompt` | vazio | Palavras que o Whisper deve esperar, como nomes e jargão do projeto |

Cada opção também aceita uma variável de ambiente, que vence o arquivo de configuração: `MIC_MODEL`, `MIC_LANG`, `MIC_SILENCE`, `MIC_MAX`, `MIC_WAIT`, `MIC_SOUND`, `MIC_PROMPT`.

Para um arranjo de áudio fora do comum, `MIC_CAPTURE_CMD` substitui o gravador por qualquer comando que escreva áudio PCM de 16 kHz, mono, 16 bits, na saída padrão.

### Qual modelo usar

Medido em um notebook com processador Intel i7 de quatro núcleos, sem placa de vídeo dedicada:

| Modelo | Tamanho | 10 s de fala | 60 s de fala |
| --- | --- | --- | --- |
| `small` | 460 MB | 1,5 s | 3,9 s |
| `large-v3-turbo` | 1,6 GB | 6,6 s | 12 s |

O `small` erra mais em nomes próprios e termos técnicos; como o Claude lê a transcrição com o contexto da conversa, costuma bastar. Depois de trocar o modelo, rode `mic.sh setup` para baixá-lo.

## Privacidade

- O áudio fica na memória e é transcrito na sua máquina. Nada é enviado a servidor algum; só o texto transcrito entra na conversa com o Claude, como qualquer mensagem digitada.
- A gravação só vai para o disco (`~/.local/share/mic-skill/last.wav`) enquanto é transcrita, e é apagada em seguida. Se a transcrição falhar, ela fica lá para `mic.sh retry` e é apagada depois de transcrita.
- A internet é usada uma vez, na instalação, para baixar os pacotes do PyPI e o modelo do Hugging Face.
- O microfone ouve o ambiente inteiro. O Claude é instruído a ignorar o que claramente não é com ele e a pedir confirmação por escrito antes de ações destrutivas, porque uma palavra mal transcrita não é uma decisão sua.

## Limites

- Uma gravação tem no máximo 75 s por padrão e 90 s no limite. O Claude Code encerra em 2 minutos os comandos que uma skill executa ao ser chamada, e esse tempo precisa cobrir a gravação e a transcrição.
- A gravação para por silêncio; não há tecla para encerrar. Quem faz pausas longas para pensar pode aumentar `silence`.
- Enquanto grava, o terminal não mostra nada: os avisos são o sinal sonoro e a notificação do sistema.

## E o `/voice` do Claude Code?

O Claude Code tem [ditado por voz embutido](https://code.claude.com/docs/en/voice-dictation), com tecla de falar. Segundo a documentação, ele envia o áudio aos servidores da Anthropic para transcrever e exige login com conta claude.ai. Esta skill é a alternativa para quem quer transcrição local ou usa o Claude Code com chave de API, Bedrock ou Vertex.

## Problemas

```bash
~/.claude/skills/mic/mic.sh doctor
```

Mostra o sistema, o microfone em uso, o nível medido em dois segundos e se o modelo está instalado. O registro da última execução fica em `~/.local/share/mic-skill/mic.log`.

## Desinstalar

```bash
rm -rf ~/.claude/skills/mic ~/.claude/skills/mic-config ~/.local/share/mic-skill
rm -rf ~/.cache/huggingface/hub/models--Systran--faster-whisper-small
```

## English summary

`/mic` is a Claude Code skill that records your microphone until you stop talking, transcribes the speech locally with faster-whisper, and gives the text to Claude as your prompt. `/mic-config` picks the microphone and adjusts the model, language and timings. Install with `npx skills add Davizuks/mic-skill -g`; the first `/mic` sets up the engine (about 900 MB, once). Tested on Linux with PipeWire; the macOS path is implemented but untested.

## Licença

[MIT](LICENSE)
