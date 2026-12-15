---
description: "Show placeholder types and counts (values only with --reveal, shown only to you)"
argument-hint: "[--reveal]"
---
<!-- maskguard runs this command locally in its UserPromptSubmit hook and blocks the prompt,
     so neither the command nor its output reaches the model. This body is only seen if
     that hook is not active. -->
The user ran `/maskguard:vault`, but maskguard's local command hook did not handle it, so the hook is probably not running in this session. Tell the user, in one or two sentences, that this command is meant to run on their machine only, and that they can run it in a terminal from the maskguard plugin folder as `scripts/maskguard vault` followed by the same arguments. Do not run any commands or tools yourself, and do not repeat any values from the arguments.
