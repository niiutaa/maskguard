---
description: "Business mode: disguise money amounts in this session, so that Claude can still analyse a report (on / off)"
argument-hint: "on | off"
---
<!-- maskguard runs this command locally in its UserPromptSubmit hook and blocks the prompt,
     so neither the command nor its output reaches the model. This body is only seen if
     that hook is not active. -->
The user ran `/maskguard:business`, but maskguard's local command hook did not handle it, so the hook is probably not running in this session. Tell the user, in one or two sentences, that maskguard's hooks don't seem to be active here (they run in Claude Code and the Code tab of the Claude desktop app, not in Claude chat), and that maskguard commands run only on their own computer. Do not run any commands or tools yourself, and do not repeat any values from the arguments.
