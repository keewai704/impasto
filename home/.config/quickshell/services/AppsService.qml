// ╭──────────────────────────────────────────────────────────────────────────╮
// │                                                                          │
// │   A P P S   S E R V I C E                                                │
// │   windows matched to their desktop entries                               │
// │                                                                          │
// │   github.com/andreumassanet/impasto                                      │
// │                                                                          │
// ╰──────────────────────────────────────────────────────────────────────────╯

pragma Singleton

import QtQml
import QtQuick
import Quickshell

import "../theme"

// Which application each window belongs to, for the workspace strip's icons,
// the overview and the notification that brings its sender up.
//
// ── MATCHING WINDOWS TO DESKTOP ENTRIES ─────────────────────────────────────
//
// `StartupWMClass` is the intended field but many entries lack it, so the
// entry's file id, its last dotted segment, its `Exec` binary and its name
// are also scored, and the highest claim on a class wins. When several entries
// share a `StartupWMClass` (a browser and its web apps), the one whose id
// matches it wins. Unmatched windows are still shown under their class.
Singleton {
    id: root

    // ── APPLICATION INDEX ───────────────────────────────────────────────────

    readonly property var applications: LauncherService.applications

    function entryOf(id: string): var {
        return root.applications.find(app => app.id === id) ?? null
    }

    // `/usr/bin/foo %U` -> `foo`.
    function binaryOf(exec: string): string {
        const first = (exec ?? "").trim().split(/\s+/)[0] ?? ""
        return first.replace(/"/g, "").split("/").pop()
    }

    // Window class -> best-scoring entry id. Built once from the application
    // list instead of searched on every focus change.
    readonly property var classIndex: {
        const best = ({})
        const claim = (key, id, score) => {
            const normalised = (key ?? "").trim().toLowerCase()
            if (normalised === "")
                return
            const held = best[normalised]
            if (!held || score > held.score)
                best[normalised] = { id: id, score: score }
        }
        for (const app of root.applications) {
            const base = app.id.replace(/\.desktop$/, "")
            const wmclass = app.wmclass ?? ""
            claim(app.name, app.id, 1)
            claim(root.binaryOf(app.exec), app.id, 2)
            // `org.kde.okular` often has the window class `okular`.
            claim(base.split(".").pop(), app.id, 3)
            claim(base, app.id, 4)
            // Bonus when the id matches too: breaks ties between a browser
            // and its web apps.
            claim(wmclass, app.id,
                  wmclass.toLowerCase() === base.toLowerCase() ? 6 : 5)
        }
        return best
    }

    function idFor(windowClass: string): string {
        const key = (windowClass ?? "").trim().toLowerCase()
        const found = key === "" ? null : root.classIndex[key]
        return found ? found.id : ""
    }

    // ── RUNNING ─────────────────────────────────────────────────────────────
    //
    // The workspace strip draws the focused workspace's applications when
    // `workspaceApps` is on, so it keeps `HyprlandService.clients` live.
    readonly property bool stripApps: SettingsService.workspaceApps

    readonly property Binding watching: Binding {
        target: HyprlandService
        property: "watchClients"
        value: root.stripApps
    }

    onStripAppsChanged: {
        if (root.stripApps)
            HyprlandService.loadClients()
    }

    Component.onCompleted: {
        if (root.stripApps)
            HyprlandService.loadClients()
    }

    // One group per application in first-opened order. Windows without a
    // class are skipped.
    readonly property var groups: {
        const order = []
        const seen = ({})
        for (const client of HyprlandService.clients) {
            const cls = (client.class ?? "").trim()
            if (cls === "")
                continue
            const id = root.idFor(cls)
            const key = id !== "" ? id : `class:${cls.toLowerCase()}`
            if (!seen[key]) {
                seen[key] = { key: key, id: id, cls: cls, windows: [] }
                order.push(seen[key])
            }
            seen[key].windows.push(client)
        }
        return order
    }

    function groupFor(key: string): var {
        return root.groups.find(group => group.key === key) ?? null
    }

    // The application a notification came from, among the open windows: by
    // its desktop entry, else its name. A window class often extends the name
    // (`Brave` and `brave-browser`), so either may start with the other.
    // Null when none matches.
    function groupOfSender(desktopEntry: string, appName: string): var {
        const known = names => names.map(name => (name ?? "").trim().toLowerCase())
            .filter(name => name.length >= 3)
        const told = known([desktopEntry.replace(/\.desktop$/, ""), appName])
        return root.groups.find(group => known([group.id.replace(/\.desktop$/, ""), group.cls])
            .some(own => told.some(name => own.startsWith(name) || name.startsWith(own)))) ?? null
    }

    // True when `showSender` has an application to bring up or start.
    function canShowSender(desktopEntry: string, appName: string): bool {
        return root.groupOfSender(desktopEntry, appName) !== null
            || DesktopEntries.heuristicLookup(desktopEntry || appName) !== null
    }

    // Brings up the application a notification came from: its window, else a
    // new instance when it has a desktop entry. False when there is nothing to bring up.
    function showSender(desktopEntry: string, appName: string): bool {
        const group = root.groupOfSender(desktopEntry, appName)
        if (group) {
            HyprlandService.focusWindow(group.windows[0].address)
            return true
        }
        const entry = DesktopEntries.heuristicLookup(desktopEntry || appName)
        if (!entry)
            return false
        LauncherService.launchDesktop(entry.id)
        return true
    }

    // A fullscreen window on the workspace a screen is showing. Hyprland
    // reports maximised as 1 and fullscreen as 2; only the latter hides the
    // bar — and only on its own screen.
    function coveredOn(name: string): bool {
        const workspace = HyprlandService.activeOn(name)
        return workspace > 0 && HyprlandService.clients.some(
            client => (client.fullscreen ?? 0) >= 2
                && client.workspace && client.workspace.id === workspace)
    }

    // The screens a full-screen window covers, as one padded string. A plain value rather
    // than a list, so the bar works it out again when the answer changes
    // and not every time a window changes its title: the client list is read
    // here, once, instead of by every bar's binding.
    readonly property string coveredScreens: {
        let out = " "
        for (const screen of Quickshell.screens)
            if (root.coveredOn(screen.name))
                out += screen.name + " "
        return out
    }
}
