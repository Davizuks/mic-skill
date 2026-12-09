---
name: mic-config
description: Choose which microphone /mic records from, test it, and adjust its settings (Whisper model, language, silence timeout, chime, notification, conversation mode). Use when the user types /mic-config or asks to list, change or test the microphone or settings that /mic uses.
argument-hint: "[what to change, such as 'use the webcam microphone']"
allowed-tools: Bash("${CLAUDE_SKILL_DIR}/../mic/mic.sh" *)
---

# Configure /mic

The user wants to see or change how `/mic` records and transcribes. Their request, which may be empty: $ARGUMENTS

Everything goes through one script that belongs to the `mic` skill, installed next to this one:

```
"${CLAUDE_SKILL_DIR}/../mic/mic.sh" <action>
```

If that file does not exist, the `mic` skill is not installed beside this one. Tell the user to install both skills from the same repository and stop.

| Action | What it does |
| --- | --- |
| `devices` | Lists the microphones, numbered, marking the system default and the one in use |
| `set device <number>` | Records from that microphone from now on |
| `set device default` | Goes back to following the system default |
| `config` | Shows every setting, its value and what it means |
| `set <option> <value>` | Changes a setting; `set <option> default` restores it |
| `doctor` | Records two seconds to measure the microphone level and checks the installation |
| `setup` | Installs the engine and downloads the configured model; give it a 600000 ms timeout |

If an action prints `[mic:setup-needed]`, the engine is not installed yet. Say that the one-time setup downloads about 900 MB, run `setup`, then repeat the action.

## Choosing a microphone

Run `devices`. If the request names one microphone on the list without ambiguity, select it. Otherwise show the numbered list and ask which one they want, with your question tool if you have one.

After selecting, run `doctor` and report the level it measured. The two-second recording exists only to measure the peak level; it is not transcribed or kept. Tell the user that before you run it. A peak reported as silent means the microphone is muted, is not the one they are speaking into, or, on macOS and Windows, that the terminal has not been allowed to use it; `doctor` prints the setting to change.

When the request is empty, run `devices` and `config`, summarise what is in use in a few lines, and ask what they want to change.

## Choosing a model

`small` is the default: about 460 MB, and on a four-core laptop processor it transcribes a stretch of speech in about a second and a half. `large-v3-turbo` makes fewer mistakes, weighs about 1.6 GB and takes about four times as long, which the user feels as a wait of several seconds without a strong machine. `base` (about 140 MB) takes half a second and gets common words wrong more often. After `set model <name>`, run `setup` so the model is downloaded now and not during the next recording.

## Conversation mode

`set continuous on` makes `/mic` a conversation: after each answer the microphone reopens by itself, with a chime, and waits `reply_wait` seconds (30 by default, 120 at most) for the user to start talking. It ends when they stay silent that long, say they are done, or press Esc. `set continuous off` goes back to one message per `/mic`.

When you turn it on, tell the user two things. The microphone will be listening to the room for up to `reply_wait` seconds after every answer, so a video or other people talking can end up as a message; a headset in a quiet room avoids that. And the next `/mic` starts in this mode, with nothing more to type.

## Speed

After the user stops talking, the wait is the larger of two times: the `silence` setting (1.5 seconds by default) and the transcription of the last stretch, which starts 0.3 seconds after the last word. Earlier stretches are transcribed while the user is still speaking, so long recordings wait no longer than short ones.

With `small`, the last stretch takes about 1.4 seconds on a four-core laptop processor, so lowering `silence` below 1.5 gains nothing. For someone who wants it faster, set `model base` and `silence 1`: the wait drops to about a second and the transcript has more mistakes. Someone who gets cut off while pausing to think should raise `silence`. The log at `~/.local/share/mic-skill/mic.log` shows how long each step of the last recording took; read it before guessing where the time went.

## When the answer is what feels slow

The recorder hands the text over within about half a second of the closing silence; `mic.log` shows it. If the wait is after that, it is the model's turn that is slow, and the settings above will not help. What does, in the order to try:

1. A long conversation is slow on every message. `/clear`, or a new session, makes the next `/mic` answer in a second or two.
2. `/effort low` cuts the thinking time for quick exchanges; `/effort` with no argument shows the current level.
3. `/fast` makes supported models about two and a half times faster at a higher price per token.
4. `/model sonnet` or `/model haiku` answers faster than the largest models.

These are Claude Code settings, not settings of this skill, so tell the user the command to type; do not try to set them through `mic.sh`.

## Language

`auto` uses the language of the system locale unless that locale is English, in which case Whisper detects the language of each recording. A code such as `pt` or `en` forces that language, which is more reliable for short phrases. `detect` always lets Whisper guess.

## Answering

Finish with one or two lines saying what is in use now. Do not paste the raw output unless the user asked to see it.
