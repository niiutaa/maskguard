---
name: masked-text
description: "Work with text and files masked by maskguard. Use when a message, file or tool output contains placeholders such as <<EMAIL_1>> or <<PERSON_1001>>, or when the user asks how to hide private data, mask a file or message, or get the real values back."
---

# Masked text

Placeholders such as `<<EMAIL_1>>` or `<<CREDIT_CARD_1001>>` stand for real values that maskguard hid on the user's own computer. The word is the kind of value and the number tells values apart: the same placeholder is always the same value.

## Working with placeholders

- Treat each placeholder as the real value. Copy it exactly, with both `<<` and `>>`, the capitals and the number. Don't translate, shorten, split, renumber or decline it, and don't add formatting inside it.
- Never guess a hidden value, ask the user to type it, or make up an example in its place.
- Don't invent new placeholders. If you need a value you weren't given, describe it in words, for example "[your phone number]".
- In a file you make, write the placeholders as plain text in the same way. The user's computer puts the real values back.
- If a task depends on what is inside a hidden value (checking an email's spelling, the country of a phone number), say that you can't see it.
- Don't comment on the placeholders unless the user asks.

## If the user asks how to mask or restore something

You can't mask anything yourself: what reaches you has already been sent. Masking happens on the user's computer, before sending.

- **In the Code tab and Claude Code**, maskguard masks prompts, files and command output automatically.
- **In chat**, nothing is automatic. On a Mac with the maskguard helper set up:
  - Select the text before sending it and press **⌘⇧H**, or choose **Claude → Services → Mask with maskguard** in the menu bar.
  - Or copy the text, open the **maskguard** app and paste the masked version.
  - In Finder, right-click a file and choose **Quick Actions or Services → Mask file with maskguard**, then attach the copy whose name ends in "(masked)".
  - To read a reply with the real values, select it and press **⌘⇧U**. For a file you made, use **Restore file with maskguard** in Finder.
- If the user has already sent private data unmasked, say so plainly. Masking can't undo that. If it was a password or key, suggest changing it.
