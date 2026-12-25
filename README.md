<p align="center">
  <img src="docs/hero.svg" width="100%" alt="A keyboard and a taskbar. While Claude works, the keyboard is blue and a card names each step. When Claude has a question, both turn orange and the card shows the question. When it is done, both turn green. With three agents, the keys 1, 2 and 3 have their own colors.">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.9%2B-3c78ff" alt="Python 3.9 or newer">
  <img src="https://img.shields.io/badge/dependencies-none-1f9d4d" alt="No dependencies">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-ff5a0a" alt="MIT license"></a>
  &nbsp;·&nbsp; <a href="README.tr.md">Türkçe</a>
</p>

You give an agent a task and turn to something else. Ten minutes later you check, and it has been waiting for nine of them, with one small question.

**Nudgelight tells you at once.** The keyboard under your hands turns orange, and a card in the taskbar shows the question. Works with Claude Code, Codex, Antigravity and Gemini CLI, all at the same time.

## What you see

| Light | Meaning |
|---|---|
| 🔵 The color of the agent | It is working. Claude is blue, Codex pink, Antigravity turquoise, Gemini purple. |
| 🟠 **Orange** | It needs you: a question or a permission. After three minutes it breathes faster. |
| 🟢 Green, for 10 seconds | It has finished. |
| ⚪ White | Nothing is running. |

The colors breathe slowly and never go below 40 % brightness, so you can always read your keys.

On Windows, a card in the taskbar says it in words:

<p align="center"><img src="docs/taskbar.png" width="470" alt="Three cards in the taskbar. The first shows the current step and that two of four steps are done. The second is orange and shows the question that waits. The third is green and shows the result. A panel above the first card lists the whole plan."></p>

- **What it is doing**, and how far its plan is
- **What it asks**, so you know if it can wait
- **What came out**, in one sentence
- Point at a card to read everything. **Click it to open that session.**

## Install

```
pip install git+https://github.com/tahirdeniz/nudgelight
nudgelight demo
nudgelight install claude
```

`demo` shows every state on your lights. `install` connects an agent: `claude`, `codex`, `antigravity` or `gemini`. In Codex, type `/hooks` once to trust the new hook.

That is all. The light starts by itself when an agent starts to work, and leaves ten minutes after the last one has stopped.

If your terminal does not find `nudgelight`, use `python -m nudgelight`.

## Which lights

| Your lights | How they connect |
|---|---|
| **Keyboards, mice, fans and strips from many brands** | Through [OpenRGB](https://openrgb.org), which controls devices from Razer, Corsair, SteelSeries, ASUS and many others. Open its *SDK Server* tab and press *Start Server*. Nudgelight finds the rest. |
| **Logitech G213** | Directly, without G HUB or OpenRGB. Needs `pip install hidapi`. |
| **No RGB lights, or a keyboard OpenRGB does not know** | On Windows, the taskbar cards are all you need. On macOS and Linux, a thin strip of light along the top edge of the screen. |

**Several agents?** On keyboards that can light single keys, the keys <kbd>1</kbd> to <kbd>9</kbd> show one session each, in the top row and on the number pad. `nudgelight status` lists the numbers.

## Which agents

| | Claude Code | Codex | Antigravity | Gemini CLI |
|---|:---:|:---:|:---:|:---:|
| Working and finished | ✅ | ✅ | ✅ | 🧪 |
| The current step | ✅ | ✅ | ✅ | 🧪 |
| A question at the end | ✅ | ✅ | ✅ | 🧪 |
| A question during the work | ✅ | 🧪 | 🧪 | – |
| A permission request | 🧪 | 🧪 | – | 🧪 |
| Progress of the plan | ✅ | 🧪 | – | – |
| A click opens it | ✅ desktop app | 🧪 terminal | 🧪 terminal | 🧪 terminal |

✅ seen in a live session &nbsp; 🧪 written from the documentation, waiting for someone to try it &nbsp; – the agent does not report it

## What did they do for you?

```
nudgelight story
```

<p align="center"><img src="docs/story.png" width="520" alt="A poster. Each line is a day from midnight to midnight, with hills where agents worked and orange marks where a question waited. Headline: Worked 272 hours. Waited 56 hours for you."></p>

Each line is a day. The hills are sessions of Claude Code at work, the orange parts are questions that waited for your answer. Pick a day and press play: the page runs through its 24 hours in 40 seconds, **and your keyboard plays them in light.**

The poster has no names and no text in it, so you can share it. The one above is made of invented data.

## How it works

```mermaid
flowchart LR
    A[Claude Code] & B[Codex] & C[Antigravity] & D[Gemini CLI] -->|hook| E[(~/.nudgelight)]
    E --> F[light]
    F --> G[keyboard]
    F --> H[taskbar cards]
```

All four agents can call a program when something happens. Nudgelight's hook writes down the state and is gone after about a tenth of a second. A small background process reads it and moves the lights. It is plain Python without dependencies.

## Your data stays yours

- **Nothing leaves your computer.** The only connection is to OpenRGB, on your own machine.
- **What you write is never saved.** For the card, the hook keeps one line (the current step, the question, or the first sentence of the result), the steps of the plan, and which folder and session it belongs to. All of it stays in `~/.nudgelight`, and each new line replaces the last.
- **Commands are cut** to the name of the program, because the rest may hold a password.
- `story` reads only the times in the transcripts that Claude Code keeps on your computer, and the cards read the title of the session there.

## Commands and settings

| Command | What it does |
|---|---|
| `nudgelight demo` | Shows all states on your lights |
| `nudgelight status` | Lists the sessions with their numbers |
| `nudgelight story --days 30` | The poster for a shorter time |
| `nudgelight install claude --file path/to/settings.json` | Connects a single project |
| `nudgelight uninstall claude` | Removes the hook and leaves your other settings as they are. Do this before you delete `~/.nudgelight`. |
| `nudgelight stop` | Turns the light off until the next `install` or `run` |

Run `install` again after an update. Settings are optional and live in `~/.nudgelight/settings.json`:

```json
{
  "lights": "g213,taskbar",
  "colors": { "claude": "#3c78ff", "waiting": "#ff5a0a", "rest": "#ffffff" }
}
```

`lights` is `auto` or a list of `openrgb`, `g213`, `taskbar` and `screen`. `rest` is the color the G213 gets back, because it cannot tell which one it had. Sessions that a program starts with `claude -p` or the SDK are left out, unless you set `NUDGELIGHT_ALL=1`.

## You can help

Nudgelight is new. This is what has been tried, and what has not:

| Where | How far |
|---|---|
| Windows 11, Logitech G213, taskbar cards | In use while this was built |
| **OpenRGB** | Tested against a stand-in server that follows its documentation. **Not yet tried on a real device.** |
| Windows 11 with the taskbar icons on the left | The cards should appear next to the clock. Not yet tried. |
| Windows 10, macOS, Linux | Not yet tried |
| Opening a terminal with a click | Only tried with a test window |

**Do you have an RGB keyboard?** Run `nudgelight demo` and [tell me what happened](https://github.com/tahirdeniz/nudgelight/issues/new). That is the most useful thing you can do for this project right now.

To add a light, write a class with `connect`, `show`, `rest` and `close`. [screen.py](nudgelight/lights/screen.py) is a short example. The tests run with `python -m unittest discover -s tests`.

## License

[MIT](LICENSE). Not affiliated with Anthropic, OpenAI, Google, Logitech or OpenRGB.
