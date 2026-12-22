"""The Manage / right-click menu shared by grid cards and the details page."""
from __future__ import annotations

from PySide6.QtWidgets import QInputDialog, QMenu

from app.i18n import tr
from ui.dialogs.dialogs import ChangePathDialog, EditGameDialog, GameSettingsDialog


def build_game_menu(ctl, game_id: int, parent, open_details=None, include_play=True) -> QMenu:
    g = ctl.game(game_id)
    m = QMenu(parent)
    if g is None:
        return m
    if include_play:
        if g.installed:
            m.addAction(tr("play").title(), lambda: ctl.play(game_id, parent))
        elif ctl.has_store(g):
            m.addAction(tr("open_store").title(), lambda: ctl.open_store(game_id))
        if open_details:
            m.addAction(tr("details"), lambda: open_details(game_id))
        m.addSeparator()
    m.addAction(tr("remove_from_favorites") if g.favorite else tr("add_to_favorites"), lambda: ctl.toggle_favorite(game_id))

    cats = m.addMenu(tr("categories"))
    colls = m.addMenu(tr("add_to_collection"))
    for c in ctl.db.list_categories():
        target = colls if c["kind"] == "collection" else cats
        a = target.addAction(c["name"])
        a.setCheckable(True)
        a.setChecked(c["name"] in g.categories)
        a.toggled.connect(lambda on, n=c["name"]: ctl.db.toggle_category(game_id, n, on))
    colls.addSeparator()

    def new_coll():
        name, ok = QInputDialog.getText(parent, tr("new_collection"), tr("name"))
        if ok and name.strip():
            ctl.db.create_category(name.strip(), "collection")
            ctl.db.toggle_category(game_id, name.strip(), True)
    colls.addAction("+ " + tr("new_collection"), new_coll)
    cats.addSeparator()

    def new_cat():
        name, ok = QInputDialog.getText(parent, tr("new_category"), tr("name"))
        if ok and name.strip():
            ctl.db.create_category(name.strip(), "category")
            ctl.db.toggle_category(game_id, name.strip(), True)
    cats.addAction("+ " + tr("new_category"), new_cat)

    m.addSeparator()
    m.addAction(tr("edit_details"), lambda: EditGameDialog(ctl.db, ctl.game(game_id), parent).exec())
    m.addAction(tr("change_cover"), lambda: EditGameDialog(ctl.db, ctl.game(game_id), parent).exec())
    m.addAction(tr("change_path"), lambda: ChangePathDialog(ctl.db, ctl.game(game_id), parent).exec())
    m.addAction(tr("game_settings"), lambda: GameSettingsDialog(ctl.db, ctl.game(game_id), parent, ctl).exec())
    from ui.perf import add_profile_menu
    add_profile_menu(m, ctl, game_id)
    if g.install_path:
        m.addAction(tr("open_folder"), lambda: ctl.open_folder(game_id))
    if ctl.has_store(g):
        m.addAction(tr("store_page"), lambda: ctl.open_store_page(game_id))
    if g.installed and ctl.uninstall_supported(g):
        m.addAction(tr("uninstall"), lambda: ctl.uninstall(game_id, parent))
    m.addSeparator()
    if g.hidden:
        m.addAction(tr("unhide_game"), lambda: ctl.db.update_game(game_id, hidden=False))
    else:
        m.addAction(tr("hide_game"), lambda: ctl.db.update_game(game_id, hidden=True))
    m.addAction(tr("remove_from_library"), lambda: ctl.remove_from_library(game_id, parent))
    return m
