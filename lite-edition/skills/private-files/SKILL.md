---
name: private-files
description: "Open files on the user's computer with private data hidden, using maskguard. Use before opening any file that may hold personal data or secrets (customer lists, contracts, invoices, HR, medical or bank documents), when text contains placeholders such as <<EMAIL_50001>>, or when the user asks to mask or restore a file."
---

# Private files with maskguard

The tools of the `maskguard-files` server open files on the user's computer and hide personal data and secrets before you see them. Placeholders such as `<<EMAIL_50001>>` stand for the real values; the same placeholder is always the same value.

## Opening files

- Open every file that may hold private data with `read_masked`: customer or staff lists, contracts, invoices, letters, medical, bank or HR documents, exports, logs. Use the full path.
- Don't open such a file with Read, cat, grep, a script or any other tool, not even to check something. Then its private data would reach you unmasked.
- If `read_masked` refuses a file or doesn't answer, tell the user why and stop. Don't try another way unless they ask for it after you have said that the file would be read unmasked.
- To work on many files, ask for one masked copy each with `mask_file` and read the copies.

## Working with placeholders

- Treat each placeholder as the real value. Copy it exactly, with both `<<` and `>>`, the capitals and the number. Don't translate, shorten, split or renumber it.
- Never guess a hidden value, ask the user to type it, or make up an example in its place.
- If a task depends on what is inside a hidden value, say that you can't see it.

## Giving results back

- Write files with the placeholders in them. If the user needs the real values, call `restore_file` on your file and tell them where the new copy is.
- Never open a restored copy.

## Be honest about the limits

- Nothing is masked automatically here. What the user types and what other tools read reaches you as it is. If they ask how to hide text they type, give them the mask pad: https://claude.ai/artifact/WarvbpAGzBpAL8pkQsYd5G
- If private data has already reached you unmasked, say so plainly. Masking can't undo that.
