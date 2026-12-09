# mic-skill

Fale com o Claude Code em vez de digitar. O comando `/mic` grava o seu microfone, transcreve a fala **na sua máquina** com o Whisper e entrega o texto ao Claude como se você tivesse digitado.

```
> /mic
  🔔 Gravando. Pode falar.
  "cria um teste para a função de login e roda a suíte"

● Entendi: "cria um teste para a função de login e roda a suíte"
  …
```

## Como funciona

1. Você digita `/mic`.
2. Toca um sinal de duas notas subindo e aparece um aviso "Gravando. Pode falar." A gravação começa na hora, antes de o Claude ser chamado.
3. Você fala. Depois de 1,5 s de silêncio a gravação para sozinha e toca o sinal descendo.
4. O áudio é transcrito localmente pelo [faster-whisper](https://github.com/SYSTRAN/faster-whisper), em segundo plano, enquanto você ainda fala. Quando o silêncio fecha, o texto já está pronto ou quase.
5. Assim que o texto fica pronto, um aviso na área de trabalho mostra o que foi ouvido ("Ouvi: …"), antes mesmo de o Claude responder.
6. O Claude escreve em uma linha o que entendeu, antes de qualquer outra coisa, e segue com o pedido.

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
- Python 3.9 ou mais novo, com o módulo `venv`.
  - Debian e Ubuntu: `sudo apt install python3-venv`.
  - Windows: instale pelo [python.org](https://www.python.org/downloads/) marcando "Add python.exe to PATH".
- Linux: PipeWire (`pw-record`) ou ALSA (`arecord`).
- Windows: [Git for Windows](https://git-scm.com/download/win). A skill roda pelo Git Bash; sem ele o Claude Code usa o PowerShell e avisa que a skill precisa do bash.
- macOS e Windows: o terminal precisa de permissão para usar o microfone.
  - macOS: Ajustes do Sistema > Privacidade e Segurança > Microfone. O sistema pergunta na primeira gravação; depois de permitir, reinicie o terminal.
  - Windows: Configurações > Privacidade e segurança > Microfone > "Permitir que aplicativos da área de trabalho acessem o microfone".

| Sistema | Situação |
| --- | --- |
| Linux com PipeWire | Testado (Ubuntu, Python 3.14) |
| Linux só com ALSA | Testado em parte: a gravação sim, o fluxo completo não |
| macOS | Implementado, **ainda não executado num Mac** |
| Windows | Implementado, **ainda não executado no Windows** |

No macOS e no Windows a gravação usa o PortAudio (`sounddevice`). Esse gravador foi testado no Linux, mas avisos, sinal sonoro, detecção de idioma e instalação têm código próprio de cada sistema que ainda não rodou de verdade. Se algo falhar, abra uma issue com a saída de `mic.sh doctor`.

## Conversa contínua

Para falar e ouvir em sequência, sem digitar `/mic` a cada mensagem:

```
> /mic-config liga o modo contínuo
```

A partir daí, cada `/mic` vira uma conversa: você fala, o Claude responde, o sinal toca e o microfone reabre sozinho para a próxima fala. Ele fica fechado enquanto o Claude trabalha e responde.

A conversa termina quando você:

- fica em silêncio por 30 s depois de uma resposta (opção `reply_wait`);
- diz que acabou ("pode parar", "chega");
- aperta Esc.

Ela também termina se o Claude ouvir algo que claramente não é com ele, para que um vídeo tocando não mantenha o microfone aberto, e quando ele precisa de uma confirmação por escrito.

Para usar uma vez só, sem mudar a configuração: `/mic conversa`. Para desligar: `/mic-config desliga o modo contínuo`.

Uma mensagem digitada no meio da conversa pode fazer o Claude Code voltar a pedir permissão para reabrir o microfone; se isso acontecer, digite `/mic` de novo.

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
| `silence` | `1.5` | Segundos de silêncio que encerram a gravação. Mais tolera pausas para pensar; menos só ajuda com um modelo mais rápido (veja abaixo) |
| `max` | `75` | Duração máxima de uma gravação, em segundos (até 90) |
| `wait` | `10` | Segundos de espera pela primeira palavra |
| `sound` | `on` | Sinal sonoro no início e no fim |
| `notify` | `on` | Avisos na área de trabalho: um quando a gravação começa e outro com o que foi ouvido, que substitui o primeiro |
| `prompt` | vazio | Palavras que o Whisper deve esperar, como nomes e jargão do projeto |
| `continuous` | `off` | Conversa contínua: o microfone reabre depois de cada resposta |
| `reply_wait` | `30` | Na conversa contínua, segundos de espera pela sua próxima fala (até 120) |

Cada opção também aceita uma variável de ambiente, que vence o arquivo de configuração: `MIC_MODEL`, `MIC_LANG`, `MIC_SILENCE`, `MIC_MAX`, `MIC_WAIT`, `MIC_SOUND`, `MIC_NOTIFY`, `MIC_PROMPT`, `MIC_CONTINUOUS`, `MIC_REPLY_WAIT`.

Para um arranjo de áudio fora do comum, `MIC_CAPTURE_CMD` substitui o gravador por qualquer comando que escreva áudio PCM de 16 kHz, mono, 16 bits, na saída padrão.

### Velocidade e modelo

O que você espera depois de parar de falar é o maior entre dois tempos: o silêncio configurado e a transcrição do último trecho, que começa 0,3 s depois da última palavra. Trechos anteriores já foram transcritos enquanto você falava, então uma fala de um minuto espera o mesmo que uma de cinco segundos.

Medido em um notebook com processador Intel i7 de quatro núcleos, sem placa de vídeo dedicada, com uma fala de 5 s:

| Modelo | Tamanho | Transcrição do trecho | Espera depois de falar | Qualidade em português |
| --- | --- | --- | --- | --- |
| `base` | 140 MB | 0,5 s | 0,9 s com `silence 1` | Erra palavras comuns |
| `small` (padrão) | 460 MB | 1,4 s | 1,7 s | Boa; erra nomes próprios e termos técnicos |
| `large-v3-turbo` | 1,6 GB | 5,4 s | 8,5 s | A melhor |

Com o `small`, baixar `silence` para menos de 1,5 não adianta: o limite passa a ser a transcrição. Para respostas mais rápidas, use `base` com `silence 1` e aceite mais erros. O `large-v3-turbo` só compensa em máquina mais forte. Como o Claude lê a transcrição com o contexto da conversa, os erros do `small` costumam não atrapalhar.

Depois de trocar o modelo, rode `mic.sh setup` para baixá-lo. O arquivo `mic.log` registra o tempo de cada etapa da última gravação.

### Quando a demora é a resposta do Claude

A skill entrega o texto cerca de meio segundo depois do silêncio final. Se a espera vem depois disso, é o turno do modelo, e o que resolve são ajustes do próprio Claude Code:

- **Conversa longa**: cada mensagem reenvia a conversa inteira. `/clear` ou uma sessão nova deixa o próximo `/mic` bem mais rápido.
- **Esforço**: `/effort low` reduz o tempo de raciocínio em trocas rápidas.
- **Modo rápido**: `/fast` deixa os modelos compatíveis até 2,5 vezes mais rápidos, com custo maior por token.
- **Modelo**: `/model sonnet` responde mais rápido que os modelos maiores.

Medido num projeto vazio, com uma pergunta de uma frase: 2,2 s de resposta com o Fable 5.2 no esforço padrão, 0,9 s com esforço baixo e 0,7 s com o Sonnet 5.5.

## Privacidade

- O áudio fica na memória e é transcrito na sua máquina. Nada é enviado a servidor algum; só o texto transcrito entra na conversa com o Claude, como qualquer mensagem digitada.
- A gravação só vai para o disco (`~/.local/share/mic-skill/last.wav`) enquanto é transcrita, e é apagada em seguida. Se a transcrição falhar, ela fica lá para `mic.sh retry` e é apagada depois de transcrita.
- A internet é usada uma vez, na instalação, para baixar os pacotes do PyPI e o modelo do Hugging Face.
- Na conversa contínua o microfone reabre depois de cada resposta e escuta o ambiente por até 30 s (`reply_wait`) à espera da sua fala. Prefira um headset e um lugar sem outras vozes.
- O microfone ouve o ambiente inteiro. O Claude é instruído a ignorar o que claramente não é com ele e a pedir confirmação por escrito antes de ações destrutivas, porque uma palavra mal transcrita não é uma decisão sua.

## Limites

- Uma gravação tem no máximo 75 s por padrão e 90 s no limite. O Claude Code encerra em 2 minutos os comandos que uma skill executa ao ser chamada, e esse tempo precisa cobrir a gravação e a transcrição.
- A gravação para por silêncio; não há tecla para encerrar. Quem faz pausas longas para pensar pode aumentar `silence`.
- Enquanto grava e transcreve, o terminal não mostra nada. O retorno vem pelo sinal sonoro e pelos avisos do sistema: "Gravando" no início e o texto ouvido no fim, um substituindo o outro, sem acumular na bandeja.

## E o `/voice` do Claude Code?

O Claude Code tem [ditado por voz embutido](https://code.claude.com/docs/en/voice-dictation), com tecla de falar. Segundo a documentação, ele envia o áudio aos servidores da Anthropic para transcrever e exige login com conta claude.ai. Esta skill é a alternativa para quem quer transcrição local ou usa o Claude Code com chave de API, Bedrock ou Vertex.

## Problemas

```bash
~/.claude/skills/mic/mic.sh doctor
```

Mostra o sistema, o microfone em uso, o nível medido em dois segundos e se o modelo está instalado. O registro da última execução, com o tempo de cada etapa, fica em `~/.local/share/mic-skill/mic.log`.

No Windows, rode os comandos desta página no Git Bash.

## Desinstalar

```bash
rm -rf ~/.claude/skills/mic ~/.claude/skills/mic-config ~/.local/share/mic-skill
rm -rf ~/.cache/huggingface/hub/models--Systran--faster-whisper-small
```

## English summary

`/mic` is a Claude Code skill that records your microphone until you stop talking, transcribes the speech locally with faster-whisper, and gives the text to Claude as your prompt. `/mic-config` picks the microphone and adjusts the model, language and timings. Install with `npx skills add Davizuks/mic-skill -g`; the first `/mic` sets up the engine (about 900 MB, once). Tested on Linux with PipeWire. macOS and Windows (through Git Bash) are implemented but have not been run on those systems yet.

## Licença

[MIT](LICENSE)
