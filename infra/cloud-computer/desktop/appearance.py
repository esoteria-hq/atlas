#!/usr/bin/env python3
"""Keep the installed window manager's controls while sizing task apps for the cloud display."""

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

NS = "http://openbox.org/3.4/rc"
ET.register_namespace("", NS)


def configure(folder: Path) -> None:
    """Preserve native window controls; desktop apps launch only through Atlas's guarded dock."""
    tree = ET.parse("/etc/xdg/openbox/rc.xml")
    root = tree.getroot()
    theme = root.find(f"{{{NS}}}theme/{{{NS}}}name")
    if theme is not None:
        theme.text = "Atlas"
    for font in root.findall(f".//{{{NS}}}theme/{{{NS}}}font"):
        for name, value in (("name", "DejaVu Sans"), ("size", "12")):
            field = font.find(f"{{{NS}}}{name}")
            if field is not None:
                field.text = value
    for parent in root.iter():
        for child in list(parent):
            if child.tag != f"{{{NS}}}action":
                continue
            menu = child.find(f"{{{NS}}}menu")
            if child.get("name") == "Execute" or (
                child.get("name") == "ShowMenu" and (menu is None or menu.text != "client-menu")
            ):
                parent.remove(child)
    applications = root.find(f"{{{NS}}}applications")
    if applications is None:
        applications = ET.SubElement(root, f"{{{NS}}}applications")
    for name in (
        "Google-chrome",
        "Chromium",
        "Mousepad",
        "Thunar",
        "Xfce4-terminal",
        "libreoffice-*",
    ):
        app = ET.SubElement(applications, f"{{{NS}}}application", {"class": name, "type": "normal"})
        position = ET.SubElement(app, f"{{{NS}}}position", {"force": "no"})
        for axis in ("x", "y"):
            ET.SubElement(position, f"{{{NS}}}{axis}").text = "center"
        size = ET.SubElement(app, f"{{{NS}}}size")
        ET.SubElement(size, f"{{{NS}}}width").text = "1600"
        ET.SubElement(size, f"{{{NS}}}height").text = "960"
        ET.SubElement(app, f"{{{NS}}}maximized").text = "no"
    tree.write(folder / "openbox.xml", encoding="utf-8", xml_declaration=True)


if __name__ == "__main__":
    configure(Path(sys.argv[1]))
