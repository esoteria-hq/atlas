# Cloud apps extend task-private display control

Extend Atlas's native graphical control to document, spreadsheet and file-management apps on the rep's cloud computer. These workflows use the existing task-private display authority, observation/focus checks and protected Take over / explicit Hand back; they do not grant graphical control of the rep's Device. This expands the initial terminal/editor-only scope of `2026-10-10-native-apps-use-task-private-display-capabilities.md` while preserving task isolation, rather than giving ordinary terminal commands unrestricted display credentials. New native credential dialogs and result capture need protection before the broader apps are enabled.

Debian's LibreOffice registry lives under `/etc/libreoffice`; graphical sandboxes mount that
public configuration and `/etc/fonts` read-only. The graphical launch enables LibreOffice's
accessibility bridge so the credential guard can verify its surfaces. Missing accessibility
metadata continues to refuse capture and input. Terminal-owned private app caches are removed
by the drained terminal runner before the service deletes the task's remaining folders.
The GTK2 file manager also requires `libgail-common`, installed with the graphical baseline,
so its accessibility root exists before the credential guard inspects it.
