---
description: "Save a masked copy of a file next to it"
argument-hint: "<file>"
---
Make a masked copy of this file with maskguard's `mask_file` tool: $ARGUMENTS

Use the full path, and don't open the original yourself. If the tool isn't available or doesn't answer, say that the maskguard helper isn't running or set up on this computer (`maskguard-helper status` in a terminal shows it) and stop. Don't open the file any other way.

Tell the user where the copy is, and that they should look it over before sharing it, because names in free text are easily missed.
