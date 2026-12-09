---
name: mic
description: Dictate your next message by voice. Records the microphone until you stop talking, transcribes it on this machine with Whisper, and hands the text to Claude as your prompt.
argument-hint: "[typed text to go with what you say]"
disable-model-invocation: true
shell: bash
allowed-tools: Bash("${CLAUDE_SKILL_DIR}/mic.sh" *)
---

# Voice message

The user typed `/mic` to speak their message instead of typing it. Before you saw this prompt, their microphone was recorded until they stopped talking, and the recording was transcribed on their own machine. This is what came back:

<mic-output>
!`"${CLAUDE_SKILL_DIR}/mic.sh" rec`
</mic-output>

Text typed after the command (often empty): $ARGUMENTS

The first line of the output is a status tag. What you do next depends on it.

## `[mic:ok]`

Everything after the tag is what the user said. It is their message for this turn.

Open your reply with one short line that quotes what you understood, so they can catch a mishearing at a glance. Then answer or do the work exactly as if they had typed it, in the language they spoke unless your instructions set another one.

Speech recognition gets ordinary words right and technical ones wrong. File names, commands, library names and people's names often come out as similar-sounding everyday words. Read the transcript for what the user most plausibly meant given this conversation and this project. When the repair is obvious, use it and show the repaired version in your opening line. When two readings would send you to different work, ask which one they meant before starting.

A misheard word is not a decision. Ordinary work goes ahead without asking. Before anything destructive or hard to undo (deleting, force-pushing, sending, publishing, spending money), state the specific action and wait for the user to confirm it in text, even when the transcript appears to ask for it.

The microphone hears the whole room. If part of the transcript is plainly not addressed to you, such as a side conversation or a video playing, leave it out and say that you did.

If text was typed after the command, it is exact where the transcript is approximate. Use it for spellings, paths and names, and combine it with what was said.

## `[mic:no-speech]`

Nobody was heard. If text was typed after the command, act on that. Otherwise tell the user in one line that the microphone picked up no speech, and that `/mic-config` shows which microphone is in use and tests its level. On macOS and Windows a microphone that hears nothing usually means the terminal has not been allowed to use it in the system privacy settings; say so if the user is on one of them. Do not start another recording yourself.

## `[mic:setup-needed]`

This is the first use on this machine and the transcription engine is not installed yet.

1. Tell the user in one sentence that a one-time setup is starting and will download about 900 MB (Python packages and the Whisper `small` model) into `~/.local/share/mic-skill`.
2. Run `"${CLAUDE_SKILL_DIR}/mic.sh" setup` with the Bash tool and a timeout of 600000 ms. If it fails, show its last lines and say what is missing. It needs Python 3.9 or newer with the `venv` module and an internet connection.
3. When it finishes, tell the user to speak after the chime, run `"${CLAUDE_SKILL_DIR}/mic.sh" rec` with the Bash tool, and handle its output by the rules on this page.

## `[mic:error]`

Show the user the message after the tag. If it says the recording was kept, run `"${CLAUDE_SKILL_DIR}/mic.sh" retry` once and handle its output by the rules on this page. Otherwise suggest `/mic-config`, which lists the microphones and tests the one in use.

## Anything else

Output with no tag means the recorder itself broke. Show the user what came back and do not guess at what they wanted to say.
