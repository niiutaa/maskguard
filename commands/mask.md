---
description: "Add a mask to the held request: TEXT or SEG:START-END [--type TYPE]"
argument-hint: "<text | seg:start-end> [--type TYPE]"
---
<!-- maskguard runs this command locally in its UserPromptSubmit hook and blocks the prompt,
     so neither the command nor its output reaches the model. This body is only seen if
     that hook is not active. -->
The user ran `/maskguard:mask`, but maskguard's local command hook did not handle it, so the hook is probably not running in this session. Tell the user, in one or two sentences, that this command is meant to run on their machine only, and that they can run it in a terminal from the maskguard plugin folder as `scripts/maskguard mask` followed by the same arguments. Do not run any commands or tools yourself, and do not repeat any values from the arguments.
