# Native desktop appearance is provisioned

The approved cloud-computer appearance uses installed Linux applications: Chrome, Xfce
Terminal, Thunar Files, Mousepad Editor and LibreOffice. Provisioning and release updates install
an original generated blue-wave wallpaper, real package icons, public GTK/Xfce defaults and
Openbox window placement. The installed window-manager configuration keeps normal window
controls; direct Execute actions and desktop root menus are removed so application launch
stays behind the private dock protocol. Editor joins the private dock launch protocol. GTK reads public
configuration from the existing read-only `/opt/cloud-computer` mount via XDG_CONFIG_DIRS;
individual preferences remain task-local. Native app launches use a private D-Bus session inside
the existing sandbox, so Thunar/Xfconf and other activated helpers cannot escape the launch
namespace or reuse an app with stale Project mounts. AT-SPI retains the explicit task display
bus capability for the existing metadata audit. No additional host configuration is mounted.

The native terminal remains an unverifiable credential surface. Replacing Xterm with Xfce
Terminal does not authorize automated terminal observation, teaching, root screenshots or
Hand back with a terminal left open. The rep opens it privately and explicit Hand back closes
rep-launched apps. Thunar remains bound to its task's sandbox, display, accessibility bus and
selected Project mounts. Display cookies and service sockets retain their existing isolation.
The new defaults do not replace app UI with renderer replicas.

Atlas's normal Screen keeps a compact 16:10 box at the top with blank space below and no
second tool-step feed. Expand fits the display into the available page. Connection, recovery
and private-control notices remain. Actual pixels are verified in the isolated Atlas app on its disposable
computer; a generated concept is never presented as installation evidence.
