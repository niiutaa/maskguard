---
description: "Open a file with private data hidden before Claude sees it"
argument-hint: "<file>"
---
Open this file with maskguard's `read_masked` tool: $ARGUMENTS

Use the full path. Never open the file with Read, cat or any other tool, not even to check it. If the answer says there are more parts, read the ones you need. The tool belongs to the `maskguard-files` server. If it isn't available, say that the maskguard program isn't connected on this computer yet, that this plugin's README explains the one-time setup, and stop. Don't open the file any other way.

Then say in one or two sentences what the file is and how many private values are hidden, and ask what to do with it, unless the user already said.
