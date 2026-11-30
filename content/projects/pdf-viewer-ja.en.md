---
title: PDF Viewer (CJK)
summary: A VS Code extension that shows PDFs with Japanese text correctly, in the browser and over Remote-SSH.
order: 20
tags: TypeScript, VS Code, pdf.js
---
Most PDF viewers for VS Code leave Japanese text blank when the fonts aren't embedded. This one ships the character maps and standard fonts, and works in the browser build of VS Code as well as over Remote-SSH.

- Pages render lazily, sharp on HiDPI screens, with selectable text and working links
- Reloads when the file changes, keeping your place
