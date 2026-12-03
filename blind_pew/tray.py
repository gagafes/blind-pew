# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Andrey Popovich
# The import order is intentional: GI versions, runtime checks or sys.path
# bootstrap must precede importing their dependent modules.
# ruff: noqa: E402
"""SNI/AppIndicator on panels and an XEmbed tray icon on X11."""
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('AyatanaAppIndicator3', '0.1')
from gi.repository import AyatanaAppIndicator3 as Indicator
from gi.repository import Gdk, Gio, GLib, Gtk
from pathlib import Path
from .i18n import tr

DEFAULT_ICON = 'input-keyboard'
ICON_DIR = Path(__file__).resolve().parents[1] / 'assets' / 'tray'


class Tray:
    def __init__(self, show, hide, retry, quit_app, changed, about, toggle):
        self.changed = changed
        self.toggle = toggle
        self.using_sni = False
        self.stopped = False
        self.host_owner = None
        self.host_proxy = None
        self.xembed = None
        self.country = None
        self.ibus_ready = None
        self.icon_path = None
        self.active = False
        self.menu = Gtk.Menu()
        for label, callback in [(tr('Open Blind Pew'), show), (tr('Hide to tray'), hide)]:
            self._item(label, callback)
        self.menu.append(Gtk.SeparatorMenuItem())
        self.source_item = self._item(tr('Current layout'), None)
        self.status_item = self._item(tr('IBus: checking…'), None)
        self._item(tr('Check and start IBus'), retry)
        self.menu.append(Gtk.SeparatorMenuItem())
        self._item(tr('About'), about)
        self._item(tr('Quit'), quit_app)
        self.menu.show_all()
        self.indicator = Indicator.Indicator.new(
            'blind-pew', DEFAULT_ICON, Indicator.IndicatorCategory.APPLICATION_STATUS)
        self.indicator.set_title('Blind Pew')
        self.indicator.set_menu(self.menu)
        self.indicator.set_status(Indicator.IndicatorStatus.PASSIVE)
        self.indicator.connect('connection-changed', lambda *_: self._changed())
        self.indicator.connect('scroll-event', self._indicator_scroll)
        display = Gdk.Display.get_default()
        if display and 'X11' in display.__gtype__.name:
            self.xembed = Gtk.StatusIcon.new_from_icon_name(DEFAULT_ICON)
            self.xembed.set_visible(False)
            self.xembed.set_tooltip_text('Blind Pew')
            self.xembed.connect('activate', lambda *_: show())
            self.xembed.connect('popup-menu', self._popup)
            self.xembed.connect('notify::embedded', lambda *_: self._changed())
            self.xembed.connect('scroll-event', self._xembed_scroll)
            self.xembed.connect('size-changed', self._size_changed)
        settings = Gtk.Settings.get_default()
        self.theme_handlers = [settings.connect('notify::' + prop, self._refresh_icon)
                              for prop in ('gtk-theme-name', 'gtk-application-prefer-dark-theme')]
        self._refresh_icon()
        self.watch = Gio.bus_watch_name(Gio.BusType.SESSION, 'org.kde.StatusNotifierWatcher',
                                       Gio.BusNameWatcherFlags.NONE,
                                       self._appeared, self._vanished)

    def _item(self, label, callback):
        item = Gtk.MenuItem(label=label)
        if callback is None:
            item.set_sensitive(False)
        else:
            item.connect('activate', lambda *_: callback())
        self.menu.append(item)
        return item

    def _popup(self, icon, button, activate_time):
        self.menu.popup(None, None, Gtk.StatusIcon.position_menu, icon, button, activate_time)

    def _indicator_scroll(self, indicator, steps, direction):
        if not self.stopped and steps and direction in (Gdk.ScrollDirection.UP, Gdk.ScrollDirection.DOWN):
            self.toggle()

    def _xembed_scroll(self, icon, event):
        if self.stopped:
            return False
        if event.direction in (Gdk.ScrollDirection.UP, Gdk.ScrollDirection.DOWN):
            self.toggle()
            return True
        if event.direction == Gdk.ScrollDirection.SMOOTH:
            ok, dx, dy = event.get_scroll_deltas()
            if ok and abs(dy) > abs(dx) and dy:
                self.toggle()
                return True
        return False

    def _appeared(self, connection, name, owner):
        if self.stopped:
            return
        self.host_owner = owner
        def ready(source, result):
            try:
                proxy = Gio.DBusProxy.new_finish(result)
            except GLib.Error:
                return
            if self.stopped or self.host_owner != owner:
                return
            self.host_proxy = proxy
            proxy.connect('g-properties-changed', lambda *_: self._host_changed(proxy, owner))
            self._host_changed(proxy, owner)
        Gio.DBusProxy.new(connection, Gio.DBusProxyFlags.DO_NOT_AUTO_START, None,
                          owner, '/StatusNotifierWatcher', 'org.kde.StatusNotifierWatcher', None, ready)

    def _host_changed(self, proxy, owner):
        if self.stopped or self.host_owner != owner:
            return
        value = proxy.get_cached_property('IsStatusNotifierHostRegistered')
        self.using_sni = bool(value and value.unpack())
        if self.xembed:
            self.xembed.set_visible(not self.using_sni)
        self.indicator.set_status(Indicator.IndicatorStatus.ACTIVE if self.using_sni
                                  else Indicator.IndicatorStatus.PASSIVE)
        self._changed()

    def _vanished(self, connection, name):
        if self.stopped:
            return
        self.host_owner = None
        self.host_proxy = None
        self.using_sni = False
        # Disable Ayatana's own xembed fallback, so exactly one icon is shown.
        self.indicator.set_status(Indicator.IndicatorStatus.PASSIVE)
        if self.xembed:
            self.xembed.set_visible(True)
        self._changed()

    def available(self):
        if self.stopped:
            return False
        if self.using_sni:
            return bool(self.indicator.get_property('connected'))
        return bool(self.xembed and self.xembed.get_visible() and self.xembed.is_embedded())

    def _changed(self):
        if not self.stopped:
            self.changed(self.available())

    def retranslate(self):
        items = self.menu.get_children()
        for index, message in ((0, 'Open Blind Pew'), (1, 'Hide to tray'),
                               (5, 'Check and start IBus'), (7, 'About'), (8, 'Quit')):
            items[index].set_label(tr(message))
        if self.ibus_ready is not None:
            self.set_ibus_status(self.ibus_ready)
        else:
            self.status_item.set_label(tr('IBus: checking…'))

    def set_ibus_status(self, ready):
        self.ibus_ready = ready
        self.status_item.set_label(tr('IBus: running') if ready else tr('IBus: not running'))

    def _size_changed(self, _icon, _size):
        self._refresh_icon()
        return False

    def _refresh_icon(self, *_):
        if self.stopped:
            return
        settings = Gtk.Settings.get_default()
        theme = settings.get_property('gtk-theme-name') or ''
        color = self.source_item.get_style_context().get_color(Gtk.StateFlags.NORMAL)
        light_text = 0.2126 * color.red + 0.7152 * color.green + 0.0722 * color.blue > 0.6
        dark = settings.get_property('gtk-application-prefer-dark-theme') or 'dark' in theme.lower() or light_text
        panel = 'dark' if dark else 'light'
        height = self.xembed.get_size() if self.xembed and self.xembed.is_embedded() else 22
        size = min((16, 22, 24), key=lambda value: abs(value - height))
        state = 'on' if self.active else 'off'
        path = str(ICON_DIR / f'blind-pew-{panel}-{state}-{size}.svg')
        detail = self.source_item.get_label()
        self.indicator.set_icon_full(path, detail)
        if self.xembed and path != self.icon_path:
            self.xembed.set_from_file(path)
        self.icon_path = path

    def set_input(self, country, detail, active):
        if self.stopped:
            return
        self.country = country
        self.active = active
        self.source_item.set_label(detail)
        self.indicator.set_title('Blind Pew — ' + detail)
        if self.xembed:
            self.xembed.set_tooltip_text('Blind Pew — ' + detail)
        self._refresh_icon()

    def stop(self):
        self.stopped = True
        for handle in self.theme_handlers:
            Gtk.Settings.get_default().disconnect(handle)
        Gio.bus_unwatch_name(self.watch)
        self.indicator.set_status(Indicator.IndicatorStatus.PASSIVE)
        if self.xembed:
            self.xembed.set_visible(False)
