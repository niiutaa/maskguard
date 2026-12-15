---
description: "List this session's placeholders (values only with --reveal, shown only to you)"
argument-hint: "[--reveal]"
---
<!-- maskguard runs this command on the user's computer (through its UserPromptSubmit hook and the
     maskguard helper) and blocks the prompt, so neither the command nor its output reaches the model.
     This body is only seen if that hook is not active. -->
The user ran `/maskguard:vault`, but maskguard's hook did not handle it, so maskguard is probably not active in this session. Tell the user, in one or two sentences, that maskguard commands run only on their own computer through the maskguard helper, and that they can check it with `maskguard-helper status` in a terminal. Do not run any commands or tools yourself, and do not repeat any values from the arguments.
