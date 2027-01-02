"""A command bar in the middle of the screen. It stays in text mode until Esc.

Enter hides the bar and prints the command; any line on stdin shows it again.

Try it on its own with: /usr/bin/python3 textbar.py
"""
import os
import sys
from ctypes import CDLL


def main() -> None:
    CDLL("libgtk4-layer-shell.so")  # must load before GTK
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Gtk4LayerShell", "1.0")
    from gi.repository import Gdk, GLib, Gtk
    from gi.repository import Gtk4LayerShell as Layer

    Gtk.init()
    loop = GLib.MainLoop()
    window = Gtk.Window()
    Layer.init_for_window(window)
    Layer.set_namespace(window, "julia-textbar")
    Layer.set_layer(window, Layer.Layer.OVERLAY)
    Layer.set_keyboard_mode(window, Layer.KeyboardMode.EXCLUSIVE)

    entry = Gtk.Entry(placeholder_text="Tell Julia…  (Enter to run, Esc to leave text mode)")
    entry.set_size_request(640, -1)

    def submit(widget) -> None:
        text = widget.get_text().strip()
        if text:
            widget.set_text("")
            window.set_visible(False)  # your window gets the keyboard while it runs
            print(text, flush=True)

    def show_again(fd, _condition) -> bool:
        if not os.read(fd, 1024):  # Julia has quit
            loop.quit()
            return False
        window.present()
        entry.grab_focus()
        return True

    def pressed(_controller, key, _code, _state) -> bool:
        if key == Gdk.KEY_Escape:
            loop.quit()
            return True
        return False

    entry.connect("activate", submit)
    keys = Gtk.EventControllerKey()
    keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    keys.connect("key-pressed", pressed)
    window.add_controller(keys)
    window.set_child(entry)

    style = Gtk.CssProvider()
    style.load_from_data(
        b"window { background: transparent; }"
        b"entry { background: #0b1020; color: white; font-size: 20px; padding: 14px 18px;"
        b" border: 2px solid #38bdf8; border-radius: 14px; }")
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(), style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    GLib.io_add_watch(sys.stdin.fileno(), GLib.PRIORITY_DEFAULT,
                      GLib.IOCondition.IN | GLib.IOCondition.HUP, show_again)
    window.present()
    entry.grab_focus()
    loop.run()


if __name__ == "__main__":
    main()
