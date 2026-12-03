// ╭──────────────────────────────────────────────────────────────────────────╮
// │                                                                          │
// │   S Y S T E M   S E R V I C E                                            │
// │   power profile · pushed by the daemon, its presence asked over D-Bus    │
// │                                                                          │
// │   github.com/andreumassanet/impasto                                      │
// │                                                                          │
// ╰──────────────────────────────────────────────────────────────────────────╯

pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Services.UPower

import "../theme"

// The power profile, pushed by power-profiles-daemon over D-Bus. Whether the
// daemon answers at all is asked on the same bus, again as the controls open;
// the read starts the daemon if D-Bus can activate it.
Singleton {
    id: root

    property bool powerAvailable: false

    // The daemon's own names. Performance is offered only where the machine
    // has it.
    readonly property var powerProfiles: [
        { id: "power-saver", label: "Saver", icon: "󰌪" },
        { id: "balanced", label: "Balanced", icon: "󰗑" }
    ].concat(PowerProfiles.hasPerformanceProfile
        ? [{ id: "performance", label: "Performance", icon: "󰓅" }] : [])

    readonly property string powerProfile: !root.powerAvailable ? ""
        : PowerProfiles.profile === PowerProfile.PowerSaver ? "power-saver"
        : PowerProfiles.profile === PowerProfile.Performance ? "performance" : "balanced"
    readonly property var powerEntry:
        root.powerProfiles.find(profile => profile.id === root.powerProfile) ?? null
    readonly property string powerLabel: root.powerEntry?.label ?? ""
    readonly property string powerIcon: root.powerEntry?.icon ?? "󰗑"
    // Balanced is the resting state; the tile is lit by either other one.
    readonly property bool powerShifted: root.powerProfile !== ""
        && root.powerProfile !== "balanced"

    // The power page, declared since the island takes its size before the
    // panel exists: a heading and one row per profile.
    readonly property int panelWidth: 440
    readonly property int panelHeight: 2 * Theme.panelPadding + Theme.detailHeader
        + Theme.detailSection(root.powerProfiles.length)

    readonly property Process daemonProbe: Process {
        command: ["busctl", "--system", "get-property",
                  "org.freedesktop.UPower.PowerProfiles", "/org/freedesktop/UPower/PowerProfiles",
                  "org.freedesktop.UPower.PowerProfiles", "ActiveProfile"]
        running: true
        onExited: code => root.powerAvailable = code === 0
    }

    function refresh(): void {
        root.daemonProbe.running = true
    }

    function setPowerProfile(id: string): void {
        if (id !== "balanced")
            SettingsService.set("powerTileProfile", id)
        PowerProfiles.profile = id === "power-saver" ? PowerProfile.PowerSaver
            : id === "performance" ? PowerProfile.Performance : PowerProfile.Balanced
    }

    // The tile's press: back to balanced, or to the last other profile
    // picked, saver where that one is not on this machine.
    function togglePower(): void {
        if (root.powerShifted) {
            root.setPowerProfile("balanced")
            return
        }
        const kept = SettingsService.powerTileProfile
        root.setPowerProfile(root.powerProfiles.some(profile => profile.id === kept)
            ? kept : "power-saver")
    }
}
